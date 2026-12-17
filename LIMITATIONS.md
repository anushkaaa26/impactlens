# ImpactLens Limitations & Failure Analysis

ImpactLens is built on a core principle: **selective test execution is an optimization problem, not an oracle**. Every test-selection engine trades a small amount of completeness risk for CI speed unless backed by deterministic fallbacks. This document details the known blind spots of ImpactLens and how the engine bounds their blast radius.

---

## 1. Dynamic Python Blind Spots (Static Graph)

Python's runtime dynamism allows control and data flow that cannot be reconstructed purely from AST parsing (`impactlens/indexer.py`):

| Dynamic Mechanism | Why Static AST Misses It | ImpactLens Mitigation | Residual Risk |
| :--- | :--- | :--- | :--- |
| `getattr(obj, name)()` / `setattr()` | Target attribute name may be computed at runtime from strings or config. | Unresolved dynamic calls emit `*::<method>` wildcard edges when static attribute name is literal; `cov-index` (`dynamic_cov`) captures observed runtime execution. | Computed string dispatch (`getattr(obj, f"handle_{kind}")`) cannot be resolved statically and relies on prior `dynamic_cov` runs or the 5% risk sample. |
| `importlib.import_module(mod_name)` / plugin entry points | Module dependencies are string values loaded dynamically rather than `import` statements. | `dynamic_cov` captures executed lines per test once a full baseline run exists; module-level registry changes trigger `fallback_full_suite = True`. | Brand-new dynamically loaded plugins added without touching existing imports or tests may be missed until `cov-index` refreshes. |
| Runtime `monkeypatch` / `unittest.mock.patch` / global mutators | Patching alters call targets or shared module state outside explicit lexical call edges. | `runner.py` isolates order-dependent shared-state flakes by re-running failed tests individually (`pytest <nodeid>`). | Tests that pass only under specific global monkeypatch side effects may still require full-suite runs when fixtures or shared helpers change. |
| Embedded DSLs (Jinja2 templates, raw SQL strings, regex registries) | Template tags (`{{ render_badge() }}`) or SQL triggers inside string literals are opaque to Python's `ast` module. | Non-`.py` config/workflow edits or module-level string constant edits trigger `fallback_full_suite = True`. | Editing an inline SQL or template string *inside* a Python function body appears as `body_only` and assumes existing `dynamic_cov` / caller edges already link the executing test. |

---

## 2. Cross-Service, Environment, and I/O Config Edits

ImpactLens tracks Python symbols and a curated set of Python build/test configuration files (`conftest.py`, `pyproject.toml`, `setup.cfg`, `setup.py`, `requirements*.txt`, `pytest.ini`, `tox.ini`, `.github/workflows/*`).

- **External data & fixtures (`.json`, `.yaml`, `.sql`, `.env`, Dockerfiles):** Edits to external fixture payloads, environment variables, or service schemas do not produce Python AST symbol diffs. Unless listed in critical fallback paths or dynamically loaded by an edited Python module, ImpactLens cannot infer which tests read a specific `.yaml` or `.csv` file without runtime filesystem tracing (e.g., `strace` / `fanotify` / `sys.monitoring` I/O hooks).
- **Subprocess & multi-service boundaries:** Calls across HTTP, gRPC, Redis, or spawned subprocesses break in-process `coverage.py` tracing (`dynamic_context = "test_function"`). A test hitting a separate server process will not register `dynamic_cov` lines executed inside that worker process unless coverage subprocess combining is configured.
- **Database / time / network nondeterminism:** Any test whose pass/fail depends on wall-clock time, external APIs, or unseeded randomness cannot be reliably modeled as deterministic impact.

---

## 3. Mutation Testing & Equivalent Mutants

ImpactLens uses a diff-scoped AST mutator (`impactlens/mutator.py`) capped at **8 mutants per commit** across **5 operators** (`compare_flip`, `binop_swap`, `int_off_by_one`, `bool_flip`, `return_none`) for both benchmark recall scoring and the `generator.py` acceptance gate:

- **Equivalent mutants:** Some syntactically valid AST mutations preserve exact observable semantics (for example, changing `x >= 0` to `x > 0` when `x == 0` yields the same fallback branch, or mutating a debug counter / cache capacity integer that only affects performance). Equivalent mutants deflate measured mutant kill rates even when tests are thorough.
- **Cap trade-off (`max_mutants = 8`):** Capping at 8 mutants per commit keeps benchmark replay and PR gate latency bounded to seconds, at the cost of sampling only a subset of changed lines on large multi-hundred-line PRs.
- **Coverage vs. assertion gap in `generator.py`:** Passing the mutation gate guarantees a drafted test detects *at least one* injected bug on the target function, not that it verifies every edge case or specification invariant.

---

## 4. Coverage Staleness & Cold-Start Behavior

- If `.coverage` is missing or stale (generated many commits ago), `dynamic_cov` edges may omit newly added code paths or retain deleted lines until `impactlens cov-index` is refreshed.
- When `module_level` code or critical config files change, ImpactLens deliberately disables pruning (`fallback_full_suite = True`) rather than risking silent regression escapes.
- For all other commits, the **risk-weighted safety-net sample** (`max(15, 5% of unselected)`) provides probabilistic protection weighted toward historically failing, high-churn, and fixture-heavy tests—not a formal 100% soundness guarantee.
