# Live Test-Execution Playbook for Layer 1 (`L1.19` and `L1.20`)

This operational playbook captures practical, cross-language execution rules for running unmodified third-party test suites reliably during a Slop Audit (`L1.19` decision/branch coverage and `L1.20` 5× randomized-order test determinism) across Linux, macOS, and Windows hosts.

It applies whether you drive Layer 1 with the canonical Python reference (`slop-audit-l1`) or the portable Rust binary (`slop-audit-rs`). Where `slop-audit-rs` lacks a specialized multi-module or fallback runner (such as Gradle, Ant, Bazel, JS/TS monorepos, `node --test`, or Microsoft.Testing.Platform in C#), switch to `slop-audit-l1` for live execution while keeping `L1.21` (`--honest-code`) disabled unless auditing an Honest Framework codebase.

---

## 1. Non-Negotiable Measurement & Target-Integrity Rules

1. **Zero-edit target integrity.** Never edit the audited repository's source files, tests, build configs, or lockfiles, never disable failing tests, and never inject undeclared runtime dependencies into the repository tree. Place all audit instrumentation (coverage agents, init scripts, custom reporters, shufflers, runtime configs) in an isolated per-job scratch directory, and confirm `git status` and tracked-file digests remain unchanged after the run.
2. **Always run static checks before live execution.** Test suites write build outputs, `.gcda` profiles, and rendered coverage HTML (for example, Ruby SimpleCov writing source snapshots) into the working tree. Running `L1.1`–`L1.18b` and all static checks *before* any test command ensures test artifacts never pollute dead-code, duplication, or mutable-state readings. (Both `slop-audit-l1` and `slop-audit-rs` enforce this order.)
3. **Separate "suite failed" from "harness failed."** A suite that executes and reports failing assertions is a valid empirical reading, not a harness error. Classify every repository run into one of four explicit outcomes:
   - **Measured:** All static checks plus live coverage (`L1.19`) and five repeat runs (`L1.20`) completed with verified test execution.
   - **Suite ran, reading missing:** Tests executed, but coverage collection or repeat accounting failed (points to a collector or harness limitation — report `n/a` with the exact error, never `0%` or `0/5`).
   - **Stopped by harness limit:** Exceeded timeout, memory/cgroup ceiling, or disk guard (attribute to harness capacity, never to the target repository).
   - **Environment hold / did not run:** Missing external prerequisite, platform mismatch, or genuinely unbuildable commit (record the exact command, file, and decisive error).
4. **Never trust exit code `0` alone.** Verify four facts on every live run:
   - Non-zero tests actually executed (reject empty or all-skipped runs).
   - Executed test identities match between baseline and every repeat pass (accounting separately for setup/`beforeAll` hook aborts).
   - Randomized repeats actually produced distinct execution orders (a silently ignored seed or orderer must be flagged, not reported as shuffled).
   - Coverage reports contain non-zero valid targets and zero silent instrumentation errors (for example, Coverlet `Mono.Cecil` warnings, JaCoCo class-ID mismatches, or `c8` reporting zero branches on worker-thread runners).
5. **Share one runner configuration between `L1.19` and `L1.20`.** Both stages must resolve the exact same project root, interpreter/JDK/SDK/Node runtime, build wrapper, test directory, and runner flags. Divergent code paths between coverage and repeat execution are the primary cause of contradictory readings on the same checkout.

---

## 2. Host, Environment, Cache, and Local-Service Hygiene

- **Clone full history and initialize submodules individually.** Never use `--depth 1` (shallow clones break `L1.1`–`L1.7` git history and `git describe --tags` during builds). Avoid blind `git clone --recurse-submodules`, which aborts the entire clone if one private submodule returns 404; instead clone full history and run `git submodule update --init --recursive -- <path>` per submodule. On Windows, clone with `git -c core.autocrlf=false` so fixture checksum tests do not break on line-ending conversion.
- **Allowlist child environment variables.** Running a third-party test suite executes untrusted code. Build child environments from an explicit allowlist of toolchain, locale, proxy, cache, and loopback-service variables—never forward the auditor's full shell or wildcard prefixes (`NPM_CONFIG_*`, `BUNDLE_*`) that can leak registry tokens or cloud credentials.
- **Isolate caches and use a short private temp directory.**
  - Redirect tool caches into per-job scratch (`XDG_CACHE_HOME`, `UV_CACHE_DIR`, `PIP_CACHE_DIR`, `GRADLE_USER_HOME`, `-Dmaven.repo.local`, `npm_config_cache`, `npm_config_store_dir`, `YARN_CACHE_FOLDER`, `BUN_INSTALL_CACHE_DIR`, `COREPACK_HOME`, `NODE_COMPILE_CACHE`, `NX_CACHE_DIRECTORY`, `PLAYWRIGHT_BROWSERS_PATH`, `NUGET_PACKAGES` with a mandatory trailing path separator, `NUGET_HTTP_CACHE_PATH`, `DOTNET_CLI_HOME`).
  - Pass `-Djava.io.tmpdir=<scratch>` in both `MAVEN_OPTS` and `GRADLE_OPTS` (the JVM ignores `TMPDIR`).
  - Keep `TMPDIR` / `TESTINGPLATFORM_PIPE_DIRECTORY` short enough that full Unix socket paths stay **≤ 103 bytes** (.NET Microsoft.Testing.Platform appends a 32-character pipe name and aborts with exit `-6` if exceeded).
- **Disable persistent daemons and noisy banners.** Always set `--no-daemon` (Gradle), `MSBUILDDISABLENODEREUSE=1`, `DOTNET_NOLOGO=1`, `DOTNET_CLI_TELEMETRY_OPTOUT=1`, `DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1`, `DOTNET_CLI_UI_LANGUAGE=en-US`, and `COREPACK_ENABLE_DOWNLOAD_PROMPT=0`.
- **Provision disposable local services without contaminating host databases.**
  - Missing local Postgres, Redis, MySQL/MariaDB, or SQL Server services silently crush branch coverage via fixture setup errors.
  - Prefer disposable per-job Unix-socket instances (`initdb --auth-local=trust --auth-host=reject` + `pg_ctl -o "-k <dir> -c listen_addresses="`; `redis-server --port 0 --unixsocket <sock> --save "" --appendonly no`) or loopback-isolated containers (`--network none` anchor + `--network container:<anchor>` with `--tmpfs`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`).
  - Supply host, port, user, and password variables only—do **not** hardcode `DATABASE_URL`, `POSTGRES_DB`, or `MYSQL_DATABASE`, which breaks frameworks (such as Django) that create their own test databases.
- **Prevent host contention and orphan processes.** Heavy parallel suites cause false flakiness and OOM kills under host contention. Gate authoritative determinism runs on quiet CPU load, available memory, and free disk headroom; run each untrusted command in its own process group (`start_new_session=True` + `killpg` / Linux subreaper + cgroup v2 / Windows `taskkill /T`); budget setup, coverage, and each repeat seed separately; and never pass `-q` or `--silent` flags that hide decisive build errors.

---

## 3. Per-Language Live Execution & Coverage Recipes

### Python (Linux & macOS)

- **Environment & install cascade (into project-local `.venv`, never `--system`):**
  1. Read `requires-python` (PEP 621), `python_requires`, or Poetry version bounds. Reject root `pyproject.toml` files missing `[project].name` unless `[tool.uv.workspace]` is declared.
  2. Set `UV_BUILD_CONSTRAINT` to a constraint file pinning `setuptools<81` (prevents legacy `pkg_resources` import failures during editable builds).
  3. Try in order: `uv sync --all-extras --all-groups` → `uv sync --all-extras` → `uv pip install -e ".[dev,test,tests]"` → `".[dev]"` → `"."` → `-r requirements-dev.txt` → `-r requirements.txt` (re-installing `pytest` after `uv sync` if synced out). Flat script repos with no package metadata still get `pytest` in `.venv` and import from the repo root.
- **Coverage & pytest execution:**
  - Install `coverage>=7,<8` into a scratch `--target` directory prepended to `sys.path` rather than mutating the repo's `.venv`.
  - Run with `PYTHONHASHSEED=<seed>`, `PYTHONDONTWRITEBYTECODE=1`, and `coverage.Coverage(branch=True, config_file=False, ...)`, omitting `.venv/`, `site-packages/`, `tests/`, and `conftest.py` (when testing an installed wheel, pass `python -I` and point `source` at the wheel directory instead).
  - Pass `--no-cov` if the project's `addopts` activates `pytest-cov` (avoids dual tracers while preserving `pytest-env` and other native options). Use `--continue-on-collection-errors` so one optional-dependency test file does not abort the entire suite.
  - Apply repairs **only on observed symptoms**: add `-s` only on stdin-capture errors; add `--import-mode=importlib` only on dotted missing test packages (never blindly, as it breaks bare sibling imports); drop custom-`conftest`-rejected flags cleanly; fall back to `tests/` or per-folder collection on whole-tree `INTERNALERROR`.
  - Filter out transient deleted files and unrendered Jinja/Cookiecutter `.py` templates before generating the JSON coverage report.
- **Massive suites & stdlib monkeypatching:**
  - For very large suites that OOM in a single process, collect one inventory (`--collect-only`), generate one global permutation per seed, and execute fixed-size batches (e.g., `16,000` tests per subprocess) under an RSS/cgroup cap, verifying the inventory hash in every batch.
  - Bind observer stdlib functions (`open`, `getrusage`, `os.replace`, `os.fsync`, `hashlib.sha256`, `time.clock_gettime_ns`) at driver import time *before* importing `coverage` or target code so test monkeypatches cannot break receipt writing.

### Java (Maven, Gradle, Ant, Bazel)

- **JDK discovery:** Probe installed JDKs (LTS first: 17, 21, 25, 11, 8) against `<java.version>`, `<release>`, and `org.gradle.jvmargs` flags (for example, `-XX:+UseCompactObjectHeaders` requires JDK 25+). Export all installed `JAVA_8_HOME`..`JAVA_26_HOME` variables for Maven Enforcer checks, and export `ANDROID_HOME`/`ANDROID_SDK_ROOT` if present. Always prefer repo wrappers (`./gradlew`, `./mvnw`).
- **Build & compile:**
  - **Gradle:** `./gradlew testClasses --no-daemon --continue -Dorg.gradle.configuration-cache=false -Pkotlin.compiler.execution.strategy=in-process` (Android library fallback: `compileDebugUnitTestSources`).
  - **Maven:** `./mvnw -B test-compile -fae`; if sibling modules require packaged JARs, fall back to `./mvnw -B install -DskipTests -fae -am`.
- **Coverage (JaCoCo `0.8.15`/`0.8.16`):**
  - Supply a digest-verified JaCoCo runtime agent via `-javaagent:<agent>=destfile=<exec>,append=true` (add `inclnolocationclasses=true` for Robolectric/sandbox classloaders) and **disable the project's own JaCoCo plugin** (`-Djacoco.skip=true` in Maven; `jacoco.enabled = false` in a Gradle init script) so two agents never collide.
  - In Gradle init scripts, set `outputs.upToDateWhen { false }` and `outputs.doNotCacheIf(...) { true }` so cached runs do not skip measurement.
  - Generate XML reports per compiled-class directory or partition duplicate internal class names across modules (JaCoCo CLI aborts on duplicate `.class` definitions or bytecode-mismatch warnings).
  - For headful AWT/Swing suites on headless Linux, run under private authenticated `Xvfb` with `-Djava.awt.headless=false`. For long classpaths exceeding `ARG_MAX`, package a manifest-only `dependencies.jar`. For massive parameterized suites, disable Gradle HTML/XML test report generation to prevent daemon heap exhaustion.
- **Tooling note:** `slop-audit-rs` currently supports Maven projects with JaCoCo already configured in `pom.xml`. Use `slop-audit-l1` for Gradle, Ant, Bazel, make+jtreg, multi-JDK step-down, or Maven projects without a preconfigured JaCoCo plugin.

### C# / .NET (Linux, macOS, and Windows Server)

- **SDK & solution discovery:** Run Arcade (`eng/common/dotnet.sh` / `.cmd`) if present and prioritize `<repo>/.dotnet` first; match the lowest installed SDK major ≥ the highest `<TargetFramework>` (`netN.0`). Pass an explicit `.sln` or test `.csproj` to avoid `MSB1011`.
- **Restore & build:** Cascade `dotnet restore -p:NuGetAudit=false` → add `-p:EnableWindowsTargeting=true` on Unix → add public Azure DevOps engineering feed if Microsoft internal test packages are referenced. On case-sensitive Linux filesystems, check for lowercase `Directory.packages.props` and pass `-p:DirectoryPackagesPropsPath=<path>`.
- **VSTest vs. Microsoft.Testing.Platform (MTP) & Coverlet:**
  - Inspect evaluated MSBuild properties (including inherited `Directory.Build.props`) for `TestingPlatformDotnetTestSupport` / `UseMicrosoftTestingPlatformRunner`. Passing VSTest `--collect:"XPlat Code Coverage"` to an MTP project fails with `MTP0001`.
  - For reliable cross-framework branch coverage (VSTest, xUnit v2/v3, MTP, TUnit), run digest-verified `coverlet.console.dll` (`--exclude "[<test_assembly>]*" --format cobertura --format json`) and scan output for silent `Mono.Cecil` / `BadImageFormatException` instrumentation errors. Never reuse binaries after an interrupted Coverlet run (in-place IL instrumentation may leave them corrupted).
- **Windows Server stratum (WPF / WinForms / `.NET Framework`):**
  - WPF and WinForms desktop apps cannot execute on Unix; omitting a Windows host silently hides a distinct stratum of C# software.
  - On modern `.NET` WPF/WinForms, invoke Coverlet with a `desktop.runtimeconfig.json` declaring both `Microsoft.NETCore.App` and `Microsoft.WindowsDesktop.App`.
  - On legacy `.NET Framework` (`net462`/`net48`), build with Visual Studio Build Tools + Windows SDK, emit **portable PDBs** (Coverlet cannot parse Windows PDBs), cap MSBuild parallelism (`-m:2`/`-m:4`), keep `--TestCaseFilter` batches ≤ 27,500 UTF-16 chars (Windows `CreateProcess` 32,767 limit), and guard NUnit `[Explicit]` cases with `<ExplicitMode>None</ExplicitMode>` or negative `NUnit.Where` exclusions.
- **Tooling note:** `slop-audit-rs` runs plain `dotnet test --collect:"XPlat Code Coverage"` (requiring `coverlet.collector` in the project). Use `slop-audit-l1` for harness-supplied Coverlet, MTP, multi-SDK probing, or per-project solution fallback.

### TypeScript / JavaScript (Node, pnpm/yarn/npm/bun, Monorepos)

- **Runtime & package manager:** Select the **oldest** installed Node (via `fnm`/`nvm`) satisfying `.node-version`, `.nvmrc`, or `engines.node` (newer majors frequently break older suites). Detect package manager from `packageManager` first, then lockfile. For `pnpm 10+/12`, try `--no-frozen-lockfile --config.dangerouslyAllowAllBuilds=true` and fall back to plain `--no-frozen-lockfile` if `onlyBuiltDependencies` conflicts.
- **Runner-specific coverage traps:**
  - **Vitest:** **Never wrap Vitest with `c8`**—Vitest runs tests inside worker threads/forks, so `c8` measures only the runner shell and reports `0` branches. Drive Vitest's own `@vitest/coverage-v8` (exact version match to installed `vitest`) or `@vitest/coverage-istanbul` (which also avoids rare negative branch counts in `ast-v8-to-istanbul`), and **always pass `--coverage.reportOnFailure`** (without it, a single failing test suppresses the entire coverage report).
  - **Turborepo / workspace monorepos:** Discover tasks via `turbo run test --dry=json`, run per-package with `--continue --concurrency=1 --only --force`, and merge per-package `coverage-final.json` via `istanbul-lib-coverage` (`CoverageMap.merge()`).
  - **Jest:** Prefer `--maxWorkers=2 --workerIdleMemoryLimit=1536MB` over `--runInBand` to recycle worker memory. When batching with `--runTestsByPath`, merge per-batch V8 `coverage-final.json` through `istanbul-lib-coverage` rather than summing raw branch IDs.
  - **Mocha / `node --test` / Jasmine:** Wrap with `c8` (`--reporter=json-summary`), excluding test directories; for Mocha `--delay`, wrap `Mocha.prototype.run` via `--require`.
  - **Bun:** Native `bun test --coverage` emits line hits only (no branch counters); use an `istanbul-lib-instrument` `--preload` plugin for true branch coverage.
  - **Playwright / Electron:** Run under `Xvfb`; for Electron `app.asar` V8 coverage, set `NODE_V8_COVERAGE`, extract executed bundles, blank missing `sourceMappingURL` lines with equal-length spaces to preserve UTF-16 offsets, and run `c8 report`.
- **Tooling note:** `slop-audit-rs` inspects root `package.json` only and supports Vitest/Jest/c8 without `--coverage.reportOnFailure`, monorepo discovery, or `node --test` shuffling. Use `slop-audit-l1` for monorepos, Vitest suites with failing tests, `node --test`, or pinned Node versions.

### Rust, Go, Ruby, and C

- **Rust:** `cargo llvm-cov --json` (`L1.19`, reports **region** coverage on stable Rust; branch coverage requires nightly `-Zcoverage-options=branch`) and 5× `cargo test --quiet` (`L1.20`, scheduler/thread-varied). Pass `--cargo-arg` in `slop-audit-l1` for workspace scoping.
- **Go:** `go test ./... -covermode=set -coverprofile=...` (`L1.19`, reports **statement** coverage via `go tool cover -func`) and 5× `go test ./... -shuffle=<seed> -count=1` (`L1.20`). Reject profiles where `[build failed]`/`[setup failed]` prevented test execution.
- **Ruby:** Resolve `rbenv`/`asdf`/`mise` shims; `L1.19` reads SimpleCov `coverage/.resultset.json` (requires `SimpleCov.enable_coverage :branch` in the project's test helper; delete stale `.resultset.json` before running); `L1.20` runs 5× `bundle exec rspec --order rand:<seed>` or `TESTOPTS=--seed=<seed> bundle exec rake test`.
- **C:** Best-effort `L1.19` via `Makefile` (`test`/`check` target) + `gcov`/`lcov` (**line** coverage); `L1.20` has no universal C randomizer and returns honest `n/a`.

---

## 4. Separating Baseline Failures (`L1.20a`) From Order-Dependence (`L1.20b`)

A raw `0/5` repeat score conflates two completely different failure modes:

- **`L1.20a` — Hermetic baseline passability (Pass 0):** Does the unmodified test suite pass once in its default order on a clean checkout with standard local services provisioned? Failing Pass 0 exposes non-hermetic tests (live external network calls, undocumented host state, missing credentials, or broken upstream tests).
- **`L1.20b` — Conditional repeat / order-independence:** Given a suite that passed Pass 0 cleanly, does it pass all five randomized or varied-order repeat runs? Failures here expose genuine shared mutable state leaking between tests, race conditions, or timing flakiness.

Always record Pass 0 status (`baseline_pass`, exit code, failure count) alongside the five repeat runs, and **always disclose the exact repeat-ordering mechanism**:

| Disclosure Label | Meaning | Typical Runners | Key Gotcha |
|---|---|---|---|
| **`shuffled`** | Explicit case-, method-, or file-order permutation with verified distinct orders across seeds. | `pytest-randomly` / collection shuffle, Maven Surefire + Jupiter, Gradle Jupiter, JUnit 4 `PanelShuffle`, Vitest `--sequence.shuffle`, Jest 29+ `--randomize`, Mocha `--require` hook, Bun `--randomize`, Jasmine `--random`, Go `-shuffle`, RSpec/Minitest. | **Gradle JUnit 4 trap:** Jupiter orderer properties silently do nothing on `junit-vintage` or TestNG—verify `junit-jupiter-engine` is active and assert observed order hashes differ. Disclose file-only shuffling (Jest ≤28, sharding) explicitly. |
| **`seeded`** | Deterministic seeded runner or seeded batch partitioner with verified distinct execution orders. | xUnit v3 MTP `--seed`, Windows VSTest seeded class batches, Node 26 `--test-randomize --test-random-seed`. | Node ≤22 rejects `--test-randomize`; Node 24 accepts it without shuffling; verify order hashes actually change. |
| **`scheduler-varied`** | Runner lacks native seed/shuffle CLI; repeats expose concurrency/timing flakiness via thread scheduling only. | Plain `dotnet test` (VSTest without partitioning), `cargo test`. | **Never report `scheduler-varied` as `shuffled`.** |
| **`unspecified`** | Legacy or fallback run whose logs did not record an order mechanism or order digest. | Manual / archival runs. | Flag explicitly in Methodology Notes. |

---

## 5. Legitimate Zero-Edit Environment-Hold Categories

When a repository cannot execute unmodified on a standard audit host, record it explicitly as an **environment hold** or **formal exclusion** (with exact command and error) rather than silently dropping it or scoring `0%`:

1. **Hardware / GPU / large external weights:** CUDA-only kernels, `CUDA_HOME` native builds, or multi-GB external ML/game asset dumps.
2. **OS-specific desktop frameworks & live GUI automation:** WPF/WinForms on Unix; interactive UI automation requiring Appium/FlaUI, installed MSIX packages, or modal desktop dialogs.
3. **Proprietary engines & mobile emulators:** Unity Editor projects, missing iOS/Android/Tizen workloads (`NETSDK1147`), or Android system-UI emulator suites.
4. **Unreleased or custom SDKs:** Pinned alpha SDKs, future boot-JDK requirements, or custom runtimes lacking a coverage collector.
5. **External credentials, private feeds, or third-party side effects:** Private submodules/artifact feeds, paid live LLM API keys, or tests containing hardcoded third-party OAuth tokens.
6. **Safety exclusions:** Offensive security/exploitation tools whose tests invoke live exploit payloads.
7. **No automated test suite:** Documentation builders, unasserted example scripts, or declaration-only type-check repositories (`tsc --noEmit` with zero runtime branches).
8. **Unsafe / non-listable custom runners:** Custom runners that ignore `--help`/`--list` and trigger destructive execution immediately.
9. **Broken upstream pins:** Commits that genuinely fail to compile or reference yanked dependencies.
10. **Host capacity limits (operational hold):** RAM, disk, or outer time-budget caps—always logged as a harness limit, never a defect of the audited repository.
