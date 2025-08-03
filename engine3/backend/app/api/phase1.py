"""Phase 1 specific API endpoints"""

from fastapi import APIRouter, HTTPException, BackgroundTasks
from typing import Dict, Any, List
from pathlib import Path
import json
import yaml

from app.models.configs import Phase1Config
from app.flows.phase1_discover_rank import phase1_discover_rank_flow
from app.utils.logging import broadcast_log

router = APIRouter()


@router.post("/runs/phase1")
async def create_phase1_run(
    config: Phase1Config,
    background_tasks: BackgroundTasks
) -> Dict[str, Any]:
    """
    Create and start a Phase 1 discover & rank run
    
    Args:
        config: Phase 1 configuration
        
    Returns:
        Run information including run_id
    """
    import uuid
    from datetime import datetime
    
    # Generate run ID
    timestamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    rand_suffix = str(uuid.uuid4())[:8]
    run_id = f"phase1-{timestamp}-{rand_suffix}"
    
    # Create run directory
    run_dir = Path(f"runs/{run_id}")
    run_dir.mkdir(parents=True, exist_ok=True)
    
    # Save configuration
    config_file = run_dir / "config.yaml"
    config_dict = config.dict()
    config_file.write_text(yaml.dump(config_dict, default_flow_style=False))
    
    # Start flow in background
    background_tasks.add_task(
        phase1_discover_rank_flow,
        run_id=run_id,
        config=config_dict
    )
    
    return {
        "run_id": run_id,
        "status": "started",
        "phase": "1",
        "config": config_dict,
        "started_at": datetime.utcnow().isoformat() + "Z"
    }


@router.get("/runs/{run_id}/phase1/status")
async def get_phase1_status(run_id: str) -> Dict[str, Any]:
    """
    Get detailed status of a Phase 1 run
    
    Args:
        run_id: Run identifier
        
    Returns:
        Detailed status including metrics
    """
    run_dir = Path(f"runs/{run_id}")
    
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found")
    
    # Check if phase 1 run
    if not run_id.startswith("phase1-"):
        raise HTTPException(status_code=400, detail="Not a Phase 1 run")
    
    status = {
        "run_id": run_id,
        "phase": "1"
    }
    
    # Check for metrics file
    metrics_file = run_dir / "phase1_metrics.json"
    if metrics_file.exists():
        metrics = json.loads(metrics_file.read_text())
        status.update(metrics)
    else:
        status["status"] = "running"
    
    # Add file information
    files = {
        "config": (run_dir / "phase1_config.yaml").exists(),
        "seeds": (run_dir / "input_seeds.txt").exists(),
        "expanded_queries": (run_dir / "expanded_queries.json").exists(),
        "search_results": (run_dir / "search_results.json").exists(),
        "ranked_urls": (run_dir / "ranked_urls.json").exists(),
        "output_urls": (run_dir / "phase1_urls.txt").exists()
    }
    status["files"] = files
    
    return status


@router.get("/runs/{run_id}/phase1/results")
async def get_phase1_results(run_id: str) -> Dict[str, Any]:
    """
    Get Phase 1 results including ranked URLs
    
    Args:
        run_id: Run identifier
        
    Returns:
        Phase 1 execution results
    """
    run_dir = Path(f"runs/{run_id}")
    
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found")
    
    # Check if completed
    metrics_file = run_dir / "phase1_metrics.json"
    if not metrics_file.exists():
        return {"status": "running", "message": "Phase 1 still in progress"}
    
    metrics = json.loads(metrics_file.read_text())
    if metrics.get("status") != "completed":
        return {"status": metrics.get("status", "unknown"), "error": metrics.get("error")}
    
    # Load results
    results = {
        "status": "completed",
        "metrics": metrics
    }
    
    # Load ranked URLs
    ranked_file = run_dir / "ranked_urls.json"
    if ranked_file.exists():
        ranked_urls = json.loads(ranked_file.read_text())
        results["ranked_urls"] = ranked_urls[:10]  # Top 10 for preview
        results["total_urls"] = len(ranked_urls)
    
    # Load expanded queries summary
    expanded_file = run_dir / "expanded_queries.json"
    if expanded_file.exists():
        expanded = json.loads(expanded_file.read_text())
        results["expansion_summary"] = {
            "seed_count": len(expanded),
            "total_queries": sum(len(queries) for queries in expanded.values())
        }
    
    return results


@router.get("/runs/{run_id}/phase1/urls")
async def get_phase1_urls(run_id: str, limit: int = 100) -> List[str]:
    """
    Get the list of discovered URLs from Phase 1
    
    Args:
        run_id: Run identifier
        limit: Maximum number of URLs to return
        
    Returns:
        List of URLs
    """
    run_dir = Path(f"runs/{run_id}")
    urls_file = run_dir / "phase1_urls.txt"
    
    if not urls_file.exists():
        raise HTTPException(status_code=404, detail="URLs file not found")
    
    urls = [
        line.strip() 
        for line in urls_file.read_text().splitlines() 
        if line.strip()
    ]
    
    return urls[:limit]