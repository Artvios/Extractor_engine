"""Seed expansion service using LLM for query generation"""

import asyncio
import json
from typing import List, Dict, Any, Optional
from datetime import datetime
import httpx
from pathlib import Path

from ..utils.logging import broadcast_log
from ..utils.metrics import record_metric


class SeedExpander:
    """Expands seed phrases into diverse search queries using LLM"""
    
    def __init__(self, llm_config: Dict[str, Any]):
        self.api_key = llm_config.get('api_key', '')
        self.api_url = llm_config.get('api_url', 'https://api.openai.com/v1/chat/completions')
        self.model = llm_config.get('model', 'gpt-3.5-turbo')
        self.max_concurrent = llm_config.get('max_concurrency', 5)
        self.timeout = llm_config.get('timeout', 30)
        self.temperature = llm_config.get('temperature', 0.7)
        self.max_queries_per_seed = llm_config.get('max_queries_per_seed', 10)
        
        # Load prompt template
        prompt_path = Path('prompts/phase1/seed_expansion.txt')
        self.prompt_template = prompt_path.read_text() if prompt_path.exists() else self._default_prompt()
        
        # Create semaphore for rate limiting
        self.semaphore = asyncio.Semaphore(self.max_concurrent)
        
    def _default_prompt(self) -> str:
        """Default prompt if template file not found"""
        return """You are a multilingual search assistant.
For the user seed below, generate up to 10 diverse search queries
covering English and Chinese. Output one query per line.

SEED: {{seed}}"""
    
    async def expand_single_seed(self, run_id: str, seed: str) -> List[str]:
        """Expand a single seed into multiple search queries"""
        async with self.semaphore:
            try:
                start_time = datetime.utcnow()
                
                # Prepare prompt
                prompt = self.prompt_template.replace('{{seed}}', seed)
                
                # Make LLM request
                async with httpx.AsyncClient() as client:
                    headers = {
                        'Authorization': f'Bearer {self.api_key}',
                        'Content-Type': 'application/json'
                    }
                    
                    payload = {
                        'model': self.model,
                        'messages': [
                            {'role': 'system', 'content': 'You are a search query expansion assistant.'},
                            {'role': 'user', 'content': prompt}
                        ],
                        'temperature': self.temperature,
                        'max_tokens': 500
                    }
                    
                    response = await client.post(
                        self.api_url,
                        headers=headers,
                        json=payload,
                        timeout=self.timeout
                    )
                    
                    if response.status_code != 200:
                        await broadcast_log(
                            run_id, 
                            f"LLM API error for seed '{seed}': {response.status_code}",
                            "ERROR"
                        )
                        return [seed]  # Fallback to original seed
                    
                    result = response.json()
                    content = result['choices'][0]['message']['content']
                    
                    # Parse queries from response
                    queries = [
                        line.strip() 
                        for line in content.split('\n') 
                        if line.strip() and not line.startswith('#')
                    ]
                    
                    # Limit to max queries
                    queries = queries[:self.max_queries_per_seed]
                    
                    # Record metrics
                    duration_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
                    await record_metric(
                        run_id,
                        'seed_expansion',
                        'duration_ms',
                        duration_ms,
                        {'seed': seed, 'query_count': len(queries)}
                    )
                    
                    await broadcast_log(
                        run_id,
                        f"Expanded '{seed}' into {len(queries)} queries",
                        "INFO"
                    )
                    
                    return queries if queries else [seed]
                    
            except asyncio.TimeoutError:
                await broadcast_log(
                    run_id,
                    f"Timeout expanding seed '{seed}'",
                    "WARNING"
                )
                return [seed]
            except Exception as e:
                await broadcast_log(
                    run_id,
                    f"Error expanding seed '{seed}': {str(e)}",
                    "ERROR"
                )
                return [seed]
    
    async def expand_seeds(self, run_id: str, seeds: List[str]) -> Dict[str, List[str]]:
        """Expand multiple seeds concurrently"""
        await broadcast_log(
            run_id,
            f"Starting expansion of {len(seeds)} seeds",
            "INFO"
        )
        
        # Create expansion tasks
        tasks = [
            self.expand_single_seed(run_id, seed)
            for seed in seeds
        ]
        
        # Execute concurrently
        expanded_results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Build result mapping
        result = {}
        for seed, expanded in zip(seeds, expanded_results):
            if isinstance(expanded, Exception):
                await broadcast_log(
                    run_id,
                    f"Exception for seed '{seed}': {str(expanded)}",
                    "ERROR"
                )
                result[seed] = [seed]  # Fallback
            else:
                result[seed] = expanded
        
        # Summary metrics
        total_queries = sum(len(queries) for queries in result.values())
        await record_metric(
            run_id,
            'seed_expansion',
            'total_queries',
            total_queries,
            {'seed_count': len(seeds)}
        )
        
        await broadcast_log(
            run_id,
            f"Expansion complete: {len(seeds)} seeds → {total_queries} queries",
            "INFO"
        )
        
        return result