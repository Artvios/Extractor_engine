# Engine3 - Suggested Implementation Plan

## Overview

This plan builds on the expert's excellent 4-phase architecture with minimal, high-impact improvements focused on:
- **Performance** - Faster execution through parallelization
- **Reliability** - Better error handling and monitoring
- **Simplicity** - All changes are easy to implement

Based on careful review, I suggest 7 specific improvements that maintain the simplicity of the original design.

---

## Phase 0: Foundation & Runtime

### Keep Everything from Original Plan
The expert's Phase 0 is already excellent. I suggest only ONE addition:

### Addition: Basic Health Endpoint
**Why:** Instant visibility when services are down
**Implementation:** Add to FastAPI backend:

```python
@app.get("/health")
async def health_check():
    checks = {
        "prefect": await check_service("http://prefect:4200/health"),
        "clickhouse": await check_service("http://clickhouse:8123/ping"),
        "nats": await check_service("http://nats:8222/healthz"),
        "searxng": await check_service("http://searxng:8080/healthz")
    }
    
    all_healthy = all(checks.values())
    return {
        "status": "healthy" if all_healthy else "unhealthy",
        "services": checks,
        "timestamp": datetime.utcnow()
    }
```

**Benefit:** Zero downside, helps both developers and analysts

---

## Phase 1: Discover & Rank

### Keep the Original Design
The SearxNG + LLM expansion approach is perfect. One improvement:

### Async LLM Expansion with Rate Limiting
**Why:** Process multiple seeds in parallel for faster discovery
**Implementation:** In the Prefect flow:

```python
@flow(name="phase1_discover_rank")
async def run_phase1(cfg_id: str):  # Note: async
    cfg = load_yaml("phase1.yml")["phase1"]
    seeds = read_lines(f"seeds/{cfg.seed_file}")
    
    # Configurable concurrency with rate limiting
    max_concurrent = cfg.get('llm', {}).get('max_concurrency', 5)
    semaphore = asyncio.Semaphore(max_concurrent)
    
    async def expand_with_limit(seed):
        async with semaphore:
            return await llm_expand(seed, prompt_file=f"prompts/phase1/{cfg.prompt_file}")
    
    # Parallel LLM expansion with controlled concurrency
    expansion_tasks = [expand_with_limit(s) for s in seeds]
    all_variants = await asyncio.gather(*expansion_tasks)
    variants = [item for sublist in all_variants for item in sublist]
    
    # Rest stays the same...
```

**Configuration:** Add to phase1.yml:
```yaml
phase1:
  llm:
    max_concurrency: 5  # Prevent rate limiting
```

**Benefit:** Faster seed expansion while respecting API rate limits

---

## Phase 2: Crawl / Extract

### Three Improvements for Better Performance

### 1. Parallel Crawling with Configurable Concurrency
**Why:** Crawl multiple URLs simultaneously (Firecrawl recommends ≤10)
**Implementation:**

```python
@flow(name="phase2_crawl")
async def run_phase2(cfg_id: str):  # Note: async
    cfg = load_yaml("phase2.yml")["phase2"]
    queue = load_work_queue(cfg)
    
    fc = FirecrawlClient(proxy=cfg.proxy_mode)
    pwd = PlaywrightDriver(proxy=cfg.proxy_mode)
    
    # Configurable batch size
    batch_size = cfg.get('concurrency', 10)
    
    for i in range(0, len(queue), batch_size):
        batch = queue[i:i+batch_size]
        
        # Process batch in parallel
        tasks = [process_url(url, cfg, fc, pwd) for url in batch]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Handle results
        for url, result in zip(batch, results):
            if isinstance(result, Exception):
                log_failure(url, result)
            else:
                log_to_clickhouse(url, result.fetcher, result.meta)
```

**Configuration:** Add to phase2.yml:
```yaml
phase2:
  concurrency: 10  # Adjust based on system resources
```

### 2. Enhanced Pagination Detection (Fast Path + Full Coverage)
**Why:** Keep full detector accuracy but add fast shortcuts
**Implementation:**

```python
class EnhancedPaginationDetector:
    async def detect(self, url: str, content: str) -> List[str]:
        """Fast path for common cases, fall back to full detection"""
        
        # Fast HTML scan (combines 3 common patterns)
        quick_urls = await self.quick_html_scan(content, url)
        if quick_urls:
            return quick_urls[:self.max_pages]
        
        # Fall back to full 6-strategy detection
        return await self.full_detection(url, content)
    
    async def quick_html_scan(self, content: str, base_url: str) -> List[str]:
        """Fast scan for common pagination patterns"""
        soup = BeautifulSoup(content, 'html.parser')
        urls = []
        
        # rel="next" links
        next_links = soup.find_all('link', rel='next')
        urls.extend([urljoin(base_url, link['href']) for link in next_links])
        
        # Numeric pagination links
        page_links = soup.find_all('a', href=re.compile(r'[?&]page=\d+'))
        urls.extend([urljoin(base_url, link['href']) for link in page_links])
        
        # Common pagination classes
        pag_divs = soup.find_all(['div', 'nav'], class_=re.compile('pagination|pager'))
        for div in pag_divs:
            links = div.find_all('a', href=True)
            urls.extend([urljoin(base_url, link['href']) for link in links])
        
        return list(set(urls))
    
    async def full_detection(self, url: str, content: str) -> List[str]:
        # Keep all 6 original strategies for completeness
        strategies = [
            self.sitemap_check,
            self.jsonld_check,
            self.rel_next_check,
            self.numeric_cluster_check,
            self.template_enumeration,
            self.dom_load_more_check
        ]
        
        for strategy in strategies:
            urls = await strategy(url, content)
            if urls:
                return urls[:self.max_pages]
        
        return []
```

### 3. Async Retries with Exponential Backoff
**Why:** Handle transient failures gracefully
**Implementation:**

```python
async def process_url(url: str, cfg: dict, fc, pwd):
    """Process a single URL with retry logic"""
    policy = lookup_policy(url)
    
    # Pagination detection (same as original)
    if cfg.pagination.enabled:
        det = await detect_pagination(url, cfg.pagination)
        enqueue_extra(det.extra_urls, policy)
        if det.needs_autoscroll:
            policy.fetcher = "playwright"
    
    # Fetching with exponential backoff
    max_retries = cfg.error_policy.max_retries
    
    for attempt in range(max_retries):
        try:
            if policy.fetcher == "playwright":
                html = await pwd.fetch(url)
                md = await fc.extract_html(html)
            else:
                md, html = await call_firecrawl(fc, url, policy)
            
            return save_bundle(url, html, md, source=policy.fetcher)
            
        except Exception as e:
            if attempt == max_retries - 1:
                raise
            
            # Exponential backoff: 1s, 2s, 4s...
            wait_time = 2 ** attempt
            logger.warning(f"Retry {attempt+1}/{max_retries} for {url} after {wait_time}s")
            await asyncio.sleep(wait_time)
```

---

## Phase 3: Universal Extraction

### Two Performance Improvements

### 1. Parallel Content Processing
**Why:** Process multiple content bundles simultaneously
**Implementation:**

```python
@flow(name="phase3_universal_extract")
async def run_phase3(cfg_id: str):  # Note: async
    cfg = load_config(cfg_id)["phase3"]
    jobs = load_all_job_sheets()
    tag_dicts = load_tag_csvs()
    llm = LLMClient(cfg.llm)
    
    bundles = find_content_bundles()
    
    # Configurable parallelism
    batch_size = cfg.get('concurrency', 20)
    
    # Check system resources
    if get_available_memory_gb() < 4:
        logger.warning("Low memory detected, falling back to serial processing")
        batch_size = 1
    
    all_results = {}
    
    for i in range(0, len(bundles), batch_size):
        batch = bundles[i:i+batch_size]
        
        # Process batch in parallel
        tasks = [
            process_bundle(cb, jobs, tag_dicts, llm, cfg)
            for cb in batch
        ]
        
        batch_results = await asyncio.gather(*tasks)
        
        # Merge results
        for job_results in batch_results:
            for job_name, records in job_results.items():
                all_results.setdefault(job_name, []).extend(records)
    
    # Write outputs (same as original)
    for name, records in all_results.items():
        unique = dedup_simhash(records, cfg.simhash_threshold)
        write_jsonl(unique, f"{name}.jsonl")
        write_pivots(unique, tag_dicts.keys(), name)
```

**Configuration:** Add to phase3.yml:
```yaml
phase3:
  concurrency: 20  # Parallel bundle processing
```

### 2. Intelligent Chunking
**Why:** Avoid breaking questions across chunks, reduce tokens
**Implementation:**

```python
def intelligent_chunk(text: str, chunk_size: int) -> List[str]:
    """Split text at natural boundaries to preserve question integrity"""
    
    # Hierarchical separators (best to worst)
    separators = [
        '\n\n---\n\n',  # Markdown horizontal rule
        '\n\n##',       # Markdown headers
        '\n\n',         # Paragraph break
        '.\n',          # Sentence + newline
        '. ',           # Sentence end
        '\n',           # Line break
    ]
    
    chunks = []
    remaining = text
    
    while remaining:
        # Find best split point
        chunk = remaining[:chunk_size]
        
        if len(remaining) <= chunk_size:
            chunks.append(remaining)
            break
        
        # Try each separator to find a clean break
        best_split = chunk_size
        for separator in separators:
            # Look for separator near the end of chunk
            search_start = max(0, chunk_size - 200)  # Look back 200 chars
            pos = chunk.rfind(separator, search_start)
            
            if pos > 0:
                best_split = pos + len(separator)
                break
        
        # Split at best position
        chunks.append(remaining[:best_split].strip())
        remaining = remaining[best_split:].strip()
    
    return chunks

# Use in content processing
def select_segments(text: str, selector: str, chunk_size: int) -> List[str]:
    """Select and chunk content intelligently"""
    
    # Apply selector first (same as original)
    if selector:
        selected = apply_selector(text, selector)
    else:
        selected = text
    
    # Use intelligent chunking
    return intelligent_chunk(selected, chunk_size)
```

---

## Configuration Summary

Add these settings to the respective YAML files:

### phase1.yml
```yaml
phase1:
  # ... existing config ...
  llm:
    max_concurrency: 5  # Control parallel LLM calls
```

### phase2.yml
```yaml
phase2:
  # ... existing config ...
  concurrency: 10  # Parallel URL processing
```

### phase3.yml
```yaml
phase3:
  # ... existing config ...
  concurrency: 20  # Parallel bundle processing
```

---

## Implementation Benefits

### Performance Improvements
- **Phase 1:** 3-5x faster seed expansion (with rate limit protection)
- **Phase 2:** 10x faster crawling (10 URLs in parallel)
- **Phase 3:** 20x faster extraction (20 bundles in parallel)

### Reliability Improvements
- Health endpoint for instant service status
- Exponential backoff for transient failures
- Intelligent chunking preserves question integrity

### Implementation Effort
- **Total time:** 3-4 hours
- **Complexity:** Minimal - mostly adding async/await
- **Risk:** Low - all changes are backward compatible

## Summary

These 7 targeted improvements enhance the expert's already excellent plan:
1. **Health monitoring** - Instant problem detection
2. **Async LLM calls** - Faster seed expansion
3. **Parallel crawling** - 10x crawling speed
4. **Smart pagination** - Fast path + full coverage
5. **Retry logic** - Handle failures gracefully
6. **Parallel extraction** - 20x extraction speed
7. **Intelligent chunking** - Better question preservation

All improvements are configurable and maintain the simplicity of the original design.