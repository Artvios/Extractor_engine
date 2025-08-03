"""File operation utilities for Engine3"""

import hashlib
import json
import yaml
from pathlib import Path
from typing import Any, Dict, List


def content_hash(content: str) -> str:
    """Generate SHA256 hash of content"""
    return hashlib.sha256(content.encode()).hexdigest()


def bundle_id_from_url(url: str) -> str:
    """Generate a bundle ID from URL using content hash"""
    # Use first 8 chars of hash for brevity
    return f"cb_{content_hash(url)[:8]}"


def save_json(path: Path, data: Any, ensure_ascii: bool = False):
    """Save data as JSON with consistent formatting"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=ensure_ascii))


def save_yaml(path: Path, data: Dict[str, Any]):
    """Save data as YAML with consistent formatting"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(data, default_flow_style=False, allow_unicode=True))


def load_json(path: Path) -> Any:
    """Load JSON file"""
    return json.loads(path.read_text())


def load_yaml(path: Path) -> Dict[str, Any]:
    """Load YAML file"""
    return yaml.safe_load(path.read_text())


def load_urls_file(path: Path) -> List[str]:
    """Load URLs from a text file (one per line)"""
    if not path.exists():
        return []
    
    urls = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith('#'):
            urls.append(line)
    
    return urls