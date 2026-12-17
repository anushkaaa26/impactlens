<div align="center">

# ImpactLens

**Deterministic Change-Impact Test Selection, Diff-Scoped AST Mutation Verification & CI Control-Plane Dashboard**

[![Live Dashboard](https://img.shields.io/badge/Live%20Dashboard-Vercel-C4000A?style=flat-square&logo=vercel&logoColor=white)](https://impactlens-lyart-ten.vercel.app)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-171717?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![DuckDB](https://img.shields.io/badge/Graph%20Store-DuckDB-FFF000?style=flat-square&logo=duckdb&logoColor=black)](https://duckdb.org/)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js 15](https://img.shields.io/badge/Dashboard-Next.js%2015-000000?style=flat-square&logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![Pytest](https://img.shields.io/badge/Runner-pytest%20%2B%20coverage-0A9EDC?style=flat-square&logo=pytest&logoColor=white)](https://docs.pytest.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-C4000A?style=flat-square)](./pyproject.toml)

*Test Impact Analysis (TIA) · Regression Test Selection (RTS) · Static Python AST Graph · Dynamic Per-Test Coverage · Diff-Scoped Mutation Testing · Order-Dependent Flake Isolation · Mutation-Gated LLM Test Generation*

---

### Interactive Dashboard Walkthrough

![ImpactLens Dashboard Walkthrough](./docs/assets/impactlens-walkthrough.gif)

[**Live Dashboard (Vercel)**](https://impactlens-lyart-ten.vercel.app) · [Architecture](#architecture) · [Quickstart](#quickstart) · [Benchmark Harness](#benchmark-methodology--results) · [Deterministic Gate](#mutation-gated-test-generation) · [Honest Limitations](./LIMITATIONS.md)

</div>

---

## Why ImpactLens?

Running the entire test suite on every commit wastes CI compute and slows developer iteration, yet naive file-name matching (`foo.py -> test_foo.py`) misses transitive callers, inheritance hierarchies, pytest fixtures, and dynamically dispatched code.

**ImpactLens solves Test Impact Analysis (TIA) with 100% deterministic graph reasoning:**

1. **Zero LLM Calls in Core Selection:** Graph indexing, diff classification, reverse-BFS traversal, risk-weighted sampling, AST mutation, and flake isolation execute deterministically with zero external AI dependencies.
2. **Hybrid Static + Dynamic Truth:** Combines a **SHA-256 cached Python AST graph** (`import`, `call`, `inherit`, `fixture`, `*::<name>` wildcards) with **per-test runtime execution edges** (`coverage.py` `dynamic_context = "test_function"`) stored in **DuckDB**.
3. **Explainable Shortest Paths:** Every selected test carries an exact auditable provenance chain (e.g., `parse() ← load_config() ← test_cli_load`), hop distance, and selection reason (`dynamic_cov`, `static_fallback`, `risk_sample`, `full_suite_fallback`).
4. **Safety-First Fallbacks & Flake Isolation:** Edits to module-level code or critical build/test configs (`conftest.py`, `pyproject.toml`, `requirements*.txt`, `.github/workflows/*`) automatically trigger full-suite fallback, while failing subset tests are re-run in isolation (`pytest <nodeid>`) to separate ordering flakes from real regressions.
5. **SentinelSQL-Style Gate for Optional LLM Tests:** Any optional LLM test draft (`generator.py`) is strictly rejected unless it passes an **AST call & no-mock verification**, **3 consecutive isolated runs `< 2.0s`**, and **kills `>= 1` diff-scoped AST mutant**.

---

## Dashboard Tour

| Overview & Plain-English Selection Cards | Interactive Reverse-BFS DAG & Path Inspector |
| :---: | :---: |
| ![Overview Dashboard](./docs/assets/dashboard-overview.png) | ![Interactive Impact Graph](./docs/assets/impact-graph.png) |
| **5-Strategy Benchmark Tearsheet** | **Mutation-Gated Test Generation (`ACCEPTED` / `REJECTED`)** |
| ![Benchmark Tearsheet](./docs/assets/benchmark-tearsheet.png) | ![Verified Test Generator](./docs/assets/test-generator.png) |

---

## Architecture

```mermaid
flowchart LR
    DIFF["git diff -U0 base...head<br/>(diff.py)"] --> CLASSIFY{"Classify Changes"}
    CLASSIFY -->|"module_level or<br/>conftest / config"| FULL["Full-Suite Fallback<br/>(100% tests + explicit reason)"]
    CLASSIFY -->|"body_only / added /<br/>deleted / signature_change"| BFS["Hybrid Reverse-BFS<br/>(selector.py)"]

    AST["Static AST Indexer<br/>SHA-256 Cached (indexer.py)"] --> DB[("DuckDB<br/>.impactlens/graph.duckdb")]
    COV["coverage.py SQLite<br/>dynamic_context=test_function"] --> DB
    DB --> BFS

    BFS -->|"dynamic_cov + static_fallback<br/>+ 5% / min-15 risk sample"| RUN["pytest Runner +<br/>Isolation Flake Verifier"]
    RUN -->|"Updates fail_count &<br/>avg_duration_ms"| DB

    UNCOV["Uncovered Changed<br/>Functions (0 tests)"] --> GEN["Optional LLM Drafter<br/>(generator.py)"]
    MUT["Diff-Scoped AST Mutator<br/>5 Operators, Max 8 Mutants"] --> GATE{"Deterministic Gate:<br/>AST + 3x <2s + >=1 Kill"}
    GEN --> GATE
```

### Core Repository Structure

```text
impactlens/
├── impactlens/
│   ├── db.py            # DuckDB schema: files, symbols, edges, test_history
│   ├── indexer.py       # Static AST parser + SHA-256 incremental file caching
│   ├── diff.py          # git diff -U0 parser + change classifier + full-suite fallback
│   ├── coverage_map.py  # Reads .coverage SQLite (context, file, line_bits) -> dynamic_cov
│   ├── selector.py      # Hybrid reverse-BFS + shortest paths + deterministic risk sampler
│   ├── mutator.py       # Diff-scoped AST mutator (5 operators, max 8 mutants/commit)
│   ├── generator.py     # Optional OpenAI/Groq adapter behind AST/3x/mutation gate
│   ├── runner.py        # pytest JUnit XML runner + isolation flake verifier
│   ├── api.py           # FastAPI server (/health, /graph, /benchmark, /select)
│   └── cli.py           # CLI: index, cov-index, select, run, mutate, generate, bench
├── benchmark/
│   ├── run_bench.py     # Commit-replay harness vs Full, Same-file, testmon, Static, Hybrid
│   └── results/         # Generated real JSON tearsheets (is_sample: false)
├── web/                 # Next.js 15 + TypeScript + Tailwind dashboard (Vercel-ready)
├── .github/workflows/
│   └── impactlens.yml   # Automated GitHub Action PR impact report comment
├── tests/               # Self-test suite (17 passing tests)
└── LIMITATIONS.md       # Honest analysis of Python dynamism, I/O configs & equivalent mutants
```

---

## DuckDB Graph Schema

Stored locally at `.impactlens/graph.duckdb` with uniform directed edges (`src_id -> dst_id` meaning `src_id` depends on or dynamically executes `dst_id`, so reverse-BFS walks `dst_id <- src_id`):

| Table | Columns | Purpose |
| :--- | :--- | :--- |
| `files` | `path TEXT PRIMARY KEY, sha256 TEXT NOT NULL` | Skips unchanged files on re-index (`0/22` parsed in `8.8ms` when cached) |
| `symbols` | `id, file, name, kind, start_line, end_line, body_hash` | `kind`: `module \| class \| function \| test` |
| `edges` | `src_id, dst_id, edge_type, source` | `edge_type`: `import \| call \| inherit \| fixture \| dynamic_cov`; `source`: `static \| dynamic` |
| `test_history` | `test_id, last_status, fail_count, avg_duration_ms, last_run_sha` | Feeds deterministic ranking and risk-weighted safety-net sampling |

---

## Quickstart

### 1. Install & Index

```bash
git clone https://github.com/anushkaaa26/impactlens.git
cd impactlens
python3 -m venv .venv && source .venv/bin/activate
pip install -e .

# Index static AST symbol graph into .impactlens/graph.duckdb
impactlens index --repo .

# Optional: run pytest with dynamic_context="test_function" to map dynamic_cov edges
impactlens cov-index --repo .
```

### 2. Select, Run & Mutate Against a Commit Range

```bash
# Compute impacted tests, shortest reasoning paths & fallback status as JSON
impactlens select --base HEAD~1 --head HEAD --json

# Run selected tests + risk sample and isolate order-dependent flakes automatically
impactlens run --base HEAD~1 --head HEAD

# Generate up to 8 diff-scoped AST mutants across 5 operators and evaluate kills
impactlens mutate --base HEAD~1 --head HEAD --eval
```

### 3. Diff-Scoped AST Mutation Operators (`mutator.py`)

Only AST nodes located inside `git diff -U0` changed line hunks are mutated, re-parsed cleanly per mutant for 1-bug isolation, and balanced round-robin up to 8 mutants per commit:

| Operator | Mutation Rule | Guardrails |
| :--- | :--- | :--- |
| `compare_flip` | `== ↔ !=`, `< ↔ <=`, `> ↔ >=` | Skips type annotations & decorators |
| `binop_swap` | `+ ↔ -`, `* ↔ //` | Preserves valid Python AST |
| `int_off_by_one` | `n → n + 1` | Excludes `bool` subclass of `int` |
| `bool_flip` | `True ↔ False` | Isolated per-mutant re-parse |
| `return_none` | `return <expr> → return None` | Skips existing `return None` no-ops |

---

## Mutation-Gated Test Generation

`impactlens/generator.py` identifies changed production functions with **0 covering tests** and enforces a strict 3-stage deterministic acceptance gate before accepting any LLM-drafted test (`OPENAI_API_KEY` or `GROQ_API_KEY`, or deterministic `DRY_RUN` when unset):

1. **AST Verification Gate:** Confirms the test calls the target function directly, contains assertions, and never mocks, patches, or shadows the function under test.
2. **3× Isolation Determinism Gate:** Executes the candidate test 3 consecutive times in isolation (`timeout = 2.0s`).
3. **Diff-Scoped Mutation Gate:** Runs the candidate against AST mutants produced by `mutator.py` on the target function and rejects tautological tests that kill `0` mutants.

```bash
impactlens generate --base HEAD~1 --head HEAD --json
```

---

## Benchmark Methodology & Results

`benchmark/run_bench.py` clones a target repository into an isolated temporary workspace and replays consecutive commits sequentially across **5 strategies**:

```bash
impactlens bench --repo . --commits 20 --out benchmark/results/impactlens_self_bench.json
```

### Measured Self-Benchmark Run (`benchmark/results/impactlens_self_bench.json`, `is_sample: false`)

Measured across commit `5a7b710b → df0daec0` (`17` total tests, `4` diff-scoped mutants):

| Strategy | % Tests Selected | Mutant Recall | CI Time Saved | Indexing Overhead |
| :--- | :---: | :---: | :---: | :---: |
| **Full Suite** | `100.0%` | `100.0%` | `0.0%` | `0.0 ms` |
| **Same-file Heuristic** | `11.8%` | `100.0%` | `95.4%` | `0.0 ms` |
| **pytest-testmon** | `23.5%` | `100.0%` | `35.7%` | `0.0 ms` |
| **ImpactLens (Static Only)** | `11.8%` | `100.0%` | `94.8%` | `53.2 ms` |
| **ImpactLens (Hybrid + Risk Sample)** | `100.0%`\* | `100.0%` | `0.0%`\* | `437.9 ms` |

> \*Note: Because the risk-weighted safety net guarantees `max(15, 5% of unselected)` tests, suites smaller than ~20 tests naturally saturate to `100%` when risk sampling is enabled (`--no-risk-sample` selects `4/17 = 23.5%`). On larger suites (`500+` tests, modeled in [sample_benchmark.json](./web/public/data/sample_benchmark.json) with `"is_sample": true`), the `max(15, 5%)` safety net keeps selection at `~6–10%`.

---

## FastAPI Control Plane & Vercel Dashboard

### Local Full-Stack Mode

```bash
# Terminal 1: FastAPI Control Plane
uvicorn impactlens.api:app --reload --port 8000

# Terminal 2: Next.js Dashboard
cd web && npm install && npm run dev
```

API endpoints exposed by `impactlens/api.py`:
- `GET /health` — Index status & DuckDB table counts
- `GET /graph` — Indexed symbols, edges, and historical failure counts
- `GET /select?base=HEAD~1&head=HEAD` — Live impacted tests, reasoning paths & uncovered functions
- `GET /benchmark` — Benchmark tearsheets from `benchmark/results/` (or `sample_benchmark.json`)

### Live Deployment & Vercel Setup

**Live Dashboard:** **https://impactlens-lyart-ten.vercel.app**

The Next.js frontend in `web/` runs serverless on Vercel with zero backend dependencies (automatically rendering `Sample Tearsheet` data from `web/public/data/sample_benchmark.json` when FastAPI is offline):

1. Import `https://github.com/anushkaaa26/impactlens` in [Vercel](https://vercel.com/new) (or deploy `web/` directly via `vercel --prod`).
2. Set **Root Directory** to `web`.
3. Keep Framework Preset as **Next.js** (`npm run build`).
4. *(Optional)* Add `NEXT_PUBLIC_API_URL` pointing to a hosted FastAPI instance to activate the `Live API` badge.

---

## GitHub Action PR Reporter

[`.github/workflows/impactlens.yml`](./.github/workflows/impactlens.yml) runs on every pull request with `fetch-depth: 0`, restores cached `.impactlens/` & `.coverage`, runs `impactlens select` and `impactlens run`, and posts an auto-updating Markdown PR comment listing impacted tests, hop distances, shortest reasoning paths, skipped counts, and fallback triggers.

---

## Honest Limitations

ImpactLens documents its exact failure modes—including dynamic `getattr`/`importlib`/monkeypatching blind spots, embedded Jinja/SQL strings, cross-process I/O configs, and equivalent mutants—in **[LIMITATIONS.md](./LIMITATIONS.md)**.
