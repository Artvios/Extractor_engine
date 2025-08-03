#!/bin/bash

# Quick test script for Phase 3
# This script performs a minimal test to verify Phase 3 is working

set -e

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

API_URL="http://localhost:8100"

echo "=== Phase 3 Quick Test ==="
echo "This will run a minimal extraction to verify Phase 3 is working"
echo

# 1. Check backend
echo -n "Checking backend health... "
if curl -f -s $API_URL/health > /dev/null; then
    echo -e "${GREEN}✓${NC}"
else
    echo -e "${RED}✗${NC}"
    echo "Backend is not running. Start it with: cd backend && uvicorn app.main:app --reload --port 8100"
    exit 1
fi

# 2. Check Phase 2 output
echo -n "Checking for Phase 2 bundles... "
if ls runs/phase2-*/bundles/*.tar.gz 2>/dev/null | head -1 > /dev/null; then
    echo -e "${GREEN}✓${NC}"
else
    echo -e "${RED}✗${NC}"
    echo "No Phase 2 bundles found. Run Phase 2 first."
    exit 1
fi

# 3. Check jobs
echo -n "Checking extraction jobs... "
JOB_COUNT=$(curl -s $API_URL/api/jobs | jq '. | length')
if [ "$JOB_COUNT" -gt 0 ]; then
    echo -e "${GREEN}✓ ($JOB_COUNT jobs)${NC}"
else
    echo -e "${RED}✗${NC}"
    echo "No extraction jobs found. Add job YAML files to the jobs/ directory."
    exit 1
fi

# 4. Create minimal config
echo
echo "Creating minimal test configuration..."
cat > /tmp/phase3_quick_test.json << EOF
{
  "llm": {
    "provider": "openai",
    "api_key": "${OPENAI_API_KEY:-sk-test}",
    "model": "gpt-4o-mini",
    "temperature": 0.2
  },
  "chunking": {
    "chunk_size": 400,
    "chunk_overlap": 50
  },
  "concurrency": 5,
  "deduplication": {
    "enabled": true,
    "simhash_threshold": 3
  },
  "output": {
    "formats": ["jsonl"],
    "generate_pivots": false
  }
}
EOF

# 5. Start extraction
echo "Starting Phase 3 extraction..."
RESPONSE=$(curl -s -X POST $API_URL/api/runs/phase3 \
    -H "Content-Type: application/json" \
    -d @/tmp/phase3_quick_test.json)

RUN_ID=$(echo $RESPONSE | jq -r '.run_id')

if [ "$RUN_ID" = "null" ] || [ -z "$RUN_ID" ]; then
    echo -e "${RED}Failed to start extraction${NC}"
    echo $RESPONSE | jq .
    exit 1
fi

echo "Started extraction: $RUN_ID"

# 6. Monitor progress (max 60 seconds)
echo -n "Waiting for completion"
MAX_WAIT=60
ELAPSED=0

while [ $ELAPSED -lt $MAX_WAIT ]; do
    STATUS=$(curl -s $API_URL/api/runs/$RUN_ID/phase3/status | jq -r '.status // "running"')
    
    if [ "$STATUS" = "completed" ]; then
        echo -e " ${GREEN}✓${NC}"
        break
    elif [ "$STATUS" = "failed" ]; then
        echo -e " ${RED}✗${NC}"
        echo "Extraction failed!"
        curl -s $API_URL/api/runs/$RUN_ID/phase3/status | jq .
        exit 1
    fi
    
    echo -n "."
    sleep 2
    ELAPSED=$((ELAPSED + 2))
done

if [ $ELAPSED -ge $MAX_WAIT ]; then
    echo -e " ${YELLOW}⚠${NC}"
    echo "Extraction is still running after ${MAX_WAIT}s. Check status with:"
    echo "  curl $API_URL/api/runs/$RUN_ID/phase3/status | jq ."
    exit 0
fi

# 7. Show results
echo
echo "Extraction Results:"
echo "==================="
RESULTS=$(curl -s $API_URL/api/runs/$RUN_ID/phase3/results)

echo "Total extracted: $(echo $RESULTS | jq -r '.metrics.total_extracted // 0')"
echo "Total cost: \$$(echo $RESULTS | jq -r '.metrics.total_cost // 0')"
echo "Duration: $(echo $RESULTS | jq -r '.metrics.duration_seconds // 0')s"

# 8. Check output files
echo
echo "Output files:"
for file in runs/$RUN_ID/*.jsonl; do
    if [ -f "$file" ]; then
        COUNT=$(wc -l < "$file")
        echo "  - $(basename $file): $COUNT records"
    fi
done

# 9. Sample record
echo
echo "Sample extracted record:"
if [ -f "runs/$RUN_ID/interview_questions.jsonl" ]; then
    head -1 "runs/$RUN_ID/interview_questions.jsonl" | jq '.'
fi

echo
echo -e "${GREEN}Phase 3 quick test completed successfully!${NC}"
echo "Full results available at: runs/$RUN_ID/"