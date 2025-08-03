# Engine3 Setup Instructions

This guide will walk you through setting up Engine3 from scratch, preparing all services and APIs needed for testing Phase 1.

## Prerequisites

- Docker and Docker Compose installed
- Python 3.8+ installed
- Node.js 16+ and npm installed
- At least 4GB RAM available
- OpenAI API key (for LLM seed expansion in Phase 1)
- Firecrawl API key (for content fetching in Phase 2)

## Step 1: Initial Project Setup

1. **Navigate to the engine3 directory**:
```bash
cd /path/to/quant-question-extractor/engine3
```

2. **Run the initialization script**:
```bash
python3 scripts/init_project.py
```

This creates all necessary directories and placeholder files.

## Step 2: Configure API Keys and Services

1. **Create a `.env` file** in the engine3 directory:
```bash
touch .env
```

2. **Add your API keys** to `.env`:
```env
# OpenAI API Key (required for Phase 1)
OPENAI_API_KEY=sk-your-api-key-here

# Firecrawl API Key (required for Phase 2)
FIRECRAWL_API_KEY=fc-your-api-key-here

# Optional: If using a different LLM provider
LLM_API_URL=https://api.openai.com/v1/chat/completions
LLM_MODEL=gpt-3.5-turbo

# Service URLs (defaults are usually fine)
SEARXNG_URL=http://searxng:8080
PREFECT_API_URL=http://prefect:4200/api
CLICKHOUSE_URL=http://clickhouse:8123
```

## Step 3: Configure SearxNG Search Engines

1. **Edit SearxNG settings** in `services/searxng/settings.yml`:
```yaml
use_default_settings: true
server:
  secret_key: "your-secret-key-here"  # Generate a random string
  
engines:
  - name: google
    engine: google
    shortcut: go
    disabled: false
    
  - name: bing
    engine: bing
    shortcut: bi
    disabled: false
    
  - name: duckduckgo
    engine: duckduckgo
    shortcut: ddg
    disabled: false

outgoing:
  request_timeout: 10.0
  max_request_timeout: 30.0
```

## Step 4: Prepare Seed Data

1. **Create default seeds file**:
```bash
mkdir -p seeds
cat > seeds/default.txt << 'EOF'
quant interview questions
quantitative finance interview
hedge fund quant test
proprietary trading interview
jane street interview questions
citadel quant assessment
two sigma coding test
optiver trading test
量化交易面试题
算法交易面试
EOF
```

2. **Create company tag groups**:
```bash
mkdir -p tag_groups
cat > tag_groups/company.csv << 'EOF'
tag,synonyms,regex,scope
Jane Street,JS,"(Jane\s*Street|JS)",all
Citadel,"Citadel Securities","(Citadel(\s*Securities)?)",all
Two Sigma,2S,"(Two\s*Sigma|2S)",all
Optiver,,"Optiver",all
IMC Trading,IMC,"IMC(\s*Trading)?",all
Jump Trading,Jump,"Jump(\s*Trading)?",all
DRW,,"DRW",all
Susquehanna,SIG,"(Susquehanna|SIG)",all
Tower Research,Tower,"Tower(\s*Research)?",all
Hudson River Trading,HRT,"(Hudson\s*River|HRT)",all
EOF
```

## Step 5: Start All Services

1. **Start Docker services**:
```bash
docker-compose up -d
```

2. **Wait for services to be healthy** (about 30 seconds):
```bash
# Check service status
docker-compose ps

# You should see all services as "Up" or "healthy"
```

3. **Verify services are running**:
```bash
# Check backend health
curl http://localhost:8100/health

# Should return something like:
# {"status":"healthy","services":{"prefect":true,"clickhouse":true,"nats":true,"searxng":true},...}
```

## Step 6: Initialize Database Tables

1. **Create ClickHouse tables**:
```bash
docker exec -it engine3-clickhouse-1 clickhouse-client --query "
CREATE DATABASE IF NOT EXISTS engine3;

CREATE TABLE IF NOT EXISTS engine3.metrics (
    timestamp DateTime64(3),
    run_id String,
    name String,
    dimension String,
    value Float64,
    tags Map(String, String)
) ENGINE = MergeTree()
ORDER BY (run_id, name, timestamp);

CREATE TABLE IF NOT EXISTS engine3.logs (
    timestamp DateTime64(3),
    run_id String,
    level String,
    message String,
    metadata Map(String, String)
) ENGINE = MergeTree()
ORDER BY (run_id, timestamp);
"
```

## Step 7: Install Backend Dependencies

1. **Create Python virtual environment**:
```bash
cd backend
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

2. **Install dependencies**:
```bash
pip install -r requirements.txt
```

## Step 8: Install Frontend Dependencies

1. **Navigate to frontend directory**:
```bash
cd ../frontend
```

2. **Install Node dependencies**:
```bash
npm install
```

## Step 9: Test Phase 0 (Self-Test)

1. **Access the frontend**:
   - Open http://localhost:3100 in your browser
   - You should see the Engine3 interface

2. **Run Phase 0 self-test**:
   - Click on "0 Setup" tab
   - Check that all services show green status
   - Click "Run Self Test"
   - Watch the logs - should complete successfully

## Step 10: Prepare for Phase 1 Testing

1. **Verify OpenAI API key**:
```bash
# Test API key directly
curl https://api.openai.com/v1/models \
  -H "Authorization: Bearer $OPENAI_API_KEY" \
  | jq '.data[0].id'

# Should return a model name like "gpt-3.5-turbo"
```

2. **Test SearxNG search**:
```bash
# Test search functionality
curl "http://localhost:8080/search?q=test&format=json" | jq '.results | length'

# Should return a number > 0
```

3. **Create test configuration**:
```bash
cat > test_phase1_config.json << 'EOF'
{
  "seeds_file": "seeds/default.txt",
  "llm_config": {
    "api_key": "YOUR_OPENAI_API_KEY_HERE",
    "model": "gpt-3.5-turbo",
    "max_concurrency": 5,
    "temperature": 0.7,
    "max_queries_per_seed": 10
  },
  "search_config": {
    "max_concurrent": 10,
    "results_per_query": 30,
    "engines": ["google", "bing", "duckduckgo"],
    "retry_attempts": 3
  },
  "ranking_config": {
    "min_score": 0.3,
    "max_results": 100,
    "weights": {
      "keyword_match": 0.3,
      "company_tag": 0.25,
      "domain_authority": 0.2,
      "position_boost": 0.15,
      "url_pattern": 0.1
    }
  }
}
EOF
```

## Step 11: Run Phase 1 Test

### Option A: Using the Web Interface

1. Navigate to http://localhost:3100
2. Click on "1 Discover" tab
3. Enter your OpenAI API key
4. Paste seed phrases (or use defaults)
5. Click "Start Discovery"
6. Monitor logs and wait for completion

### Option B: Using the API

```bash
# Replace YOUR_API_KEY with actual OpenAI key
curl -X POST http://localhost:8100/api/runs/phase1 \
  -H "Content-Type: application/json" \
  -d '{
    "seeds_file": "seeds/default.txt",
    "llm_config": {
      "api_key": "YOUR_API_KEY",
      "model": "gpt-3.5-turbo",
      "max_concurrency": 5
    }
  }'

# Response will include run_id
# {"run_id":"phase1-20240108-120000-abc123",...}
```

## Step 12: Monitor Progress

1. **Check run status**:
```bash
RUN_ID="phase1-20240108-120000-abc123"  # Use actual run_id
curl http://localhost:8100/api/runs/$RUN_ID/phase1/status | jq
```

2. **View logs in Grafana**:
   - Open http://localhost:3200
   - Default login: admin/admin
   - Navigate to Engine3 dashboard

3. **Check output files**:
```bash
ls -la runs/$RUN_ID/
# Should see:
# - phase1_config.yaml
# - input_seeds.txt
# - expanded_queries.json
# - search_results.json
# - ranked_urls.json
# - phase1_urls.txt
```

## Troubleshooting

### Common Issues and Solutions

1. **"Connection refused" errors**:
   ```bash
   # Check if services are running
   docker-compose ps
   
   # Restart services if needed
   docker-compose restart
   ```

2. **"401 Unauthorized" from OpenAI**:
   ```bash
   # Verify API key is set correctly
   echo $OPENAI_API_KEY
   
   # Test API key
   curl https://api.openai.com/v1/models \
     -H "Authorization: Bearer $OPENAI_API_KEY"
   ```

3. **SearxNG returns no results**:
   ```bash
   # Check SearxNG logs
   docker-compose logs searxng
   
   # Test with simple query
   docker exec -it engine3-searxng-1 \
     curl "http://localhost:8080/search?q=hello&format=json"
   ```

4. **Frontend can't connect to backend**:
   ```bash
   # Check CORS settings in backend
   # Verify ports are correct (3100 for frontend, 8100 for backend)
   # Check firewall settings
   ```

5. **ClickHouse connection errors**:
   ```bash
   # Check ClickHouse is running
   docker exec -it engine3-clickhouse-1 clickhouse-client --query "SELECT 1"
   ```

## Quick Health Check Script

Create `check_health.sh`:
```bash
#!/bin/bash

echo "=== Engine3 Health Check ==="

# Check Docker services
echo -n "Docker services: "
if [ $(docker-compose ps | grep -c "Up") -eq 7 ]; then
    echo "✓ All running"
else
    echo "✗ Some services down"
    docker-compose ps
fi

# Check backend API
echo -n "Backend API: "
if curl -s http://localhost:8100/health | grep -q "healthy"; then
    echo "✓ Healthy"
else
    echo "✗ Unhealthy"
fi

# Check frontend
echo -n "Frontend: "
if curl -s http://localhost:3100 | grep -q "Engine3"; then
    echo "✓ Accessible"
else
    echo "✗ Not accessible"
fi

# Check SearxNG
echo -n "SearxNG: "
if curl -s http://localhost:8080 | grep -q "SearxNG"; then
    echo "✓ Running"
else
    echo "✗ Not running"
fi

# Check API key
echo -n "OpenAI API: "
if [ -n "$OPENAI_API_KEY" ]; then
    echo "✓ Key configured"
else
    echo "✗ No API key set"
fi

echo "=== Check Complete ==="
```

## Step 13: Prepare for Phase 2 Testing

1. **Get Firecrawl API Key**:
   - Sign up at https://firecrawl.dev
   - Get your API key from the dashboard
   - Add to your .env file

2. **Test Firecrawl API**:
```bash
# Test API key directly
curl -X POST https://api.firecrawl.dev/v0/scrape \
  -H "Authorization: Bearer $FIRECRAWL_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com"}' | jq '.success'

# Should return true
```

3. **Configure Domain Policies** (optional):
```bash
# Add custom policy for specific domains
curl -X POST http://localhost:8100/api/domain-policies \
  -H "Content-Type: application/json" \
  -d '{
    "pattern": "*.github.com",
    "fetcher": "firecrawl",
    "strategy_params": {"strategy": "crawl", "depth": 2},
    "priority": 1
  }'
```

## Step 14: Run Phase 2 Test

### Option A: Using the Web Interface

1. Navigate to http://localhost:3100
2. Click on "2 Crawl" tab
3. Choose input mode (Auto or Manual)
4. Enter your Firecrawl API key
5. Configure crawl settings
6. Click "Start Crawl"
7. Monitor progress and download results

### Option B: Using the API

```bash
# Run Phase 2 using Phase 1 output
curl -X POST http://localhost:8100/api/runs/phase2 \
  -H "Content-Type: application/json" \
  -d '{
    "crawler_config": {
      "firecrawl": {
        "api_key": "YOUR_FIRECRAWL_KEY"
      },
      "pagination": {
        "enabled": true
      }
    }
  }'
```

## Next Steps

Once everything is set up and Phase 2 is working:

1. Run the comprehensive test suites:
   - `phase1_tests.md` for URL discovery
   - `phase2_tests.md` for content crawling
2. Monitor metrics in Grafana
3. Review crawled content in `runs/*/bundles/`
4. Download archives for offline analysis
5. Prepare for Phase 3 implementation (content extraction)

## Support

If you encounter issues:

1. Check service logs: `docker-compose logs [service-name]`
2. Review run logs in `runs/*/logs/`
3. Check ClickHouse metrics for error patterns
4. Ensure all API keys and URLs are correctly configured