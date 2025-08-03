"""Phase 0 self-test Prefect flow"""

from prefect import flow, task
from datetime import datetime
from pathlib import Path
import json
import asyncio
import time

from app.core.services import publish_log, record_metric
from app.api.runs import broadcast_log

@task
async def create_test_file(run_id: str) -> str:
    """Create a test file to verify flow execution"""
    run_dir = Path(f"/app/data/phase0/{run_id}")
    run_dir.mkdir(parents=True, exist_ok=True)
    
    test_file = run_dir / "hello.txt"
    test_file.write_text("it works")
    
    return str(test_file)

@task
async def record_test_metric(run_id: str, duration_ms: int):
    """Record test execution in ClickHouse"""
    record_metric("self_tests", {
        "run_id": run_id,
        "timestamp": datetime.utcnow(),
        "status": "success",
        "duration_ms": duration_ms
    })

@task
async def emit_logs(run_id: str):
    """Emit the three required log lines"""
    # Log to NATS
    await publish_log(run_id, "START", "INFO")
    await publish_log(run_id, "WORKING", "INFO")
    await publish_log(run_id, "DONE", "INFO")
    
    # Broadcast to WebSocket clients
    await broadcast_log(run_id, "START", "INFO")
    await asyncio.sleep(1)  # Small delay for visual effect
    
    await broadcast_log(run_id, "WORKING", "INFO")
    await asyncio.sleep(1)
    
    await broadcast_log(run_id, "DONE", "INFO")

@flow(name="phase0_selftest")
async def phase0_selftest_flow(run_id: str):
    """
    Phase 0 self-test flow
    
    This flow:
    1. Creates a hello.txt file in the run directory
    2. Records a metric in ClickHouse
    3. Emits three log lines: START, WORKING, DONE
    """
    start_time = time.time()
    
    try:
        # Create run directory
        run_dir = Path(f"/app/data/phase0/{run_id}")
        run_dir.mkdir(parents=True, exist_ok=True)
        
        # Emit START log
        await broadcast_log(run_id, "START", "INFO")
        await publish_log(run_id, "START", "INFO")
        
        # Create test file
        await broadcast_log(run_id, "Creating test file...", "INFO")
        test_file = await create_test_file(run_id)
        
        # Emit WORKING log
        await broadcast_log(run_id, "WORKING", "INFO")
        await publish_log(run_id, "WORKING", "INFO")
        
        # Simulate some work
        await asyncio.sleep(2)
        
        # Record metric
        duration_ms = int((time.time() - start_time) * 1000)
        await broadcast_log(run_id, f"Recording metrics (duration: {duration_ms}ms)...", "INFO")
        await record_test_metric(run_id, duration_ms)
        
        # Emit DONE log
        await broadcast_log(run_id, "DONE", "INFO")
        await publish_log(run_id, "DONE", "INFO")
        
        # Mark as completed
        completion_data = {
            "completed_at": datetime.utcnow().isoformat() + "Z",
            "duration_ms": duration_ms,
            "artifacts": ["hello.txt"]
        }
        
        with open(run_dir / "completed.json", "w") as f:
            json.dump(completion_data, f, indent=2)
        
        await broadcast_log(run_id, f"Self-test completed successfully in {duration_ms}ms", "SUCCESS")
        
    except Exception as e:
        # Log error
        await broadcast_log(run_id, f"Self-test failed: {str(e)}", "ERROR")
        await publish_log(run_id, f"ERROR: {str(e)}", "ERROR")
        
        # Mark as failed
        error_data = {
            "failed_at": datetime.utcnow().isoformat() + "Z",
            "error": str(e)
        }
        
        with open(run_dir / "error.json", "w") as f:
            json.dump(error_data, f, indent=2)
        
        raise