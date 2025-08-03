# Phase 0 - Comprehensive Test Plan

## Overview
This document contains comprehensive tests for Phase 0 (Foundation & Runtime) of the Engine3 extraction platform. Tests are organized by component and include both automated and manual verification steps.

## Prerequisites
- Docker and Docker Compose installed
- Python 3.8+ available
- At least 8GB RAM free
- Required ports available: 3100, 8100, 4200, 8080, 8123, 3001, 4222, 9000

## Test Categories

### 1. Bootstrap & Setup Tests

#### Test 1.1: Bootstrap Script Execution
**Purpose**: Verify the bootstrap script creates all required files and directories

```bash
# Clean start
rm -rf engine3_test
mkdir engine3_test
cd engine3_test
cp ../engine3/scripts/init_project.py scripts/
python3 scripts/init_project.py
```

**Expected Results**:
- [ ] All directories created (backend, frontend, conf, data, etc.)
- [ ] All placeholder files created
- [ ] No Python errors during execution
- [ ] docker-compose.yml generated correctly
- [ ] .env.template contains all required keys

**Verification**:
```bash
# Check directory structure
find . -type d | wc -l  # Should be >= 25 directories

# Check key files exist
test -f docker-compose.yml && echo "✓ docker-compose.yml exists"
test -f .env.template && echo "✓ .env.template exists"
test -f backend/Dockerfile && echo "✓ backend/Dockerfile exists"
test -f frontend/package.json && echo "✓ frontend/package.json exists"
```

#### Test 1.2: Environment Configuration
**Purpose**: Verify environment template has all required variables

```bash
cp .env.template .env
grep -E "OPENAI_API_KEY|FIRECRAWL_API_KEY|BACKEND_PORT|FRONTEND_PORT" .env
```

**Expected Results**:
- [ ] All API key placeholders present
- [ ] Service URLs configured correctly
- [ ] Custom ports (8100, 3100) specified

### 2. Docker Infrastructure Tests

#### Test 2.1: Docker Compose Validation
**Purpose**: Verify docker-compose.yml is valid and all services defined

```bash
docker compose config --quiet && echo "✓ Docker Compose config is valid"
docker compose config --services | wc -l  # Should output 7
```

**Expected Services**:
- [ ] backend
- [ ] frontend
- [ ] prefect
- [ ] nats
- [ ] clickhouse
- [ ] searxng
- [ ] grafana

#### Test 2.2: Service Startup
**Purpose**: Verify all services start without errors

```bash
# Start services
docker compose up -d

# Wait for services to initialize
sleep 30

# Check all services are running
docker compose ps --format "table {{.Service}}\t{{.Status}}"
```

**Expected Results**:
- [ ] All 7 services show "Up" status
- [ ] No services in "Restarting" state
- [ ] No error messages in startup

#### Test 2.3: Service Health Checks
**Purpose**: Verify Docker health checks work

```bash
# Check health status of backend
docker inspect engine3-backend --format='{{.State.Health.Status}}'  # Should be "healthy"

# Check service logs for errors
docker compose logs backend | grep -i error | wc -l  # Should be 0
docker compose logs frontend | grep -i error | wc -l  # Should be 0
```

### 3. Backend API Tests

#### Test 3.1: Health Endpoint
**Purpose**: Verify health endpoint returns correct service statuses

```bash
# Test health endpoint
curl -s http://localhost:8100/health | jq
```

**Expected Response Structure**:
```json
{
  "status": "healthy",
  "services": {
    "prefect": true,
    "clickhouse": true,
    "nats": true,
    "searxng": true
  },
  "timestamp": "2024-01-01T00:00:00Z",
  "version": "0.1.0"
}
```

**Validation**:
```bash
# Check overall status
curl -s http://localhost:8100/health | jq -r '.status' | grep -q "healthy" && echo "✓ System healthy"

# Check individual services
curl -s http://localhost:8100/health | jq -r '.services.prefect' | grep -q "true" && echo "✓ Prefect healthy"
curl -s http://localhost:8100/health | jq -r '.services.clickhouse' | grep -q "true" && echo "✓ ClickHouse healthy"
```

#### Test 3.2: Configuration Endpoints
**Purpose**: Test configuration get/set functionality

```bash
# Get default config for phase 0
curl -s http://localhost:8100/config/0 | jq

# Update config
curl -X POST http://localhost:8100/config/0 \
  -H "Content-Type: application/json" \
  -d '{"self_test": {"enabled": true, "interval_minutes": 30}}'

# Verify update
curl -s http://localhost:8100/config/0 | jq '.self_test.interval_minutes'  # Should be 30
```

#### Test 3.3: Run Management
**Purpose**: Test starting and monitoring runs

```bash
# Start a self-test run
RUN_RESPONSE=$(curl -s -X POST http://localhost:8100/runs/0)
RUN_ID=$(echo $RUN_RESPONSE | jq -r '.run_id')
echo "Started run: $RUN_ID"

# Check run status
sleep 5
curl -s http://localhost:8100/runs/$RUN_ID/status | jq
```

**Expected Status Response**:
```json
{
  "run_id": "phase0-20240101-120000-abcd1234",
  "status": "completed",
  "phase": "0"
}
```

#### Test 3.4: WebSocket Log Streaming
**Purpose**: Test real-time log streaming

```python
# Save as test_websocket.py
import asyncio
import websockets
import json

async def test_logs():
    # Start a new run
    import requests
    response = requests.post("http://localhost:8100/runs/0")
    run_id = response.json()["run_id"]
    
    # Connect to WebSocket
    uri = f"ws://localhost:8100/runs/{run_id}/logs"
    async with websockets.connect(uri) as websocket:
        # Receive logs
        for _ in range(5):  # Get first 5 messages
            message = await websocket.recv()
            log = json.loads(message)
            print(f"{log['level']}: {log['message']}")
            
            # Check for completion
            if log['message'] == 'DONE':
                print("✓ Self-test completed")
                break

asyncio.run(test_logs())
```

#### Test 3.5: Artifact Management
**Purpose**: Test artifact listing and download

```bash
# Get latest run ID
RUN_ID=$(ls -t data/phase0 | grep phase0- | head -1)

# List artifacts
curl -s http://localhost:8100/artifacts/0/$RUN_ID | jq

# Download specific artifact
curl -s http://localhost:8100/artifacts/0/$RUN_ID/hello.txt

# Download all as ZIP
curl -s http://localhost:8100/artifacts/0/$RUN_ID/download-all -o artifacts.zip
unzip -l artifacts.zip
```

### 4. Frontend UI Tests

#### Test 4.1: UI Accessibility
**Purpose**: Verify frontend is accessible and loads correctly

```bash
# Check frontend is responding
curl -s -o /dev/null -w "%{http_code}" http://localhost:3100  # Should be 200

# Check static assets load
curl -s http://localhost:3100/_next/static/chunks/main.js -o /dev/null -w "%{http_code}"  # Should be 200
```

#### Test 4.2: Service Status Display
**Manual Test Steps**:
1. Open http://localhost:3100
2. Verify 4 tabs are visible: "0 Setup", "1 Discover", "2 Crawl", "3 Extract"
3. Check Tab 0 is active by default
4. Verify service status chips show:
   - [ ] Prefect (green)
   - [ ] ClickHouse (green)
   - [ ] NATS (green)
   - [ ] SearxNG (green)
5. Click "Refresh" link and verify statuses update

#### Test 4.3: Self-Test Execution via UI
**Manual Test Steps**:
1. In Tab 0, locate "Self Test" section
2. Click "Run Self Test" button
3. Verify:
   - [ ] Button becomes disabled and shows "Running..."
   - [ ] Live Logs section starts showing messages
   - [ ] Three specific logs appear: START, WORKING, DONE
   - [ ] Button re-enables after completion
4. Check timestamp format is readable

#### Test 4.4: Tab Navigation
**Manual Test Steps**:
1. Click on each tab (1, 2, 3)
2. Verify each shows appropriate placeholder content
3. Verify tab highlighting changes correctly
4. Return to Tab 0 and verify content persists

### 5. Service Integration Tests

#### Test 5.1: Prefect Flow Execution
**Purpose**: Verify Prefect can execute flows

```bash
# Check Prefect API is accessible
curl -s http://localhost:4200/api/health | jq

# Verify self-test flow is registered (via backend)
curl -s -X POST http://localhost:8100/runs/0
```

#### Test 5.2: ClickHouse Metrics Storage
**Purpose**: Verify metrics are stored correctly

```bash
# Connect to ClickHouse and check tables
docker exec -it engine3-clickhouse clickhouse-client --query "SHOW TABLES FROM metrics"

# Verify self_tests table has data
docker exec -it engine3-clickhouse clickhouse-client --query "SELECT count(*) FROM metrics.self_tests"

# Check latest test record
docker exec -it engine3-clickhouse clickhouse-client --query "SELECT * FROM metrics.self_tests ORDER BY timestamp DESC LIMIT 1 FORMAT Pretty"
```

#### Test 5.3: NATS Log Streaming
**Purpose**: Verify NATS is operational

```bash
# Check NATS health
curl -s http://localhost:8222/healthz  # Should return {"status":"ok"}

# Check JetStream is enabled
curl -s http://localhost:8222/jsz | jq '.streams[].name' | grep -q "engine3-logs" && echo "✓ Log stream exists"
```

#### Test 5.4: SearxNG Accessibility
**Purpose**: Verify search engine is operational

```bash
# Check SearxNG UI
curl -s -o /dev/null -w "%{http_code}" http://localhost:8080  # Should be 200

# Test search API
curl -s "http://localhost:8080/search?q=test&format=json" | jq '.results | length'  # Should be > 0
```

#### Test 5.5: Grafana Dashboard
**Purpose**: Verify monitoring is set up

```bash
# Check Grafana is running
curl -s -o /dev/null -w "%{http_code}" http://localhost:3001  # Should be 200

# Login works (admin/admin)
curl -s -X POST http://localhost:3001/login \
  -H "Content-Type: application/json" \
  -d '{"user":"admin","password":"admin"}' \
  -c grafana-cookies.txt

# Dashboard exists
curl -s http://localhost:3001/api/dashboards/uid/phase0-self-tests \
  -b grafana-cookies.txt | jq '.dashboard.title'  # Should be "Phase0 Self-Tests"
```

### 6. Data Persistence Tests

#### Test 6.1: Run Data Persistence
**Purpose**: Verify run data is saved correctly

```bash
# Run a test
RUN_ID=$(curl -s -X POST http://localhost:8100/runs/0 | jq -r '.run_id')
sleep 5

# Check files were created
test -f data/phase0/$RUN_ID/hello.txt && echo "✓ hello.txt created"
test -f data/phase0/$RUN_ID/completed.json && echo "✓ completed.json created"

# Verify content
cat data/phase0/$RUN_ID/hello.txt  # Should contain "it works"
```

#### Test 6.2: Service Restart Persistence
**Purpose**: Verify data persists across restarts

```bash
# Get run count before restart
BEFORE=$(docker exec -it engine3-clickhouse clickhouse-client --query "SELECT count(*) FROM metrics.self_tests" 2>/dev/null | tr -d '\r\n')

# Restart services
docker compose restart

# Wait for services
sleep 30

# Check count after restart
AFTER=$(docker exec -it engine3-clickhouse clickhouse-client --query "SELECT count(*) FROM metrics.self_tests" 2>/dev/null | tr -d '\r\n')

[ "$BEFORE" = "$AFTER" ] && echo "✓ Data persisted across restart"
```

### 7. Error Handling Tests

#### Test 7.1: Invalid Phase Number
**Purpose**: Test API error handling

```bash
# Try invalid phase
curl -s -X POST http://localhost:8100/runs/5 | jq '.detail'  # Should show error

# Try invalid config
curl -s -X POST http://localhost:8100/config/0 \
  -H "Content-Type: application/json" \
  -d 'invalid json'  # Should return 422
```

#### Test 7.2: Service Failure Recovery
**Purpose**: Test system behavior when a service is down

```bash
# Stop ClickHouse
docker compose stop clickhouse

# Check health endpoint
curl -s http://localhost:8100/health | jq '.services.clickhouse'  # Should be false
curl -s http://localhost:8100/health | jq '.status'  # Should be "unhealthy"

# Restart ClickHouse
docker compose start clickhouse
sleep 10

# Verify recovery
curl -s http://localhost:8100/health | jq '.services.clickhouse'  # Should be true again
```

### 8. Performance Tests

#### Test 8.1: Concurrent Run Handling
**Purpose**: Test system under concurrent load

```bash
# Start 5 concurrent runs
for i in {1..5}; do
  curl -s -X POST http://localhost:8100/runs/0 &
done
wait

# Check all completed
sleep 10
ls -1 data/phase0 | grep phase0- | wc -l  # Should show at least 5 runs
```

#### Test 8.2: Response Time Validation
**Purpose**: Ensure API responses are fast

```bash
# Test health endpoint response time
time curl -s http://localhost:8100/health > /dev/null  # Should be < 100ms

# Test with timing details
curl -w "@-" -o /dev/null -s http://localhost:8100/health <<'EOF'
    time_namelookup:  %{time_namelookup}\n
       time_connect:  %{time_connect}\n
    time_appconnect:  %{time_appconnect}\n
   time_pretransfer:  %{time_pretransfer}\n
      time_redirect:  %{time_redirect}\n
 time_starttransfer:  %{time_starttransfer}\n
                    ----------\n
         time_total:  %{time_total}\n
EOF
```

### 9. Security Tests

#### Test 9.1: CORS Configuration
**Purpose**: Verify CORS is properly configured

```bash
# Test CORS headers
curl -s -I -X OPTIONS http://localhost:8100/health \
  -H "Origin: http://localhost:3100" \
  -H "Access-Control-Request-Method: GET" | grep -i "access-control"
```

#### Test 9.2: Path Traversal Protection
**Purpose**: Verify artifact endpoint protects against path traversal

```bash
# Try to access files outside run directory
curl -s http://localhost:8100/artifacts/0/phase0-test/../../.env  # Should return 403 or 404
```

### 10. Cleanup Tests

#### Test 10.1: Graceful Shutdown
**Purpose**: Verify services shut down cleanly

```bash
# Stop services
docker compose down

# Check no containers running
docker ps | grep engine3 | wc -l  # Should be 0

# Check data preserved
ls -la data/phase0/  # Should still contain run directories
```

## Test Summary Checklist

### Automated Test Script
Save as `run_phase0_tests.sh`:

```bash
#!/bin/bash

echo "🧪 Running Phase 0 Automated Tests"
echo "=================================="

# Color codes
GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m'

# Test counter
PASSED=0
FAILED=0

# Test function
test_case() {
    if eval "$2"; then
        echo -e "${GREEN}✓${NC} $1"
        ((PASSED++))
    else
        echo -e "${RED}✗${NC} $1"
        ((FAILED++))
    fi
}

# Run tests
test_case "Docker Compose valid" "docker compose config --quiet"
test_case "Backend health check" "curl -s http://localhost:8100/health | jq -e '.status == \"healthy\"' > /dev/null"
test_case "Frontend accessible" "curl -s -o /dev/null -w '%{http_code}' http://localhost:3100 | grep -q 200"
test_case "Prefect running" "curl -s http://localhost:4200/api/health | jq -e '.status' > /dev/null"
test_case "ClickHouse running" "docker exec engine3-clickhouse clickhouse-client --query 'SELECT 1' > /dev/null 2>&1"
test_case "NATS healthy" "curl -s http://localhost:8222/healthz | jq -e '.status == \"ok\"' > /dev/null"
test_case "SearxNG accessible" "curl -s -o /dev/null -w '%{http_code}' http://localhost:8080 | grep -q 200"
test_case "Self-test runs" "curl -s -X POST http://localhost:8100/runs/0 | jq -e '.run_id' > /dev/null"

echo "=================================="
echo "Tests Passed: $PASSED"
echo "Tests Failed: $FAILED"

if [ $FAILED -eq 0 ]; then
    echo -e "${GREEN}All tests passed!${NC}"
    exit 0
else
    echo -e "${RED}Some tests failed!${NC}"
    exit 1
fi
```

### Manual Test Checklist

- [ ] Bootstrap script creates all files
- [ ] Docker services start without errors
- [ ] Health endpoint shows all services healthy
- [ ] Frontend loads with correct styling
- [ ] Service status chips display correctly
- [ ] Self-test button works and shows logs
- [ ] WebSocket streaming displays real-time logs
- [ ] Artifacts can be downloaded
- [ ] Grafana dashboard accessible
- [ ] Data persists across restarts
- [ ] Error handling works correctly
- [ ] Performance is acceptable
- [ ] Security measures in place

## Troubleshooting Guide

### Common Issues and Solutions

1. **Port Already in Use**
   ```bash
   # Find process using port
   lsof -i :8100
   # Change port in .env and docker-compose.yml
   ```

2. **Service Won't Start**
   ```bash
   # Check specific service logs
   docker compose logs [service-name] --tail=50
   ```

3. **Health Check Failing**
   ```bash
   # Check individual service
   docker compose ps [service-name]
   docker compose restart [service-name]
   ```

4. **Frontend Build Error**
   ```bash
   # Rebuild frontend
   docker compose build frontend --no-cache
   ```

5. **ClickHouse Connection Error**
   ```bash
   # Check ClickHouse is listening
   docker exec engine3-clickhouse netstat -tlnp | grep 8123
   ```

## Success Criteria

Phase 0 is considered successfully tested when:
- All automated tests pass
- All manual UI tests complete successfully
- No critical errors in any service logs
- Data persistence is verified
- Performance meets expectations (health check < 100ms)
- Security measures are validated

## Next Steps

Once all tests pass:
1. Document any issues found and their resolutions
2. Create baseline performance metrics
3. Prepare for Phase 1 implementation
4. Set up monitoring alerts based on test findings