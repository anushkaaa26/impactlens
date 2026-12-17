# ImpactLens

**Deterministic Change-Impact Test Selection Engine, Mutation-Gated Test Generator, Benchmark Harness & Control-Plane Dashboard**

ImpactLens cuts CI test runtime without sacrificing fault-detection confidence. Instead of relying on coarse file-name heuristics or opaque ML models, ImpactLens combines a **static Python AST dependency graph** (`import`, `call`, `inherit`, `fixture`) with **dynamic per-test runtime coverage** (`coverage.py` `dynamic_context = "test_function"`) persisted in **DuckDB** (`.impactlens/graph.duckdb`).

Every selected test includes an auditable **shortest reasoning path** (e.g., `parse() ← load_config() ← test_cli_load`), deterministic change classification, full-suite safety fallbacks, order-dependent flake isolation, and a risk-weighted safety-net sample.

> **Strict Determinism Guarantee:** The core selection, diff classification, mutation, and execution pipeline is **100% deterministic**. Optional LLM test drafting lives strictly isolated in `impactlens/generator.py` behind a deterministic **AST + 3× isolation run + diff-scoped mutation gate**.

---

## Architecture

```text
                git diff -U0 <base>...<head>
                             │
                             ▼
                ┌─────────────────────────┐
                │   diff.py Classifier    │
                │ body_only | signature   │
                │ added | deleted | mod   │
                └──────────┬──────────────┘
                           │
         ┌─────────────────┴─────────────────┐
         │ module_level / config changed?    │
         ▼ (YES)                             ▼ (NO)
  Full-Suite Fallback             Hybrid Reverse-BFS (selector.py)
  (100% tests + reason)           ├─ Static AST edges (DuckDB)
                                  ├─ Dynamic .coverage edges (dynamic_cov)
                                  ├─ Signature depth >= 2 broadening
                                  └─ Risk-weighted 5% / min-15 safety net
                                             │
                                             ▼
                                  ┌─────────────────────────┐
                                  │   runner.py Execution   │
                                  │ pytest JUnit XML +      │
                                  │ isolation flake check   │
                                  └─────────────────────────┘
```

### Repository Layout

```text
impactlens/
├── impactlens/
│   ├── db.py            # DuckDB schema: files, symbols, edges, test_history
│   ├── indexer.py       # Static AST parser + SHA-256 incremental file caching
│   ├── diff.py          # git diff -U0 parser + change classifier + full-suite fallback
│   ├── coverage_map.py  # Runs coverage dynamic_context="test_function" & maps .coverage SQLite
│   ├── selector.py      # Hybrid reverse-BFS + shortest-path tracer + risk-weighted sampler
│   ├── mutator.py       # Diff-scoped AST mutator (5 operators, max 8 mutants/commit)
│   ├── generator.py     # Optional OpenAI/Groq drafter + AST/3x/mutation gate
│   ├── runner.py        # pytest runner + isolation flake verifier + history writer
│   ├── api.py           # FastAPI server (/health, /graph, /benchmark, /select)
│   └── cli.py           # CLI: index, cov-index, select, run, mutate, generate, bench
├── benchmark/
│   ├── run_bench.py     # Commit-replay harness vs Full, Same-file, testmon, Static, Hybrid
│   └── results/         # Generated JSON benchmark tearsheets
├── web/                 # Next.js (App Router) + Tailwind CSS dashboard (Vercel-ready)
├── .github/workflows/
│   └── impactlens.yml   # GitHub Action PR reporter comment workflow
├── tests/               # Self-test suite
└── LIMITATIONS.md       # Honest failure analysis & dynamic Python blind spots
```

---

## Quickstart

### 1. Install Python Package

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

### 2. Index Repository & Collect Dynamic Coverage

```bash
# Build static AST graph in .impactlens/graph.duckdb (incremental SHA-256 cached)
impactlens index --repo .

# Optional: run pytest under coverage.py (dynamic_context="test_function") to add dynamic_cov edges
impactlens cov-index --repo .
```

### 3. Select, Run, and Mutate Against a Git Diff

```bash
# Inspect selected tests and shortest reasoning paths
impactlens select --base HEAD~1 --head HEAD --json

# Execute selected subset + risk sample with automatic isolation flake verification
impactlens run --base HEAD~1 --head HEAD

# Generate up to 8 diff-scoped AST mutants across 5 operators (and optionally evaluate)
impactlens mutate --base HEAD~1 --head HEAD --eval
```

### 4. Optional Mutation-Gated Test Generation

```bash
# Dry-run without API keys (finds uncovered changed functions)
impactlens generate --base HEAD~1 --head HEAD

# With optional OPENAI_API_KEY or GROQ_API_KEY set:
# Drafts tests and rejects any candidate unless AST call check, 3x <2s runs, and >=1 mutant kill pass
OPENAI_API_KEY=... impactlens generate --base HEAD~1 --head HEAD --apply
```

---

## Benchmark Methodology

`benchmark/run_bench.py` clones the target git repository into an isolated temporary workspace and replays consecutive commits sequentially, comparing **5 strategies**:

1. **Full Suite** — ground-truth baseline (`100%` tests, `100%` mutant recall).
2. **Same-file Heuristic** — selects `test_<stem>.py` matching modified file stems.
3. **pytest-testmon** — incremental coverage-based test selection via `.testmondata`.
4. **ImpactLens (Static Only)** — reverse-BFS over AST `import`, `call`, `inherit`, `fixture`, and `*::<name>` edges.
5. **ImpactLens (Hybrid + Risk Sample)** — hybrid static + `dynamic_cov` reverse-BFS + deterministic `max(15, 5% unselected)` risk-weighted sample.

Run a live benchmark across historical commits:

```bash
impactlens bench --repo . --commits 20 --out benchmark/results/impactlens_bench.json
```

Each commit is evaluated on:
- **% Tests Selected**
- **Mutant Recall** (`|subset_killed ∩ full_suite_killed| / |full_suite_killed|`) using diff-scoped mutants from `mutator.py`
- **Wall-Clock Time Saved (%)**
- **Indexing Overhead (ms)**

---

## FastAPI Control Plane & Next.js Dashboard

Start the backend API:

```bash
uvicorn impactlens.api:app --reload --port 8000
```

Endpoints:
- `GET /health` — index status & DuckDB table counts
- `GET /graph` — indexed symbols, edges, and historical failure stats
- `GET /select?base=HEAD~1&head=HEAD` — live selection report, reasoning paths, and uncovered functions
- `GET /benchmark` — generated tearsheets from `benchmark/results/` (or sample tearsheet fallback)

Start the Next.js dashboard locally:

```bash
cd web
npm install
npm run dev
```

### Deploying Dashboard to Vercel

The `web/` dashboard runs cleanly on Vercel with zero Python runtime required—when the FastAPI backend is unreachable, it automatically renders `web/public/data/sample_benchmark.json` (explicitly badged **`Sample Tearsheet`** with `"is_sample": true`).

1. Import the repository in Vercel.
2. Set **Root Directory** to `web`.
3. Framework Preset: **Next.js** (Build Command: `npm run build`, Output Directory: `.next`).
4. *(Optional)* Set `NEXT_PUBLIC_API_URL` if hosting the FastAPI control plane separately.

---

## Honest Limitations

See [LIMITATIONS.md](./LIMITATIONS.md) for a detailed analysis of dynamic Python blind spots (`getattr`, `importlib`, monkeypatching, Jinja/SQL strings), external I/O configuration edits, and equivalent mutants.
