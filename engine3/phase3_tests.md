# Phase 3: Universal Extract - Test Suite

This document contains comprehensive tests for Phase 3, which transforms raw pages and markdown from Phase 2 into structured datasets using analyst-defined extraction jobs.

## Prerequisites

- Phase 2 output bundles available (run Phase 2 first)
- API keys configured:
  - OpenAI API key (for GPT-4o-mini)
  - Anthropic API key (for Claude 3 Haiku)
  - Google API key (for Gemini 1.5 Flash)
- Backend services running on port 8100
- Frontend running on port 3100
- Tag group CSV files in `tag_groups/` directory
- Extraction job YAML files in `jobs/` directory

## Automated Test Script

```bash
#!/bin/bash

# Phase 3 Test Script - Universal Extract
# This script tests the Phase 3 universal extraction functionality

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

API_URL="http://localhost:8100"

# Test case function
test_case() {
    local test_name="$1"
    local command="$2"
    
    echo -e "\nTesting: $test_name"
    if eval "$command"; then
        echo -e "${GREEN}✓ $test_name passed${NC}"
        return 0
    else
        echo -e "${RED}✗ $test_name failed${NC}"
        return 1
    fi
}

echo "=== Phase 3 Universal Extract Test Suite ==="

# 1. Check services are running
test_case "Backend health check" "curl -f -s $API_URL/health > /dev/null"

# 2. Check Phase 2 output exists
test_case "Phase 2 bundles exist" "ls runs/phase2-*/bundles/*.tar.gz 2>/dev/null | head -1"

# 3. List available extraction jobs
echo -e "\n${YELLOW}Available extraction jobs:${NC}"
curl -s $API_URL/api/jobs | jq -r '.[] | "\(.name) - \(.scope) - \(.enabled)"'

# 4. List tag groups
echo -e "\n${YELLOW}Available tag groups:${NC}"
curl -s $API_URL/api/tag-groups | jq -r '.[] | .name'

# 5. Test job management API
test_case "Get job details" "curl -f -s $API_URL/api/jobs/interview_questions > /dev/null"

# 6. Create Phase 3 configuration
cat > /tmp/phase3_config.json << EOF
{
  "llm": {
    "provider": "openai",
    "api_key": "${OPENAI_API_KEY:-sk-test}",
    "model": "gpt-4o-mini",
    "temperature": 0.2
  },
  "chunking": {
    "chunk_size": 600,
    "chunk_overlap": 100,
    "separators": ["\n\n", "\n", ". ", " "]
  },
  "concurrency": 20,
  "deduplication": {
    "enabled": true,
    "simhash_threshold": 3
  },
  "output": {
    "formats": ["jsonl", "csv"],
    "generate_pivots": true
  }
}
EOF

# 7. Start Phase 3 extraction
echo -e "\n${YELLOW}Starting Phase 3 extraction...${NC}"
RESPONSE=$(curl -s -X POST $API_URL/api/runs/phase3 \
    -H "Content-Type: application/json" \
    -d @/tmp/phase3_config.json)

RUN_ID=$(echo $RESPONSE | jq -r '.run_id')
echo "Run ID: $RUN_ID"

# 8. Monitor extraction progress
echo -e "\n${YELLOW}Monitoring extraction progress...${NC}"
MAX_WAIT=300  # 5 minutes timeout
ELAPSED=0

while [ $ELAPSED -lt $MAX_WAIT ]; do
    STATUS=$(curl -s $API_URL/api/runs/$RUN_ID/phase3/status | jq -r '.status // "running"')
    
    if [ "$STATUS" = "completed" ]; then
        echo -e "\n${GREEN}Extraction completed successfully!${NC}"
        break
    elif [ "$STATUS" = "failed" ]; then
        echo -e "\n${RED}Extraction failed!${NC}"
        curl -s $API_URL/api/runs/$RUN_ID/phase3/status | jq .
        exit 1
    fi
    
    echo -n "."
    sleep 5
    ELAPSED=$((ELAPSED + 5))
done

if [ $ELAPSED -ge $MAX_WAIT ]; then
    echo -e "\n${RED}Timeout waiting for extraction to complete${NC}"
    exit 1
fi

# 9. Get extraction results
echo -e "\n${YELLOW}Extraction results:${NC}"
RESULTS=$(curl -s $API_URL/api/runs/$RUN_ID/phase3/results)
echo $RESULTS | jq .

# 10. Validate output files
echo -e "\n${YELLOW}Validating output files...${NC}"

# Check JSONL files
test_case "Interview questions JSONL exists" "[ -f runs/$RUN_ID/interview_questions.jsonl ]"

# Check CSV files  
test_case "Interview questions CSV exists" "[ -f runs/$RUN_ID/interview_questions.csv ]"

# Check pivot tables
test_case "Company pivot table exists" "[ -f runs/$RUN_ID/company_pivot.csv ]"
test_case "Topic pivot table exists" "[ -f runs/$RUN_ID/topic_pivot.csv ]"

# 11. Validate extraction data
echo -e "\n${YELLOW}Validating extracted data...${NC}"

# Count extracted records
RECORD_COUNT=$(wc -l < runs/$RUN_ID/interview_questions.jsonl)
echo "Extracted records: $RECORD_COUNT"
test_case "Records were extracted" "[ $RECORD_COUNT -gt 0 ]"

# Validate JSONL structure
test_case "Valid JSONL format" "jq -e . runs/$RUN_ID/interview_questions.jsonl > /dev/null"

# Check for required fields
SAMPLE_RECORD=$(head -1 runs/$RUN_ID/interview_questions.jsonl | jq .)
test_case "Has question field" "echo '$SAMPLE_RECORD' | jq -e '.question' > /dev/null"
test_case "Has metadata" "echo '$SAMPLE_RECORD' | jq -e '.__metadata' > /dev/null"
test_case "Has source URL" "echo '$SAMPLE_RECORD' | jq -e '.__metadata.source_url' > /dev/null"

# 12. Test deduplication
echo -e "\n${YELLOW}Testing deduplication...${NC}"
UNIQUE_QUESTIONS=$(jq -r '.question' runs/$RUN_ID/interview_questions.jsonl | sort -u | wc -l)
echo "Total records: $RECORD_COUNT"
echo "Unique questions: $UNIQUE_QUESTIONS"
DUPLICATE_RATIO=$(echo "scale=2; ($RECORD_COUNT - $UNIQUE_QUESTIONS) / $RECORD_COUNT" | bc)
echo "Duplicate ratio: $DUPLICATE_RATIO"

# 13. Test API data retrieval
echo -e "\n${YELLOW}Testing API data retrieval...${NC}"

# Get extracted records via API
test_case "Retrieve records via API" \
    "curl -f -s '$API_URL/api/runs/$RUN_ID/phase3/extractions/interview_questions?limit=10' > /dev/null"

# Download CSV via API
test_case "Download CSV format" \
    "curl -f -s '$API_URL/api/runs/$RUN_ID/phase3/extractions/interview_questions?format=csv' > /tmp/test_extract.csv"

# Download pivot table
test_case "Download company pivot" \
    "curl -f -s '$API_URL/api/runs/$RUN_ID/phase3/pivots/company' > /tmp/test_pivot.csv"

# 14. Performance metrics
echo -e "\n${YELLOW}Performance metrics:${NC}"
METRICS=$(curl -s $API_URL/api/runs/$RUN_ID/phase3/results | jq '.metrics')
echo "Total bundles processed: $(echo $METRICS | jq -r '.total_bundles')"
echo "Total extracted: $(echo $METRICS | jq -r '.total_extracted')"
echo "Total cost: \$$(echo $METRICS | jq -r '.total_cost')"
echo "Average cost per record: \$$(echo $METRICS | jq -r '.avg_cost_per_record')"

echo -e "\n${GREEN}=== Phase 3 automated tests completed ===${NC}"
```

## Manual Test Checklist

### Service Integration Tests

- [ ] **LLM Provider Tests**
  - [ ] OpenAI GPT-4o-mini extraction works
  - [ ] Anthropic Claude 3 Haiku extraction works
  - [ ] Google Gemini 1.5 Flash extraction works
  - [ ] Provider switching mid-run works correctly
  - [ ] API key validation provides clear errors

### Core Functionality Tests

- [ ] **Text Chunking**
  - [ ] Long documents are chunked correctly
  - [ ] Chunk overlap preserves context
  - [ ] Protected regions (code blocks) are not split
  - [ ] Token counting is accurate

- [ ] **Tag Matching**
  - [ ] URL-level tags are applied correctly
  - [ ] Page-level tags are detected in content
  - [ ] Record-level tags are extracted from records
  - [ ] Regex patterns work correctly
  - [ ] Synonyms are matched properly
  - [ ] Case sensitivity settings work

- [ ] **Job Execution**
  - [ ] Enabled jobs run, disabled jobs are skipped
  - [ ] Job scope filtering works (url/page/record)
  - [ ] Job selectors extract correct content
  - [ ] Schema validation catches invalid outputs
  - [ ] Confidence thresholds filter low-quality extractions

- [ ] **Deduplication**
  - [ ] SimHash identifies near-duplicates
  - [ ] Threshold setting affects strictness
  - [ ] Deduplication can be disabled
  - [ ] Original source tracking works

### Error Handling Tests

- [ ] **Resilience**
  - [ ] LLM API failures are retried
  - [ ] Rate limiting is handled gracefully
  - [ ] Malformed responses are logged and skipped
  - [ ] Large files don't cause OOM errors
  - [ ] Network timeouts are handled

### Frontend UI Tests

- [ ] **Configuration**
  - [ ] All LLM providers can be selected
  - [ ] API key input is masked
  - [ ] Temperature slider works (0-2)
  - [ ] Chunk size can be adjusted
  - [ ] Concurrency limits work

- [ ] **Job Management**
  - [ ] Jobs list displays correctly
  - [ ] Job enable/disable toggles work
  - [ ] Job configuration can be viewed
  - [ ] New jobs can be added
  - [ ] Jobs can be deleted

- [ ] **Execution & Monitoring**
  - [ ] Start button triggers extraction
  - [ ] WebSocket logs stream in real-time
  - [ ] Progress is displayed accurately
  - [ ] Errors are shown clearly

- [ ] **Results**
  - [ ] Metrics display correctly
  - [ ] Download buttons work for all formats
  - [ ] Pivot tables can be downloaded
  - [ ] Large results paginate properly

## Performance Tests

```python
#!/usr/bin/env python3
"""Phase 3 Performance Test - Large Scale Extraction"""

import time
import requests
import json
import statistics

API_URL = "http://localhost:8100"

def test_large_scale_extraction():
    """Test extraction with high volume"""
    
    # Configuration for performance test
    config = {
        "llm": {
            "provider": "openai",
            "api_key": "your-api-key",
            "model": "gpt-4o-mini",
            "temperature": 0.1
        },
        "chunking": {
            "chunk_size": 800
        },
        "concurrency": 50,  # High concurrency
        "deduplication": {
            "enabled": True,
            "simhash_threshold": 3
        },
        "output": {
            "formats": ["jsonl"],
            "generate_pivots": False  # Skip for performance
        }
    }
    
    # Start extraction
    start_time = time.time()
    response = requests.post(f"{API_URL}/api/runs/phase3", json=config)
    run_id = response.json()["run_id"]
    
    print(f"Started run: {run_id}")
    
    # Monitor progress
    while True:
        status = requests.get(f"{API_URL}/api/runs/{run_id}/phase3/status").json()
        if status.get("status") == "completed":
            break
        time.sleep(10)
    
    end_time = time.time()
    duration = end_time - start_time
    
    # Get results
    results = requests.get(f"{API_URL}/api/runs/{run_id}/phase3/results").json()
    metrics = results["metrics"]
    
    print(f"\nPerformance Results:")
    print(f"Duration: {duration:.2f} seconds")
    print(f"Bundles processed: {metrics['total_bundles']}")
    print(f"Records extracted: {metrics['total_extracted']}")
    print(f"Throughput: {metrics['total_extracted'] / duration:.2f} records/second")
    print(f"Cost: ${metrics['total_cost']}")
    print(f"Cost per record: ${metrics['avg_cost_per_record']}")

if __name__ == "__main__":
    test_large_scale_extraction()
```

## Validation Tests

```python
#!/usr/bin/env python3
"""Phase 3 Output Validation"""

import json
import jsonschema
from pathlib import Path
import pandas as pd

def validate_extraction_quality(run_id):
    """Validate the quality of extracted data"""
    
    # Load extracted data
    jsonl_file = Path(f"runs/{run_id}/interview_questions.jsonl")
    records = []
    with open(jsonl_file) as f:
        for line in f:
            records.append(json.loads(line))
    
    print(f"Loaded {len(records)} records")
    
    # 1. Schema validation
    schema = {
        "type": "object",
        "properties": {
            "question": {"type": "string", "minLength": 10},
            "answer": {"type": "string"},
            "difficulty": {"type": "string", "enum": ["easy", "medium", "hard"]},
            "__metadata": {
                "type": "object",
                "required": ["source_url", "extraction_timestamp", "confidence"]
            }
        },
        "required": ["question", "__metadata"]
    }
    
    valid_count = 0
    for record in records:
        try:
            jsonschema.validate(record, schema)
            valid_count += 1
        except jsonschema.ValidationError as e:
            print(f"Invalid record: {e.message}")
    
    print(f"Schema validation: {valid_count}/{len(records)} valid")
    
    # 2. Content quality checks
    quality_issues = []
    
    for record in records:
        # Check for empty or too short questions
        if len(record.get("question", "")) < 20:
            quality_issues.append("Short question")
        
        # Check for missing answers
        if not record.get("answer"):
            quality_issues.append("Missing answer")
        
        # Check confidence scores
        confidence = record.get("__metadata", {}).get("confidence", 0)
        if confidence < 0.7:
            quality_issues.append(f"Low confidence: {confidence}")
    
    print(f"\nQuality issues found: {len(quality_issues)}")
    
    # 3. Deduplication effectiveness
    questions = [r.get("question", "") for r in records]
    unique_questions = set(questions)
    duplication_rate = 1 - (len(unique_questions) / len(questions))
    print(f"\nDuplication rate: {duplication_rate:.2%}")
    
    # 4. Tag coverage analysis
    company_tags = set()
    topic_tags = set()
    
    for record in records:
        metadata = record.get("__metadata", {})
        company_tags.update(metadata.get("tags", {}).get("company", []))
        topic_tags.update(metadata.get("tags", {}).get("topic", []))
    
    print(f"\nTag coverage:")
    print(f"Unique companies: {len(company_tags)}")
    print(f"Unique topics: {len(topic_tags)}")
    
    # 5. Cost analysis
    total_cost = sum(r.get("__metadata", {}).get("cost", 0) for r in records)
    avg_cost = total_cost / len(records) if records else 0
    print(f"\nCost analysis:")
    print(f"Total cost: ${total_cost:.4f}")
    print(f"Average cost per record: ${avg_cost:.4f}")

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        validate_extraction_quality(sys.argv[1])
    else:
        print("Usage: python validate_phase3.py <run_id>")
```

## Monitoring & Metrics

```sql
-- ClickHouse queries for Phase 3 metrics

-- Extraction performance by job
SELECT
    job_name,
    count() as total_extracted,
    avg(confidence) as avg_confidence,
    sum(cost) as total_cost,
    avg(extraction_duration_ms) as avg_duration_ms
FROM phase3_extractions
WHERE run_id = 'phase3-20250729-abc123'
GROUP BY job_name
ORDER BY total_extracted DESC;

-- Tag distribution
SELECT
    tag_group,
    tag_value,
    count() as frequency
FROM phase3_tags
WHERE run_id = 'phase3-20250729-abc123'
GROUP BY tag_group, tag_value
ORDER BY tag_group, frequency DESC;

-- LLM provider performance
SELECT
    llm_provider,
    llm_model,
    count() as requests,
    avg(response_time_ms) as avg_response_time,
    sum(tokens_used) as total_tokens,
    sum(cost) as total_cost
FROM phase3_llm_calls
WHERE run_id = 'phase3-20250729-abc123'
GROUP BY llm_provider, llm_model;

-- Deduplication effectiveness
SELECT
    job_name,
    count() as total_records,
    count(DISTINCT content_hash) as unique_records,
    (count() - count(DISTINCT content_hash)) as duplicates_removed
FROM phase3_extractions
WHERE run_id = 'phase3-20250729-abc123'
GROUP BY job_name;
```

## Troubleshooting

### Common Issues

1. **No Phase 2 bundles found**
   - Run Phase 2 first to generate input bundles
   - Check `runs/phase2-*/bundles/` directory

2. **LLM API errors**
   - Verify API keys are correct
   - Check rate limits and quotas
   - Monitor API status pages

3. **Low extraction quality**
   - Review and refine extraction prompts
   - Adjust temperature settings
   - Check job selectors and schemas

4. **High costs**
   - Use cheaper models (gpt-4o-mini, claude-3-haiku)
   - Increase chunk size to reduce API calls
   - Enable deduplication to avoid redundant processing

5. **Slow performance**
   - Increase concurrency setting
   - Use smaller chunk sizes
   - Disable pivot generation for large datasets

### Debug Commands

```bash
# Check Phase 3 logs
tail -f runs/phase3-*/phase3.log

# Inspect job configurations
cat jobs/*.yaml

# View tag group definitions
cat tag_groups/*.csv

# Check extraction metrics
cat runs/phase3-*/extraction_metrics.json | jq .

# Sample extracted records
head -5 runs/phase3-*/interview_questions.jsonl | jq .
```

## Success Criteria

- [✅] All enabled extraction jobs produce output
- [✅] LLM providers can be switched seamlessly
- [✅] Deduplication reduces redundant records
- [✅] Tags are applied at all three levels (URL, page, record)
- [✅] Output formats (JSONL, CSV) are generated correctly
- [✅] Pivot tables aggregate data by tag groups
- [✅] API endpoints return data in expected formats
- [✅] Frontend displays results and allows downloads
- [✅] Costs are tracked and reported accurately
- [✅] System handles large datasets efficiently