"""Phase 2 specific API endpoints"""

from fastapi import APIRouter, HTTPException, BackgroundTasks, Response
from typing import Dict, Any, List, Optional
from pathlib import Path
import json
import yaml
import csv

from app.models.phase2_config import Phase2Config, DomainPolicy
from app.flows.phase2_crawl_extract import phase2_crawl_extract_flow
from app.services.domain_policy import DomainPolicyManager
from app.utils.logging import broadcast_log

router = APIRouter()


@router.post("/runs/phase2")
async def create_phase2_run(
    config: Phase2Config,
    background_tasks: BackgroundTasks
) -> Dict[str, Any]:
    """
    Create and start a Phase 2 crawl & extract run
    
    Args:
        config: Phase 2 configuration
        
    Returns:
        Run information including run_id
    """
    import uuid
    from datetime import datetime
    
    # Generate run ID
    timestamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    rand_suffix = str(uuid.uuid4())[:8]
    run_id = f"phase2-{timestamp}-{rand_suffix}"
    
    # Create run directory
    run_dir = Path(f"runs/{run_id}")
    run_dir.mkdir(parents=True, exist_ok=True)
    
    # Handle input file path
    if config.run_mode == "normal":
        # Check if Phase 1 output exists
        if not config.input_urls_file.startswith("/"):
            # Relative path - look for Phase 1 output
            phase1_runs = list(Path("runs").glob("phase1-*/phase1_urls.txt"))
            if phase1_runs:
                # Use most recent Phase 1 output
                phase1_runs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
                config.input_urls_file = str(phase1_runs[0])
            else:
                # Use default if exists
                default_path = Path("runs") / config.input_urls_file
                if not default_path.exists():
                    return {
                        "error": "No Phase 1 output found. Please run Phase 1 first or provide manual URLs.",
                        "status": "failed"
                    }
    
    # Save configuration
    config_dict = config.dict()
    config_file = run_dir / "config.yaml"
    config_file.write_text(yaml.dump(config_dict, default_flow_style=False))
    
    # Start flow in background
    background_tasks.add_task(
        phase2_crawl_extract_flow,
        run_id=run_id,
        config=config_dict
    )
    
    return {
        "run_id": run_id,
        "status": "started",
        "phase": "2",
        "config": config_dict,
        "started_at": datetime.utcnow().isoformat() + "Z"
    }


@router.get("/runs/{run_id}/phase2/status")
async def get_phase2_status(run_id: str) -> Dict[str, Any]:
    """
    Get detailed status of a Phase 2 run
    
    Args:
        run_id: Run identifier
        
    Returns:
        Detailed status including metrics
    """
    run_dir = Path(f"runs/{run_id}")
    
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found")
    
    # Check if phase 2 run
    if not run_id.startswith("phase2-"):
        raise HTTPException(status_code=400, detail="Not a Phase 2 run")
    
    status = {
        "run_id": run_id,
        "phase": "2"
    }
    
    # Check for metrics file
    metrics_file = run_dir / "phase2_metrics.json"
    if metrics_file.exists():
        metrics = json.loads(metrics_file.read_text())
        status.update(metrics)
    else:
        status["status"] = "running"
    
    # Add file information
    files = {
        "config": (run_dir / "phase2_config.yaml").exists(),
        "crawl_report": (run_dir / "crawl_report.csv").exists(),
        "failures": (run_dir / "failures.csv").exists(),
        "html_archive": (run_dir / "html.zip").exists(),
        "markdown_archive": (run_dir / "markdown.zip").exists()
    }
    status["files"] = files
    
    # Count bundles
    bundles_dir = run_dir / "bundles"
    if bundles_dir.exists():
        bundle_count = sum(1 for d in bundles_dir.iterdir() if d.is_dir())
        status["bundle_count"] = bundle_count
    
    return status


@router.get("/runs/{run_id}/phase2/results")
async def get_phase2_results(run_id: str) -> Dict[str, Any]:
    """
    Get Phase 2 results including crawl statistics
    
    Args:
        run_id: Run identifier
        
    Returns:
        Phase 2 execution results
    """
    run_dir = Path(f"runs/{run_id}")
    
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found")
    
    # Check if completed
    metrics_file = run_dir / "phase2_metrics.json"
    if not metrics_file.exists():
        return {"status": "running", "message": "Phase 2 still in progress"}
    
    metrics = json.loads(metrics_file.read_text())
    if metrics.get("status") != "completed":
        return {"status": metrics.get("status", "unknown"), "error": metrics.get("error")}
    
    # Load results
    results = {
        "status": "completed",
        "metrics": metrics
    }
    
    # Load crawl report summary
    report_file = run_dir / "crawl_report.csv"
    if report_file.exists():
        with open(report_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            rows = list(reader)
            
            # Summarize by status and source
            status_counts = {}
            source_counts = {}
            
            for row in rows:
                status = row.get('status', 'unknown')
                source = row.get('source', 'unknown')
                
                status_counts[status] = status_counts.get(status, 0) + 1
                source_counts[source] = source_counts.get(source, 0) + 1
            
            results["summary"] = {
                "total_urls": len(rows),
                "by_status": status_counts,
                "by_source": source_counts
            }
            
            # Sample of results
            results["sample_results"] = rows[:10]
    
    return results


@router.get("/runs/{run_id}/phase2/bundles")
async def list_bundles(run_id: str, limit: int = 100) -> List[Dict[str, Any]]:
    """
    List content bundles created in Phase 2
    
    Args:
        run_id: Run identifier
        limit: Maximum number of bundles to return
        
    Returns:
        List of bundle information
    """
    run_dir = Path(f"runs/{run_id}")
    bundles_dir = run_dir / "bundles"
    
    if not bundles_dir.exists():
        raise HTTPException(status_code=404, detail="No bundles found")
    
    bundles = []
    for bundle_dir in list(bundles_dir.iterdir())[:limit]:
        if bundle_dir.is_dir():
            meta_file = bundle_dir / "meta.json"
            if meta_file.exists():
                meta = json.loads(meta_file.read_text())
                bundles.append({
                    "bundle_id": meta.get("bundle_id"),
                    "url": meta.get("url"),
                    "timestamp": meta.get("timestamp"),
                    "source": meta.get("source"),
                    "has_html": meta.get("has_html"),
                    "has_markdown": meta.get("has_markdown")
                })
    
    return bundles


@router.get("/runs/{run_id}/phase2/bundle/{bundle_id}/content")
async def get_bundle_content(
    run_id: str,
    bundle_id: str,
    format: str = "markdown"
) -> Response:
    """
    Get content from a specific bundle
    
    Args:
        run_id: Run identifier
        bundle_id: Bundle identifier
        format: Content format (markdown or html)
        
    Returns:
        Content as text
    """
    run_dir = Path(f"runs/{run_id}")
    bundle_dir = run_dir / "bundles" / bundle_id
    
    if not bundle_dir.exists():
        raise HTTPException(status_code=404, detail="Bundle not found")
    
    if format == "markdown":
        content_file = bundle_dir / "raw.md"
        media_type = "text/markdown"
    elif format == "html":
        content_file = bundle_dir / "raw.html"
        media_type = "text/html"
    else:
        raise HTTPException(status_code=400, detail="Invalid format. Use 'markdown' or 'html'")
    
    if not content_file.exists():
        raise HTTPException(status_code=404, detail=f"No {format} content in bundle")
    
    content = content_file.read_text(encoding='utf-8')
    return Response(content=content, media_type=media_type)


@router.get("/runs/{run_id}/phase2/failures")
async def get_failures(run_id: str) -> List[Dict[str, str]]:
    """
    Get list of failed URLs for retry
    
    Args:
        run_id: Run identifier
        
    Returns:
        List of failed URLs with error messages
    """
    run_dir = Path(f"runs/{run_id}")
    failures_file = run_dir / "failures.csv"
    
    if not failures_file.exists():
        return []
    
    failures = []
    with open(failures_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            failures.append(row)
    
    return failures


@router.post("/runs/{run_id}/phase2/retry")
async def retry_failed_urls(
    run_id: str,
    background_tasks: BackgroundTasks,
    use_playwright: bool = False
) -> Dict[str, Any]:
    """
    Retry failed URLs from a Phase 2 run
    
    Args:
        run_id: Original run identifier
        use_playwright: Force use of Playwright for retries
        
    Returns:
        New run information
    """
    # Load failures from original run
    original_dir = Path(f"runs/{run_id}")
    failures_file = original_dir / "failures.csv"
    
    if not failures_file.exists():
        raise HTTPException(status_code=404, detail="No failures found to retry")
    
    # Create list of failed URLs
    failed_urls = []
    with open(failures_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            failed_urls.append(row['url'])
    
    if not failed_urls:
        return {"message": "No failed URLs to retry"}
    
    # Load original config
    config_file = original_dir / "phase2_config.yaml"
    if config_file.exists():
        original_config = yaml.safe_load(config_file.read_text())
    else:
        original_config = {}
    
    # Create retry configuration
    import uuid
    from datetime import datetime
    
    timestamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    rand_suffix = str(uuid.uuid4())[:8]
    retry_run_id = f"phase2-retry-{timestamp}-{rand_suffix}"
    
    # Save failed URLs to new input file
    retry_dir = Path(f"runs/{retry_run_id}")
    retry_dir.mkdir(parents=True, exist_ok=True)
    
    retry_urls_file = retry_dir / "retry_urls.txt"
    retry_urls_file.write_text('\n'.join(failed_urls))
    
    # Update config for retry
    retry_config = original_config.copy()
    retry_config['run_mode'] = 'retry'
    retry_config['input_urls_file'] = str(retry_urls_file)
    retry_config['original_run_id'] = run_id
    
    if use_playwright:
        # Force all URLs through Playwright
        retry_config['crawler_config']['domain_policies'] = [{
            'pattern': '*',
            'fetcher': 'playwright',
            'strategy_params': {},
            'priority': 0
        }]
    
    # Start retry flow
    background_tasks.add_task(
        phase2_crawl_extract_flow,
        run_id=retry_run_id,
        config=retry_config
    )
    
    return {
        "run_id": retry_run_id,
        "status": "started",
        "phase": "2",
        "mode": "retry",
        "urls_to_retry": len(failed_urls),
        "original_run_id": run_id,
        "started_at": datetime.utcnow().isoformat() + "Z"
    }


# Domain policy management endpoints

@router.get("/domain-policies")
async def list_domain_policies() -> List[Dict[str, Any]]:
    """Get all configured domain policies"""
    manager = DomainPolicyManager()
    policies = manager.get_all_policies()
    
    return [
        {
            "pattern": p.pattern,
            "fetcher": p.fetcher.value,
            "strategy_params": p.strategy_params,
            "priority": p.priority
        }
        for p in policies
    ]


@router.post("/domain-policies")
async def add_domain_policy(policy: DomainPolicy) -> Dict[str, str]:
    """Add or update a domain policy"""
    manager = DomainPolicyManager()
    success = manager.add_policy(policy)
    
    if success:
        return {"status": "success", "message": "Policy added/updated"}
    else:
        raise HTTPException(status_code=500, detail="Failed to add policy")


@router.delete("/domain-policies/{pattern}")
async def remove_domain_policy(pattern: str) -> Dict[str, str]:
    """Remove a domain policy by pattern"""
    manager = DomainPolicyManager()
    success = manager.remove_policy(pattern)
    
    if success:
        return {"status": "success", "message": "Policy removed"}
    else:
        raise HTTPException(status_code=404, detail="Policy not found")