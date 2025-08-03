# Phase 1 Tests - Discover & Rank

This document provides comprehensive tests for Phase 1 functionality.

## Prerequisites

- All services running (docker-compose up)
- Valid OpenAI API key for LLM expansion
- Test seed file created

## Automated Test Script

Create and run `test_phase1.sh`:

```bash
#!/bin/bash

# Test configuration
API_URL="http://localhost:8100"
API_KEY="your-openai-api-key-here"

# Colors for output
GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m'

echo "=== Phase 1 Integration Tests ==="

# Function to test API endpoint
test_case() {
    local name=$1
    local cmd=$2
    echo -n "Testing $name... "
    if eval $cmd > /dev/null 2>&1; then
        echo -e "${GREEN}PASSED${NC}"
        return 0
    else
        echo -e "${RED}FAILED${NC}"
        return 1
    fi
}

# 1. Health check
test_case "Service health" "curl -s $API_URL/health | jq -e '.services.searxng == true'"

# 2. Create test seeds
echo "quant interview questions
quantitative trading interview
hedge fund quant test
量化交易面试题" > test_seeds.txt

# 3. Start Phase 1 run
echo -n "Starting Phase 1 run... "
RUN_RESPONSE=$(curl -s -X POST $API_URL/api/runs/phase1 \
  -H "Content-Type: application/json" \
  -d '{
    "seeds_file": "test_seeds.txt",
    "llm_config": {
      "api_key": "'$API_KEY'",
      "model": "gpt-3.5-turbo",
      "max_concurrency": 3,
      "temperature": 0.7
    },
    "search_config": {
      "max_concurrent": 5,
      "results_per_query": 20,
      "engines": ["google", "bing"]
    },
    "ranking_config": {
      "min_score": 0.3,
      "max_results": 50
    }
  }')

RUN_ID=$(echo $RUN_RESPONSE | jq -r '.run_id')
if [ "$RUN_ID" != "null" ]; then
    echo -e "${GREEN}STARTED${NC} (Run ID: $RUN_ID)"
else
    echo -e "${RED}FAILED${NC}"
    exit 1
fi

# 4. Wait for completion
echo "Waiting for completion (max 2 minutes)..."
for i in {1..24}; do
    STATUS=$(curl -s $API_URL/api/runs/$RUN_ID/phase1/status | jq -r '.status')
    if [ "$STATUS" == "completed" ]; then
        echo -e "${GREEN}COMPLETED${NC}"
        break
    elif [ "$STATUS" == "failed" ]; then
        echo -e "${RED}FAILED${NC}"
        exit 1
    fi
    sleep 5
    echo -n "."
done

# 5. Check results
test_case "Results endpoint" "curl -s $API_URL/api/runs/$RUN_ID/phase1/results | jq -e '.status == \"completed\"'"
test_case "URLs discovered" "curl -s $API_URL/api/runs/$RUN_ID/phase1/results | jq -e '.total_urls > 0'"
test_case "URL list endpoint" "curl -s $API_URL/api/runs/$RUN_ID/phase1/urls | jq -e 'length > 0'"

# 6. Check output files
test_case "Config file exists" "test -f runs/$RUN_ID/phase1_config.yaml"
test_case "Seeds file exists" "test -f runs/$RUN_ID/input_seeds.txt"
test_case "Expanded queries exist" "test -f runs/$RUN_ID/expanded_queries.json"
test_case "Search results exist" "test -f runs/$RUN_ID/search_results.json"
test_case "Ranked URLs exist" "test -f runs/$RUN_ID/ranked_urls.json"
test_case "Output URLs exist" "test -f runs/$RUN_ID/phase1_urls.txt"

# 7. Validate output format
echo ""
echo "=== Output Validation ==="

# Check expanded queries structure
QUERY_COUNT=$(jq '[.[] | length] | add' runs/$RUN_ID/expanded_queries.json)
echo "Total expanded queries: $QUERY_COUNT"

# Check ranked URLs structure
URL_COUNT=$(jq 'length' runs/$RUN_ID/ranked_urls.json)
echo "Total ranked URLs: $URL_COUNT"

# Show top 3 URLs
echo ""
echo "Top 3 URLs:"
jq -r '.[:3] | .[] | "\(.score | tostring | .[0:5]) - \(.title[:60])"' runs/$RUN_ID/ranked_urls.json

echo ""
echo "=== Phase 1 Tests Complete ==="
```

## Manual Test Checklist

### 1. Service Integration Tests

- [ ] SearxNG responds to search queries
- [ ] LLM API key is validated correctly
- [ ] WebSocket logs stream in real-time
- [ ] ClickHouse records metrics

### 2. Seed Expansion Tests

- [ ] Empty seed file handled gracefully
- [ ] Single seed expands to multiple queries
- [ ] Multi-language seeds (English + Chinese) work
- [ ] Invalid API key shows clear error
- [ ] Rate limiting prevents API overload

### 3. Search Tests

- [ ] Search timeout handled properly
- [ ] Empty search results don't crash
- [ ] Multiple search engines return results
- [ ] Duplicate URLs are deduplicated

### 4. Ranking Tests

- [ ] URLs scored between 0-1
- [ ] Company tags detected correctly
- [ ] Domain authority affects ranking
- [ ] Minimum score filter works
- [ ] Result limit enforced

### 5. Frontend Tests

- [ ] Phase 1 tab loads without errors
- [ ] Configuration form validation works
- [ ] Start button disabled without API key
- [ ] Live logs display correctly
- [ ] Results summary shows accurate counts
- [ ] Download URLs button works
- [ ] Top URLs display with scores

### 6. Error Handling Tests

- [ ] Invalid seeds file path
- [ ] LLM API timeout
- [ ] SearxNG unavailable
- [ ] Malformed configuration
- [ ] Disk space issues

## Performance Tests

### Load Test (100 seeds)

```bash
# Create large seed file
for i in {1..100}; do
    echo "quant interview question variation $i" >> large_seeds.txt
done

# Run with timing
time curl -X POST $API_URL/api/runs/phase1 \
  -H "Content-Type: application/json" \
  -d '{
    "seeds_file": "large_seeds.txt",
    "llm_config": {
      "api_key": "'$API_KEY'",
      "max_concurrency": 10
    }
  }'
```

### Concurrent Run Test

```bash
# Start 3 runs simultaneously
for i in {1..3}; do
    curl -X POST $API_URL/api/runs/phase1 \
      -H "Content-Type: application/json" \
      -d '{"llm_config": {"api_key": "'$API_KEY'"}}' &
done
wait
```

## Validation Tests

### 1. Verify Seed Expansion Quality

```python
import json

with open('runs/{run_id}/expanded_queries.json') as f:
    expanded = json.load(f)

# Check expansion ratio
for seed, queries in expanded.items():
    assert len(queries) >= 5, f"Seed '{seed}' expanded to only {len(queries)} queries"
    assert len(set(queries)) == len(queries), f"Duplicate queries for seed '{seed}'"
```

### 2. Verify Ranking Distribution

```python
import json

with open('runs/{run_id}/ranked_urls.json') as f:
    urls = json.load(f)

scores = [u['score'] for u in urls]
assert all(0 <= s <= 1 for s in scores), "Invalid scores found"
assert max(scores) - min(scores) > 0.2, "Insufficient score variance"
```

### 3. Verify Tag Detection

```python
import json

with open('runs/{run_id}/ranked_urls.json') as f:
    urls = json.load(f)

tagged_urls = [u for u in urls if u['tags']]
assert len(tagged_urls) > 0, "No company tags detected"
```

## Monitoring & Metrics

Check ClickHouse for Phase 1 metrics:

```sql
-- Seed expansion performance
SELECT 
    avg(value) as avg_duration_ms,
    max(value) as max_duration_ms,
    count(*) as total_expansions
FROM metrics
WHERE name = 'seed_expansion'
  AND dimension = 'duration_ms'
  AND run_id LIKE 'phase1-%';

-- Search performance by engine
SELECT 
    tags['engine'] as engine,
    avg(value) as avg_duration_ms,
    count(*) as search_count
FROM metrics
WHERE name = 'search_query'
  AND run_id LIKE 'phase1-%'
GROUP BY tags['engine'];

-- URL ranking distribution
SELECT 
    CASE 
        WHEN value >= 0.7 THEN 'high'
        WHEN value >= 0.4 THEN 'medium'
        ELSE 'low'
    END as score_range,
    count(*) as url_count
FROM metrics
WHERE name = 'url_ranking'
  AND dimension = 'score'
  AND run_id LIKE 'phase1-%'
GROUP BY score_range;
```

## Troubleshooting

### Common Issues

1. **"LLM API error"** - Check API key and rate limits
2. **"No search results"** - Verify SearxNG is running and configured
3. **"WebSocket disconnected"** - Check CORS settings and firewall
4. **"Timeout errors"** - Increase timeout values in config

### Debug Commands

```bash
# Check SearxNG directly
curl "http://localhost:8080/search?q=test&format=json"

# Check Prefect flows
curl http://localhost:4200/api/flows

# View container logs
docker-compose logs -f searxng
docker-compose logs -f backend

# Check file permissions
ls -la runs/phase1-*/
```

## Success Criteria

Phase 1 is considered working when:

1. ✅ Seeds expand to 5-10 queries each
2. ✅ Search returns results from multiple engines
3. ✅ URLs are ranked with varied scores
4. ✅ Company tags are detected
5. ✅ Output files are properly formatted
6. ✅ Frontend displays results correctly
7. ✅ Metrics are recorded in ClickHouse
8. ✅ Logs stream via WebSocket