# Claude Crawling Platform - Complete Implementation Guide

## Overview

This is a 4-phase web crawling and content extraction platform designed for analysts to discover, crawl, and extract structured data from web content without requiring code changes or redeploys.

---

## Phase 0 – Setup / Runtime

### Mission
Create a single-command runtime—Docker-based—that every later phase plugs into. Phase 0 provides:
- A web UI with tabs 0 → 3
- A FastAPI back-end with a uniform run-ID file system
- Prefect for job orchestration, ClickHouse for metrics, NATS for log streaming
- A skeleton SearxNG meta-search instance (used in Phase 1)

### Folder & File Layout
```
project_root/
│
├─ docker-compose.yml         # all core services
├─ .env.template              # copy to .env and fill keys
│
├─ backend/                   # FastAPI skeleton (auto-generated)
├─ frontend/                  # Next.js skeleton (auto-generated)
│
├─ seeds/                     # (Phase 1)
├─ prompts/
├─ tag_groups/
├─ jobs/
│
└─ data/
     ├─ phase0/               # runtime health, self-test
     ├─ phase1/               # will be filled later
     ├─ phase2/
     └─ phase3/
```

### Docker Compose Configuration
```yaml
version: "3.9"
services:

  backend:
    build: ./backend
    env_file: .env
    volumes:
      - ./data:/app/data
      - ./seeds:/app/seeds
      - ./prompts:/app/prompts
      - ./tag_groups:/app/tag_groups
      - ./jobs:/app/jobs
    depends_on: [nats, clickhouse, prefect]

  frontend:
    build: ./frontend
    env_file: .env
    ports:
      - "3000:3000"
    depends_on: [backend]

  prefect:
    image: prefecthq/prefect:2.17-python3.11
    env_file: .env
    command: ["prefect", "orion", "start"]
    volumes:
      - ./data:/root/.prefect

  nats:
    image: nats:2
    ports: ["4222:4222"]

  clickhouse:
    image: clickhouse/clickhouse-server:23
    ulimits: {nofile: {soft: 262144, hard: 262144}}
    volumes: ["./data/clickhouse:/var/lib/clickhouse"]

  searxng:                      # Meta-search gateway (Phase 1)
    image: searxng/searxng:latest
    volumes: ["./conf/searxng:/etc/searxng"]
    ports: ["8080:8080"]

  grafana:                      # Optional cost dashboard
    image: grafana/grafana
    ports: ["3001:3000"]
    volumes: ["./conf/grafana:/etc/grafana"]
```

### Environment Template (.env.template)
```bash
# ==== API KEYS ====
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
FIRECRAWL_API_KEY=
BRAVE_API_KEY=
DATAFORSEO_LOGIN=
DATAFORSEO_PASSWORD=
PROXY_RESIDENTIAL_TOKEN=

# ==== PORTS & SECRETS ====
PREFECT_API_URL=http://prefect:4200/api
NATS_URL=nats://nats:4222
CLICKHOUSE_URL=http://clickhouse:8123
```

### Bootstrap Script
Create `scripts/init_project.py`:
```python
from pathlib import Path, PurePath
import shutil, yaml, os, secrets

folders = ["seeds", "prompts/phase1", "prompts/phase3",
           "tag_groups", "jobs", "data/phase0"]
for f in folders:
    Path(f).mkdir(parents=True, exist_ok=True)

# placeholder files
Path("seeds/default.txt").write_text("quant interview question\n")
Path("prompts/phase1/seed_expansion.txt").write_text(
    "Generate diverse queries for: {{seed}}")
Path("tag_groups/company.csv").write_text("tag,synonyms,regex,scope\n")
Path("jobs/.gitkeep").touch()

# minimal phase0 health JSON
import json, datetime
Path("data/phase0/health.json").write_text(json.dumps({
    "created": datetime.datetime.utcnow().isoformat() + "Z",
    "status": "bootstrap-complete"
}, indent=2))
print("Bootstrap complete.  Now run:  docker compose up -d")
```

### FastAPI Backend Routes
| Method | Path | Description |
|--------|------|-------------|
| GET | `/config/{phase}` | Return YAML/JSON of saved config snapshot |
| POST | `/config/{phase}` | Save new config; increment version |
| POST | `/run/{phase}` | Kick Prefect flow; returns run_id |
| GET | `/runs/{run_id}/logs` | WebSocket/SSE stream for UI console |
| GET | `/artifacts/{phase}/{run_id}/{file}` | Download any generated file |
| GET | `/health` | Returns status of backend + deps |

### Next.js UI Structure
- Tab navigation with 4 tabs: "0 Setup", "1 Discover", "2 Crawl", "3 Extract"
- Tab 0 shows:
  - Service-status chips (health endpoint)
  - "Run self-test" button
  - Live logs – WebSocket connect to `/runs/{id}/logs`
  - Config editors – File-backed YAML/JSON editors

### Self-Test Flow
- Prefect flow name: `phase0_selftest`
- Creates run-ID `phase0-<UTCdate>-<time>-<rand>`
- Writes `hello.txt` in `data/phase0/<run-id>/` containing "it works"
- Inserts a row in ClickHouse table `self_tests` with timestamp & run-id
- Emits three log lines: START, WORKING, DONE

### Testing Procedure
1. **Bootstrap:**
   ```bash
   python scripts/init_project.py
   cp .env.template .env   # then paste your API keys
   docker compose up -d
   ```
2. Open UI → http://localhost:3000 → Tab 0
3. All chips should be green
4. Click "Run self-test"
5. Console shows 3 lines. `hello.txt` appears in `data/phase0/.../`
6. Check metrics → http://localhost:3001 (Grafana)
7. Dashboard "Phase0 Self-Tests" shows one row

---

## Phase 1 – Discover / Rank

### Mission
Turn a handful of analyst-written "seed phrases" (and optional domain names) into a rank-ordered crawl queue while meeting a cost ceiling and supporting any subject—finance, cosmetics, stocks, etc.

### High-Level Flow
```
Seeds ─► LLM prompt expansion ─► Meta-Search Gateway ─► Raw SERP pile
                   │                                │
                   ▼                                ▼
          Language & dup filter         Authority • Freshness enrich
                                                 ▼
                                       Score + Top-K keeper
                                                 ▼
                                 ranked_queue.jsonl  (→ Phase 2)
```

### Configuration (phase1.yml)
```yaml
phase1:
  seed_file: default.txt            # found inside /seeds/
  prompt_file: seed_expansion.txt   # inside /prompts/phase1/
  target_langs: ["en", "zh"]        # ISO-639-1 codes
  search_engines:                   # must exist in SearxNG engines.yml
    - brave_api
    - google_dfs
    - baidu_dfs
    - bing_free
  top_k: 5000                       # keep the best K URLs
  scoring_weights:
    serp_pos:       0.35
    authority:      0.30
    freshness:      0.25
    language_match: 0.10
  cost_limits:
    usd_per_run: 20
```

### Meta-Search Gateway Engines
| Engine ID | Data Source | Unit Cost |
|-----------|-------------|-----------|
| brave_api | Brave Search API | free 2,000/mo → $3 CPM |
| google_dfs | DataForSEO Google JSON | $0.0006 / query |
| baidu_dfs | DataForSEO Baidu JSON | same |
| bing_free | Free HTML scrape (fallback) | $0 |
| apify_google | Apify Google actor (CAPTCHA-proof) | $0.001 / query |

### Front-End Controls (Tab "1 Discover / Rank")
| Widget | Saves to... | Example use |
|--------|-------------|-------------|
| Seed list selector | phase1.seed_file | switch to skin_care.txt |
| Prompt editor | prompts/phase1/seed_expansion.txt | add "+ translate to German" |
| Engine multi-select | phase1.search_engines | turn Google off, enable Bing |
| Language chips | phase1.target_langs | keep only "en" |
| Scoring sliders | phase1.scoring_weights.* | give freshness 40% |
| Top-K numeric | phase1.top_k | keep 2,000 best links |
| Domain focus box | domain_focus.txt | paste https://openquant.co |
| Budget field | phase1.cost_limits.usd_per_run | set max $5 |
| Run Phase 1 | POST /run/1 | — |
| Results pane | renders ranked_queue.jsonl & cost chips | — |

### Prompt Template (prompts/phase1/seed_expansion.txt)
```
You are a multilingual search assistant.
For the user seed below, generate up to 10 diverse search queries
covering English and Chinese.  Output one query per line.

SEED:  {{seed}}
```

### Pipeline Implementation (Prefect 2.x)
```python
@flow(name="phase1_discover_rank")
def run_phase1(cfg_id: str):
    cfg = load_yaml("phase1.yml")["phase1"]
    seeds = read_lines(f"seeds/{cfg.seed_file}")

    # 1) expand seeds via LLM
    variants = []
    for s in seeds:
        variants += llm_expand(s, prompt_file=f"prompts/phase1/{cfg.prompt_file}")

    # 2) query search engines
    raw_serp = []
    for q in variants:
        raw_serp += searx_query(q, engines=cfg.search_engines)

    # 3) domain-focus additions
    for dom in read_lines("domain_focus.txt", default=[]):
        raw_serp += searx_query(f"site:{dom}", engines=["brave_api","google_dfs"])

    write_csv(raw_serp, "raw_serp_temp.csv")      # before cost calc
    cost = estimate_cost(raw_serp)
    if cost > cfg.cost_limits.usd_per_run:
        raise Exception(f"Budget {cost} exceeds limit")

    # 4) dedup & lang filter
    uniq = simhash_dedup(raw_serp)
    keep = [u for u in uniq if lang(u.url) in cfg.target_langs]

    # 5) enrich
    for u in keep:
        u.authority = get_authority(u.domain)
        u.freshness = get_freshness(u.url)
        u.score = score(u, cfg.scoring_weights)

    # 6) top-K
    ranked = sorted(keep, key=lambda x: x.score, reverse=True)[: cfg.top_k]
    write_jsonl(ranked, "ranked_queue.jsonl")

    # 7) package
    pkg_dir = f"data/phase1/disc_{flow_run_id}"
    move("raw_serp_temp.csv", pkg_dir+"/raw_serp.csv")
    copy("ranked_queue.jsonl", pkg_dir)
    write_json({"cost_usd": cost}, pkg_dir+"/cost_metrics.json")
    save_config_hash(cfg, pkg_dir+"/config_hash.txt")
    record_run("phase1", cfg_id)
```

### Outputs (Discovery Package)
```
data/phase1/disc_<run-id>/
    raw_serp.csv            every raw search hit
    ranked_queue.jsonl      URLs + scores (for Phase 2)
    cost_metrics.json       {"queries":48,"tokens":750,"usd":1.87}
    config_hash.txt         SHA-1 of phase1.yml + prompt + seed file
```

### Testing Scenarios
1. **Quick smoke test:** Seeds = default.txt (3 lines). Engines = Brave only. Top-K = 10. Expect 30–40 raw hits, ranked_queue size 10, cost $0.
2. **Language filter:** Add Chinese seed line; set target_langs = ["zh"]. Result ranked_queue contains only Chinese URLs.
3. **Cost guard:** Set usd_per_run = 0.01; Seeds = 200 lines; Engines = Google DFS. Flow aborts with "Budget exceeded".
4. **Domain-only crawl:** Empty seed file; put https://openquant.co in domain_focus.txt. ranked_queue should contain only openquant URLs.

### Key Libraries
| Purpose | Library/API |
|---------|-------------|
| LLM expansion | OpenAI/Anthropic chat completion |
| Meta-search | SearxNG Docker + HTTP calls |
| Language ID | fasttext or langdetect |
| Dedup | simhash |
| Authority | OpenPageRank API (free) |
| Freshness | htmldate from Trafilatura |
| Cost desk | simple hard-coded price table per engine |

---

## Phase 2 – Crawl / Extract

### Mission Statement
Firecrawl does the heavy lifting for nearly all pages; a small Pagination Suite finds extra "next pages" without any site-specific rules; Playwright-stealth is used only when an analyst asks for it or when the Pagination Suite briefly "sniffs" a hidden API. The result is a folder full of Content Bundles—one bundle per page—ready for universal extraction in Phase 3.

### Key Components
```
Work-Queue  ─┐                 ┌── Pagination Suite ──► extra URLs
 (CSV)       │                 │
             ▼                 ▼
        Task Dispatcher ──►  Firecrawl Workers  ──┐
             │                 ▲                 │
             │                 │ HTML+MD         │
             ▼                 │                 ▼
      Playwright Workers  (only when flagged)  Content Bundles
```

### File Layout & Inputs
```
project_root/
├─ phase2.yml                      ← single config file
├─ domain_policy.db                ← SQLite table (created by UI)
├─ ranked_queue.jsonl              ← auto queue from Phase 1
├─ manual_urls.txt                 ← optional manual list (one URL/line)
└─ data/phase2/                    ← outputs
```

### Configuration (phase2.yml)
```yaml
phase2:
  mode: auto                         # auto | manual
  max_urls: 2000                     # only if mode=auto
  proxy_mode: free                   # free | residential
  default_strategy: scrape           # scrape | crawl | map_batch
  pagination:
    enabled: true
    sitemap: true
    jsonld: true
    max_pages: 30
    marginal_gain_pct: 5             # stop when <5% new URLs
  playwright:
    enabled: true                    # analyst may override per domain
    sniff_mode: false                # off by default (costly)
  error_policy:
    max_retries: 2
  failure_threshold: 5               # % allowed failures before run flagged
```

### Domain Policy Table (SQLite)
| pattern (PK) | fetcher | strategy / params (JSON) |
|--------------|---------|---------------------------|
| domain:*.gov | firecrawl | {"strategy":"crawl","depth":2} |
| https://weird.com | playwright | {"depth":1} |
| * (default row) | firecrawl | {"strategy":"scrape"} |

Patterns can be:
- `domain:*.gov` (wildcard)
- `re:openquant\.co/` (regular expression)
- full exact URL

### Front-End Controls (Tab "2 Crawl / Extract")
| Widget | Saves to... | Example use |
|--------|-------------|-------------|
| Top-K slider | phase2.max_urls | Limit crawl to first 1000 URLs |
| Manual URL box | manual_urls.txt | Paste five one-off pages |
| Toggle Playwright | phase2.playwright.enabled | Turn off to save money |
| Enable sniff mode | phase2.playwright.sniff_mode | Let Pagination Suite run one Playwright load to discover hidden API URLs |
| Pagination options | phase2.pagination.* | Change max pages or stop threshold |
| Domain override editor | domain_policy.db | Route glassdoor.com via Playwright, depth 3 |
| Run Phase 2 | POST /run/2 | Triggers Prefect flow |
| Results pane | reads crawl_report.csv | Shows success %, cost, fetcher split, allows re-queue |

### Pagination Suite – REST API
```bash
POST /detect
{
  "url": "https://site.com/questions",
  "max_pages": 30,
  "marginal_pct": 5,
  "sniff": false
}
```

Response:
```json
{
  "extra_urls": ["https://site.com/questions?page=2", ...],
  "needs_autoscroll": false          # true only when sniff required
}
```

Heuristics to implement (in order):
1. Sitemap / RSS probe
2. JSON-LD "nextPage"
3. rel="next" link
4. Numeric anchor cluster
5. ?page= or {page} template enumeration
6. DOM load-more → needs_autoscroll=true (only if sniff=true)

### Dispatcher & Workers (Prefect pseudocode)
```python
@flow(name="phase2_crawl")
def run_phase2(cfg_id: str):
    cfg = load_yaml("phase2.yml")["phase2"]
    queue = load_work_queue(cfg)

    fc  = FirecrawlClient(proxy=cfg.proxy_mode)
    pwd = PlaywrightDriver(proxy=cfg.proxy_mode)

    for url in queue:
        policy = lookup_policy(url)               # from SQLite

        # pagination expansion
        if cfg.pagination.enabled:
            det = detect_pagination(url, cfg.pagination, sniff=cfg.playwright.sniff_mode)
            enqueue_extra(det.extra_urls, policy)
            if det.needs_autoscroll:
                policy.fetcher = "playwright"

        # choose fetcher
        if policy.fetcher == "playwright":
            html   = pwd.fetch(url, depth=policy.get("depth",1))
            bundle = save_bundle(url, html, source="playwright")
            md     = fc.extract_html(html)        # keep markdown uniform
        else:
            md, html = call_firecrawl(fc, url, policy)
            bundle   = save_bundle(url, html, md, source="firecrawl")

        log_to_clickhouse(url, policy.fetcher, bundle.meta)
```

### Outputs
```
data/phase2/<run_id>/
│
├─ bundles/
│   ├─ cb_A1B2.../raw.md
│   ├─ cb_A1B2.../raw.html
│   └─ cb_A1B2.../meta.json
│   └─ ...
├─ markdown.zip          (all raw.md)
├─ html.zip              (all raw.html)
├─ crawl_report.csv      (url, fetcher, status, bytes, cost_est)
└─ failures.csv          (subset of crawl_report)
```

### Testing Instructions
1. **Happy path:** Set Phase-2 mode = auto, Top-K = 5, leave all defaults. Run. Ensure crawl_report.csv shows 5 successes, all fetcher=firecrawl. Each cb_*/raw.md contains readable text.
2. **Pagination check:** Add https://openquant.co/questions to manual_urls.txt, enable Pagination, max_pages = 5. Run. Expect extra_urls to include "…?page=2" etc. Crawl report should list ~50 lines.
3. **Playwright override:** Insert into policy table: `https://example.com/ , playwright , {"depth":1}`. Run again; confirm crawl report marks that URL with fetcher playwright and bundles exist.
4. **Cost dashboard:** Open Grafana board; verify two bars: Firecrawl cost, Playwright cost.

---

## Phase 3 – Universal Extraction & Tagging

### Role & Mission
Phase 3 must turn the raw pages and markdown produced in Phase 2 into structured data sets whose fields and tags are defined entirely by analysts—no code edits, no redeploys.

### Purpose
- Accept Content Bundles (cb_<SHA>/raw.md) from Phase 2
- For each Extraction Job specified by the analyst:
  - Find the desired text (question, review, bullet-point, …)
  - Parse it into JSON that matches a user-provided schema
  - Attach zero-or-more tags drawn from any number of tag groups at three scopes: URL, Page, Record
- Save one JSONL file per job plus ready-made pivot tables for every tag group

### File & Folder Layout
```
project_root/
│
├─ tag_groups/
│   ├─ company.csv
│   ├─ topic.csv
│   └─ product.csv
│
├─ prompts/
│   └─ phase3/
│        ├─ qa_default.txt
│        └─ review_default.txt
│
├─ jobs/
│   ├─ interview_qs.yaml
│   └─ skin_reviews.yaml
│
└─ data/phase3/<run_id>/   ← engine writes outputs here
```

### Front-End (Tab "3 Extract / Tag")
| Zone | Widget | Saves to... |
|------|--------|-------------|
| Job Designer | Add / edit YAML (name, scope, selector, prompt, schema, tag groups) | jobs/*.yaml |
| Prompt Editor | Monaco editor with syntax-highlight | prompts/phase3/*.txt |
| Tag-Group Manager | Upload/Download CSV; grid edit | tag_groups/*.csv |
| Global settings | Model dropdown, chunk size, SimHash slider | phase3.yml |
| Run button | POST /run/3 with current config ID | — |
| Results pane | KPI chips, dynamic table, download links | reads /data/phase3/<run_id>/ |

### Extraction Job YAML – Example
```yaml
name: interview_qs
enabled: true
scope: record                 # page-level or record-level
selector: "^### Question"      # regex OR CSS selector OR "" (whole text)
prompt: qa_default             # which template in prompts/phase3/
schema:
  required: [question]
  properties:
    question: {type: string}
    answer:   {type: string}
tag_groups: [company, topic]   # tag dictionaries to apply
```

### Phase-wide Config (phase3.yml)
```yaml
phase3:
  llm:
    model: gpt-4o-mini         # or claude-3-sonnet, etc.
    temperature: 0.2
  chunk_size: 600              # tokens before LLM call
  simhash_threshold: 3         # duplicate collapse
  pagination:                  # not used here but reserved
```

### Tag CSV Format
```csv
tag,synonyms,regex,scope
SIG,"Susquehanna","",url
probability,,"\\b(probability|概率)\\b",page
Cerave,,"\\bCerave\\b",record
```
- `scope` = where to apply automatically (url/page/record)
- `synonyms` is a comma-separated list; `regex` is optional PCRE

### Back-End Pipeline (Prefect 2.x pseudocode)
```python
@flow(name="phase3_universal_extract")
def run_phase3(cfg_id: str):
    cfg        = load_config(cfg_id)["phase3"]
    jobs       = load_all_job_sheets()          # dict[name] -> JobConfig
    tag_dicts  = load_tag_csvs()                # dict[group] -> patterns
    ruler      = build_spacy_ruler(tag_dicts)   # EntityRuler
    llm        = LLMClient(cfg.llm)             # wraps OpenAI / Anthropic

    bundles = find_content_bundles()            # iterate cb_SHA directories
    for cb in bundles:
        url_tags = apply_scope_tags(cb.url, tag_dicts, "url")

        text_md  = read(cb/"raw.md")
        page_tags = apply_scope_tags(text_md, tag_dicts, "page")
        for job in jobs.values():
            if not job.enabled: continue

            segments = select_segments(text_md, job.selector, cfg.chunk_size)
            for seg in segments:
                # ---- LLM extraction ----
                prompt_txt = render_prompt(job.prompt, tag_dicts.keys())
                record     = llm.extract(seg, prompt_txt, job.schema)

                # ---- Tagging ----
                rec_tags = {
                    g: ruler(seg).get(g, []) for g in tag_dicts.keys()
                }
                merged_tags = merge_tags(url_tags, page_tags, rec_tags, record.tags)

                # ---- Save ----
                job_outputs[job.name].append({
                    **record,
                    "url": cb.url,
                    **{f"{g}_tags": merged_tags[g] for g in tag_dicts}
                })

    # dedup, write JSONL + pivots
    for name, records in job_outputs.items():
        unique = dedup_simhash(records, cfg.simhash_threshold)
        write_jsonl(unique, f"{name}.jsonl")
        write_pivots(unique, tag_dicts.keys(), name)

    record_run("phase3", cfg_id)
```

### Prompt Template – qa_default.txt
```
You are an expert data extractor.
Return a JSON **object** matching the schema given below.
If the pattern does not exist, return {"skip": true}.

SCHEMA:
{{schema_json}}

TEXT:
{{text}}

TAG_GROUPS:
{{tag_groups}}   # list: ["company","topic",...]
```

### Testing Checklist
1. **Create a new tag group:** Open the Tag-Group Manager → click "Add group" → name it test_product → paste rows:
   ```csv
   tag,synonyms,regex,scope
   WidgetCo,,WidgetCo,page
   ```
   Save.

2. **Clone a job sheet:** Duplicate interview_qs.yaml → rename to widget_mentions.yaml → change:
   - prompt: review_default
   - schema to item, sentiment
   - tag_groups: [test_product]
   Save.

3. **Edit the prompt:** In Prompt Editor select review_default.txt, change the instruction to: "Extract each customer review sentence and its sentiment (positive/negative)."

4. **Run Phase 3:** Click Run. After completion, download widget_mentions.jsonl. You should see:
   ```json
   {"item":"WidgetCo completions are great…","sentiment":"positive","test_product_tags":["WidgetCo"]}
   ```

5. **Pivot table:** Download test_product_pivot_widget_mentions.csv – it shows WidgetCo, record_count=N.

### Summary for Implementers
- Engine expects files, not hard-coded lists
- Job YAMLs drive everything: scope, schema, selector, prompt
- Tag CSVs define dictionaries and scope (url/page/record)
- Prompts can reference {{tag_groups}} to be self-aware
- Outputs auto-expand columns based on tag groups present at run-time
- UI writes/reads exactly these files, so testing is only file-editing + button clicks

---

## Implementation Notes

### Key Design Principles
1. **Everything in Docker** – analysts install only Docker Desktop
2. **File-first** – phases never fight over databases; each writes its own folder
3. **Run-ID discipline** – reproducibility and audit trail built-in
4. **Web UI** – non-tech users can tweak YAML and run flows
5. **Metrics + Log streaming** – ops can watch cost and errors live

### Architecture Benefits
- **Future-proof:** Modular design allows for easy extension
- **Cost-conscious:** Built-in budget controls and monitoring
- **Analyst-friendly:** No code changes required for new use cases
- **Scalable:** Docker-based with proper orchestration
- **Observable:** Comprehensive logging and metrics

This platform enables analysts to discover, crawl, and extract structured data from web content through a user-friendly interface while maintaining full control over costs and data quality.