# Executive Summary
**What this engine does, in 60 seconds**

| Phase | One‑line purpose | Who edits what? |
|-------|------------------|-----------------|
| **0 Setup** | Spin up a self‑contained Docker stack (backend + UI + Prefect + ClickHouse + SearxNG). | DevOps runs `python scripts/init_project.py` and fills `.env`. |
| **1 Discover** | Turn short “seed” phrases into a **rank‑ordered list of URLs** to crawl, respecting a cost cap. | Analysts edit plain‑text seeds, a prompt file, and sliders in the UI. |
| **2 Crawl** | Fetch every page (and its hidden paginated children) into clean Markdown using Firecrawl by default, Playwright only on demand. | Analysts toggle pagination and per‑site overrides via the UI JSON editor. |
| **3 Extract** | Pull out *whatever* units of information the analyst defines (questions, reviews, stock bullets …), tag them with any number of vocabularies, export JSONL + pivot CSVs. | Analysts create YAML “job sheets”, tweak the prompt, and upload tag CSVs. |

**Everything is file‑driven** → new topics need only new text files, never code changes.  
**Every run is reproducible** → results live in `data/<phase>/<run‑id>/`.  
**Cost is transparent** → ClickHouse + Grafana show $/page and $/query in real time.
# 0 Setup / Runtime
*(Phase 0 bootstrap guide)*

> **Goal:** one‑command developer & analyst workspace that all later phases share.

| Step | Command / action | Notes |
|------|------------------|-------|
| **1. Bootstrap files** | `python scripts/init_project.py` | Creates folders, placeholder seed file, etc. |
| **2. Fill secrets** | `cp .env.template .env` → edit API keys | All keys live in `.env`; *never* commit it. |
| **3. Start stack** | `docker compose up -d` | Brings up **backend**, **frontend**, **Prefect**, **ClickHouse**, **NATS**, **SearxNG**, **Grafana**. |
| **4. Self‑test** | In UI Tab 0 click **Run self‑test** | Should create `data/phase0/.../hello.txt` and show 3 log lines. |

### Services & Ports

| Service | Port | Why we need it |
|---------|------|----------------|
| Front‑end (Next.js) | <http://localhost:3000> | 4 tabs UI |
| Grafana | <http://localhost:3001> | Cost & health dashboards |
| SearxNG meta‑search | `http://localhost:8080` | Queryable by browser for quick checks |

The stack **writes everything** under `data/phase*/<run‑id>/` so nothing is overwritten.

---

# 1 Discover / Rank
*(Phase 1 – turn ideas into URLs to crawl)*

## Quick‑start

1. **Edit seeds**  
   `seeds/default.txt` (one phrase per line)  
   Example for skin‑care:  
   ```
   best moisturizer review
   保湿 乳液 评价
   ```
2. **Adjust sliders** in the tab:  
   * choose search engines (Brave, Google, Baidu, …)  
   * set languages (e.g. `en`, `zh`)  
   * move “Freshness” or “Authority” weight if needed  
3. **Optionally** paste a site into the **Domain Focus** box (`https://openquant.co`) to vacuum that site even if no search result points to it.  
4. **Run Phase 1** → result folder appears in `data/phase1/disc_<id>/`.

### What the engine does internally

```text
Seeds → AI prompt → 4–10 variants each
         ↓
   Query 3–5 search APIs via SearxNG
         ↓
  Deduplicate • language filter
         ↓
Enrich with authority & publish date
         ↓
Score = 0.35·SearchPos + 0.30·Authority + 0.25·Fresh + 0.10·Lang
         ↓
Keep top‑K (set by slider) ⇒ ranked_queue.jsonl
```

If cost > budget (set in the UI) the run halts with a clear error.

---

# 2 Crawl / Extract
*(Phase 2 – download every necessary web page)*

### How to run in practice

1. **Choose mode**  
   *Automatic* = use `ranked_queue.jsonl` from Phase 1.  
   *Manual* = paste URLs into the text area.
2. **Decide pagination rules** (toggle Sitemap, JSON‑LD, numeric pages, etc.).  
3. **Leave Playwright OFF** for most domains—turn it on only if Firecrawl can’t load a site.  
4. **Optionally** add per‑domain overrides in the JSON editor, e.g.

```jsonc
{
  "domain:*.gov":  { "strategy": "crawl",  "depth": 2 },
  "https://glassdoor.com": { "fetcher": "playwright", "depth": 3 }
}
```

5. **Run Phase 2**.  Watch the live console; when done you’ll get:

```
markdown.zip   → all pages as Markdown
html.zip       → raw HTML for evidence
crawl_report.csv (URL, status, fetcher, bytes, cost)
failures.csv   → rows you can re‑queue with Playwright
```

### What happens automatically

```
Work‑Queue        Pagination Suite       Firecrawl         Content Bundle
     ─────→ (find page 2,3,4) ─────→ (fetch) ─────→ cb_<sha>/raw.md
                 ↓ need‑sniff?                    ↑
                 └─► Playwright‑stealth (once) ───┘  (only if flagged)
```

---

# 3 Extract / Tag
*(Phase 3 – pull out questions, reviews, stock facts…)*

| You supply | File/folder | Example |
|------------|-------------|---------|
| **Jobs** (what to extract) | `jobs/interview_qs.yaml` | Scope = `record`, selector = `^### Question`, schema = `question,answer`, tag groups = `company,topic` |
| **Prompts** | `prompts/phase3/qa_default.txt` | “Return JSON object matching this schema …” |
| **Tag dictionaries** | `tag_groups/company.csv` | `SIG,Susquehanna,,url` |

1. **Edit / add job sheets** via the Job Designer card in the UI.  
2. **Update tag CSVs** (Excel → Save CSV).  
3. **Pick the LLM model & chunk size** in settings.  
4. **Run Phase 3** → you’ll get one JSONL per job (`interview_qs.jsonl`, `skin_reviews.jsonl`, …) plus pivot tables such as `company_pivot.csv`.

Example output row for the Q‑&‑A job:

```json
{
  "url": "https://csoahelp.com/…",
  "question": "If a story has at least 100 likes, compute …",
  "answer": "30/37",
  "company_tags": ["SIG"],
  "topic_tags": ["probability"]
}
```

Columns expand automatically when you add new tag groups.

---