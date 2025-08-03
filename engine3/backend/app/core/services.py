"""Core services initialization and management"""

import os
from typing import Optional
import nats
from nats.js import JetStreamContext
import clickhouse_driver
from prefect import get_client as get_prefect_base_client
from contextlib import asynccontextmanager

# Global service instances
_nats_client: Optional[nats.NATS] = None
_jetstream: Optional[JetStreamContext] = None
_clickhouse_client: Optional[clickhouse_driver.Client] = None
_prefect_client = None

async def init_services():
    """Initialize all backend services"""
    global _nats_client, _jetstream, _clickhouse_client
    
    # Initialize NATS
    nats_url = os.getenv("NATS_URL", "nats://nats:4222")
    _nats_client = await nats.connect(nats_url)
    _jetstream = _nats_client.jetstream()
    
    # Create streams if they don't exist
    try:
        await _jetstream.add_stream(
            name="engine3-logs",
            subjects=["logs.>"],
            max_age=86400 * 7  # 7 days retention
        )
    except:
        pass  # Stream might already exist
    
    # Initialize ClickHouse
    clickhouse_url = os.getenv("CLICKHOUSE_URL", "http://clickhouse:8123")
    _clickhouse_client = clickhouse_driver.Client(
        host=clickhouse_url.replace("http://", "").replace(":8123", ""),
        port=9000
    )
    
    # Create tables if they don't exist
    _clickhouse_client.execute("""
        CREATE TABLE IF NOT EXISTS metrics.self_tests (
            run_id String,
            timestamp DateTime,
            status String,
            duration_ms UInt32
        ) ENGINE = MergeTree()
        ORDER BY timestamp
    """)
    
    _clickhouse_client.execute("""
        CREATE TABLE IF NOT EXISTS metrics.crawl_metrics (
            url String,
            fetcher String,
            status String,
            bytes UInt32,
            cost_estimate Float32,
            timestamp DateTime
        ) ENGINE = MergeTree()
        ORDER BY timestamp
    """)

async def cleanup_services():
    """Cleanup service connections"""
    global _nats_client, _clickhouse_client
    
    if _nats_client:
        await _nats_client.close()
        _nats_client = None
    
    if _clickhouse_client:
        _clickhouse_client.disconnect()
        _clickhouse_client = None

def get_nats_client() -> nats.NATS:
    """Get NATS client instance"""
    if not _nats_client:
        raise RuntimeError("NATS client not initialized")
    return _nats_client

def get_jetstream() -> JetStreamContext:
    """Get JetStream context"""
    if not _jetstream:
        raise RuntimeError("JetStream not initialized")
    return _jetstream

def get_clickhouse_client() -> clickhouse_driver.Client:
    """Get ClickHouse client instance"""
    if not _clickhouse_client:
        raise RuntimeError("ClickHouse client not initialized")
    return _clickhouse_client

@asynccontextmanager
async def get_prefect_client():
    """Get Prefect client instance"""
    async with get_prefect_base_client() as client:
        yield client

async def publish_log(run_id: str, message: str, level: str = "INFO"):
    """Publish log message to NATS"""
    if _jetstream:
        subject = f"logs.{run_id}.{level.lower()}"
        await _jetstream.publish(
            subject,
            message.encode(),
            headers={
                "run_id": run_id,
                "level": level
            }
        )

def record_metric(table: str, data: dict):
    """Record metric to ClickHouse"""
    if _clickhouse_client:
        columns = ", ".join(data.keys())
        values = ", ".join([f"'{v}'" if isinstance(v, str) else str(v) for v in data.values()])
        query = f"INSERT INTO metrics.{table} ({columns}) VALUES ({values})"
        _clickhouse_client.execute(query)