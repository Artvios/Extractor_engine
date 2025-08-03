"""Run management and log streaming endpoints"""

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, HTTPException
from datetime import datetime
import asyncio
import json
import uuid
from typing import Dict, Any, List
from pathlib import Path

from app.core.services import get_prefect_client, get_nats_client
from app.flows.phase0_selftest import phase0_selftest_flow
from app.flows.phase1_discover_rank import phase1_discover_rank_flow
from app.flows.phase2_crawl_extract import phase2_crawl_extract_flow
from app.flows.phase3_universal_extract import phase3_universal_extract_flow
from app.models.configs import Phase0Config, Phase1Config, Phase2Config, Phase3Config
from app.utils.logging import set_active_connections, broadcast_log as utils_broadcast_log

router = APIRouter()

# Active WebSocket connections for log streaming
active_connections: Dict[str, List[WebSocket]] = {}

# Set connections in utils module
set_active_connections(active_connections)

# Use centralized broadcast_log
async def broadcast_log(run_id: str, message: str, level: str = "INFO"):
    """Wrapper for centralized broadcast_log"""
    await utils_broadcast_log(run_id, message, level)

@router.post("/{phase}")
async def start_run(phase: str, config: Dict[str, Any] = {}) -> Dict[str, Any]:
    """
    Start a Prefect flow for the specified phase
    
    Args:
        phase: Phase number (0, 1, 2, or 3)
        config: Optional configuration override
        
    Returns:
        Run ID and status
    """
    if phase not in ["0", "1", "2", "3"]:
        raise HTTPException(status_code=400, detail="Invalid phase number")
    
    # Generate run ID
    timestamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    rand_suffix = str(uuid.uuid4())[:8]
    run_id = f"phase{phase}-{timestamp}-{rand_suffix}"
    
    # Start appropriate flow based on phase
    if phase == "0":
        # Phase 0: Self-test
        deployment = await phase0_selftest_flow.to_deployment(
            name="phase0-selftest",
            parameters={"run_id": run_id}
        )
        
        # Create run
        flow_run = await deployment.create_flow_run(
            parameters={"run_id": run_id},
            tags=["phase0", "selftest"]
        )
        
        # Start broadcasting logs
        await broadcast_log(run_id, "Starting Phase 0 self-test", "INFO")
        
        return {
            "run_id": run_id,
            "flow_run_id": str(flow_run.id),
            "status": "started",
            "phase": phase,
            "started_at": datetime.utcnow().isoformat() + "Z"
        }
    
    elif phase == "1":
        # Phase 1: Discover/Rank
        deployment = await phase1_discover_rank_flow.to_deployment(
            name="phase1-discover-rank",
            parameters={"run_id": run_id, "config": config}
        )
        
        # Create run
        flow_run = await deployment.create_flow_run(
            parameters={"run_id": run_id, "config": config},
            tags=["phase1", "discover", "rank"]
        )
        
        # Start broadcasting logs
        await broadcast_log(run_id, "Starting Phase 1 discover & rank", "INFO")
        
        return {
            "run_id": run_id,
            "flow_run_id": str(flow_run.id),
            "status": "started",
            "phase": phase,
            "started_at": datetime.utcnow().isoformat() + "Z"
        }
    
    elif phase == "2":
        # Phase 2: Crawl/Extract
        deployment = await phase2_crawl_extract_flow.to_deployment(
            name="phase2-crawl-extract",
            parameters={"run_id": run_id, "config": config}
        )
        
        # Create run
        flow_run = await deployment.create_flow_run(
            parameters={"run_id": run_id, "config": config},
            tags=["phase2", "crawl", "extract"]
        )
        
        # Start broadcasting logs
        await broadcast_log(run_id, "Starting Phase 2 crawl & extract", "INFO")
        
        return {
            "run_id": run_id,
            "flow_run_id": str(flow_run.id),
            "status": "started",
            "phase": phase,
            "started_at": datetime.utcnow().isoformat() + "Z"
        }
    
    elif phase == "3":
        # Phase 3: Universal Extract
        deployment = await phase3_universal_extract_flow.to_deployment(
            name="phase3-universal-extract",
            parameters={"run_id": run_id, "config": config}
        )
        
        # Create run
        flow_run = await deployment.create_flow_run(
            parameters={"run_id": run_id, "config": config},
            tags=["phase3", "extract", "universal"]
        )
        
        # Start broadcasting logs
        await broadcast_log(run_id, "Starting Phase 3 universal extract", "INFO")
        
        return {
            "run_id": run_id,
            "flow_run_id": str(flow_run.id),
            "status": "started",
            "phase": phase,
            "started_at": datetime.utcnow().isoformat() + "Z"
        }

@router.get("/{run_id}/status")
async def get_run_status(run_id: str) -> Dict[str, Any]:
    """Get the status of a specific run"""
    
    # Parse run ID to get phase
    try:
        phase = run_id.split("-")[0].replace("phase", "")
    except:
        raise HTTPException(status_code=400, detail="Invalid run ID format")
    
    # Check if run directory exists
    run_dir = Path(f"/app/data/phase{phase}/{run_id}")
    
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found")
    
    # Check for completion marker
    if (run_dir / "completed.json").exists():
        with open(run_dir / "completed.json", "r") as f:
            completion_data = json.load(f)
        
        return {
            "run_id": run_id,
            "status": "completed",
            "phase": phase,
            **completion_data
        }
    
    # Check for error marker
    if (run_dir / "error.json").exists():
        with open(run_dir / "error.json", "r") as f:
            error_data = json.load(f)
        
        return {
            "run_id": run_id,
            "status": "failed",
            "phase": phase,
            **error_data
        }
    
    # Otherwise, still running
    return {
        "run_id": run_id,
        "status": "running",
        "phase": phase
    }

@router.websocket("/{run_id}/logs")
async def stream_logs(websocket: WebSocket, run_id: str):
    """WebSocket endpoint for streaming logs"""
    await websocket.accept()
    
    # Add to active connections
    if run_id not in active_connections:
        active_connections[run_id] = []
    active_connections[run_id].append(websocket)
    
    try:
        # Send initial connection message
        await websocket.send_json({
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "level": "INFO",
            "message": f"Connected to log stream for run {run_id}",
            "run_id": run_id
        })
        
        # Keep connection alive
        while True:
            # Wait for messages (this keeps the connection open)
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=30.0)
            except asyncio.TimeoutError:
                # Send ping to keep connection alive
                await websocket.send_json({
                    "timestamp": datetime.utcnow().isoformat() + "Z",
                    "level": "PING",
                    "message": "keepalive",
                    "run_id": run_id
                })
            
    except WebSocketDisconnect:
        # Remove from active connections
        if run_id in active_connections:
            active_connections[run_id].remove(websocket)
            if not active_connections[run_id]:
                del active_connections[run_id]
    except Exception as e:
        # Clean up on any error
        if run_id in active_connections and websocket in active_connections[run_id]:
            active_connections[run_id].remove(websocket)

@router.get("/active")
async def get_active_runs() -> List[Dict[str, Any]]:
    """Get list of all active runs"""
    active_runs = []
    
    # Check each phase directory for running jobs
    for phase in range(4):
        phase_dir = Path(f"/app/data/phase{phase}")
        if not phase_dir.exists():
            continue
            
        for run_dir in phase_dir.iterdir():
            if run_dir.is_dir() and run_dir.name.startswith(f"phase{phase}-"):
                # Check if still running
                if not (run_dir / "completed.json").exists() and not (run_dir / "error.json").exists():
                    active_runs.append({
                        "run_id": run_dir.name,
                        "phase": phase,
                        "has_active_log_streams": run_dir.name in active_connections
                    })
    
    return active_runs