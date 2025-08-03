"""Search service integration with SearxNG meta-search engine"""

import asyncio
import json
from typing import List, Dict, Any, Optional, Set
from datetime import datetime
from dataclasses import dataclass
import httpx
from urllib.parse import quote

from ..utils.logging import broadcast_log
from ..utils.metrics import record_metric


@dataclass
class SearchResult:
    """Single search result from SearxNG"""
    url: str
    title: str
    snippet: str
    engine: str
    score: float = 0.0
    position: int = 0
    

class SearchService:
    """Handles search queries through SearxNG"""
    
    def __init__(self, searxng_url: str, search_config: Dict[str, Any] = None):
        self.searxng_url = searxng_url.rstrip('/')
        self.search_config = search_config or {}
        
        # Configuration
        self.max_concurrent = self.search_config.get('max_concurrent', 10)
        self.timeout = self.search_config.get('timeout', 30)
        self.results_per_query = self.search_config.get('results_per_query', 50)
        self.engines = self.search_config.get('engines', ['google', 'bing', 'duckduckgo'])
        self.retry_attempts = self.search_config.get('retry_attempts', 3)
        self.retry_delay = self.search_config.get('retry_delay', 2)
        
        # Create semaphore for rate limiting
        self.semaphore = asyncio.Semaphore(self.max_concurrent)
        
    async def search_single_query(self, run_id: str, query: str) -> List[SearchResult]:
        """Execute a single search query"""
        async with self.semaphore:
            for attempt in range(self.retry_attempts):
                try:
                    start_time = datetime.utcnow()
                    
                    # Build search parameters
                    params = {
                        'q': query,
                        'format': 'json',
                        'engines': ','.join(self.engines),
                        'pageno': 1,
                        'safesearch': 0,
                        'time_range': '',
                        'categories': 'general'
                    }
                    
                    # Execute search
                    async with httpx.AsyncClient() as client:
                        response = await client.get(
                            f"{self.searxng_url}/search",
                            params=params,
                            timeout=self.timeout
                        )
                        
                        if response.status_code != 200:
                            raise Exception(f"Search API returned {response.status_code}")
                        
                        data = response.json()
                        
                        # Parse results
                        results = []
                        for idx, item in enumerate(data.get('results', [])[:self.results_per_query]):
                            result = SearchResult(
                                url=item.get('url', ''),
                                title=item.get('title', ''),
                                snippet=item.get('content', ''),
                                engine=item.get('engine', 'unknown'),
                                score=item.get('score', 0.0),
                                position=idx + 1
                            )
                            if result.url:  # Only add if URL exists
                                results.append(result)
                        
                        # Record metrics
                        duration_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
                        await record_metric(
                            run_id,
                            'search_query',
                            'duration_ms',
                            duration_ms,
                            {'query': query[:50], 'result_count': len(results)}
                        )
                        
                        await broadcast_log(
                            run_id,
                            f"Search '{query[:50]}...' returned {len(results)} results",
                            "INFO"
                        )
                        
                        return results
                        
                except asyncio.TimeoutError:
                    await broadcast_log(
                        run_id,
                        f"Timeout searching '{query[:50]}...' (attempt {attempt + 1})",
                        "WARNING"
                    )
                    if attempt < self.retry_attempts - 1:
                        await asyncio.sleep(self.retry_delay)
                    continue
                    
                except Exception as e:
                    await broadcast_log(
                        run_id,
                        f"Error searching '{query[:50]}...': {str(e)} (attempt {attempt + 1})",
                        "ERROR"
                    )
                    if attempt < self.retry_attempts - 1:
                        await asyncio.sleep(self.retry_delay)
                    continue
            
            # All attempts failed
            return []
    
    async def search_batch(self, run_id: str, queries: List[str]) -> Dict[str, List[SearchResult]]:
        """Execute multiple search queries concurrently"""
        await broadcast_log(
            run_id,
            f"Starting batch search for {len(queries)} queries",
            "INFO"
        )
        
        # Create search tasks
        tasks = [
            self.search_single_query(run_id, query)
            for query in queries
        ]
        
        # Execute concurrently
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Build result mapping
        query_results = {}
        for query, result in zip(queries, results):
            if isinstance(result, Exception):
                await broadcast_log(
                    run_id,
                    f"Exception for query '{query[:50]}...': {str(result)}",
                    "ERROR"
                )
                query_results[query] = []
            else:
                query_results[query] = result
        
        # Summary metrics
        total_results = sum(len(r) for r in query_results.values())
        successful_queries = sum(1 for r in query_results.values() if r)
        
        await record_metric(
            run_id,
            'search_batch',
            'total_results',
            total_results,
            {'query_count': len(queries), 'successful_queries': successful_queries}
        )
        
        await broadcast_log(
            run_id,
            f"Batch search complete: {successful_queries}/{len(queries)} successful, {total_results} total results",
            "INFO"
        )
        
        return query_results
    
    def deduplicate_results(self, all_results: Dict[str, List[SearchResult]]) -> List[SearchResult]:
        """Deduplicate results by URL, keeping the best score"""
        url_to_best: Dict[str, SearchResult] = {}
        
        for query_results in all_results.values():
            for result in query_results:
                url = result.url.lower().rstrip('/')
                
                if url not in url_to_best or result.score > url_to_best[url].score:
                    url_to_best[url] = result
        
        # Return sorted by score
        return sorted(url_to_best.values(), key=lambda r: r.score, reverse=True)