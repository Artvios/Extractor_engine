"""Logging utilities for Engine3"""

from typing import Dict, List, Optional
from datetime import datetime
import json
import httpx
import nats
from nats.aio.client import Client as NATS

# Global WebSocket connections (imported from runs.py)
active_connections: Dict[str, List[any]] = {}

# NATS client for distributed logging
nats_client: Optional[NATS] = None


async def init_nats_client(nats_url: str = "nats://nats:4222"):
    """Initialize NATS client for distributed logging"""
    global nats_client
    nc = NATS()
    await nc.connect(nats_url)
    nats_client = nc


async def broadcast_log(run_id: str, message: str, level: str = "INFO", metadata: Dict = None):
    """
    Broadcast log message to multiple destinations:
    1. WebSocket clients (if connected)
    2. NATS pub/sub (for distributed systems)
    3. ClickHouse (for persistence)
    
    Args:
        run_id: Run identifier
        message: Log message
        level: Log level (INFO, WARNING, ERROR, SUCCESS, DEBUG)
        metadata: Additional metadata to include
    """
    timestamp = datetime.utcnow()
    
    log_entry = {
        "timestamp": timestamp.isoformat() + "Z",
        "level": level,
        "message": message,
        "run_id": run_id,
        "metadata": metadata or {}
    }
    
    # 1. Broadcast to WebSocket clients
    if run_id in active_connections:
        disconnected = []
        for websocket in active_connections[run_id]:
            try:
                await websocket.send_json(log_entry)
            except:
                disconnected.append(websocket)
        
        # Clean up disconnected clients
        for ws in disconnected:
            active_connections[run_id].remove(ws)
    
    # 2. Publish to NATS for distributed logging
    if nats_client:
        try:
            await nats_client.publish(
                f"logs.{run_id}",
                json.dumps(log_entry).encode()
            )
        except Exception as e:
            # Don't fail if NATS is unavailable
            pass
    
    # 3. Store in ClickHouse (async, fire-and-forget)
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                "http://clickhouse:8123/",
                params={"query": f"""
                    INSERT INTO engine3.logs 
                    (timestamp, run_id, level, message, metadata) 
                    VALUES
                """}, 
                data=f"('{timestamp}', '{run_id}', '{level}', '{message}', {json.dumps(metadata or {})})"
            )
    except:
        # Don't fail if ClickHouse is unavailable
        pass


def set_active_connections(connections: Dict[str, List[any]]):
    """Set the active WebSocket connections dict from main app"""
    global active_connections
    active_connections = connections