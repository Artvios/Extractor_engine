# Phase 1: Discover & Rank - Implementation Plan

## Overview
Phase 1 transforms seed phrases into a ranked list of URLs for extraction. Following Phase 0 patterns, we'll implement async processing, proper logging, metrics collection, and file-based artifacts.

## Architecture

### Core Components
1. **Seed Expansion Service**
   - Async LLM integration for query generation
   - Rate limiting and concurrent request handling
   - Multi-language support (English/Chinese)

2. **Search Integration** 
   - SearxNG meta-search engine integration
   - Concurrent search execution
   - Result deduplication and merging

3. **Ranking Engine**
   - URL relevance scoring based on:
     - Title/snippet keyword matching
     - Company tag detection
     - Domain authority patterns
   - Configurable ranking weights

### Data Flow
```
Seeds → LLM Expansion → Search Queries → SearxNG → Raw Results → 
Ranking → Filtered URLs → Output File
```

## Implementation Details

### 1. Seed Expansion Module (`backend/app/services/seed_expander.py`)
```python
class SeedExpander:
    def __init__(self, llm_config: Dict[str, Any]):
        self.prompt_template = load_prompt("phase1/seed_expansion.txt")
        self.max_concurrent = llm_config.get('max_concurrency', 5)
        
    async def expand_seeds(self, seeds: List[str]) -> Dict[str, List[str]]:
        # Async expansion with rate limiting
        # Returns mapping of seed -> expanded queries
```

### 2. Search Service (`backend/app/services/search_service.py`)
```python
class SearchService:
    def __init__(self, searxng_url: str):
        self.searxng_url = searxng_url
        self.session = httpx.AsyncClient()
        
    async def search_batch(self, queries: List[str]) -> List[SearchResult]:
        # Concurrent search with retries
        # Deduplication by URL
```

### 3. Ranking Engine (`backend/app/services/ranking_engine.py`)
```python
class RankingEngine:
    def __init__(self, tag_groups_path: str, ranking_config: Dict):
        self.company_tags = load_tag_groups(tag_groups_path)
        self.weights = ranking_config.get('weights', default_weights)
        
    def rank_urls(self, results: List[SearchResult]) -> List[RankedURL]:
        # Score based on relevance signals
        # Filter by minimum score threshold
```

### 4. Prefect Flow (`backend/app/flows/phase1_discover_rank.py`)
```python
@flow(name="phase1_discover_rank")
async def discover_rank_flow(run_id: str, config: Dict[str, Any]):
    # Load seeds
    seeds = await load_seeds(config['seeds_file'])
    
    # Expand seeds (with metrics)
    expanded = await expand_seeds_task(run_id, seeds)
    
    # Execute searches  
    results = await search_all_task(run_id, expanded)
    
    # Rank and filter
    ranked_urls = await rank_urls_task(run_id, results)
    
    # Save outputs
    await save_phase1_outputs(run_id, ranked_urls)
```

### 5. API Endpoints (`backend/app/api/runs.py` - additions)
```python
@router.post("/runs/phase1")
async def create_phase1_run(config: Phase1Config):
    # Validate config
    # Create run directory
    # Trigger Prefect flow
    # Return run_id

@router.get("/runs/{run_id}/phase1/status")
async def get_phase1_status(run_id: str):
    # Return expansion progress, search status, ranking results
```

### 6. Configuration Schema (`backend/app/models/phase1_config.py`)
```python
class Phase1Config(BaseModel):
    seeds_file: str = "seeds/default.txt"
    llm_config: LLMConfig
    search_config: SearchConfig
    ranking_config: RankingConfig
    output_limit: int = 100
```

## File Structure
```
runs/{run_id}/
├── config.yaml          # Phase 1 configuration
├── seeds.txt           # Input seeds
├── expanded_queries.json # LLM expansion results
├── search_results.json  # Raw search results
├── ranked_urls.json    # Final ranked output
└── metrics.json        # Performance metrics
```

## Metrics Collection
- Seed expansion time and token usage
- Search query performance (per engine)
- Total URLs discovered vs. filtered
- Ranking distribution by score ranges

## Error Handling
- LLM timeouts → Skip expansion for that seed
- Search failures → Retry with exponential backoff
- Empty results → Log warning, continue with other queries

## Testing Strategy
1. Unit tests for each service component
2. Integration test with mock LLM/search responses
3. End-to-end test with real services
4. Performance test with 100+ seeds

## Next Steps
1. Implement seed expansion service
2. Create search integration
3. Build ranking engine
4. Wire up Prefect flow
5. Add API endpoints
6. Update frontend UI
7. Write comprehensive tests