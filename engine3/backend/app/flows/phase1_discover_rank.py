"""Phase 1: Discover & Rank - Prefect flow implementation"""

import asyncio
import json
import yaml
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List
from prefect import flow, task

from ..services.seed_expander import SeedExpander
from ..services.search_service import SearchService
from ..services.ranking_engine import RankingEngine
from ..utils.logging import broadcast_log
from ..utils.metrics import record_metric


@task(name="load_seeds")
async def load_seeds_task(run_id: str, seeds_file: str) -> List[str]:
    """Load seeds from file"""
    await broadcast_log(run_id, f"Loading seeds from {seeds_file}", "INFO")
    
    seeds_path = Path(seeds_file)
    if not seeds_path.exists():
        # Try default location
        seeds_path = Path('seeds/default.txt')
    
    if not seeds_path.exists():
        raise FileNotFoundError(f"Seeds file not found: {seeds_file}")
    
    seeds = [
        line.strip() 
        for line in seeds_path.read_text().splitlines() 
        if line.strip() and not line.startswith('#')
    ]
    
    await broadcast_log(run_id, f"Loaded {len(seeds)} seeds", "INFO")
    return seeds


@task(name="expand_seeds")
async def expand_seeds_task(run_id: str, seeds: List[str], llm_config: Dict[str, Any]) -> Dict[str, List[str]]:
    """Expand seeds using LLM"""
    await broadcast_log(run_id, "Starting seed expansion", "INFO")
    
    expander = SeedExpander(llm_config)
    expanded = await expander.expand_seeds(run_id, seeds)
    
    # Save expanded queries
    run_dir = Path(f"runs/{run_id}")
    expanded_file = run_dir / "expanded_queries.json"
    expanded_file.write_text(json.dumps(expanded, indent=2, ensure_ascii=False))
    
    return expanded


@task(name="search_all")
async def search_all_task(
    run_id: str, 
    expanded_queries: Dict[str, List[str]], 
    searxng_url: str,
    search_config: Dict[str, Any]
) -> List[Any]:
    """Execute all search queries"""
    await broadcast_log(run_id, "Starting search phase", "INFO")
    
    # Flatten all queries
    all_queries = []
    for seed_queries in expanded_queries.values():
        all_queries.extend(seed_queries)
    
    # Remove duplicates while preserving order
    seen = set()
    unique_queries = []
    for q in all_queries:
        if q not in seen:
            seen.add(q)
            unique_queries.append(q)
    
    await broadcast_log(run_id, f"Searching {len(unique_queries)} unique queries", "INFO")
    
    # Execute searches
    search_service = SearchService(searxng_url, search_config)
    query_results = await search_service.search_batch(run_id, unique_queries)
    
    # Deduplicate results
    all_results = search_service.deduplicate_results(query_results)
    
    # Save raw search results
    run_dir = Path(f"runs/{run_id}")
    search_file = run_dir / "search_results.json"
    search_data = [
        {
            'url': r.url,
            'title': r.title,
            'snippet': r.snippet,
            'engine': r.engine,
            'score': r.score,
            'position': r.position
        }
        for r in all_results
    ]
    search_file.write_text(json.dumps(search_data, indent=2, ensure_ascii=False))
    
    return all_results


@task(name="rank_urls")
async def rank_urls_task(
    run_id: str, 
    search_results: List[Any],
    tag_groups_path: str,
    ranking_config: Dict[str, Any]
) -> List[Any]:
    """Rank and filter URLs"""
    await broadcast_log(run_id, "Starting URL ranking", "INFO")
    
    # Create ranking engine
    engine = RankingEngine(tag_groups_path, ranking_config)
    
    # Extract keywords from original seeds for ranking
    # In a real implementation, we'd pass these from the flow
    keywords = ['quant', 'interview', 'quantitative', 'trading', 'finance', '量化', '面试']
    
    # Rank URLs
    ranked_urls = await engine.rank_urls(run_id, search_results, keywords)
    
    # Save ranked results
    run_dir = Path(f"runs/{run_id}")
    ranked_file = run_dir / "ranked_urls.json"
    ranked_data = [
        {
            'url': url.url,
            'title': url.title,
            'snippet': url.snippet,
            'score': round(url.score, 4),
            'signals': {k: round(v, 4) for k, v in url.signals.items()},
            'tags': url.tags
        }
        for url in ranked_urls
    ]
    ranked_file.write_text(json.dumps(ranked_data, indent=2, ensure_ascii=False))
    
    # Also save simplified URL list for next phase
    urls_file = run_dir / "phase1_urls.txt"
    urls_file.write_text('\n'.join(url.url for url in ranked_urls))
    
    return ranked_urls


@task(name="save_phase1_metrics")
async def save_phase1_metrics_task(run_id: str, metrics_summary: Dict[str, Any]):
    """Save phase 1 execution metrics"""
    run_dir = Path(f"runs/{run_id}")
    metrics_file = run_dir / "phase1_metrics.json"
    
    metrics_file.write_text(json.dumps(metrics_summary, indent=2))
    
    await broadcast_log(
        run_id, 
        f"Phase 1 metrics saved: {metrics_summary.get('total_urls', 0)} URLs discovered",
        "INFO"
    )


@flow(name="phase1_discover_rank")
async def phase1_discover_rank_flow(run_id: str, config: Dict[str, Any]):
    """Phase 1: Discover & Rank URLs from seed phrases"""
    
    start_time = datetime.utcnow()
    
    try:
        await broadcast_log(run_id, "=== PHASE 1: DISCOVER & RANK START ===", "INFO")
        
        # Create run directory
        run_dir = Path(f"runs/{run_id}")
        run_dir.mkdir(parents=True, exist_ok=True)
        
        # Save configuration
        config_file = run_dir / "phase1_config.yaml"
        config_file.write_text(yaml.dump(config, default_flow_style=False))
        
        # Load seeds
        seeds = await load_seeds_task(run_id, config.get('seeds_file', 'seeds/default.txt'))
        
        # Save input seeds
        seeds_file = run_dir / "input_seeds.txt"
        seeds_file.write_text('\n'.join(seeds))
        
        # Expand seeds
        llm_config = config.get('llm_config', {})
        expanded_queries = await expand_seeds_task(run_id, seeds, llm_config)
        
        # Execute searches
        searxng_url = config.get('searxng_url', 'http://searxng:8080')
        search_config = config.get('search_config', {})
        search_results = await search_all_task(run_id, expanded_queries, searxng_url, search_config)
        
        # Rank URLs
        tag_groups_path = config.get('tag_groups_path', 'tag_groups/company.csv')
        ranking_config = config.get('ranking_config', {})
        ranked_urls = await rank_urls_task(run_id, search_results, tag_groups_path, ranking_config)
        
        # Calculate summary metrics
        total_queries = sum(len(queries) for queries in expanded_queries.values())
        metrics_summary = {
            'phase': 'discover_rank',
            'start_time': start_time.isoformat(),
            'end_time': datetime.utcnow().isoformat(),
            'duration_seconds': (datetime.utcnow() - start_time).total_seconds(),
            'seed_count': len(seeds),
            'total_queries': total_queries,
            'unique_results': len(search_results),
            'total_urls': len(ranked_urls),
            'status': 'completed'
        }
        
        # Save metrics
        await save_phase1_metrics_task(run_id, metrics_summary)
        
        # Record completion
        await record_metric(
            run_id,
            'phase1_completion',
            'duration_seconds',
            metrics_summary['duration_seconds'],
            {
                'total_urls': len(ranked_urls),
                'seed_count': len(seeds)
            }
        )
        
        await broadcast_log(run_id, "=== PHASE 1: DISCOVER & RANK COMPLETE ===", "INFO")
        
        return {
            'status': 'completed',
            'urls_discovered': len(ranked_urls),
            'output_file': str(run_dir / 'phase1_urls.txt')
        }
        
    except Exception as e:
        await broadcast_log(run_id, f"Phase 1 failed: {str(e)}", "ERROR")
        
        # Save error metrics
        metrics_summary = {
            'phase': 'discover_rank',
            'start_time': start_time.isoformat(),
            'end_time': datetime.utcnow().isoformat(),
            'duration_seconds': (datetime.utcnow() - start_time).total_seconds(),
            'status': 'failed',
            'error': str(e)
        }
        
        await save_phase1_metrics_task(run_id, metrics_summary)
        
        raise