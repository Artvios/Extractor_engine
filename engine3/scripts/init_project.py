#!/usr/bin/env python3
"""
Engine3 Bootstrap Script - Phase 0
Creates folder structure and placeholder files for the extraction platform
"""

from pathlib import Path
import json
import datetime
import secrets
import os

def create_folder_structure():
    """Create all required directories"""
    folders = [
        "backend/app",
        "backend/app/api",
        "backend/app/core",
        "backend/app/flows",
        "frontend/src",
        "frontend/src/components",
        "frontend/src/pages",
        "frontend/public",
        "seeds",
        "prompts/phase1",
        "prompts/phase3",
        "tag_groups",
        "jobs",
        "conf/searxng",
        "conf/grafana",
        "data/phase0",
        "data/phase1",
        "data/phase2",
        "data/phase3",
        "data/clickhouse",
        "data/nats",
        "data/redis",
        "scripts",
        "dashboards"
    ]
    
    for folder in folders:
        Path(folder).mkdir(parents=True, exist_ok=True)
        print(f"✓ Created {folder}")

def create_placeholder_files():
    """Create initial placeholder files"""
    
    # Seeds file
    Path("seeds/default.txt").write_text(
        "quant interview question\n"
        "quantitative finance interview\n"
        "量化面试题\n"
    )
    
    # Prompt template
    Path("prompts/phase1/seed_expansion.txt").write_text(
        "You are a multilingual search assistant.\n"
        "For the user seed below, generate up to 10 diverse search queries\n"
        "covering English and Chinese. Output one query per line.\n\n"
        "SEED: {{seed}}\n"
    )
    
    # Tag groups CSV
    Path("tag_groups/company.csv").write_text(
        "tag,synonyms,regex,scope\n"
        "Jane Street,JS,\"(Jane\\s*Street|JS)\",url\n"
        "Citadel,\"Citadel Securities\",\"Citadel\",url\n"
        "Two Sigma,2S,\"(Two\\s*Sigma|2S)\",url\n"
    )
    
    # Jobs gitkeep
    Path("jobs/.gitkeep").touch()
    
    # Initial health JSON
    health_data = {
        "created": datetime.datetime.utcnow().isoformat() + "Z",
        "status": "bootstrap-complete",
        "version": "0.1.0"
    }
    Path("data/phase0/health.json").write_text(json.dumps(health_data, indent=2))
    
    print("✓ Created placeholder files")

def create_docker_compose():
    """Create docker-compose.yml"""
    docker_compose = """version: "3.9"

services:
  # Backend API
  backend:
    build: ./backend
    container_name: engine3-backend
    env_file: .env
    ports:
      - "8100:8000"
    volumes:
      - ./data:/app/data
      - ./seeds:/app/seeds
      - ./prompts:/app/prompts
      - ./tag_groups:/app/tag_groups
      - ./jobs:/app/jobs
    depends_on:
      - nats
      - clickhouse
      - prefect
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/health"]
      interval: 30s
      timeout: 10s
      retries: 3
    networks:
      - engine3-network

  # Frontend UI
  frontend:
    build: ./frontend
    container_name: engine3-frontend
    env_file: .env
    ports:
      - "3100:3000"
    depends_on:
      - backend
    networks:
      - engine3-network

  # Workflow Orchestration
  prefect:
    image: prefecthq/prefect:2.17-python3.11
    container_name: engine3-prefect
    env_file: .env
    command: ["prefect", "orion", "start", "--host", "0.0.0.0"]
    ports:
      - "4200:4200"
    volumes:
      - ./data/prefect:/root/.prefect
    environment:
      - PREFECT_ORION_DATABASE_CONNECTION_URL=sqlite:////root/.prefect/orion.db
      - PREFECT_ORION_API_HOST=0.0.0.0
    networks:
      - engine3-network

  # Log Streaming
  nats:
    image: nats:2-alpine
    container_name: engine3-nats
    command: "-js -m 8222"
    ports:
      - "4222:4222"
      - "8222:8222"
    volumes:
      - ./data/nats:/data
    networks:
      - engine3-network

  # Metrics Database
  clickhouse:
    image: clickhouse/clickhouse-server:23
    container_name: engine3-clickhouse
    ulimits:
      nofile:
        soft: 262144
        hard: 262144
    ports:
      - "8123:8123"
      - "9000:9000"
    volumes:
      - ./data/clickhouse:/var/lib/clickhouse
    environment:
      - CLICKHOUSE_DB=metrics
      - CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT=1
    networks:
      - engine3-network

  # Meta-Search Gateway
  searxng:
    image: searxng/searxng:latest
    container_name: engine3-searxng
    volumes:
      - ./conf/searxng:/etc/searxng
    ports:
      - "8080:8080"
    environment:
      - SEARXNG_SECRET=${SEARXNG_SECRET:-ultrasecretkey}
      - SEARXNG_BASE_URL=http://localhost:8080
    networks:
      - engine3-network

  # Monitoring Dashboard
  grafana:
    image: grafana/grafana:latest
    container_name: engine3-grafana
    ports:
      - "3001:3000"
    volumes:
      - ./conf/grafana:/etc/grafana
      - ./dashboards:/var/lib/grafana/dashboards
    environment:
      - GF_SECURITY_ADMIN_PASSWORD=admin
      - GF_USERS_ALLOW_SIGN_UP=false
    networks:
      - engine3-network

networks:
  engine3-network:
    driver: bridge
"""
    
    Path("docker-compose.yml").write_text(docker_compose)
    print("✓ Created docker-compose.yml")

def create_env_template():
    """Create .env.template file"""
    env_template = """# Engine3 Environment Configuration
# Copy this file to .env and fill in your API keys

# ==== API KEYS ====
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
FIRECRAWL_API_KEY=
BRAVE_API_KEY=
DATAFORSEO_LOGIN=
DATAFORSEO_PASSWORD=
PROXY_RESIDENTIAL_TOKEN=

# ==== LLM CONFIGURATION ====
GEMINI_API_KEY=
DEFAULT_LLM_MODEL=gpt-4o-mini
LLM_TEMPERATURE=0.2

# ==== SEARCH CONFIGURATION ====
SEARXNG_SECRET=ultrasecretkey

# ==== INTERNAL SERVICES ====
PREFECT_API_URL=http://prefect:4200/api
NATS_URL=nats://nats:4222
CLICKHOUSE_URL=http://clickhouse:8123
BACKEND_URL=http://backend:8000

# ==== PORTS (Customized to avoid conflicts) ====
BACKEND_PORT=8100
FRONTEND_PORT=3100
GRAFANA_PORT=3001
"""
    
    Path(".env.template").write_text(env_template)
    print("✓ Created .env.template")

def create_backend_files():
    """Create initial backend files"""
    
    # Backend Dockerfile
    dockerfile = """FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \\
    curl \\
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Expose port
EXPOSE 8000

# Run the application
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
"""
    Path("backend/Dockerfile").write_text(dockerfile)
    
    # Requirements.txt
    requirements = """fastapi==0.109.0
uvicorn[standard]==0.27.0
pydantic==2.5.3
pydantic-settings==2.1.0
prefect==2.14.0
clickhouse-driver==0.2.6
nats-py==2.6.0
websockets==12.0
httpx==0.26.0
pyyaml==6.0.1
python-multipart==0.0.6
aiofiles==23.2.1
"""
    Path("backend/requirements.txt").write_text(requirements)
    
    # Main FastAPI app
    main_py = """from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from app.api import health, config, runs, artifacts
from app.core.services import init_services, cleanup_services

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await init_services()
    yield
    # Shutdown
    await cleanup_services()

app = FastAPI(
    title="Engine3 Backend",
    version="0.1.0",
    lifespan=lifespan
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3100", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(health.router, tags=["health"])
app.include_router(config.router, prefix="/config", tags=["config"])
app.include_router(runs.router, prefix="/runs", tags=["runs"])
app.include_router(artifacts.router, prefix="/artifacts", tags=["artifacts"])

@app.get("/")
async def root():
    return {
        "message": "Engine3 Backend API",
        "version": "0.1.0",
        "docs": "/docs"
    }
"""
    Path("backend/app/main.py").write_text(main_py)
    
    # Create __init__.py files
    Path("backend/app/__init__.py").touch()
    Path("backend/app/api/__init__.py").touch()
    Path("backend/app/core/__init__.py").touch()
    Path("backend/app/flows/__init__.py").touch()
    
    print("✓ Created backend files")

def create_frontend_files():
    """Create initial frontend files"""
    
    # Frontend Dockerfile
    dockerfile = """FROM node:20-alpine

WORKDIR /app

# Copy package files
COPY package*.json ./

# Install dependencies
RUN npm ci

# Copy application code
COPY . .

# Build the application
RUN npm run build

# Expose port
EXPOSE 3000

# Run the application
CMD ["npm", "run", "dev"]
"""
    Path("frontend/Dockerfile").write_text(dockerfile)
    
    # package.json
    package_json = {
        "name": "engine3-frontend",
        "version": "0.1.0",
        "private": True,
        "scripts": {
            "dev": "next dev",
            "build": "next build",
            "start": "next start",
            "lint": "next lint"
        },
        "dependencies": {
            "next": "14.0.4",
            "react": "^18",
            "react-dom": "^18",
            "@radix-ui/react-tabs": "^1.0.4",
            "@radix-ui/react-icons": "^1.3.0",
            "axios": "^1.6.5",
            "socket.io-client": "^4.6.0"
        },
        "devDependencies": {
            "@types/node": "^20",
            "@types/react": "^18",
            "@types/react-dom": "^18",
            "autoprefixer": "^10.0.1",
            "eslint": "^8",
            "eslint-config-next": "14.0.4",
            "postcss": "^8",
            "tailwindcss": "^3.3.0",
            "typescript": "^5"
        }
    }
    
    Path("frontend/package.json").write_text(json.dumps(package_json, indent=2))
    
    # Basic Next.js config
    next_config = """/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
}

module.exports = nextConfig
"""
    Path("frontend/next.config.js").write_text(next_config)
    
    # TypeScript config
    tsconfig = {
        "compilerOptions": {
            "target": "es5",
            "lib": ["dom", "dom.iterable", "esnext"],
            "allowJs": True,
            "skipLibCheck": True,
            "strict": True,
            "forceConsistentCasingInFileNames": True,
            "noEmit": True,
            "esModuleInterop": True,
            "module": "esnext",
            "moduleResolution": "bundler",
            "resolveJsonModule": True,
            "isolatedModules": True,
            "jsx": "preserve",
            "incremental": True,
            "paths": {
                "@/*": ["./src/*"]
            }
        },
        "include": ["next-env.d.ts", "**/*.ts", "**/*.tsx"],
        "exclude": ["node_modules"]
    }
    
    Path("frontend/tsconfig.json").write_text(json.dumps(tsconfig, indent=2))
    
    print("✓ Created frontend files")

def create_gitignore():
    """Create .gitignore file"""
    gitignore = """# Environment
.env
.env.local

# Data directories
data/
!data/.gitkeep

# Dependencies
node_modules/
__pycache__/
*.pyc
.pytest_cache/

# Build outputs
.next/
out/
dist/
build/

# IDE
.vscode/
.idea/
*.swp
*.swo
.DS_Store

# Logs
*.log
npm-debug.log*
yarn-debug.log*
yarn-error.log*

# Testing
coverage/
.coverage
htmlcov/

# Temporary files
*.tmp
*.temp
"""
    
    Path(".gitignore").write_text(gitignore)
    print("✓ Created .gitignore")

def main():
    """Main bootstrap function"""
    print("🚀 Engine3 Bootstrap Script - Phase 0")
    print("=" * 50)
    
    # Change to engine3 directory
    engine3_path = Path(__file__).parent.parent
    os.chdir(engine3_path)
    print(f"📁 Working directory: {engine3_path}")
    
    # Create everything
    create_folder_structure()
    create_placeholder_files()
    create_docker_compose()
    create_env_template()
    create_backend_files()
    create_frontend_files()
    create_gitignore()
    
    print("\n" + "=" * 50)
    print("✅ Bootstrap complete!")
    print("\n📋 Next steps:")
    print("1. cp .env.template .env")
    print("2. Fill in your API keys in .env")
    print("3. docker compose up -d")
    print("4. Open http://localhost:3100")
    print("\n🎉 Happy extracting!")

if __name__ == "__main__":
    main()