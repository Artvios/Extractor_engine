"""Metrics recording utilities for Engine3"""

from typing import Dict, Any, Optional
from datetime import datetime
import json
import httpx
import asyncio


async def record_metric(
    run_id: str,
    name: str,
    dimension: str,
    value: float,
    tags: Optional[Dict[str, Any]] = None
):
    """
    Record a metric to ClickHouse
    
    Args:
        run_id: Run identifier
        name: Metric name (e.g., 'url_fetch', 'pagination_detection')
        dimension: What the value represents (e.g., 'duration_ms', 'count', 'bytes')
        value: Numeric value
        tags: Additional tags/metadata
    """
    timestamp = datetime.utcnow()
    
    # Prepare tags as JSON
    tags_json = json.dumps(tags or {})
    
    # Insert into ClickHouse
    try:
        async with httpx.AsyncClient() as client:
            query = """
                INSERT INTO engine3.metrics 
                (timestamp, run_id, name, dimension, value, tags) 
                VALUES
                (?, ?, ?, ?, ?, ?)
            """
            
            await client.post(
                "http://clickhouse:8123/",
                params={"query": query.replace("?", "%s")},
                data=f"('{timestamp}', '{run_id}', '{name}', '{dimension}', {value}, '{tags_json}')"
            )
    except Exception as e:
        # Don't fail the main operation if metrics recording fails
        # Could log this error if needed
        pass


async def record_batch_metrics(
    run_id: str,
    metrics: list[tuple[str, str, float, Optional[Dict[str, Any]]]]
):
    """
    Record multiple metrics in a single batch
    
    Args:
        run_id: Run identifier
        metrics: List of (name, dimension, value, tags) tuples
    """
    timestamp = datetime.utcnow()
    
    # Build batch insert
    values = []
    for name, dimension, value, tags in metrics:
        tags_json = json.dumps(tags or {})
        values.append(
            f"('{timestamp}', '{run_id}', '{name}', '{dimension}', {value}, '{tags_json}')"
        )
    
    if not values:
        return
    
    try:
        async with httpx.AsyncClient() as client:
            query = """
                INSERT INTO engine3.metrics 
                (timestamp, run_id, name, dimension, value, tags) 
                VALUES
            """ + ",".join(values)
            
            await client.post(
                "http://clickhouse:8123/",
                params={"query": query}
            )
    except Exception:
        # Silently fail if metrics recording fails
        pass


async def get_run_metrics(run_id: str) -> Dict[str, Any]:
    """
    Retrieve aggregated metrics for a run
    
    Args:
        run_id: Run identifier
        
    Returns:
        Dictionary of aggregated metrics
    """
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                "http://clickhouse:8123/",
                params={
                    "query": f"""
                        SELECT 
                            name,
                            dimension,
                            count(*) as count,
                            avg(value) as avg_value,
                            sum(value) as sum_value,
                            min(value) as min_value,
                            max(value) as max_value
                        FROM engine3.metrics
                        WHERE run_id = '{run_id}'
                        GROUP BY name, dimension
                        FORMAT JSON
                    """
                }
            )
            
            if response.status_code == 200:
                data = response.json()
                return data.get('data', [])
            else:
                return []
    except Exception:
        return []