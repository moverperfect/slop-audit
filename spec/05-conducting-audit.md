## 5. Conducting an audit (operational walkthrough)

### 5.1 Prerequisites before Day 1

Before the audit begins, the assessor must have:

- Read access to the target repository (clone or remote read)
- A defined branch and date range for assessment
- A written statement from the client identifying the codebase as representative of their current AI-assisted development practice
- Confirmation from the client that the codebase contains no material the assessor cannot legally inspect (export-controlled cryptography, regulated personally identifiable information without appropriate contractual cover, classified material)
- A working copy of this methodology (`spec/dimensions/00-quick-reference.md`, `01-*.md`–`18-*.md`, `spec/04-compliance-frameworks.md`, `spec/05b-live-execution-playbook.md`, `spec/06-slop-report-template.md`) and a Layer 1 tool: either the portable Rust binary (`slop-audit-rs`, built from `tools/slop-audit-rs/` on `main`) or the canonical Python CLI (`slop-audit-l1` in `tools/l1_analyzer/`). Use `slop-audit-l1` whenever the audit needs `--since`/`--until` date ranges, `--timeout > 300s`, `--format json`, `L1.18p`, or expanded live runners (Gradle/Ant/Bazel/jtreg, supplied JaCoCo/Coverlet, Microsoft.Testing.Platform, JS/TS monorepos, `node --test`, or pytest collection repair).
- **Explicit `L1.21` exclusion for general audits:** Do **not** run `L1.21` (`--honest-code` / `--honest-code-clauses`) during a general Slop Audit unless the client has explicitly adopted the Honest Framework. (`slop-audit-rs` excludes `L1.21` automatically.)
- Approximately 5 working days blocked on the calendar with no other commitments
- **A 30-minute interview slot scheduled with the client's technical lead**, to be held no later than end of Day 3. Two Layer 3 markers in Section 4 require direct conversation with the technical lead to score: dimension 4.16 Marker 5 (the team's list of things the AI is bad at, with reasons) and dimension 4.17 Marker 3 (the worst part of the codebase and the plan for it). These markers cannot be scored from artifacts alone because their evidence is in the team's working knowledge, not in the repository. The assessor should send the two interview prompts to the technical lead with the audit kick-off email so the lead has time to prepare a considered answer rather than an improvised one.

### 5.2 Day 1. Scoping and Layer 1 mechanical pass

**Morning (3–4 hours)**

- Clone the repository locally with **full git history** (never `--depth 1`; initialize submodules individually so a single private submodule cannot abort the clone; on Windows use `core.autocrlf=false`) and record the exact branch and pinned commit SHA.
- Run a fast structural preview first (`--no-exec`) if the build environment is not yet ready, then provision the target runtime and disposable local services (Postgres, Redis, MySQL/MariaDB, or SQL Server — see `spec/05b-live-execution-playbook.md`) and run the full Layer 1 panel **with live execution enabled** (without `--no-exec`). Static indicators run automatically before any test suite so test artifacts cannot pollute static readings.
- Separate **Pass 0 baseline passability (`L1.20a`)** from **5× repeat determinism (`L1.20b`)**, disclose the exact repeat-ordering mechanism (`shuffled`, `seeded`, `scheduler-varied`, or `unspecified`), and classify any unmeasured live metric cleanly as a harness limit (`OURS`), platform/environment hold (`HOST`, such as Windows-only WPF/WinForms on a Unix host or GPU/GUI blockers), or project build failure (`PROJECT`) rather than faking `0%` or `0/5`.
- Generate the Layer 1 quantitative panel (`--tsv` or `--format json` plus human table) and verify `L1.21` was not included.
- Record any git anomalies (missing commits, force-pushes, history rewrites) and review directory layout (production code, tests, config, docs).

**Afternoon (3–4 hours)**

- Note the slop signal count from Layer 1 and the resulting overall pattern classification
- Sketch a working hypothesis for which Layer 2 dimensions are most likely to be absent based on what Layer 1 surfaced (this hypothesis is for prioritization only and must not be allowed to bias the Layer 2 scoring)
- Build a per-dimension inspection plan: which files to inspect for each dimension, in what order
- Confirm the time budget for Days 2 and 3 against the per-dimension time estimates in Section 4

**Day 1 deliverable.** The Layer 1 panel as a complete page, plus the per-dimension inspection plan as a working document.

### 5.3 Day 2. Layer 2 and Layer 3 — dimensions 4.1–4.9

The assessor walks through the first nine dimensions in order, starting with the 5-minute kill check and disqualifier in `spec/dimensions/00-quick-reference.md` and then completing the Layer 2 mechanical inspection and Layer 3 specified qualitative markers from each dimension file (`spec/dimensions/01-*.md`–`09-*.md`). Each dimension is scored *absent*, *partial*, *present*, or *not applicable* (where justified, e.g., `4.4` on single-tenant systems, `4.8`/`4.9` when absent by design) with at least one cited `file:line` artifact. The assessor records the score, the evidence, the Layer 3 marker outcomes, and one to three sentences of qualitative assessment per dimension. Time budget is 30 to 90 minutes per dimension (roughly 7 to 10 hours across nine dimensions; split across an extra half-day if the codebase exceeds 150k LOC).

If a dimension cannot be scored within its time budget because the codebase does not yield clear evidence, the assessor records this as an explicit limitation in the Slop Report and proceeds. Spending more than the time budget on a single dimension is a sign that either the dimension is genuinely ambiguous (rare) or that the assessor is doing **Layer 4 / Phase 1** architectural analysis disguised as Phase 0 (common). The latter is forbidden.

**Day 2 deliverable.** Nine completed dimension entries (Layers 2 and 3) with scores, `file:line` evidence, and qualitative assessment.

### 5.4 Day 3. Layer 2 and Layer 3 — dimensions 4.10–4.18 (plus tech-lead interview)

Same procedure as Day 2 for dimensions `4.10` through `4.18` (noting `4.18` scores *not applicable* on headless backends/libraries with no UI). Complete the scheduled 30-minute technical-lead interview no later than end of Day 3 to score `4.16` Marker 5 and `4.17` Marker 3. End of Day 3 produces a complete 18-dimension scorecard.

**Day 3 deliverable.** Eighteen completed dimension entries; the Layer 2 and Layer 3 body of the Slop Report is now complete in raw form.

### 5.5 Day 4. Report writing and Layer 4 flagged findings

**Morning (3 hours)**

- Convert the raw Layer 1 panel and 18-dimension Layer 2/3 scorecard into the Slop Report template (`spec/06-slop-report-template.md`), observing the compliance-claim rules in `spec/04-compliance-frameworks.md` (six formally claimed frameworks vs. additional cited controls; never claim off-code compliance or FFIEC/SIG).
- Write the executive summary: the Layer 1 slop-signal count (`X of M` measured out of 20) and pattern classification, the Layer 2/3 dimension counts by score band (`N = 18 − Not Applicable`), the mandatory repository-ownership sentence (`spec/06-slop-report-template.md §6.4`), and the three to five most consequential absences.
- Complete Part IV (Methodology Notes): pinned commit SHA, branch, date range, tool name and version (`slop-audit-rs` or `slop-audit-l1`), methodology commit hash, explicit confirmation that `L1.21` was excluded, and any `n/a` runtime failure classes (`OURS`/`HOST`/`PROJECT`).

**Afternoon (3 hours)**

- Complete **Part III (Layer 4 flagged-for-follow-up observations)**. During Days 2 and 3, the assessor will notice deeper architectural patterns (inheritance hierarchies, hidden state, mocks-as-substitutes, application caches compensating for unindexed queries). Record these here, **without scoring**, as candidates for Phase 1 architectural review.
- Cross-check that no Layer 2 or Layer 3 dimension score has been influenced by a Layer 4 observation.
- Final pass: grammar, citations, file paths, evidence quotes.

**Day 4 deliverable.** A complete draft of the Slop Report, ready for client debrief.

### 5.6 Day 5. Debrief, SOC 2 evidence extract, and Phase 1 scoping

**Morning (2–4 hours)**

- Walk the client's technical lead and CIO through the Slop Report; field questions on individual dimension scores and show cited evidence files live in the IDE.
- Distinguish *findings* from *recommendations*: the Slop Report records facts and thresholds only, never remediation plans.
- If SOC 2 Type I or Type II is in scope, compile the **SOC 2 Technical-Controls Evidence Extract** (~2 hours mechanical inverse mapping per `spec/06-slop-report-template.md §6.3`), applying the fixed roll-up rules and including the mandatory *Controls Not Evaluated* scope boundary.

**Afternoon (3 hours)**

- Use the audit findings to draft the **Escape Pod Proposal** (identifying one greenfield candidate module scoped for an 8 to 12 week Phase 1 build) and the **Self-Service Gap Analysis** (identifying business-user requests that cannot safely be supported until specific absent dimensions are remediated).

**Day 5 deliverable.** Complete Phase 0 package (Slop Report, optional SOC 2 Technical-Controls Evidence Extract, Self-Service Gap Analysis, and Escape Pod Proposal).

### 5.7 Common time-budget and execution failures

The 5-day budget is tight. The most common reasons it overruns:

1. **Layer 4 creep during Days 2 and 3.** The assessor finds an architectural flaw, gets absorbed, and spends two hours investigating instead of logging a Part III observation and moving on. Enforcing this boundary is the single largest schedule protection in the methodology.
2. **Codebase larger than 250,000 LOC.** The 5-day budget assumes a mid-size codebase. Larger codebases require an extended budget (typically 7 to 10 days) or a deliberate scope reduction to a representative subset.
3. **History rewrites, shallow clones, or missing local services.** Shallow clones (`--depth`) break `L1.1`–`L1.7`; missing Postgres/Redis/MySQL or unconfigured Windows hosts (for WPF/WinForms C#) cause avoidable `L1.19`/`L1.20` degradation. Validate clone depth and runtime prerequisites on Day 1 morning using `spec/05b-live-execution-playbook.md`.
4. **Suite timeouts or host contention during `L1.20`.** Running heavy suites concurrently or hitting the default `300s` per-run cap wastes hours; run authoritative determinism checks serially on a quiet host and raise `--timeout` on `slop-audit-l1` when justified.
5. **Client unavailability for Day 3 interview or Day 5 debrief.** Confirm both slots during prerequisites.

---

