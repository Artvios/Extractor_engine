"""Phase 3: Universal Extract - Prefect flow implementation"""

import asyncio
import json
import csv
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Optional
from collections import defaultdict
import yaml
from prefect import flow, task

from ..models.phase3_config import Phase3Config, ExtractionResult, ExtractionScope
from ..services.text_chunker import TextChunker
from ..services.tag_matcher import TagMatcher
from ..services.llm_extractor import LLMExtractor
from ..services.job_manager import JobManager
from ..services.deduplicator import Deduplicator
from ..services.bundle_manager import BundleManager
from ..utils.logging import broadcast_log
from ..utils.metrics import record_metric, record_batch_metrics
from ..utils.files import save_json, save_yaml


@task(name="load_bundles")
async def load_bundles_task(run_id: str, phase2_run_id: Optional[str] = None) -> List[Any]:
    """Load content bundles from Phase 2"""
    await broadcast_log(run_id, "Loading content bundles", "INFO")
    
    # Find Phase 2 run directory
    if phase2_run_id:
        bundle_dir = Path(f"runs/{phase2_run_id}")
    else:
        # Find most recent Phase 2 run
        phase2_runs = sorted(
            Path("runs").glob("phase2-*/bundles"),
            key=lambda p: p.stat().st_mtime,
            reverse=True
        )
        
        if not phase2_runs:
            raise ValueError("No Phase 2 runs found. Please run Phase 2 first.")
        
        bundle_dir = phase2_runs[0].parent
    
    # Load bundles
    bundle_manager = BundleManager(bundle_dir)
    bundles = await bundle_manager.list_bundles(run_id)
    
    await broadcast_log(
        run_id,
        f"Loaded {len(bundles)} bundles from {bundle_dir}",
        "INFO"
    )
    
    return bundles


@task(name="init_services")
async def init_services_task(run_id: str, config: Phase3Config) -> Dict[str, Any]:
    """Initialize all extraction services"""
    await broadcast_log(run_id, "Initializing extraction services", "INFO")
    
    services = {
        'chunker': TextChunker(config.chunking),
        'tag_matcher': TagMatcher(config.tag_groups),
        'llm_extractor': LLMExtractor(config.llm),
        'job_manager': JobManager(config.jobs_dir),
        'deduplicator': Deduplicator(config.deduplication)
    }
    
    # Load extraction jobs
    job_count = await services['job_manager'].load_jobs(run_id, config.jobs)
    
    await broadcast_log(
        run_id,
        f"Services initialized with {job_count} extraction jobs",
        "INFO"
    )
    
    return services


@task(name="process_bundle")
async def process_bundle_task(
    run_id: str,
    bundle: Any,
    services: Dict[str, Any],
    config: Phase3Config
) -> List[ExtractionResult]:
    """Process a single bundle through all extraction jobs"""
    results = []
    
    # Load bundle content
    bundle_path = Path(f"runs/{bundle.bundle_id}")
    
    # Try to load markdown first, fallback to HTML
    content_file = bundle_path / "bundles" / bundle.bundle_id / "raw.md"
    if not content_file.exists():
        content_file = bundle_path / "bundles" / bundle.bundle_id / "raw.html"
    
    if not content_file.exists():
        await broadcast_log(
            run_id,
            f"No content found for bundle {bundle.bundle_id}",
            "WARNING"
        )
        return results
    
    content = content_file.read_text(encoding='utf-8')
    
    # Process each job
    for job_name in services['job_manager'].list_jobs():
        job = services['job_manager'].get_job(job_name)
        
        if not job or not job.enabled:
            continue
        
        try:
            # Extract content based on job scope
            if job.scope == ExtractionScope.PAGE:
                # Page-level extraction
                segments = [content]
            else:
                # Record-level extraction with selector
                segments = services['job_manager'].filter_content_for_job(
                    job,
                    content,
                    services['chunker']
                )
            
            # Extract from each segment
            job_records = []
            
            for segment in segments:
                # Chunk if needed
                chunks = await services['chunker'].chunk_text(
                    run_id,
                    segment,
                    preserve_patterns=job.schema.get('preserve_patterns')
                )
                
                for chunk in chunks:
                    # Extract structured data
                    extraction_response = await services['llm_extractor'].extract(
                        run_id,
                        chunk.text,
                        job.prompt,
                        job.schema,
                        {'url': bundle.url}
                    )
                    
                    if extraction_response.success and extraction_response.data:
                        # Handle single record or list of records
                        if isinstance(extraction_response.data, list):
                            job_records.extend(extraction_response.data)
                        else:
                            job_records.append(extraction_response.data)
            
            if job_records:
                # Apply schema defaults
                job_records = services['job_manager'].apply_schema_defaults(
                    job_records,
                    job.schema
                )
                
                # Filter by confidence
                job_records = services['job_manager'].filter_by_confidence(
                    job_records,
                    job.min_confidence
                )
                
                # Apply tags
                for record in job_records:
                    # Match tags at all scopes
                    tag_results = await services['tag_matcher'].match_all_scopes(
                        run_id,
                        bundle.url,
                        content,
                        record.get('question', '') + ' ' + record.get('answer', ''),
                        job.tag_groups
                    )
                    
                    # Merge tags
                    merged_tags = services['tag_matcher'].merge_tags(tag_results)
                    
                    # Add tags to record
                    for group_name, tags in merged_tags.items():
                        record[f"{group_name}_tags"] = tags
                    
                    # Add metadata
                    record['url'] = bundle.url
                    record['bundle_id'] = bundle.bundle_id
                
                # Create extraction result
                result = ExtractionResult(
                    bundle_id=bundle.bundle_id,
                    job_name=job_name,
                    success=True,
                    records=job_records,
                    url=bundle.url,
                    extraction_method=config.llm.provider.value,
                    model_used=config.llm.model,
                    tokens_used=sum(r.tokens_used for r in job_records if hasattr(r, 'tokens_used')),
                    cost=sum(r.cost for r in job_records if hasattr(r, 'cost')),
                )
                
                results.append(result)
                
        except Exception as e:
            await broadcast_log(
                run_id,
                f"Failed to process job {job_name} for bundle {bundle.bundle_id}: {str(e)}",
                "ERROR"
            )
            
            # Add failed result
            results.append(ExtractionResult(
                bundle_id=bundle.bundle_id,
                job_name=job_name,
                success=False,
                url=bundle.url,
                extraction_method=config.llm.provider.value,
                model_used=config.llm.model,
                error=str(e)
            ))
    
    return results


@task(name="aggregate_results")
async def aggregate_results_task(
    run_id: str,
    all_results: List[ExtractionResult],
    services: Dict[str, Any],
    config: Phase3Config
) -> Dict[str, List[Dict[str, Any]]]:
    """Aggregate results by job and apply deduplication"""
    await broadcast_log(run_id, "Aggregating extraction results", "INFO")
    
    # Group by job
    job_records: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    
    for result in all_results:
        if result.success and result.records:
            job_records[result.job_name].extend(result.records)
    
    # Deduplicate within each job
    if config.deduplication.enabled:
        for job_name, records in job_records.items():
            job = services['job_manager'].get_job(job_name)
            
            if job and job.deduplicate:
                deduplicated = await services['deduplicator'].deduplicate_records(
                    run_id,
                    records,
                    group_by='url'  # Group by URL before deduplication
                )
                
                job_records[job_name] = deduplicated
    
    # Log summary
    for job_name, records in job_records.items():
        await broadcast_log(
            run_id,
            f"Job '{job_name}': {len(records)} records extracted",
            "INFO"
        )
    
    return dict(job_records)


@task(name="generate_outputs")
async def generate_outputs_task(
    run_id: str,
    job_records: Dict[str, List[Dict[str, Any]]],
    services: Dict[str, Any],
    config: Phase3Config
) -> Dict[str, Path]:
    """Generate output files in various formats"""
    await broadcast_log(run_id, "Generating output files", "INFO")
    
    run_dir = Path(f"runs/{run_id}")
    output_files = {}
    
    for job_name, records in job_records.items():
        if not records:
            continue
        
        # JSONL format (default)
        if 'jsonl' in config.output.formats:
            jsonl_file = run_dir / f"{job_name}.jsonl"
            with open(jsonl_file, 'w', encoding='utf-8') as f:
                for record in records:
                    f.write(json.dumps(record, ensure_ascii=False) + '\n')
            output_files[f"{job_name}_jsonl"] = jsonl_file
        
        # CSV format
        if 'csv' in config.output.formats and records:
            csv_file = run_dir / f"{job_name}.csv"
            
            # Get all field names
            fieldnames = set()
            for record in records:
                fieldnames.update(record.keys())
            fieldnames = sorted(list(fieldnames))
            
            with open(csv_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(records)
            
            output_files[f"{job_name}_csv"] = csv_file
        
        # JSON format (single file)
        if 'json' in config.output.formats:
            json_file = run_dir / f"{job_name}.json"
            save_json(json_file, records)
            output_files[f"{job_name}_json"] = json_file
    
    # Generate pivot tables
    if config.output.generate_pivots:
        await generate_pivot_tables_task(
            run_id,
            job_records,
            config.output.pivot_tag_groups or ['company', 'topic'],
            run_dir,
            output_files
        )
    
    return output_files


@task(name="generate_pivot_tables")
async def generate_pivot_tables_task(
    run_id: str,
    job_records: Dict[str, List[Dict[str, Any]]],
    tag_groups: List[str],
    run_dir: Path,
    output_files: Dict[str, Path]
):
    """Generate pivot tables by tag groups"""
    await broadcast_log(run_id, "Generating pivot tables", "INFO")
    
    for tag_group in tag_groups:
        tag_field = f"{tag_group}_tags"
        
        # Aggregate counts by tag
        tag_counts = defaultdict(lambda: defaultdict(int))
        
        for job_name, records in job_records.items():
            for record in records:
                tags = record.get(tag_field, [])
                if isinstance(tags, list):
                    for tag in tags:
                        tag_counts[tag][job_name] += 1
                        tag_counts[tag]['total'] += 1
        
        if tag_counts:
            # Create pivot CSV
            pivot_file = run_dir / f"{tag_group}_pivot.csv"
            
            # Get all job names
            all_jobs = sorted(set(
                job for counts in tag_counts.values()
                for job in counts.keys()
                if job != 'total'
            ))
            
            with open(pivot_file, 'w', newline='', encoding='utf-8') as f:
                fieldnames = ['tag'] + all_jobs + ['total']
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                
                for tag, counts in sorted(tag_counts.items()):
                    row = {'tag': tag}
                    for job in all_jobs:
                        row[job] = counts.get(job, 0)
                    row['total'] = counts['total']
                    writer.writerow(row)
            
            output_files[f"{tag_group}_pivot"] = pivot_file
            
            await broadcast_log(
                run_id,
                f"Generated {tag_group} pivot with {len(tag_counts)} tags",
                "INFO"
            )


@task(name="save_metrics")
async def save_metrics_task(
    run_id: str,
    metrics_summary: Dict[str, Any]
):
    """Save extraction metrics"""
    metrics_file = Path(f"runs/{run_id}/extraction_metrics.json")
    save_json(metrics_file, metrics_summary)
    
    await broadcast_log(
        run_id,
        f"Phase 3 metrics saved: {metrics_summary.get('total_extracted', 0)} records extracted",
        "INFO"
    )


@flow(name="phase3_universal_extract")
async def phase3_universal_extract_flow(run_id: str, config: Dict[str, Any]):
    """Phase 3: Universal extraction from content bundles"""
    
    start_time = datetime.utcnow()
    
    try:
        await broadcast_log(run_id, "=== PHASE 3: UNIVERSAL EXTRACT START ===", "INFO")
        
        # Parse configuration
        phase3_config = Phase3Config(**config)
        
        # Create run directory
        run_dir = Path(f"runs/{run_id}")
        run_dir.mkdir(parents=True, exist_ok=True)
        
        # Save configuration
        config_file = run_dir / "phase3_config.yaml"
        save_yaml(config_file, config)
        
        # Load bundles from Phase 2
        phase2_run_id = config.get('phase2_run_id')
        bundles = await load_bundles_task(run_id, phase2_run_id)
        
        # Initialize services
        services = await init_services_task(run_id, phase3_config)
        
        # Process bundles in batches
        batch_size = phase3_config.batch_size
        all_results = []
        total_cost = 0.0
        
        for i in range(0, len(bundles), batch_size):
            batch = bundles[i:i + batch_size]
            
            await broadcast_log(
                run_id,
                f"Processing batch {i // batch_size + 1}/{(len(bundles) + batch_size - 1) // batch_size}",
                "INFO"
            )
            
            # Process batch concurrently
            batch_tasks = [
                process_bundle_task(run_id, bundle, services, phase3_config)
                for bundle in batch
            ]
            
            batch_results = await asyncio.gather(*batch_tasks, return_exceptions=True)
            
            # Collect results
            for results in batch_results:
                if isinstance(results, Exception):
                    await broadcast_log(
                        run_id,
                        f"Batch processing error: {str(results)}",
                        "ERROR"
                    )
                else:
                    all_results.extend(results)
                    
                    # Track costs
                    for result in results:
                        if result.success:
                            total_cost += result.cost
            
            # Check cost limits
            if total_cost >= phase3_config.cost_limits['max_total_cost']:
                await broadcast_log(
                    run_id,
                    f"Cost limit reached: ${total_cost:.2f}",
                    "WARNING"
                )
                break
        
        # Aggregate results by job
        job_records = await aggregate_results_task(
            run_id,
            all_results,
            services,
            phase3_config
        )
        
        # Generate output files
        output_files = await generate_outputs_task(
            run_id,
            job_records,
            services,
            phase3_config
        )
        
        # Calculate summary metrics
        total_extracted = sum(len(records) for records in job_records.values())
        successful_bundles = len(set(r.bundle_id for r in all_results if r.success))
        failed_bundles = len(set(r.bundle_id for r in all_results if not r.success))
        
        metrics_summary = {
            'phase': 'universal_extract',
            'start_time': start_time.isoformat(),
            'end_time': datetime.utcnow().isoformat(),
            'duration_seconds': (datetime.utcnow() - start_time).total_seconds(),
            'total_bundles': len(bundles),
            'successful_bundles': successful_bundles,
            'failed_bundles': failed_bundles,
            'total_extracted': total_extracted,
            'records_by_job': {job: len(records) for job, records in job_records.items()},
            'total_cost': round(total_cost, 2),
            'llm_provider': phase3_config.llm.provider.value,
            'llm_model': phase3_config.llm.model,
            'status': 'completed'
        }
        
        # Save metrics
        await save_metrics_task(run_id, metrics_summary)
        
        # Record completion metrics
        await record_batch_metrics(
            run_id,
            [
                ('phase3_completion', 'duration_seconds', metrics_summary['duration_seconds'], None),
                ('phase3_completion', 'records_extracted', total_extracted, None),
                ('phase3_completion', 'total_cost_usd', total_cost, None)
            ]
        )
        
        await broadcast_log(run_id, "=== PHASE 3: UNIVERSAL EXTRACT COMPLETE ===", "INFO")
        
        return {
            'status': 'completed',
            'extracted': total_extracted,
            'output_files': {k: str(v) for k, v in output_files.items()}
        }
        
    except Exception as e:
        await broadcast_log(run_id, f"Phase 3 failed: {str(e)}", "ERROR")
        
        # Save error metrics
        metrics_summary = {
            'phase': 'universal_extract',
            'start_time': start_time.isoformat(),
            'end_time': datetime.utcnow().isoformat(),
            'duration_seconds': (datetime.utcnow() - start_time).total_seconds(),
            'status': 'failed',
            'error': str(e)
        }
        
        await save_metrics_task(run_id, metrics_summary)
        
        raise