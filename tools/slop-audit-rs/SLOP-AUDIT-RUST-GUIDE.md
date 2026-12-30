# Running a Full Slop Audit (Using the Rust CLI for Layer 1)

**Scope:** Complete Phase 0 Slop Audit — Layer 1 (automated via `slop-audit-rs` `v0.3.0`, or `slop-audit-l1` for complex multi-module/Gradle/monorepo/MTP suites), Layer 2 (mechanical inspection across all 18 regulatory-compliance dimensions), Layer 3 (specified qualitative markers), and Slop Report / SOC 2 evidence assembly.  
**Explicitly Excluded:** `L1.21` (`--honest-code` / `--honest-code-clauses`), the optional Honest Framework–specific conformity check.  
**Standard & Methodology Repo:** [slopaudit.org](https://slopaudit.org) · [github.com/openhonest/slop-audit](https://github.com/openhonest/slop-audit) (Apache-2.0)  
**Detailed Runtime Recipes:** [spec/05b-live-execution-playbook.md](../../spec/05b-live-execution-playbook.md)

---

## 1. What the Full Slop Audit Is

The **Slop Audit** is an open, reproducible audit standard that scores an existing production codebase across **four nested layers** and **18 enterprise and regulatory compliance dimensions**.

Two facts define how it works:

- **It is not a static-only checker.** Layer 1 pairs structural analysis (abstract syntax tree parsing and git history) with **live execution** of the repository's own unmodified test suite. Layers 2 and 3 inspect real security, compliance, operational, and lifecycle artifacts in the codebase (plus a short technical-lead interview) to produce audit-grade evidence backed by exact `file:line` citations.
- **It is not a style linter or an "AI detector."** It never grades formatting or whether code looks human- or machine-written. Every layer measures either an objective precondition of exhaustive behavioral verifiability or a documented control threshold mapped to named regulatory and industry frameworks.

### The Four-Layer Model (What You Run in a Full Audit)

| Layer | Name | How It Runs | In Scope for This Audit? |
|---|---|---|---|
| **Layer 1** | Quantitative panel (git history, AST, and live test execution) | Automated via **`slop-audit-rs`** (20 indicators `L1.1`–`L1.20`, `L1.18b`, and 4 additive checks). | **Yes** — run via Rust binary (skip optional `L1.21`). |
| **Layer 2** | Mechanical artifact inspection across 18 dimensions (`4.1`–`4.18`) | Assessor inspects code, configs, CI, and infrastructure against `spec/dimensions/01-*.md`–`18-*.md`; scores `PRESENT`, `PARTIAL`, `ABSENT`, or `NOT APPLICABLE` with `file:line` citations. | **Yes** — core regulatory compliance inspection. |
| **Layer 3** | Specified qualitative judgment | Assessor scores 3–5 explicit rubric markers per dimension (including two technical-lead interview markers). | **Yes** — completed alongside Layer 2. |
| **Layer 4** | Architectural synthesis | Senior architectural observations (hidden couplings, domain fit). | **Flag only** — record observations in Part III without scoring or altering Layer 2/3 grades. |

### What to Skip: `L1.21` (Honest Framework Conformity)

Do **not** run **`L1.21`** (`--honest-code` / `--honest-code-clauses`). That check is an opt-in, 19-clause strict conformity gate specific to the Honest Code and Honest Framework standards. It is **not** part of the general Slop Audit, **not** part of the 18 regulatory compliance dimensions, and **not** included in `slop-audit-rs` (it exists only as an opt-in flag on the Python reference CLI). Running `slop-audit-rs` automatically excludes `L1.21`.

### Compliance Framework Scope (Read Carefully)

Per `spec/04-compliance-frameworks.md`, the 18 dimensions formally claim mappings to **six core frameworks**: **NIST SP 800-53** (18/18), **SOC 2 Trust Services Criteria** (11/18), **OWASP** (ASVS / API Top 10 / SAMM, 3/18), **DORA** (3/18), **CIS Benchmarks** (2/18), and **CNCF** (2/18). Individual dimension files also cite specific controls in **OSFI B-13** (10/18), **ISO/IEC 25010** (4/18), **NI 31-103** (2/18), **SEC Reg S-P / Rule 17a-4**, **FINRA Rule 3110**, **PCI-DSS**, **PIPEDA**, **GDPR**, **Quebec Law 25**, and **Section 508 / EN 301 549 / AODA / WCAG**.

A dimension citing a framework means its `file:line` evidence answers what an auditor asks for that control. A Slop Audit measures the codebase and supplies technical-control evidence; it does **not** cover off-code organizational controls (HR background checks, vendor management, physical security) and is not a substitute for an external compliance attestation.

---

## 2. Prerequisites Before Day 1

1. **Full git clone of the target repository** (do **not** use `--depth 1`; `L1.1`–`L1.7` require full commit history). Confirm the target branch, commit SHA, and assessment date range.
2. **Local copy of the Slop Audit methodology specs** (contains all 18 dimension rubrics and the report template):
   ```bash
   git clone https://github.com/openhonest/slop-audit.git
   ```
   Key files you will use throughout the audit:
   - `spec/05-conducting-audit.md` — full operational walkthrough
   - `spec/05b-live-execution-playbook.md` — cross-language live test-execution, coverage, local-service, and randomization recipes
   - `spec/dimensions/00-quick-reference.md` — 1-page kill-check & disqualifier lookup sheet
   - `spec/dimensions/01-entitlement.md` through `18-ux-from-code.md` — detailed Layer 2/3 rubrics
   - `spec/06-slop-report-template.md` — fixed Slop Report and SOC 2 evidence extract templates
3. **Schedule a 30-minute technical-lead interview** (to occur no later than end of Day 3). Two Layer 3 markers cannot be scored from code alone and require direct answers from the technical lead:
   - **Dimension 4.16, Marker 5:** The team's concrete list of things AI coding tools are bad at in this codebase, with reasons.
   - **Dimension 4.17, Marker 3:** What the team considers the worst part of the codebase and their concrete plan for it.
   Send both prompts in the kick-off email so the technical lead can prepare considered answers.
4. **Calendar budget:** Plan **~5 working days** for a mid-size codebase (`50k–250k` LOC), or `7–10` days for larger repositories.

---

## 3. Day 1 — Run Layer 1 Using the Rust Binary (`slop-audit-rs`)

`slop-audit-rs` is a single, self-contained native executable with all nine `tree-sitter` C grammars (`python`, `rust`, `c`, `java`, `typescript`, `csharp`, `javascript`, `ruby`, `go`) statically linked. It requires no Python and no install, is validated equal to the canonical Python `l1_analyzer` on static/git checks, runs live tests by default, and never runs `L1.21`.

### 3.1 Download Prebuilt `v0.3.0` Binaries (Recommended) or Build From Source

> **Version note:** Use **`v0.3.0`** (or newer). The older `v0.2.0` release (`2026-08-14`) was an early 16-row static snapshot lacking `L1.12`–`L1.14`, `L1.18`, `L1.18b`, live `L1.19`/`L1.20`, `--no-exec`, and `--version`.

**Option A — Download prebuilt `v0.3.0` binary (fastest, zero Rust install):**  
Release page: <https://github.com/openhonest/slop-audit/releases/tag/v0.3.0>

*macOS (Apple Silicon / arm64):*
```bash
curl -LO https://github.com/openhonest/slop-audit/releases/download/v0.3.0/slop-audit-rs-aarch64-macos
curl -LO https://github.com/openhonest/slop-audit/releases/download/v0.3.0/SHA256SUMS
shasum -a 256 -c SHA256SUMS --ignore-missing
chmod +x slop-audit-rs-aarch64-macos && mv slop-audit-rs-aarch64-macos slop-audit-rs
xattr -d com.apple.quarantine ./slop-audit-rs 2>/dev/null || true
./slop-audit-rs --version   # prints: slop-audit-rs 0.3.0
```

*Linux (`x86_64` static musl — zero libc dependencies):*
```bash
curl -LO https://github.com/openhonest/slop-audit/releases/download/v0.3.0/slop-audit-rs-x86_64-linux-musl
curl -LO https://github.com/openhonest/slop-audit/releases/download/v0.3.0/SHA256SUMS
sha256sum -c SHA256SUMS --ignore-missing
chmod +x slop-audit-rs-x86_64-linux-musl && mv slop-audit-rs-x86_64-linux-musl slop-audit-rs
./slop-audit-rs --version   # prints: slop-audit-rs 0.3.0
```

*Windows (PowerShell, `x86_64`):*
```powershell
Invoke-WebRequest -Uri https://github.com/openhonest/slop-audit/releases/download/v0.3.0/slop-audit-rs-x86_64-windows.exe -OutFile slop-audit-rs.exe
.\slop-audit-rs.exe --version
```

**Option B — Build from source** (requires Rust `cargo` and a C compiler):
```bash
git clone https://github.com/openhonest/slop-audit.git
cd slop-audit && git checkout v0.3.0
cd tools/slop-audit-rs
cargo build --release
./target/release/slop-audit-rs --version
```

### 3.2 When to Use `slop-audit-l1` (Python) Instead for Live Execution

`slop-audit-rs` covers all 26 canonical rows on standard single-project repositories. Switch to the canonical Python CLI (`uv run slop-audit-l1 /path/to/target-repo` in `tools/l1_analyzer/`, still **without** `--honest-code`) if the target repository uses any of the following:
- **Java:** Gradle, Ant, Bazel, make+jtreg, multi-JDK projects, or Maven projects without JaCoCo already configured in `pom.xml` (`slop-audit-rs` supports Maven with preconfigured JaCoCo only).
- **C# / .NET:** Microsoft.Testing.Platform (MTP), multi-project solution fallbacks, or test projects without `coverlet.collector` pre-installed.
- **TypeScript / JavaScript:** Workspace monorepos (pnpm/yarn/Turborepo), Vitest suites with failing tests (requires `--coverage.reportOnFailure`), `node --test` shuffling, pinned Node versions (`.nvmrc`/`.node-version`), or React `.tsx` files where JSX parsing matters for `L1.15`/`L1.18`.
- **Audit options:** Date-range filtering (`--since`/`--until`), custom suite timeouts (`--timeout > 300`), or `--format json`.

### 3.3 Execute the Full Layer 1 Panel (With Live Tests)

Before running live tests, provision any local services the suite requires (disposable local Postgres, Redis, MySQL/MariaDB, or SQL Server — see [spec/05b-live-execution-playbook.md](../../spec/05b-live-execution-playbook.md) for isolation recipes) and ensure the repository's dependencies are installed. Then run from the repository root (**do not pass `--no-exec`** for a complete audit):

```bash
# Human-readable Layer 1 panel (stdout = panel, stderr = live timing log)
./target/release/slop-audit-rs /path/to/target-repo | tee layer1-panel.txt

# Tab-separated export for spreadsheets / report tables
./target/release/slop-audit-rs /path/to/target-repo --tsv > layer1-panel.tsv

# Optional: override auto-detected primary language in a polyglot repo
# Keys: python, rust, c, java, typescript, csharp, javascript, ruby, go
./target/release/slop-audit-rs /path/to/target-repo --lang typescript | tee layer1-panel.txt
```

*Notes on execution behavior:*
- **Static checks always finish before tests run**, so coverage artifacts written by your test runner never contaminate dead-code or duplication readings.
- **Progress prints to `stderr`** (`[slop-audit] L1.18 started` / `took 0.4s`), keeping `stdout` clean for redirection.
- **Separate Pass 0 baseline (`L1.20a`) from repeat flakiness (`L1.20b`):** Run the target test suite once in default order first (or read the baseline result) so non-hermetic baseline failures (missing services/keys/broken tests) are never conflated with randomized-order flakiness (`L1.20b`). Disclose the exact repeat-ordering mechanism (`shuffled`, `seeded`, `scheduler-varied`, or `unspecified`).
- **Fast structural preview only:** If you want an immediate static/git reading before setting up the target's build environment, run with `--no-exec` first, then re-run without `--no-exec` once the test toolchain is ready so `L1.19` (exercised coverage) and `L1.20` (5× randomized repeat passability) are captured.

### 3.4 Runtime Tools Needed for Live `L1.19` and `L1.20`

`slop-audit-rs` invokes the repository's native build and test toolchain on `PATH` (hardcoded `300`-second timeout per suite run; use `slop-audit-l1 --timeout N` if a large suite needs longer). Full per-language flags, cache isolation, Windows WPF/WinForms recipes, and environment-hold rules live in [spec/05b-live-execution-playbook.md](../../spec/05b-live-execution-playbook.md):

| Language | `slop-audit-rs` Coverage (`L1.19`) | `slop-audit-rs` Determinism (`L1.20`) | Extra Tool / Note |
|---|---|---|---|
| **Python** | `coverage.py` branch | `pytest --randomly-seed` | `pip install coverage pytest-randomly` (for collection errors/workspaces, use `slop-audit-l1`) |
| **Rust** | `cargo llvm-cov` (region) | 5× `cargo test` (`scheduler-varied`) | `cargo install cargo-llvm-cov` |
| **JS / TypeScript** | Native Vitest/Jest or `c8` | Vitest / Jest `--seed` | Never wrap Vitest in `c8`; for monorepos, failing Vitest suites, or `node --test`, use `slop-audit-l1` |
| **C#** | `dotnet test --collect:"XPlat Code Coverage"` | 5× `dotnet test` (`scheduler-varied`) | Requires `coverlet.collector`; for MTP, Windows WPF/WinForms, or supplied Coverlet, use `slop-audit-l1` |
| **Java** | `mvn test jacoco:report` | Maven Surefire random | Requires Maven + JaCoCo in `pom.xml`; for Gradle/Ant/Bazel or supplied JaCoCo, use `slop-audit-l1` |
| **Go** | `go test -coverprofile` (statement) | `go test -shuffle` | Built into Go |
| **Ruby** | SimpleCov `:branch` | RSpec `--order rand` / Minitest `--seed` | Requires `simplecov` enabled in test helper |
| **C** | `Makefile` + `gcov`/`lcov` (line) | Honest `n/a` | Requires `lcov` |

If any required tool is missing or a suite times out, `slop-audit-rs` fails loud—printing `n/a` and the exact reason rather than faking a zero.

### 3.5 What the 26 Layer 1 Rows Tell You (and How They Feed Layer 2)

`slop-audit-rs` emits **26 canonical rows** (`Healthy`, `Not Healthy`, `Slop`, or `n/a`):

- **Git history & rework (`L1.1`–`L1.7`):** `doc-only-commits`, `code-only-commits`, `mixed-commits`, `doc-line-ratio`, `delete-add-ratio`, `net-negative-commits`, `high-delete-commits`.
- **Test & automation gates (`L1.8`–`L1.11`):** `test-to-prod-ratio`, `pre-commit hooks`, `CI/CD pipelines`, `containerization`.
- **Code hygiene & secrets (`L1.12`–`L1.17`):** `dead-code`, `duplication`, `secret-scan`, `type-escapes`, `trailing-whitespace`, `god-files`.
- **Finite-testability core (`L1.18`, `L1.18b`, `L1.18p`, `L1.19`, `L1.20`):** external mutable-state ratio (`L1.18`), finite vs. unbounded state bounds (`L1.18b`), promiscuous state mutation (`L1.18p`), live branch/decision-space coverage (`L1.19`), and 5× randomized-order test determinism (`L1.20`).
- **Additive structural checks:** `abs-paths`, `path_cover`, `thread_surface`, `interleaving_robustness`.

Use Day 1 afternoon to map Layer 1 warning signs onto your Day 2–3 inspection plan (for prioritization only—never let Layer 1 bias a Layer 2 score):
- `L1.14` secret hits → inspect **4.7 Configuration & secrets** immediately.
- `L1.10` / `L1.9` absent → inspect **4.10 CI/CD** and **4.16 SDLC with AI safeguards**.
- `L1.11` absent → inspect **4.11 Containerization**.
- `L1.5` low delete/add, `L1.12` dead code, `L1.17` god-files → inspect **4.17 Tech debt management**.
- `L1.3` low mixed commits / `L1.4` low doc lines → inspect **4.15 Live documentation**.
- `L1.15` high type escapes → inspect **4.12 Dependency injection**.
- `L1.13` high duplication → inspect **4.14 Architectural philosophy**.

---

## 4. Days 2–3 — Layer 2 & Layer 3 Across All 18 Compliance Dimensions

Work through **Dimensions `4.1`–`4.9` on Day 2** and **Dimensions `4.10`–`4.18` on Day 3**, opening each dimension's spec file in `spec/dimensions/` as you go.

### Per-Dimension Procedure

1. **Run the 5-minute kill check & disqualifier first.** If a disqualifier is present, score **`ABSENT`** immediately, record the exact `file:line` evidence, and move to the next dimension.
2. **Execute the Layer 2 mechanical inspection** from the dimension's spec file (`spec/dimensions/XX-*.md`). Score **`PRESENT`**, **`PARTIAL`**, **`ABSENT`**, or **`NOT APPLICABLE`** (e.g., `4.4` on single-tenant systems, `4.8`/`4.9` if unused, `4.18` on headless backends/libraries) with at least one cited `file:line` or config artifact.
3. **Score the Layer 3 qualitative markers** (3–5 explicit markers per dimension) using the aggregation rule in the spec file. Include the technical-lead interview answers for `4.16` Marker 5 and `4.17` Marker 3.
4. **Enforce the time budget and Layer 4 boundary.** If you spot a deeper architectural flaw (Layer 4), log it in your Part III follow-up notes and **move on**—do not spend hours investigating it, and never let a Layer 4 note change a Layer 2 score.

### Complete 18-Dimension Regulatory Compliance & Quick-Reference Table

| # | Dimension (`spec/dimensions/`) | Core Threshold | Disqualifier (Scores `ABSENT`) | Key Regulatory / Compliance Mappings | Time |
|---|---|---|---|---|---|
| **4.1** | **Entitlement system** (`01-entitlement.md`) | Per-endpoint authz, deny-by-default, RBAC/ABAC, access logged | No authz beyond "is logged in" | SOC 2 `CC6.1`, `CC6.3`; NIST 800-53 `AC-2`, `AC-3`, `AC-6`; OSFI B-13 §4.3; NI 31-103 §11.1 | 60–90m |
| **4.2** | **Authentication** (`02-authentication.md`) | NIST SP 800-63B-4 AAL2, session binding, MFA, salted hashes | Plaintext passwords or hardcoded credentials in source | NIST 800-63B-4; SOC 2 `CC6.1`; OSFI B-13 §4.3; SEC Reg S-P; FINRA Rule 3110 | 60–90m |
| **4.3** | **Inter-service security** (`03-inter-service-security.md`) | Cryptographic verification (HMAC/mTLS/signed JWT) + replay protection | Plain HTTP between services with shared static API key | CISA Zero Trust v2.0; NIST 800-53 `SC-8`, `SC-23`; OSFI B-13 §4.4 | 60m (15m monolith) |
| **4.4** | **Multi-tenancy** (`04-multi-tenancy.md`) | Tenant context enforced at query layer; zero cross-tenant paths | Cross-tenant ID enumeration succeeds in test environment | SOC 2 `CC6.1`; OSFI B-13 §4.3; SEC Reg S-P Rule 248.30; PIPEDA §7; Quebec Law 25 | 75m (N/A single-tenant) |
| **4.5** | **Audit infrastructure** (`05-audit-infrastructure.md`) | Tamper-evident, structured, queryable who/what/when/where/outcome logs | No structured audit log (print/app logs only) | NIST 800-53 `AU-2`, `AU-3`, `AU-10`; SOC 2 `CC7.2`; OSFI B-13 §4.6; NI 31-103 §11.5; SEC Rule 17a-4 | 75–90m |
| **4.6** | **Rate limiting** (`06-rate-limiting.md`) | Per-endpoint sliding window, distributed state, `429` + `Retry-After` | No rate limiter, or protects only one endpoint | OWASP API Top 10 `API4`; NIST 800-53 `SC-5`; OSFI B-13 §4.4 | 60m |
| **4.7** | **Configuration & secrets** (`07-configuration-secrets.md`) | Zero secrets in source/history; env/vault-injected; rotatable | `L1.14` Slop (`≥3` secrets) or any confirmed hardcoded credential | NIST 800-53 `SC-12`, `SC-28`, `IA-5`; SOC 2 `CC6.1`, `CC6.7`; OSFI B-13 §4.4; CIS; PCI-DSS Req 3.5 | 30–45m (uses `L1.14`) |
| **4.8** | **Caching** (`08-caching.md`) | Tiered TTLs, explicit invalidation, cache keys include tenant/user | Cache key omits tenant or user identifier (cross-context leak) | NIST 800-53 `SC-28`; SOC 2 `CC6.1`; GDPR Art. 32 | 45–60m (N/A no cache) |
| **4.9** | **Notifications** (`09-notifications.md`) | Async event-driven delivery with queue, retry, and DLQ | Synchronous in-request notifications blocking responses | NIST 800-53 `SI-4`, `CP-2`; SOC 2 `CC7.4`, `A1.2`; OSFI B-13 §4.5 | 45m (N/A none) |
| **4.10** | **CI/CD** (`10-cicd.md`) | Automated test, build, deploy, security scan with gating (`≥5` pipelines) | Zero pipelines; manual deploys only | NIST 800-53 `SA-11`, `SA-15`, `CM-3`; SOC 2 `CC8.1`; OSFI B-13 §4.7; NIST SSDF `PW.7`/`PW.8`/`PS.1`; DORA | 45m (uses `L1.10`) |
| **4.11** | **Containerization** (`11-containerization.md`) | Multi-stage builds, non-root, health checks, dev/prod/test configs | No containerization at all | NIST SP 800-190; CIS Docker & K8s Benchmarks; NIST 800-53 `SA-11`, `SI-7`; CNCF | 30–45m (uses `L1.11`) |
| **4.12** | **Dependency injection** (`12-dependency-injection.md`) | Explicit registration, lifecycle management, swappable contracts | Global singletons everywhere; no swappability | NIST 800-53 `SA-11`; ISO/IEC 25010 (Maintainability / Testability) | 45–60m |
| **4.13** | **Pattern sophistication** (`13-pattern-sophistication.md`) | Diverse battle-tested patterns chosen for problem fit | One pattern cargo-culted everywhere regardless of context | NIST SP 800-160; ISO/IEC 25010 (Maintainability) | 60–75m |
| **4.14** | **Architectural philosophy** (`14-architectural-philosophy.md`) | Coherent articulated philosophy consistently reflected across modules | No coherent style; each module looks improvised independently | NIST SP 800-160; ISO/IEC 25010 (All quality characteristics) | 75m |
| **4.15** | **Live documentation** (`15-live-documentation.md`) | Docs updated with code (`L1.3` mixed commits `≥12%`); current within 90d | Docs reference functions or classes that no longer exist | NIST 800-53 `SA-5`, `CM-3`; SOC 2 `CC2.1`; DORA; ISO/IEC 26514:2022 | 45–60m (uses `L1.3`/`L1.4`) |
| **4.16** | **SDLC with AI safeguards** (`16-sdlc-ai-safeguards.md`) | Spec-before-code, BDD-first, real-time review, automated quality gates + **Lead interview (Marker 5)** | No spec files, no pre-commit hooks, no quality gates | NIST 800-53 `SA-3`, `SA-8`, `SA-11`; SOC 2 `CC8.1`; OSFI B-13 §4.1.3; DORA; ISO/IEC 12207:2017 | 60m |
| **4.17** | **Tech debt management** (`17-tech-debt-management.md`) | Active deletion (`L1.5 ≥60%`), routine net-negative commits, unreachable `<1%` (`L1.12`) + **Lead interview (Marker 3)** | Pure accumulation (`L1.5 <15%` OR `L1.12 >5%`) | NIST 800-53 `CM-8`, `SA-15`; SOC 2 `CC7.1`; ISO/IEC 25010 | 30m (uses `L1.5`–`L1.7`, `L1.12`, `L1.17`) |
| **4.18** | **UX from code** (`18-ux-from-code.md`) | Lighthouse / Core Web Vitals pass, WCAG 2.2 accessibility, `<7` elements per primary view | Lighthouse `<50` OR zero accessibility attributes anywhere | NIST 800-53 `AC-8`, `SI-11`; Section 508; EN 301 549; AODA; WCAG 2.2; Quebec Law 25 | 45m (N/A no UI) |

---

## 5. Days 4–5 — Produce the Slop Report and Compliance Deliverables

### 5.1 Assemble the Slop Report (`spec/06-slop-report-template.md`)

Follow the fixed structure in `spec/06-slop-report-template.md` (typically 20–30 pages including evidence excerpts):

1. **Executive Summary (1 page):** Layer 1 slop-signal count, Layer 2 pattern classification (`Structured` / `Mixed` / `Unstructured`), counts of `PRESENT` / `PARTIAL` / `ABSENT` out of `N = 18 − (Not Applicable count)`, the 3 most consequential absences, and one recommended next step.
2. **Part I — Quantitative Panel (1 page):** Paste the full 25-row Layer 1 output from `slop-audit-rs`.
3. **Part II — Per-Dimension Scorecard (12–18 pages):** One entry per dimension (`4.1`–`4.18`) with score, industry threshold, cited `file:line` evidence, 1–3 sentences of qualitative assessment, observed failure mode (or 1-sentence `NOT APPLICABLE` justification).
4. **Part III — Flagged for Follow-Up (1–3 pages):** Un-scored Layer 4 architectural observations (pattern observed, files, why it warrants deeper review). Confirm zero Layer 4 observations influenced any Layer 2 score.
5. **Part IV — Methodology Notes (1 page):** Branch, commit SHA, date range, LOC in scope, commit count, any runtime limitations (`n/a` rows from `slop-audit-rs`), and methodology commit hash.
6. **Appendix — Verbatim Evidence Excerpts:** Quoted source/config excerpts with `file:line` headers so every score is independently inspectable.

Keep the Slop Report strictly **factual and non-recommendatory** ("Dimension X is absent; threshold is Y; evidence at `file:line`"). Separate remediation recommendations into follow-on scoping documents.

### 5.2 Extract the SOC 2 Technical-Controls Evidence Package (Optional, ~2 Hours)

If SOC 2 Type I/II is in scope, re-key your Part II dimension scores into a standalone **SOC 2 Technical-Controls Evidence Extract** using `spec/06-slop-report-template.md §6.3`:

- **Inverse map** dimensions to Trust Services Criteria (`CC6.1`, `CC6.3`, `CC6.7`, `CC7.1`, `CC7.2`, `CC7.4`, `CC8.1`, `CC2.1`, `A1.2`).
- Apply the fixed roll-up rules:
  - **Substantially compliant:** All bearing dimensions score `PRESENT` and evidence satisfies AICPA TSC thresholds.
  - **Partially compliant:** At least one bearing dimension scores `PARTIAL`, or a non-primary bearing dimension scores `ABSENT` while others score `PRESENT`.
  - **Non-compliant:** The control's primary driver scores `ABSENT` (e.g., `4.1` for `CC6.1`/`CC6.3`; `4.10`/`4.16` for `CC8.1`), or no bearing dimension scores `PRESENT`.
- Include the mandatory **Controls Not Evaluated** section stating clearly which organizational/non-code SOC 2 controls lie outside a codebase audit.

### 5.3 Day 5 Debrief

Walk the technical lead and executive sponsor through the Slop Report live (showing cited files in the IDE where helpful). Keep findings separate from remediation proposals; if running a full Phase 0 engagement, follow the debrief with the Self-Service Gap Analysis and Escape Pod Proposal (`spec/05-conducting-audit.md §5.6`).

---

## 6. Quick Troubleshooting Checklist

- **Shallow git clone?** Re-clone without `--depth 1` before running `slop-audit-rs`, or `L1.1`–`L1.7` will be invalid.
- **Wrong language detected in a polyglot repo?** Pass `--lang <key>` explicitly to `slop-audit-rs`.
- **Missing `L1.19` or `L1.20` reading?** Check the `details` column—`slop-audit-rs` names the exact missing tool or timeout (`300s` cap per suite run).
- **Secrets in `L1.14`?** `slop-audit-rs` never prints raw secret values—only file, line, rule name, and redacted shape excerpt, separating production hits from test-fixture hits so you can verify them safely in Dimension `4.7`.
- **Verify `L1.21` was not run:** Confirm your Layer 1 panel ends at `interleaving_robustness` (26 rows total) with no `--honest-code` / `L1.21` section attached.
