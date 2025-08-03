"""Health check endpoint with service status monitoring"""

from fastapi import APIRouter, HTTPException
from datetime import datetime
import httpx
import asyncio
from typing import Dict, Any

router = APIRouter()

async def check_service(url: str, timeout: float = 5.0) -> bool:
    """Check if a service is healthy by calling its endpoint"""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(url, timeout=timeout)
            return response.status_code == 200
    except Exception:
        return False

@router.get("/health")
async def health_check() -> Dict[str, Any]:
    """
    Check health status of all services
    
    Returns:
        Dict containing overall status, individual service statuses, and timestamp
    """
    
    # Define service health endpoints
    service_checks = {
        "prefect": check_service("http://prefect:4200/health"),
        "clickhouse": check_service("http://clickhouse:8123/ping"),
        "nats": check_service("http://nats:8222/healthz"),
        "searxng": check_service("http://searxng:8080/healthz")
    }
    
    # Run all checks concurrently
    service_names = list(service_checks.keys())
    check_results = await asyncio.gather(
        *service_checks.values(),
        return_exceptions=True
    )
    
    # Build service status dict
    services = {}
    for name, result in zip(service_names, check_results):
        if isinstance(result, Exception):
            services[name] = False
        else:
            services[name] = result
    
    # Determine overall health
    all_healthy = all(services.values())
    
    return {
        "status": "healthy" if all_healthy else "unhealthy",
        "services": services,
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "version": "0.1.0"
    }

@router.get("/ready")
async def readiness_check() -> Dict[str, str]:
    """Simple readiness check for Kubernetes/Docker health probes"""
    return {"status": "ready"}