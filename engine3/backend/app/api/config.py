"""Configuration management endpoints"""

from fastapi import APIRouter, HTTPException, UploadFile, File
from pathlib import Path
from datetime import datetime
import json
import yaml
import hashlib
from typing import Dict, Any, Optional

router = APIRouter()

# Base configuration directory
CONFIG_DIR = Path("/app/data/configs")
CONFIG_DIR.mkdir(parents=True, exist_ok=True)

def get_config_path(phase: str, version: Optional[int] = None) -> Path:
    """Get the path to a config file for a given phase and version"""
    if version is None:
        # Get latest version
        phase_dir = CONFIG_DIR / phase
        if not phase_dir.exists():
            return None
        
        versions = []
        for file in phase_dir.glob("*.yml"):
            try:
                v = int(file.stem.split("_v")[1])
                versions.append(v)
            except (IndexError, ValueError):
                continue
        
        if not versions:
            return None
            
        version = max(versions)
    
    return CONFIG_DIR / phase / f"config_v{version}.yml"

def save_config(phase: str, config: Dict[str, Any]) -> Dict[str, Any]:
    """Save configuration with versioning"""
    phase_dir = CONFIG_DIR / phase
    phase_dir.mkdir(parents=True, exist_ok=True)
    
    # Find next version number
    existing_versions = []
    for file in phase_dir.glob("*.yml"):
        try:
            v = int(file.stem.split("_v")[1])
            existing_versions.append(v)
        except (IndexError, ValueError):
            continue
    
    next_version = max(existing_versions, default=0) + 1
    
    # Save config
    config_path = phase_dir / f"config_v{next_version}.yml"
    
    # Add metadata
    config_with_meta = {
        "_metadata": {
            "version": next_version,
            "created_at": datetime.utcnow().isoformat() + "Z",
            "hash": hashlib.sha256(
                json.dumps(config, sort_keys=True).encode()
            ).hexdigest()[:8]
        },
        **config
    }
    
    with open(config_path, "w") as f:
        yaml.dump(config_with_meta, f, default_flow_style=False)
    
    return {
        "phase": phase,
        "version": next_version,
        "path": str(config_path),
        "hash": config_with_meta["_metadata"]["hash"]
    }

@router.get("/{phase}")
async def get_config(phase: str, version: Optional[int] = None) -> Dict[str, Any]:
    """
    Get configuration for a specific phase
    
    Args:
        phase: Phase number (0, 1, 2, or 3)
        version: Specific version number (optional, defaults to latest)
    
    Returns:
        Configuration as JSON/YAML
    """
    if phase not in ["0", "1", "2", "3"]:
        raise HTTPException(status_code=400, detail="Invalid phase number")
    
    config_path = get_config_path(f"phase{phase}", version)
    
    if not config_path or not config_path.exists():
        # Return default config for phase
        default_configs = {
            "0": {
                "self_test": {
                    "enabled": True,
                    "interval_minutes": 60
                }
            },
            "1": {
                "seed_file": "default.txt",
                "prompt_file": "seed_expansion.txt",
                "target_langs": ["en", "zh"],
                "search_engines": ["brave_api", "google_dfs"],
                "top_k": 5000,
                "scoring_weights": {
                    "serp_pos": 0.35,
                    "authority": 0.30,
                    "freshness": 0.25,
                    "language_match": 0.10
                },
                "cost_limits": {
                    "usd_per_run": 20
                }
            },
            "2": {
                "mode": "auto",
                "max_urls": 2000,
                "proxy_mode": "free",
                "default_strategy": "scrape",
                "pagination": {
                    "enabled": True,
                    "max_pages": 30
                },
                "error_policy": {
                    "max_retries": 2
                }
            },
            "3": {
                "llm": {
                    "model": "gpt-4o-mini",
                    "temperature": 0.2
                },
                "chunk_size": 600,
                "simhash_threshold": 3
            }
        }
        
        return default_configs.get(phase, {})
    
    with open(config_path, "r") as f:
        config = yaml.safe_load(f)
    
    return config

@router.post("/{phase}")
async def update_config(phase: str, config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Save new configuration for a phase
    
    Args:
        phase: Phase number (0, 1, 2, or 3)
        config: New configuration as JSON
        
    Returns:
        Version info and save location
    """
    if phase not in ["0", "1", "2", "3"]:
        raise HTTPException(status_code=400, detail="Invalid phase number")
    
    result = save_config(f"phase{phase}", config)
    return result

@router.post("/{phase}/upload")
async def upload_config(phase: str, file: UploadFile = File(...)) -> Dict[str, Any]:
    """Upload a YAML configuration file"""
    if phase not in ["0", "1", "2", "3"]:
        raise HTTPException(status_code=400, detail="Invalid phase number")
    
    if not file.filename.endswith((".yml", ".yaml")):
        raise HTTPException(status_code=400, detail="File must be YAML")
    
    contents = await file.read()
    
    try:
        config = yaml.safe_load(contents)
    except yaml.YAMLError as e:
        raise HTTPException(status_code=400, detail=f"Invalid YAML: {str(e)}")
    
    result = save_config(f"phase{phase}", config)
    return result