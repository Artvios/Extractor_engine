# Engine3 - Quant Question Extractor

A sophisticated three-phase extraction system for discovering, crawling, and extracting structured data from quantitative finance interview questions and technical content.

## Overview

Engine3 is a production-ready extraction pipeline that transforms unstructured web content into structured datasets through three distinct phases:

### Phase 1: Discover & Rank
- Intelligent seed expansion using LLMs
- Multi-engine search (Google, Bing, Brave, Searx)
- Domain ranking and prioritization
- Company detection and tagging

### Phase 2: Crawl & Extract  
- Parallel crawling with Firecrawl integration
- Smart pagination detection
- Domain-specific routing policies
- Bundle creation and archiving

### Phase 3: Universal Extract
- Analyst-defined extraction without code changes
- Multi-provider LLM support (OpenAI, Anthropic, Google)
- SimHash-based deduplication
- Three-level tagging system (URL, page, record)

## Architecture

```
engine3/
├── backend/           # FastAPI backend services
│   ├── app/
│   │   ├── models/   # Pydantic models for all phases
│   │   ├── services/ # Core business logic
│   │   ├── flows/    # Prefect workflow orchestration
│   │   └── api/      # REST API endpoints
├── frontend/         # React TypeScript UI
│   └── src/
│       └── components/
├── jobs/            # Extraction job definitions (YAML)
├── prompts/         # LLM prompt templates
├── tag_groups/      # Tag definitions (CSV)
├── tests/           # Comprehensive test suite
└── runs/           # Output directory for results
```

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+
- API keys for:
  - OpenAI (GPT-4o-mini)
  - Anthropic (Claude 3 Haiku) - optional
  - Google (Gemini 1.5 Flash) - optional
  - Search engines (Google, Bing, Brave)
  - Firecrawl

### Installation

1. Clone the repository:
```bash
git clone https://github.com/Artvios/Extractor_engine.git
cd Extractor_engine/engine3
```

2. Install backend dependencies:
```bash
cd backend
pip install -r requirements.txt
```

3. Install frontend dependencies:
```bash
cd ../frontend
npm install
```

4. Set up environment variables:
```bash
cp .env.example .env
# Edit .env with your API keys
```

### Running the System

1. Start the backend:
```bash
cd backend
uvicorn app.main:app --reload --port 8100
```

2. Start the frontend:
```bash
cd frontend
npm start
```

3. Access the UI at http://localhost:3100

## Usage

### Phase 1: Discover & Rank

```python
# Configuration
{
  "seeds": ["quantitative trading interview questions"],
  "llm": {
    "provider": "openai",
    "model": "gpt-4o-mini",
    "temperature": 0.7
  },
  "search": {
    "engines": ["google", "bing", "brave"],
    "max_results_per_engine": 30
  },
  "max_urls": 500
}
```

### Phase 2: Crawl & Extract

```python
# Configuration
{
  "concurrency": 50,
  "timeout": 30000,
  "use_firecrawl": true,
  "retry_failed": true,
  "archive": {
    "enabled": true,
    "format": "tar.gz"
  }
}
```

### Phase 3: Universal Extract

```python
# Configuration
{
  "llm": {
    "provider": "openai",
    "model": "gpt-4o-mini",
    "temperature": 0.2
  },
  "chunking": {
    "chunk_size": 600,
    "chunk_overlap": 100
  },
  "deduplication": {
    "enabled": true,
    "simhash_threshold": 3
  }
}
```

## Testing

Run the comprehensive test suite:

```bash
# Quick test
./tests/quick_test_phase3.sh

# Full test suite
python -m pytest tests/

# Integration tests
python tests/test_phase3_integration.py

# Performance benchmark
python tests/benchmark_phase3.py
```

## API Documentation

Interactive API documentation available at:
- http://localhost:8100/docs (Swagger UI)
- http://localhost:8100/redoc (ReDoc)

## License

MIT License

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.