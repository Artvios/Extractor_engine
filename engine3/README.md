# Engine3 - Universal Question Extraction Platform

Engine3 is a 4-phase web crawling and content extraction platform designed for discovering, crawling, and extracting structured data from web content without requiring code changes or redeploys.

## Quick Start

### Prerequisites
- Docker Desktop installed and running
- At least 8GB of RAM available
- Ports 3100, 8100, 4200, 8080, 8123, 3001 available

### Setup Instructions

1. **Bootstrap the project**
   ```bash
   cd engine3
   python scripts/init_project.py
   ```

2. **Configure environment**
   ```bash
   cp .env.template .env
   ```
   
   Edit `.env` and add your API keys:
   - `OPENAI_API_KEY` - For LLM seed expansion
   - `GEMINI_API_KEY` - For extraction (optional)
   - `FIRECRAWL_API_KEY` - For web crawling (Phase 2)
   - Other keys as needed

3. **Start all services**
   ```bash
   docker compose up -d
   ```
   
   This will start:
   - Backend API (FastAPI) on http://localhost:8100
   - Frontend UI (Next.js) on http://localhost:3100
   - Prefect Orion on http://localhost:4200
   - SearxNG on http://localhost:8080
   - Grafana on http://localhost:3001
   - ClickHouse, NATS (internal services)

4. **Verify installation**
   - Open http://localhost:3100
   - Check that all service status chips show green
   - Click "Run Self Test" to verify the system works

## Architecture

### Phase 0: Foundation & Runtime
- Docker-based infrastructure
- Web UI with tabbed interface
- Service health monitoring
- Self-test capability

### Phase 1: Discover & Rank
- Seed phrase expansion using LLMs
- Multi-engine search via SearxNG
- URL ranking and scoring

### Phase 2: Crawl & Extract
- Firecrawl-based web crawling
- Pagination detection
- Content bundle generation

### Phase 3: Universal Extraction
- LLM-powered data extraction
- Custom schemas and tagging
- Multi-format output

## Service Endpoints

### Backend API (http://localhost:8100)
- `GET /health` - Service health status
- `GET /config/{phase}` - Get phase configuration
- `POST /config/{phase}` - Update phase configuration
- `POST /runs/{phase}` - Start a phase run
- `GET /runs/{run_id}/logs` - WebSocket log streaming
- `GET /artifacts/{phase}/{run_id}/{file}` - Download artifacts

### Monitoring
- Prefect UI: http://localhost:4200
- Grafana Dashboards: http://localhost:3001 (admin/admin)
- SearxNG Search: http://localhost:8080

## Development

### Project Structure
```
engine3/
├── backend/          # FastAPI backend
├── frontend/         # Next.js frontend
├── conf/            # Service configurations
├── data/            # Runtime data (gitignored)
├── seeds/           # Search seed phrases
├── prompts/         # LLM prompts
├── tag_groups/      # Tagging configurations
├── jobs/            # Extraction job definitions
└── scripts/         # Utility scripts
```

### Adding New Features
1. Backend changes go in `backend/app/`
2. Frontend changes go in `frontend/src/`
3. New Prefect flows go in `backend/app/flows/`
4. Configuration templates in respective phase sections

## Troubleshooting

### Services not starting
```bash
# Check logs
docker compose logs -f [service-name]

# Restart specific service
docker compose restart [service-name]
```

### Port conflicts
If you get port binding errors, the Scraperr app might be using ports 3000/8000. Engine3 uses:
- Frontend: 3100
- Backend: 8100

### Health check failures
1. Ensure all services are running: `docker compose ps`
2. Check individual service logs
3. Verify `.env` file has all required keys

## Phase Implementation Status

- ✅ Phase 0: Foundation & Runtime (Complete)
- ⏳ Phase 1: Discover & Rank (Pending)
- ⏳ Phase 2: Crawl & Extract (Pending)
- ⏳ Phase 3: Universal Extraction (Pending)

## License

This project is part of the quant-question-extractor system.