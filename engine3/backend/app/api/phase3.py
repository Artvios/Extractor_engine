"""Phase 3 specific API endpoints"""

from fastapi import APIRouter, HTTPException, BackgroundTasks, Response, UploadFile, File
from typing import Dict, Any, List, Optional
from pathlib import Path
import json
import yaml
import csv
import io

from app.models.phase3_config import Phase3Config, ExtractionJobConfig, TagGroupConfig
from app.flows.phase3_universal_extract import phase3_universal_extract_flow
from app.services.job_manager import JobManager
from app.services.tag_matcher import TagMatcher
from app.utils.logging import broadcast_log

router = APIRouter()


@router.post("/runs/phase3")
async def create_phase3_run(
    config: Phase3Config,
    background_tasks: BackgroundTasks
) -> Dict[str, Any]:
    """
    Create and start a Phase 3 universal extraction run
    
    Args:
        config: Phase 3 configuration
        
    Returns:
        Run information including run_id
    """
    import uuid
    from datetime import datetime
    
    # Generate run ID
    timestamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    rand_suffix = str(uuid.uuid4())[:8]
    run_id = f"phase3-{timestamp}-{rand_suffix}"
    
    # Create run directory
    run_dir = Path(f"runs/{run_id}")
    run_dir.mkdir(parents=True, exist_ok=True)
    
    # Find Phase 2 output if not specified
    phase2_run_id = None
    if not phase2_run_id:
        # Find most recent Phase 2 run
        phase2_runs = list(Path("runs").glob("phase2-*/bundles"))
        if not phase2_runs:
            return {
                "error": "No Phase 2 output found. Please run Phase 2 first.",
                "status": "failed"
            }
        phase2_runs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        phase2_run_id = phase2_runs[0].parent.name
    
    # Save configuration
    config_dict = config.dict()
    config_dict['phase2_run_id'] = phase2_run_id
    config_file = run_dir / "config.yaml"
    config_file.write_text(yaml.dump(config_dict, default_flow_style=False))
    
    # Start flow in background
    background_tasks.add_task(
        phase3_universal_extract_flow,
        run_id=run_id,
        config=config_dict
    )
    
    return {
        "run_id": run_id,
        "status": "started",
        "phase": "3",
        "phase2_run_id": phase2_run_id,
        "config": config_dict,
        "started_at": datetime.utcnow().isoformat() + "Z"
    }


@router.get("/runs/{run_id}/phase3/status")
async def get_phase3_status(run_id: str) -> Dict[str, Any]:
    """
    Get detailed status of a Phase 3 run
    
    Args:
        run_id: Run identifier
        
    Returns:
        Detailed status including metrics
    """
    run_dir = Path(f"runs/{run_id}")
    
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found")
    
    # Check if phase 3 run
    if not run_id.startswith("phase3-"):
        raise HTTPException(status_code=400, detail="Not a Phase 3 run")
    
    status = {
        "run_id": run_id,
        "phase": "3"
    }
    
    # Check for metrics file
    metrics_file = run_dir / "extraction_metrics.json"
    if metrics_file.exists():
        metrics = json.loads(metrics_file.read_text())
        status.update(metrics)
    else:
        status["status"] = "running"
    
    # Add file information
    files = {
        "config": (run_dir / "phase3_config.yaml").exists(),
        "metrics": metrics_file.exists()
    }
    
    # Check for output files
    for file_path in run_dir.glob("*.jsonl"):
        files[f"output_{file_path.stem}"] = True
    
    for file_path in run_dir.glob("*_pivot.csv"):
        files[f"pivot_{file_path.stem}"] = True
    
    status["files"] = files
    
    return status


@router.get("/runs/{run_id}/phase3/results")
async def get_phase3_results(run_id: str) -> Dict[str, Any]:
    """
    Get Phase 3 extraction results
    
    Args:
        run_id: Run identifier
        
    Returns:
        Phase 3 execution results
    """
    run_dir = Path(f"runs/{run_id}")
    
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found")
    
    # Check if completed
    metrics_file = run_dir / "extraction_metrics.json"
    if not metrics_file.exists():
        return {"status": "running", "message": "Phase 3 still in progress"}
    
    metrics = json.loads(metrics_file.read_text())
    if metrics.get("status") != "completed":
        return {"status": metrics.get("status", "unknown"), "error": metrics.get("error")}
    
    # Load results
    results = {
        "status": "completed",
        "metrics": metrics,
        "output_files": {}
    }
    
    # List output files
    for jsonl_file in run_dir.glob("*.jsonl"):
        job_name = jsonl_file.stem
        
        # Count records
        record_count = sum(1 for _ in open(jsonl_file))
        
        results["output_files"][job_name] = {
            "file": str(jsonl_file.name),
            "records": record_count,
            "size_kb": jsonl_file.stat().st_size // 1024
        }
    
    # List pivot tables
    results["pivot_tables"] = []
    for pivot_file in run_dir.glob("*_pivot.csv"):
        results["pivot_tables"].append(pivot_file.name)
    
    return results


@router.get("/runs/{run_id}/phase3/extractions/{job_name}")
async def get_extractions(
    run_id: str,
    job_name: str,
    format: str = "json",
    limit: int = 100,
    offset: int = 0
) -> Any:
    """
    Get extracted records for a specific job
    
    Args:
        run_id: Run identifier
        job_name: Extraction job name
        format: Output format (json, csv)
        limit: Maximum records to return
        offset: Offset for pagination
        
    Returns:
        Extracted records
    """
    run_dir = Path(f"runs/{run_id}")
    jsonl_file = run_dir / f"{job_name}.jsonl"
    
    if not jsonl_file.exists():
        raise HTTPException(status_code=404, detail=f"No results for job '{job_name}'")
    
    # Load records
    records = []
    with open(jsonl_file, 'r', encoding='utf-8') as f:
        for i, line in enumerate(f):
            if i >= offset and len(records) < limit:
                records.append(json.loads(line))
            elif i >= offset + limit:
                break
    
    if format == "csv":
        # Convert to CSV
        if not records:
            return Response(content="", media_type="text/csv")
        
        output = io.StringIO()
        fieldnames = sorted(set(k for r in records for k in r.keys()))
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)
        
        return Response(
            content=output.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": f"attachment; filename={job_name}_extract.csv"
            }
        )
    else:
        return {
            "job_name": job_name,
            "total": sum(1 for _ in open(jsonl_file)),
            "offset": offset,
            "limit": limit,
            "records": records
        }


@router.get("/runs/{run_id}/phase3/pivots/{tag_group}")
async def get_pivot_table(run_id: str, tag_group: str) -> Response:
    """
    Get pivot table for a tag group
    
    Args:
        run_id: Run identifier
        tag_group: Tag group name (e.g., 'company', 'topic')
        
    Returns:
        CSV pivot table
    """
    run_dir = Path(f"runs/{run_id}")
    pivot_file = run_dir / f"{tag_group}_pivot.csv"
    
    if not pivot_file.exists():
        raise HTTPException(status_code=404, detail=f"No pivot table for '{tag_group}'")
    
    content = pivot_file.read_text(encoding='utf-8')
    
    return Response(
        content=content,
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename={tag_group}_pivot.csv"
        }
    )


# Job management endpoints

@router.get("/jobs")
async def list_jobs() -> List[Dict[str, Any]]:
    """List all extraction job definitions"""
    job_manager = JobManager()
    await job_manager.load_jobs("api", None)
    
    jobs = []
    for job_name in job_manager.list_jobs():
        job = job_manager.get_job(job_name)
        if job:
            jobs.append({
                "name": job.name,
                "enabled": job.enabled,
                "scope": job.scope.value,
                "prompt": job.prompt,
                "tag_groups": job.tag_groups
            })
    
    return jobs


@router.get("/jobs/{job_name}")
async def get_job(job_name: str) -> Dict[str, Any]:
    """Get detailed job configuration"""
    job_manager = JobManager()
    await job_manager.load_jobs("api", None)
    
    job = job_manager.get_job(job_name)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    
    return job.dict()


@router.post("/jobs")
async def create_or_update_job(job_config: ExtractionJobConfig) -> Dict[str, str]:
    """Create or update an extraction job"""
    job_manager = JobManager()
    
    # Validate job
    if not job_manager.validate_job_schema(job_config):
        raise HTTPException(status_code=400, detail="Invalid job schema")
    
    # Save job
    success = await job_manager.save_job("api", job_config, overwrite=True)
    
    if success:
        return {"status": "success", "message": f"Job '{job_config.name}' saved"}
    else:
        raise HTTPException(status_code=500, detail="Failed to save job")


@router.delete("/jobs/{job_name}")
async def delete_job(job_name: str) -> Dict[str, str]:
    """Delete an extraction job"""
    job_manager = JobManager()
    
    success = await job_manager.delete_job("api", job_name)
    
    if success:
        return {"status": "success", "message": f"Job '{job_name}' deleted"}
    else:
        raise HTTPException(status_code=404, detail="Job not found")


# Tag management endpoints

@router.get("/tag-groups")
async def list_tag_groups() -> List[Dict[str, Any]]:
    """List all tag group configurations"""
    tag_groups_dir = Path("tag_groups")
    
    groups = []
    if tag_groups_dir.exists():
        for csv_file in tag_groups_dir.glob("*.csv"):
            groups.append({
                "name": csv_file.stem,
                "file": csv_file.name,
                "size_kb": csv_file.stat().st_size // 1024
            })
    
    return groups


@router.post("/tag-groups/{group_name}")
async def upload_tag_group(
    group_name: str,
    file: UploadFile = File(...),
    case_sensitive: bool = False
) -> Dict[str, str]:
    """Upload a tag group CSV file"""
    # Validate file type
    if not file.filename.endswith('.csv'):
        raise HTTPException(status_code=400, detail="File must be CSV format")
    
    # Create tag_groups directory
    tag_groups_dir = Path("tag_groups")
    tag_groups_dir.mkdir(exist_ok=True)
    
    # Save file
    file_path = tag_groups_dir / f"{group_name}.csv"
    content = await file.read()
    
    # Validate CSV structure
    try:
        reader = csv.DictReader(io.StringIO(content.decode('utf-8')))
        required_fields = {'tag', 'synonyms', 'regex', 'scope'}
        
        first_row = next(reader, None)
        if first_row and not required_fields.issubset(set(first_row.keys())):
            raise HTTPException(
                status_code=400,
                detail=f"CSV must have columns: {', '.join(required_fields)}"
            )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid CSV: {str(e)}")
    
    # Save file
    file_path.write_bytes(content)
    
    return {
        "status": "success",
        "message": f"Tag group '{group_name}' uploaded",
        "file": file_path.name
    }


@router.get("/tag-groups/{group_name}/tags")
async def get_tag_group_tags(group_name: str) -> List[str]:
    """Get all tags in a group"""
    tag_config = TagGroupConfig(
        name=group_name,
        file_path=f"tag_groups/{group_name}.csv"
    )
    
    tag_matcher = TagMatcher([tag_config])
    tags = tag_matcher.get_all_tags(group_name)
    
    return tags


# Prompt management

@router.get("/prompts")
async def list_prompts() -> List[Dict[str, Any]]:
    """List available prompt templates"""
    prompts_dir = Path("prompts/phase3")
    
    prompts = []
    if prompts_dir.exists():
        for txt_file in prompts_dir.glob("*.txt"):
            prompts.append({
                "name": txt_file.stem,
                "file": txt_file.name,
                "size_bytes": txt_file.stat().st_size
            })
    
    return prompts


@router.get("/prompts/{prompt_name}")
async def get_prompt(prompt_name: str) -> str:
    """Get prompt template content"""
    prompt_file = Path(f"prompts/phase3/{prompt_name}.txt")
    
    if not prompt_file.exists():
        raise HTTPException(status_code=404, detail="Prompt not found")
    
    return prompt_file.read_text(encoding='utf-8')