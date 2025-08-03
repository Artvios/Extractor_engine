"""Artifact download endpoints"""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pathlib import Path
import zipfile
import io
from typing import List, Dict, Any

router = APIRouter()

def get_run_directory(phase: str, run_id: str) -> Path:
    """Get the directory for a specific run"""
    run_dir = Path(f"/app/data/phase{phase}/{run_id}")
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found")
    return run_dir

@router.get("/{phase}/{run_id}")
async def list_artifacts(phase: str, run_id: str) -> List[Dict[str, Any]]:
    """
    List all artifacts for a specific run
    
    Args:
        phase: Phase number (0, 1, 2, or 3)
        run_id: Run identifier
        
    Returns:
        List of available artifacts with metadata
    """
    if phase not in ["0", "1", "2", "3"]:
        raise HTTPException(status_code=400, detail="Invalid phase number")
    
    run_dir = get_run_directory(phase, run_id)
    
    artifacts = []
    for file_path in run_dir.rglob("*"):
        if file_path.is_file():
            relative_path = file_path.relative_to(run_dir)
            artifacts.append({
                "filename": str(relative_path),
                "size_bytes": file_path.stat().st_size,
                "modified": file_path.stat().st_mtime,
                "download_url": f"/artifacts/{phase}/{run_id}/{relative_path}"
            })
    
    return artifacts

@router.get("/{phase}/{run_id}/{file_path:path}")
async def download_artifact(phase: str, run_id: str, file_path: str):
    """
    Download a specific artifact file
    
    Args:
        phase: Phase number (0, 1, 2, or 3)
        run_id: Run identifier
        file_path: Path to file within run directory
        
    Returns:
        File download response
    """
    if phase not in ["0", "1", "2", "3"]:
        raise HTTPException(status_code=400, detail="Invalid phase number")
    
    run_dir = get_run_directory(phase, run_id)
    full_path = run_dir / file_path
    
    # Security check - ensure file is within run directory
    try:
        full_path.resolve().relative_to(run_dir.resolve())
    except ValueError:
        raise HTTPException(status_code=403, detail="Access denied")
    
    if not full_path.exists() or not full_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    
    # Determine media type
    media_type = "application/octet-stream"
    if full_path.suffix == ".json":
        media_type = "application/json"
    elif full_path.suffix == ".csv":
        media_type = "text/csv"
    elif full_path.suffix == ".txt":
        media_type = "text/plain"
    elif full_path.suffix in [".yml", ".yaml"]:
        media_type = "text/yaml"
    elif full_path.suffix == ".jsonl":
        media_type = "application/x-ndjson"
    
    return FileResponse(
        path=str(full_path),
        media_type=media_type,
        filename=full_path.name
    )

@router.get("/{phase}/{run_id}/download-all")
async def download_all_artifacts(phase: str, run_id: str):
    """
    Download all artifacts as a ZIP file
    
    Args:
        phase: Phase number (0, 1, 2, or 3)
        run_id: Run identifier
        
    Returns:
        ZIP file containing all artifacts
    """
    if phase not in ["0", "1", "2", "3"]:
        raise HTTPException(status_code=400, detail="Invalid phase number")
    
    run_dir = get_run_directory(phase, run_id)
    
    # Create ZIP file in memory
    zip_buffer = io.BytesIO()
    
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for file_path in run_dir.rglob("*"):
            if file_path.is_file():
                # Add file to ZIP with relative path
                arcname = file_path.relative_to(run_dir)
                zip_file.write(file_path, arcname=str(arcname))
    
    # Seek to beginning of buffer
    zip_buffer.seek(0)
    
    # Return as streaming response
    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename={run_id}.zip"
        }
    )

@router.get("/latest/{phase}")
async def get_latest_artifacts(phase: str) -> Dict[str, Any]:
    """
    Get artifacts from the most recent run of a phase
    
    Args:
        phase: Phase number (0, 1, 2, or 3)
        
    Returns:
        Information about the latest run and its artifacts
    """
    if phase not in ["0", "1", "2", "3"]:
        raise HTTPException(status_code=400, detail="Invalid phase number")
    
    phase_dir = Path(f"/app/data/phase{phase}")
    if not phase_dir.exists():
        raise HTTPException(status_code=404, detail="No runs found for this phase")
    
    # Find most recent run
    run_dirs = [d for d in phase_dir.iterdir() if d.is_dir() and d.name.startswith(f"phase{phase}-")]
    
    if not run_dirs:
        raise HTTPException(status_code=404, detail="No runs found for this phase")
    
    # Sort by modification time to get most recent
    latest_run = max(run_dirs, key=lambda d: d.stat().st_mtime)
    run_id = latest_run.name
    
    # Get artifacts
    artifacts = await list_artifacts(phase, run_id)
    
    return {
        "run_id": run_id,
        "phase": phase,
        "created": latest_run.stat().st_mtime,
        "artifacts": artifacts
    }