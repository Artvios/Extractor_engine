"""Phase 2: Crawl & Extract - Prefect flow implementation"""

import asyncio
import csv
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Set, Optional
import yaml
from prefect import flow, task

from ..models.phase2_config import Phase2Config, CrawlerConfig, FetcherType
from ..services.firecrawl_service import FirecrawlService, FirecrawlResult
from ..services.domain_policy import DomainPolicyManager
from ..services.bundle_manager import BundleManager
from ..services.pagination_detector import PaginationDetector
from ..utils.logging import broadcast_log
from ..utils.metrics import record_metric, record_batch_metrics
from ..utils.files import load_urls_file, save_json, save_yaml


@task(name="load_urls")
async def load_urls_task(run_id: str, config: CrawlerConfig, input_file: str) -> List[str]:
    """Load URLs from input file based on mode"""
    await broadcast_log(run_id, f"Loading URLs in {config.mode} mode", "INFO")
    
    if config.mode == "manual" and config.input_file:
        # Manual mode - use specified file
        urls_path = Path(config.input_file)
    else:
        # Auto mode - use input from Phase 1
        urls_path = Path(input_file)
    
    if not urls_path.exists():
        raise FileNotFoundError(f"Input URLs file not found: {urls_path}")
    
    urls = load_urls_file(urls_path)
    
    # Apply max_urls limit
    if config.max_urls and len(urls) > config.max_urls:
        urls = urls[:config.max_urls]
        await broadcast_log(
            run_id,
            f"Limited to {config.max_urls} URLs (from {len(urls)} total)",
            "INFO"
        )
    
    await broadcast_log(run_id, f"Loaded {len(urls)} URLs to process", "INFO")
    return urls


@task(name="init_services")
async def init_services_task(run_id: str, config: CrawlerConfig) -> Dict[str, Any]:
    """Initialize all required services"""
    await broadcast_log(run_id, "Initializing services", "INFO")
    
    # Initialize services
    services = {
        'firecrawl': FirecrawlService(config.firecrawl),
        'policy_manager': DomainPolicyManager(default_policies=config.domain_policies),
        'bundle_manager': BundleManager(Path(f"runs/{run_id}")),
        'pagination_detector': PaginationDetector(config.pagination)
    }
    
    # Playwright will be initialized on-demand if needed
    services['playwright'] = None
    
    await broadcast_log(run_id, "Services initialized", "INFO")
    return services


@task(name="process_url_batch")
async def process_url_batch_task(
    run_id: str,
    urls: List[str],
    services: Dict[str, Any],
    config: CrawlerConfig,
    processed_urls: Set[str]
) -> List[Dict[str, Any]]:
    """Process a batch of URLs"""
    results = []
    
    for url in urls:
        if url in processed_urls:
            continue
            
        try:
            # Check if already processed (duplicate check)
            if services['bundle_manager'].check_duplicate(url):
                await broadcast_log(run_id, f"Skipping duplicate: {url}", "INFO")
                processed_urls.add(url)
                continue
            
            # Look up domain policy
            policy = services['policy_manager'].lookup_policy(url)
            
            await broadcast_log(
                run_id,
                f"Processing {url} with {policy.fetcher.value} (policy: {policy.pattern})",
                "INFO"
            )
            
            # Fetch content based on policy
            if policy.fetcher == FetcherType.FIRECRAWL:
                # Use Firecrawl
                firecrawl_result = await services['firecrawl'].scrape_url(
                    run_id,
                    url,
                    policy.strategy_params
                )
                
                if firecrawl_result.success:
                    # Create bundle
                    bundle = await services['bundle_manager'].create_bundle(
                        run_id,
                        url,
                        firecrawl_result.html,
                        firecrawl_result.markdown,
                        firecrawl_result.metadata,
                        source="firecrawl"
                    )
                    
                    results.append({
                        'url': url,
                        'status': 'success',
                        'bundle_id': bundle.bundle_id,
                        'source': 'firecrawl',
                        'cost': firecrawl_result.cost
                    })
                    
                    # Detect pagination if enabled
                    if config.pagination.enabled:
                        pagination_result = await services['pagination_detector'].detect_pagination(
                            run_id,
                            url,
                            firecrawl_result.html,
                            processed_urls
                        )
                        
                        if pagination_result.found_urls:
                            await broadcast_log(
                                run_id,
                                f"Found {len(pagination_result.found_urls)} paginated URLs",
                                "INFO"
                            )
                            
                            # Add to processing queue (would be handled in main flow)
                            results[-1]['pagination_urls'] = pagination_result.found_urls
                            results[-1]['needs_javascript'] = pagination_result.needs_javascript
                else:
                    results.append({
                        'url': url,
                        'status': 'failed',
                        'error': firecrawl_result.error,
                        'source': 'firecrawl'
                    })
                    
            elif policy.fetcher == FetcherType.PLAYWRIGHT:
                # Use Playwright (placeholder - would initialize service on demand)
                await broadcast_log(
                    run_id,
                    f"Playwright not implemented yet, falling back to Firecrawl for {url}",
                    "WARNING"
                )
                
                # Fallback to Firecrawl
                firecrawl_result = await services['firecrawl'].scrape_url(run_id, url)
                
                if firecrawl_result.success:
                    bundle = await services['bundle_manager'].create_bundle(
                        run_id,
                        url,
                        firecrawl_result.html,
                        firecrawl_result.markdown,
                        firecrawl_result.metadata,
                        source="firecrawl_fallback"
                    )
                    
                    results.append({
                        'url': url,
                        'status': 'success',
                        'bundle_id': bundle.bundle_id,
                        'source': 'firecrawl_fallback'
                    })
                else:
                    results.append({
                        'url': url,
                        'status': 'failed',
                        'error': firecrawl_result.error,
                        'source': 'firecrawl_fallback'
                    })
            
            processed_urls.add(url)
            
        except Exception as e:
            await broadcast_log(
                run_id,
                f"Error processing {url}: {str(e)}",
                "ERROR"
            )
            
            results.append({
                'url': url,
                'status': 'failed',
                'error': str(e),
                'source': 'unknown'
            })
            
            processed_urls.add(url)
    
    return results


@task(name="save_crawl_report")
async def save_crawl_report_task(
    run_id: str,
    all_results: List[Dict[str, Any]],
    services: Dict[str, Any]
) -> Path:
    """Generate and save crawl report"""
    report_path = Path(f"runs/{run_id}/crawl_report.csv")
    
    with open(report_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=[
            'url', 'status', 'bundle_id', 'source', 'cost', 'error', 'timestamp'
        ])
        writer.writeheader()
        
        for result in all_results:
            row = {
                'url': result['url'],
                'status': result['status'],
                'bundle_id': result.get('bundle_id', ''),
                'source': result.get('source', ''),
                'cost': result.get('cost', 0.0),
                'error': result.get('error', ''),
                'timestamp': datetime.utcnow().isoformat()
            }
            writer.writerow(row)
    
    # Also save failures separately for easy retry
    failures = [r for r in all_results if r['status'] == 'failed']
    if failures:
        failures_path = Path(f"runs/{run_id}/failures.csv")
        with open(failures_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=['url', 'error', 'source'])
            writer.writeheader()
            for failure in failures:
                writer.writerow({
                    'url': failure['url'],
                    'error': failure.get('error', 'Unknown'),
                    'source': failure.get('source', 'unknown')
                })
        
        await broadcast_log(
            run_id,
            f"Saved {len(failures)} failed URLs to failures.csv",
            "WARNING"
        )
    
    return report_path


@task(name="create_archives")
async def create_archives_task(
    run_id: str,
    services: Dict[str, Any],
    config: Dict[str, bool]
) -> Dict[str, Path]:
    """Create content archives if configured"""
    archives = {}
    
    if config.get('compress_bundles', True):
        html_zip, md_zip = await services['bundle_manager'].create_archives(run_id)
        archives['html_zip'] = html_zip
        archives['markdown_zip'] = md_zip
    
    return archives


@task(name="save_phase2_metrics")
async def save_phase2_metrics_task(
    run_id: str,
    metrics_summary: Dict[str, Any]
):
    """Save phase 2 execution metrics"""
    metrics_file = Path(f"runs/{run_id}/phase2_metrics.json")
    save_json(metrics_file, metrics_summary)
    
    await broadcast_log(
        run_id,
        f"Phase 2 metrics saved: {metrics_summary.get('total_processed', 0)} URLs processed",
        "INFO"
    )


@flow(name="phase2_crawl_extract")
async def phase2_crawl_extract_flow(run_id: str, config: Dict[str, Any]):
    """Phase 2: Crawl & Extract content from URLs"""
    
    start_time = datetime.utcnow()
    
    try:
        await broadcast_log(run_id, "=== PHASE 2: CRAWL & EXTRACT START ===", "INFO")
        
        # Parse configuration
        phase2_config = Phase2Config(**config)
        
        # Create run directory
        run_dir = Path(f"runs/{run_id}")
        run_dir.mkdir(parents=True, exist_ok=True)
        
        # Save configuration
        config_file = run_dir / "phase2_config.yaml"
        save_yaml(config_file, config)
        
        # Load URLs
        urls = await load_urls_task(
            run_id,
            phase2_config.crawler_config,
            phase2_config.input_urls_file
        )
        
        # Initialize services
        services = await init_services_task(run_id, phase2_config.crawler_config)
        
        # Process URLs in batches
        batch_size = phase2_config.crawler_config.batch_size
        all_results = []
        processed_urls = set()
        total_cost = 0.0
        
        # Add pagination queue
        pagination_queue = []
        
        for i in range(0, len(urls), batch_size):
            batch = urls[i:i + batch_size]
            
            await broadcast_log(
                run_id,
                f"Processing batch {i // batch_size + 1}/{(len(urls) + batch_size - 1) // batch_size}",
                "INFO"
            )
            
            # Process batch
            batch_results = await process_url_batch_task(
                run_id,
                batch,
                services,
                phase2_config.crawler_config,
                processed_urls
            )
            
            # Collect results
            all_results.extend(batch_results)
            
            # Extract pagination URLs
            for result in batch_results:
                if 'pagination_urls' in result:
                    pagination_queue.extend(result['pagination_urls'])
                
                # Track costs
                if 'cost' in result:
                    total_cost += result['cost']
            
            # Check cost limits
            if total_cost >= phase2_config.cost_limits['max_total_cost']:
                await broadcast_log(
                    run_id,
                    f"Cost limit reached: ${total_cost:.2f}",
                    "WARNING"
                )
                break
        
        # Process pagination URLs if any
        if pagination_queue and phase2_config.crawler_config.pagination.enabled:
            await broadcast_log(
                run_id,
                f"Processing {len(pagination_queue)} pagination URLs",
                "INFO"
            )
            
            # Limit pagination URLs
            max_pagination = min(
                len(pagination_queue),
                phase2_config.crawler_config.pagination.max_total_pages
            )
            pagination_queue = pagination_queue[:max_pagination]
            
            # Process in batches
            for i in range(0, len(pagination_queue), batch_size):
                batch = pagination_queue[i:i + batch_size]
                
                batch_results = await process_url_batch_task(
                    run_id,
                    batch,
                    services,
                    phase2_config.crawler_config,
                    processed_urls
                )
                
                all_results.extend(batch_results)
        
        # Generate reports
        report_path = await save_crawl_report_task(run_id, all_results, services)
        
        # Create archives
        archives = await create_archives_task(
            run_id,
            services,
            phase2_config.output_options
        )
        
        # Get bundle statistics
        bundle_stats = await services['bundle_manager'].get_bundle_stats(run_id)
        
        # Calculate summary metrics
        successful = sum(1 for r in all_results if r['status'] == 'success')
        failed = sum(1 for r in all_results if r['status'] == 'failed')
        
        metrics_summary = {
            'phase': 'crawl_extract',
            'start_time': start_time.isoformat(),
            'end_time': datetime.utcnow().isoformat(),
            'duration_seconds': (datetime.utcnow() - start_time).total_seconds(),
            'total_urls_input': len(urls),
            'total_processed': len(all_results),
            'successful': successful,
            'failed': failed,
            'success_rate': successful / len(all_results) if all_results else 0,
            'total_cost': round(total_cost, 2),
            'bundle_stats': bundle_stats,
            'status': 'completed'
        }
        
        # Save metrics
        await save_phase2_metrics_task(run_id, metrics_summary)
        
        # Record completion metrics
        await record_batch_metrics(
            run_id,
            [
                ('phase2_completion', 'duration_seconds', metrics_summary['duration_seconds'], None),
                ('phase2_completion', 'urls_processed', len(all_results), None),
                ('phase2_completion', 'success_rate', metrics_summary['success_rate'], None),
                ('phase2_completion', 'total_cost_usd', total_cost, None)
            ]
        )
        
        # Output summary
        output_summary = {
            'status': 'completed',
            'processed': len(all_results),
            'successful': successful,
            'report_file': str(report_path),
            'bundles_created': bundle_stats['total_bundles']
        }
        
        if archives:
            output_summary['archives'] = {k: str(v) for k, v in archives.items()}
        
        await broadcast_log(run_id, "=== PHASE 2: CRAWL & EXTRACT COMPLETE ===", "INFO")
        
        return output_summary
        
    except Exception as e:
        await broadcast_log(run_id, f"Phase 2 failed: {str(e)}", "ERROR")
        
        # Save error metrics
        metrics_summary = {
            'phase': 'crawl_extract',
            'start_time': start_time.isoformat(),
            'end_time': datetime.utcnow().isoformat(),
            'duration_seconds': (datetime.utcnow() - start_time).total_seconds(),
            'status': 'failed',
            'error': str(e)
        }
        
        await save_phase2_metrics_task(run_id, metrics_summary)
        
        raise