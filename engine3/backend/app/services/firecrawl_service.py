"""Firecrawl API service for content fetching"""

import asyncio
import json
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime
from dataclasses import dataclass
import httpx

from ..models.phase2_config import FirecrawlConfig, FirecrawlStrategy
from ..utils.logging import broadcast_log
from ..utils.metrics import record_metric


@dataclass
class FirecrawlResult:
    """Result from Firecrawl API"""
    url: str
    success: bool
    markdown: Optional[str] = None
    html: Optional[str] = None
    metadata: Dict[str, Any] = None
    error: Optional[str] = None
    cost: float = 0.0
    duration_ms: int = 0


class FirecrawlService:
    """Handles content fetching through Firecrawl API"""
    
    # Approximate costs per request (in USD)
    COST_PER_SCRAPE = 0.01
    COST_PER_CRAWL_PAGE = 0.005
    COST_PER_MAP_URL = 0.002
    
    def __init__(self, config: FirecrawlConfig):
        self.config = config
        self.api_key = config.api_key
        self.api_url = config.api_url.rstrip('/')
        
        # Create HTTP client with auth header
        self.headers = {
            'Authorization': f'Bearer {self.api_key}',
            'Content-Type': 'application/json'
        }
        
        # Semaphore for rate limiting (Firecrawl recommends max 10 concurrent)
        self.semaphore = asyncio.Semaphore(10)
    
    async def scrape_url(self, run_id: str, url: str, options: Dict[str, Any] = None) -> FirecrawlResult:
        """
        Scrape a single URL using Firecrawl
        
        Args:
            run_id: Run identifier for logging
            url: URL to scrape
            options: Additional options for Firecrawl
            
        Returns:
            FirecrawlResult with content and metadata
        """
        async with self.semaphore:
            start_time = datetime.utcnow()
            
            try:
                # Prepare request payload
                payload = {
                    'url': url,
                    'formats': []
                }
                
                if self.config.include_markdown:
                    payload['formats'].append('markdown')
                if self.config.include_html:
                    payload['formats'].append('html')
                
                if self.config.wait_for_selector:
                    payload['waitFor'] = self.config.wait_for_selector
                
                # Merge custom options
                if options:
                    payload.update(options)
                
                await broadcast_log(
                    run_id,
                    f"Scraping {url} with Firecrawl",
                    "INFO"
                )
                
                # Make API request
                async with httpx.AsyncClient(timeout=self.config.timeout) as client:
                    response = await client.post(
                        f"{self.api_url}/scrape",
                        headers=self.headers,
                        json=payload
                    )
                    
                    duration_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
                    
                    if response.status_code == 200:
                        data = response.json()
                        
                        # Extract content
                        result = FirecrawlResult(
                            url=url,
                            success=True,
                            markdown=data.get('markdown'),
                            html=data.get('html'),
                            metadata=data.get('metadata', {}),
                            cost=self.COST_PER_SCRAPE,
                            duration_ms=duration_ms
                        )
                        
                        # Record metrics
                        await record_metric(
                            run_id,
                            'firecrawl_scrape',
                            'duration_ms',
                            duration_ms,
                            {'url': url[:100], 'status': 'success'}
                        )
                        
                        await record_metric(
                            run_id,
                            'firecrawl_cost',
                            'usd',
                            self.COST_PER_SCRAPE,
                            {'operation': 'scrape'}
                        )
                        
                        return result
                    else:
                        error_msg = f"Firecrawl API error: {response.status_code}"
                        if response.text:
                            error_msg += f" - {response.text[:200]}"
                        
                        await broadcast_log(
                            run_id,
                            f"Failed to scrape {url}: {error_msg}",
                            "ERROR"
                        )
                        
                        return FirecrawlResult(
                            url=url,
                            success=False,
                            error=error_msg,
                            duration_ms=duration_ms
                        )
                        
            except asyncio.TimeoutError:
                error_msg = f"Timeout scraping {url} after {self.config.timeout}s"
                await broadcast_log(run_id, error_msg, "ERROR")
                
                return FirecrawlResult(
                    url=url,
                    success=False,
                    error=error_msg,
                    duration_ms=int((datetime.utcnow() - start_time).total_seconds() * 1000)
                )
                
            except Exception as e:
                error_msg = f"Exception scraping {url}: {str(e)}"
                await broadcast_log(run_id, error_msg, "ERROR")
                
                return FirecrawlResult(
                    url=url,
                    success=False,
                    error=error_msg,
                    duration_ms=int((datetime.utcnow() - start_time).total_seconds() * 1000)
                )
    
    async def crawl_site(
        self, 
        run_id: str, 
        url: str, 
        depth: int = None,
        max_pages: int = None,
        options: Dict[str, Any] = None
    ) -> List[FirecrawlResult]:
        """
        Crawl a website starting from URL
        
        Args:
            run_id: Run identifier
            url: Starting URL
            depth: Crawl depth (default from config)
            max_pages: Max pages to crawl (default from config)
            options: Additional Firecrawl options
            
        Returns:
            List of FirecrawlResults for all crawled pages
        """
        depth = depth or self.config.crawl_depth
        max_pages = max_pages or self.config.max_pages_per_crawl
        
        await broadcast_log(
            run_id,
            f"Starting crawl of {url} (depth={depth}, max_pages={max_pages})",
            "INFO"
        )
        
        try:
            # Prepare crawl request
            payload = {
                'url': url,
                'crawlerOptions': {
                    'depth': depth,
                    'limit': max_pages,
                    'formats': []
                }
            }
            
            if self.config.include_markdown:
                payload['crawlerOptions']['formats'].append('markdown')
            if self.config.include_html:
                payload['crawlerOptions']['formats'].append('html')
            
            if options:
                payload['crawlerOptions'].update(options)
            
            # Start crawl job
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    f"{self.api_url}/crawl",
                    headers=self.headers,
                    json=payload
                )
                
                if response.status_code != 200:
                    await broadcast_log(
                        run_id,
                        f"Failed to start crawl: {response.status_code} - {response.text[:200]}",
                        "ERROR"
                    )
                    return []
                
                job_data = response.json()
                job_id = job_data.get('jobId')
                
                if not job_id:
                    await broadcast_log(run_id, "No job ID returned from crawl API", "ERROR")
                    return []
                
                await broadcast_log(
                    run_id,
                    f"Crawl job started: {job_id}",
                    "INFO"
                )
                
                # Poll for completion
                results = await self._poll_crawl_job(run_id, job_id)
                
                # Calculate total cost
                total_cost = len(results) * self.COST_PER_CRAWL_PAGE
                await record_metric(
                    run_id,
                    'firecrawl_cost',
                    'usd',
                    total_cost,
                    {'operation': 'crawl', 'pages': len(results)}
                )
                
                return results
                
        except Exception as e:
            await broadcast_log(
                run_id,
                f"Crawl failed for {url}: {str(e)}",
                "ERROR"
            )
            return []
    
    async def _poll_crawl_job(self, run_id: str, job_id: str) -> List[FirecrawlResult]:
        """Poll crawl job status until completion"""
        results = []
        poll_interval = 2  # seconds
        max_polls = 300  # 10 minutes max
        
        async with httpx.AsyncClient(timeout=10) as client:
            for i in range(max_polls):
                try:
                    response = await client.get(
                        f"{self.api_url}/crawl/status/{job_id}",
                        headers=self.headers
                    )
                    
                    if response.status_code != 200:
                        await broadcast_log(
                            run_id,
                            f"Failed to check crawl status: {response.status_code}",
                            "ERROR"
                        )
                        break
                    
                    status_data = response.json()
                    status = status_data.get('status')
                    
                    if status == 'completed':
                        # Extract results
                        pages = status_data.get('data', [])
                        
                        for page in pages:
                            results.append(FirecrawlResult(
                                url=page.get('url', ''),
                                success=True,
                                markdown=page.get('markdown'),
                                html=page.get('html'),
                                metadata=page.get('metadata', {}),
                                cost=self.COST_PER_CRAWL_PAGE
                            ))
                        
                        await broadcast_log(
                            run_id,
                            f"Crawl completed: {len(results)} pages",
                            "INFO"
                        )
                        break
                        
                    elif status == 'failed':
                        await broadcast_log(
                            run_id,
                            f"Crawl job failed: {status_data.get('error', 'Unknown error')}",
                            "ERROR"
                        )
                        break
                    
                    # Still running
                    completed = status_data.get('completed', 0)
                    total = status_data.get('total', 0)
                    
                    if i % 5 == 0:  # Log progress every 10 seconds
                        await broadcast_log(
                            run_id,
                            f"Crawl progress: {completed}/{total} pages",
                            "INFO"
                        )
                    
                except Exception as e:
                    await broadcast_log(
                        run_id,
                        f"Error polling crawl job: {str(e)}",
                        "ERROR"
                    )
                    break
                
                await asyncio.sleep(poll_interval)
        
        return results
    
    async def batch_scrape(
        self,
        run_id: str,
        urls: List[str],
        options: Dict[str, Any] = None
    ) -> List[FirecrawlResult]:
        """
        Scrape multiple URLs concurrently
        
        Args:
            run_id: Run identifier
            urls: List of URLs to scrape
            options: Options to apply to all URLs
            
        Returns:
            List of FirecrawlResults
        """
        await broadcast_log(
            run_id,
            f"Starting batch scrape of {len(urls)} URLs",
            "INFO"
        )
        
        # Create scrape tasks
        tasks = [
            self.scrape_url(run_id, url, options)
            for url in urls
        ]
        
        # Execute concurrently
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Process results
        final_results = []
        for url, result in zip(urls, results):
            if isinstance(result, Exception):
                final_results.append(FirecrawlResult(
                    url=url,
                    success=False,
                    error=f"Exception: {str(result)}"
                ))
            else:
                final_results.append(result)
        
        # Summary metrics
        successful = sum(1 for r in final_results if r.success)
        await record_metric(
            run_id,
            'firecrawl_batch',
            'success_rate',
            successful / len(urls) if urls else 0,
            {'total': len(urls), 'successful': successful}
        )
        
        await broadcast_log(
            run_id,
            f"Batch scrape complete: {successful}/{len(urls)} successful",
            "INFO"
        )
        
        return final_results
    
    async def extract_markdown_from_html(self, html: str) -> str:
        """
        Convert HTML to Markdown using Firecrawl's extraction
        
        Args:
            html: Raw HTML content
            
        Returns:
            Markdown representation
        """
        # This would use Firecrawl's HTML to Markdown API if available
        # For now, return empty string as placeholder
        # In production, you might use beautifulsoup + markdownify
        return ""