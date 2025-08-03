# Phase 2 Tests - Crawl & Extract

This document provides comprehensive tests for Phase 2 functionality.

## Prerequisites

- All services running (docker-compose up)
- Valid Firecrawl API key
- Phase 1 output available (or manual URLs prepared)
- Test domain policies configured

## Automated Test Script

Create and run `test_phase2.sh`:

```bash
#!/bin/bash

# Test configuration
API_URL="http://localhost:8100"
FIRECRAWL_KEY="your-firecrawl-api-key-here"

# Colors for output
GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m'

echo "=== Phase 2 Integration Tests ==="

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
test_case "Service health" "curl -s $API_URL/health | jq -e '.status == \"healthy\"'"

# 2. Check domain policies
test_case "Domain policies endpoint" "curl -s $API_URL/api/domain-policies | jq -e 'length > 0'"

# 3. Create test URLs file
echo "https://example.com
https://news.ycombinator.com
https://github.com/trending
https://stackoverflow.com/questions" > test_urls.txt

# 4. Start Phase 2 run with manual URLs
echo -n "Starting Phase 2 crawl... "
RUN_RESPONSE=$(curl -s -X POST $API_URL/api/runs/phase2 \
  -H "Content-Type: application/json" \
  -d '{
    "run_mode": "manual",
    "input_urls_file": "test_urls.txt",
    "crawler_config": {
      "mode": "manual",
      "max_urls": 5,
      "firecrawl": {
        "api_key": "'$FIRECRAWL_KEY'"
      },
      "pagination": {
        "enabled": true,
        "max_total_pages": 10
      }
    }
  }')

RUN_ID=$(echo $RUN_RESPONSE | jq -r '.run_id')
if [ "$RUN_ID" != "null" ]; then
    echo -e "${GREEN}STARTED${NC} (Run ID: $RUN_ID)"
else
    echo -e "${RED}FAILED${NC}"
    echo $RUN_RESPONSE
    exit 1
fi

# 5. Wait for completion
echo "Waiting for completion (max 3 minutes)..."
for i in {1..36}; do
    STATUS=$(curl -s $API_URL/api/runs/$RUN_ID/phase2/status | jq -r '.status')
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

# 6. Check results
test_case "Results endpoint" "curl -s $API_URL/api/runs/$RUN_ID/phase2/results | jq -e '.status == \"completed\"'"
test_case "Bundles created" "curl -s $API_URL/api/runs/$RUN_ID/phase2/bundles | jq -e 'length > 0'"
test_case "Bundle count" "curl -s $API_URL/api/runs/$RUN_ID/phase2/status | jq -e '.bundle_count > 0'"

# 7. Check output files
test_case "Config file exists" "test -f runs/$RUN_ID/phase2_config.yaml"
test_case "Crawl report exists" "test -f runs/$RUN_ID/crawl_report.csv"
test_case "Bundles directory exists" "test -d runs/$RUN_ID/bundles"
test_case "HTML archive exists" "test -f runs/$RUN_ID/html.zip"
test_case "Markdown archive exists" "test -f runs/$RUN_ID/markdown.zip"

# 8. Test bundle content retrieval
BUNDLE_ID=$(curl -s $API_URL/api/runs/$RUN_ID/phase2/bundles | jq -r '.[0].bundle_id')
test_case "Get bundle markdown" "curl -s $API_URL/api/runs/$RUN_ID/phase2/bundle/$BUNDLE_ID/content?format=markdown"
test_case "Get bundle HTML" "curl -s $API_URL/api/runs/$RUN_ID/phase2/bundle/$BUNDLE_ID/content?format=html"

# 9. Test pagination detection
echo ""
echo "=== Pagination Test ==="
PAGINATION_URL="https://openquant.co/questions"

PAGINATION_RESPONSE=$(curl -s -X POST $API_URL/api/runs/phase2 \
  -H "Content-Type: application/json" \
  -d '{
    "run_mode": "manual",
    "crawler_config": {
      "mode": "manual",
      "max_urls": 1,
      "firecrawl": {
        "api_key": "'$FIRECRAWL_KEY'"
      },
      "pagination": {
        "enabled": true,
        "max_total_pages": 5
      }
    }
  }')

PAGINATION_RUN_ID=$(echo $PAGINATION_RESPONSE | jq -r '.run_id')
echo "Pagination test run: $PAGINATION_RUN_ID"

echo ""
echo "=== Phase 2 Tests Complete ==="
```

## Manual Test Checklist

### 1. Firecrawl Integration Tests

- [ ] Single URL scrape succeeds
- [ ] HTML content saved correctly
- [ ] Markdown conversion works
- [ ] Metadata extracted (title, description)
- [ ] Cost tracking recorded

### 2. Domain Policy Tests

- [ ] Default policy applies to unknown domains
- [ ] Custom policy overrides default
- [ ] Wildcard patterns work (*.gov)
- [ ] Priority ordering respected
- [ ] Policy CRUD operations work

### 3. Pagination Detection Tests

- [ ] Sitemap.xml detection works
- [ ] rel="next" links detected
- [ ] Numeric page clusters found
- [ ] URL template patterns recognized
- [ ] Marginal gain calculation prevents infinite loops

### 4. Bundle Management Tests

- [ ] Bundles created with unique IDs
- [ ] Content hash prevents duplicates
- [ ] Archives compress correctly
- [ ] CSV report accurate
- [ ] Bundle retrieval by ID works

### 5. Error Handling Tests

- [ ] Invalid URLs handled gracefully
- [ ] Timeout errors logged
- [ ] Failed URLs saved to failures.csv
- [ ] Retry mechanism works
- [ ] Cost limits enforced

### 6. Frontend Tests

- [ ] Phase 2 tab loads without errors
- [ ] Manual URL input works
- [ ] Configuration validation works
- [ ] Live logs stream correctly
- [ ] Results display accurately
- [ ] Download buttons work
- [ ] Retry failed button appears when needed

## Performance Tests

### Concurrent Crawl Test

```bash
# Test concurrent processing
cat > concurrent_urls.txt << EOF
https://example.com/1
https://example.com/2
https://example.com/3
https://example.com/4
https://example.com/5
https://example.com/6
https://example.com/7
https://example.com/8
https://example.com/9
https://example.com/10
EOF

time curl -X POST $API_URL/api/runs/phase2 \
  -H "Content-Type: application/json" \
  -d '{
    "crawler_config": {
      "max_urls": 10,
      "max_concurrent": 10,
      "batch_size": 10,
      "firecrawl": {
        "api_key": "'$FIRECRAWL_KEY'"
      }
    }
  }'
```

### Large Site Crawl Test

```bash
# Test crawl strategy with depth
curl -X POST $API_URL/api/domain-policies \
  -H "Content-Type: application/json" \
  -d '{
    "pattern": "news.ycombinator.com",
    "fetcher": "firecrawl",
    "strategy_params": {
      "strategy": "crawl",
      "depth": 2
    },
    "priority": 1
  }'

# Run crawl
curl -X POST $API_URL/api/runs/phase2 \
  -H "Content-Type: application/json" \
  -d '{
    "crawler_config": {
      "max_urls": 50,
      "firecrawl": {
        "api_key": "'$FIRECRAWL_KEY'",
        "default_strategy": "crawl"
      }
    }
  }'
```

## Validation Tests

### 1. Verify Bundle Content Quality

```python
import json
import zipfile
from pathlib import Path

run_id = "phase2-20240108-120000-abc123"  # Replace with actual

# Check bundle metadata
bundles_dir = Path(f"runs/{run_id}/bundles")
for bundle_dir in bundles_dir.iterdir():
    if bundle_dir.is_dir():
        meta_file = bundle_dir / "meta.json"
        if meta_file.exists():
            meta = json.loads(meta_file.read_text())
            assert meta['has_html'] or meta['has_markdown'], "Bundle has no content"
            assert meta['url'], "Bundle missing URL"
            assert meta['content_hash'], "Bundle missing content hash"

# Verify archives
with zipfile.ZipFile(f"runs/{run_id}/html.zip", 'r') as z:
    assert len(z.filelist) > 0, "HTML archive is empty"

with zipfile.ZipFile(f"runs/{run_id}/markdown.zip", 'r') as z:
    assert len(z.filelist) > 0, "Markdown archive is empty"
```

### 2. Verify Pagination Results

```python
import csv

# Check if pagination found multiple pages
report_path = f"runs/{run_id}/crawl_report.csv"
with open(report_path, 'r') as f:
    reader = csv.DictReader(f)
    urls = [row['url'] for row in reader]
    
    # Check for pagination patterns
    domains = {}
    for url in urls:
        domain = urlparse(url).netloc
        domains[domain] = domains.get(domain, 0) + 1
    
    # If pagination worked, should have multiple URLs from same domain
    for domain, count in domains.items():
        if count > 1:
            print(f"Found {count} pages from {domain}")
```

### 3. Verify Cost Tracking

```sql
-- Check cost metrics in ClickHouse
SELECT 
    sum(value) as total_cost,
    count(*) as requests,
    avg(value) as avg_cost_per_request
FROM metrics
WHERE name = 'firecrawl_cost'
  AND run_id LIKE 'phase2-%';

-- Cost breakdown by operation
SELECT 
    tags['operation'] as operation,
    sum(value) as total_cost,
    count(*) as request_count
FROM metrics
WHERE name = 'firecrawl_cost'
  AND run_id LIKE 'phase2-%'
GROUP BY tags['operation'];
```

## Monitoring & Metrics

Check metrics for Phase 2 performance:

```sql
-- Bundle creation metrics
SELECT 
    avg(value) as avg_bundle_size_bytes,
    sum(value) as total_size_bytes,
    count(*) as bundle_count
FROM metrics
WHERE name = 'bundle_created'
  AND run_id LIKE 'phase2-%';

-- Pagination detection performance
SELECT 
    tags['strategy'] as strategy,
    sum(value) as total_pages_found,
    count(*) as times_used
FROM metrics
WHERE name = 'pagination_detection'
  AND dimension = 'pages_found'
  AND run_id LIKE 'phase2-%'
GROUP BY tags['strategy']
ORDER BY total_pages_found DESC;

-- Success rates by source
SELECT 
    tags['source'] as source,
    countIf(tags['status'] = 'success') as successful,
    count(*) as total,
    round(countIf(tags['status'] = 'success') / count(*) * 100, 2) as success_rate
FROM metrics
WHERE name = 'url_fetch'
  AND run_id LIKE 'phase2-%'
GROUP BY tags['source'];
```

## Retry Failed URLs Test

```bash
# Get original run with failures
ORIGINAL_RUN_ID="phase2-20240108-120000-abc123"

# Check failures
curl -s $API_URL/api/runs/$ORIGINAL_RUN_ID/phase2/failures | jq

# Retry with Playwright
RETRY_RESPONSE=$(curl -s -X POST $API_URL/api/runs/$ORIGINAL_RUN_ID/phase2/retry \
  -d '{"use_playwright": true}')

RETRY_RUN_ID=$(echo $RETRY_RESPONSE | jq -r '.run_id')
echo "Retry run started: $RETRY_RUN_ID"

# Monitor retry progress
watch -n 2 "curl -s $API_URL/api/runs/$RETRY_RUN_ID/phase2/status | jq '.metrics'"
```

## Troubleshooting

### Common Issues

1. **"Firecrawl API error"** - Check API key and rate limits
2. **"No bundles created"** - Verify Firecrawl is returning content
3. **"Pagination timeout"** - Reduce max_pages or disable strategies
4. **"Archive creation failed"** - Check disk space

### Debug Commands

```bash
# Check Firecrawl directly
curl -X POST https://api.firecrawl.dev/v0/scrape \
  -H "Authorization: Bearer $FIRECRAWL_KEY" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com"}'

# View container logs
docker-compose logs -f backend

# Check bundle contents
ls -la runs/phase2-*/bundles/

# Inspect failures
cat runs/phase2-*/failures.csv
```

## Success Criteria

Phase 2 is considered working when:

1. ✅ URLs are fetched and content saved
2. ✅ Bundles created with unique IDs
3. ✅ Pagination detection finds additional pages
4. ✅ Domain policies route correctly
5. ✅ Failed URLs tracked for retry
6. ✅ Archives created successfully
7. ✅ Cost tracking accurate
8. ✅ Frontend displays results