# l1_analyzer

The reference implementation of the twenty Layer 1 quantitative indicators (`L1.1` through `L1.20`), `L1.18b`, `L1.18p`, opt-in `L1.21` (22-clause Honest Code conformity), the additive checks, and the prove loops. It reads a repository and prints a panel: a grade, the finitely-testable share, each indicator's value and band, and (opt-in) generated proofs for the gaps it finds.

This is the canonical instrument. A separate Rust redistribution for portability lives at `../slop-audit-rs/` (parity on static/git checks for 26 rows including `L1.18p`; opt-in `L1.21`, scorecard grading, and the expanded multi-language runtime harnesses live here). See `../../spec/05b-live-execution-playbook.md` for full live-execution recipes.

## Install it

```
uv tool install --python 3.13 <path-to-this-directory>
```

**Name the interpreter.** Without `--python`, uv picks the newest one it can find, and on a machine carrying a FREE-THREADED build that is what it picks. tree-sitter's parsers ship abi3 wheels, abi3 wheels do not exist for free-threaded builds, and the source build then fails with `The limited API is not currently supported in the free-threaded build`. Any ordinary CPython 3.12 or later works; the free-threaded one does not. `requires-python` cannot express this, because the constraint is on the build rather than on the version.

## Run it

```
uv run slop-audit-l1 <repo>                      # the full panel, text
uv run slop-audit-l1 <repo> --format json        # machine-readable
uv run slop-audit-l1 <repo> --no-exec            # static only, skip the runtime indicators
uv run slop-audit-l1 <repo> --report ./out       # write <slug>.md and <slug>.html cards
```

Four commands operate on specific files or modules rather than running a whole-repository panel (plus `--node-for PATH` to query a path):

```
uv run slop-audit-l1 --honest-code <file> [more ...]         # L1.21 (22 clauses), built for a write hook
uv run slop-audit-l1 --facets <module> <tests>...            # closeable facets and the Silence index
uv run slop-audit-l1 --prove-facet <mod> <tests> <idx> <in> <prop> <why>
uv run slop-audit-l1 --call-map <module> [tests...]          # call-graph inspection
```

In its default `hook` format, `--honest-code` prints nothing when files are clean, prints what to change to stderr when violations exist, and exits `1` (it also exits `1` on violations under `--format text` and `--format json`). The panel commands need a directory and refuse a file; pointing one at a file's parent measures the directory, which is a different question.

Tests run with the dev extra: `uv run --extra dev pytest`.

## What it measures

- **L1.1 through L1.8** are `git log` ratios (doc-only, code-only, mixed commits, doc-line ratio, delete/add, net-negative, high-delete, test-to-production). Language-agnostic; supports `--since` / `--until`.
- **L1.9 through L1.11** are config-presence checks (pre-commit hooks, CI/CD, containerization).
- **L1.12 through L1.17** are source metrics via tree-sitter (dead code, duplication, secrets, type-escape density, trailing whitespace, god-file concentration), across `--lang {c, csharp, go, java, javascript, python, ruby, rust, typescript}` or `auto` (with TSX grammar dispatch on `.tsx`).
- **L1.18** mutable-state ratio, **L1.18b** the state-bounds classifier (which sets the scorecard grade below), and **L1.18p** promiscuous state mutation (Java, C#, TypeScript, Python).
- **L1.19** decision-space coverage and **L1.20** test determinism: the two runtime indicators. They execute the target's own suite.
- **Opt-in L1.21 (`--honest-code` / `--honest-code-clauses`):** 22-clause Honest Code / Honest Framework conformity check (18 multi-language tree clauses, 2 browser text clauses, 1 whole-repo clause, 1 undecidable; excluded from general audits unless explicitly requested).
- **Additive checks** reported alongside: `path_cover`, `thread_surface`, `absolute_paths` (hardcoded machine-specific paths), and, when the opt-in prove/race loops run, `coverage_proofs`, `interleaving_robustness`, `race`, and `proofs`.

## The grade

Verifiability first, by a published rule (`report.py`): any promiscuous state that drives a decision makes the code provably-not-exhaustively-testable, so the verdict is CANNOT and the grade is **F**. State the analyzer could not decide is **silence**, reported beside the grade and never inside it, because a state we did not read is not evidence about the audited code; above a silence floor of **52%** (`report.SILENCE_FLOOR = 0.52`) no grade is issued at all, so hiding state from the analyzer buys no letter rather than a good one. D is the COARSE verdict: a reaching partition that is finite and countable, but unordered and wider than a published bound. Boundary values cover a large ordered domain with a handful of tests and cover a large unordered one with none, which is why cardinality alone was never the test. No bound is configured at present (`report.UNORDERED_CLASS_BOUND` is `None`) because the measured distribution does not support one; see `../../research/candidates/silence-index-for-finite-testability.md`. When every piece of state is finitely testable and coverable the verdict is CAN, and the grade is A/B/C by hygiene (god-files and type-escapes weigh most). The finitely-testable percentage is a detail, not the tier: a 94%-clean codebase with one promiscuous decision-driver still grades F, because one such driver breaks exhaustive verification.

## Directory-insensitive by design

The two runtime indicators (L1.19, L1.20) run the target's suite under the **target's own runtime**, not whatever launched the analyzer, so the result depends only on the repository (see `../../spec/05b-live-execution-playbook.md` for full operational recipes and environment-hold handling):

| Language | Coverage (L1.19) | Determinism (L1.20) | Runtime it resolves |
|---|---|---|---|
| Python | `coverage.py` branch (`--continue-on-collection-errors`, arg/workspace repair) | `pytest-randomly` / collection shuffle | repo `.venv` (auto-detected) or `--python` |
| Rust | `cargo-llvm-cov` region (supports `--cargo-arg`) | `cargo test` (`scheduler-varied`) | rustup + `rust-toolchain.toml` |
| Go | `go test -cover` (statement) | `go test -shuffle` | `go.mod` toolchain |
| Ruby | SimpleCov branch (when wired) | RSpec / Minitest `--seed` | `rbenv` / `asdf` / `mise` shim |
| JS / TS | Native Vitest (`--coverage.reportOnFailure`) / Jest V8, or harness-supplied `c8` across monorepo manifest trees | Vitest, Jest (native/custom sequencer), `node --test` (Node 24+) | `fnm` / `nvm` via `.nvmrc`, `.node-version`, `engines.node` |
| Java | Harness-supplied JaCoCo `0.8.16` agent across **Maven, Gradle, Ant, Bazel, make+jtreg** | Surefire + Jupiter orderers, Gradle Jupiter / JUnit 4 vintage replay, Ant | `./mvnw`, `./gradlew`, multi-JDK step-down (`JAVA_8_HOME`..`JAVA_26_HOME`) |
| C# | Harness-supplied Coverlet (collector for VSTest + console driver for **Microsoft.Testing.Platform**) | `dotnet test` / MTP (`scheduler-varied` or seeded) | `global.json` multi-SDK probing + per-project fallback |
| C | Best-effort `Makefile` (`test`/`check`) + `gcov`/`lcov` (line) | Honest `n/a` (no universal C randomizer) | system `cc` / `make` / `lcov` |

Pass `--python PATH` to force the interpreter (for example a 3.11 target audited from a 3.12+ analyzer). Every measured result **names the runtime that ran it**, disambiguates child exit `124` from timeouts (`1124`), and when a toolchain, plugin, or dependency is missing returns `n/a` with the exact remedy rather than a fabricated number.

## Prove loops (opt-in, CLI-only)

These generate and run code, so they are explicit and need `ANTHROPIC_API_KEY`:

- `--prove` / `--race` locate concurrency hazards and generate tests that reproduce races (`interleaving_robustness`, `race`, `proofs`).
- `--prove-coverage-repo` / `--prove-coverage MODULE` locate uncovered decision branches (L1.19's own gaps) and generate one test per gap, run it under the target's runtime, and keep it only if it fails on its own assertion (a proven divergence). Missing-test generation exists for **Rust and Python**; `--coverage-repair-rounds N` caps the compiler/setup-error repair loop; `--prove-max` / `--prove-max-total` cap gaps; `--workers N` sets parallelism.

slop-audit proves the gap; it never writes into your test file. Adopting a surviving proof is your choice.

## Key flags

| Flag | Effect |
|---|---|
| `--lang` | Primary language (default `auto`). |
| `--since DATE` / `--until DATE` | Git history window for `L1.1`–`L1.7`. |
| `--indicators LIST\|all` | Run a specific subset of indicators (unknown tokens exit `2`). |
| `--python PATH` | Interpreter for the L1.19/L1.20 harness; defaults to auto-detecting the target's venv. |
| `--cargo-arg ARG` | Repeatable extra argument forwarded to Rust `cargo llvm-cov`. |
| `--no-exec` | Skip the runtime indicators (static panel only). |
| `--timeout N` | Seconds per test-suite execution (default `300.0`). |
| `--format {text,json,hook}` | Output format (`hook` is default for `--honest-code`). |
| `--report [DIR]` | Write `<slug>.md` and `<slug>.html` scorecard files. |
| `--gate` | Pass/fail pre-commit hook mode (optional ratchets: `--max-type-escapes`, `--max-honest-code`, `--max-thread-exposed`). |
| `--no-state-bounds` | Emit the frozen L1.18 set without `L1.18b`/`L1.18p`. |
| `--honest-code FILE...` / `--honest-code-clauses` | Opt-in `L1.21` 22-clause Honest Code conformity check (excluded from general audits). |
| `--facets` / `--prove-facet` / `--call-map` / `--node-for` | Single-module facet, call-graph, and path-query modes. |
| `--race` / `--prove` / `--prove-coverage-repo` / `--prove-coverage MODULE` | Opt-in race/coverage prove loops (`--prove-max`, `--prove-max-total`, `--coverage-repair-rounds`, `--workers`). |
| `--version` | Print package version and git build stamp (`1.0.0+g<sha>`). |
