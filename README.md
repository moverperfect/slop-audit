# Slop Audit Methodology

## About this fork

This is [moverperfect/slop-audit](https://github.com/moverperfect/slop-audit), maintained by
moverperfect. It is a fork of [openhonest/slop-audit](https://github.com/openhonest/slop-audit),
started at commit `81a4200` and synced through `4019cc0`. Apart from this section, the README is
upstream's, unchanged.

**Why it exists.** The Python reference analyzer (`tools/l1_analyzer`) gave wrong or missing
readings on a TypeScript web application audited on Windows. Some readings failed to run at all,
and some measured the wrong thing. This fork fixes those readings. Each fix is one commit, with a
test that fails without it. The commit messages explain the defect and the change; `git log
81a4200..` is the detailed record.

**What changed:**

- **Windows.** The suite runner starts `npx`, stops a hung suite, and reads output as UTF-8. git
  output and `package.json` are read as UTF-8 too. vitest's colour codes no longer reach a
  reported failure line.
- **What counts as production code.** Colocated test files (`price.test.ts`, `__tests__/`,
  `calc_test.go`) are recognised as tests. The headers of the Wrangler and Kontent.ai code
  generators mark their files as generated.
- **L1.15 type escapes.** For TypeScript, only `any` counts, outside declaration files, as the canon
  defines it. `unknown` no longer counts.
- **L1.10 CI/CD.** A deliberate methodology change: L1.10 counts which of six gates the pipelines
  run, not how many files they are spread over. The gates are build, test, static checks, security
  scan, deploy, and post-deploy verification. Healthy is 5 or 6, Not Healthy 1–4, Slop 0. Each
  step counts for the command it runs, never its name, so an echo-only pipeline counts for
  nothing. GitHub, GitLab, Jenkins and Azure Pipelines are read, including the Azure templates a
  pipeline includes. See `research/amendments/amendment-2026-11-13-l1-10-gate-categories.md`.
- **L1.11 containerization.** It reads n/a for an app deployed with Wrangler to Cloudflare Workers
  or Pages: a root `wrangler.toml`, `wrangler.json` or `wrangler.jsonc` with no Dockerfile or
  docker-compose.yml. That platform runs no container, so the row drops out of the hygiene score
  instead of grading Slop.
- **L1.18b state classifier, for JavaScript and TypeScript:**
  - It reads more of the language: `readonly` types, `as`/`satisfies`/`await`, loops, template
    literals, ternaries, object and array literals, arrow-function bodies and type queries.
  - It follows a value into this repository's own helpers, one level deep.
  - It treats package imports, platform globals and `new X(...)` as the boundaries they are.
  - It reads a key named by a constant as that constant. This applies in every language that can
    declare a binding that is never reassigned, so not in Python or Ruby.
- **The carried-value rule** (all languages). A state is no longer cleared as deciding nothing
  when its element is tested inside a loop, or when a value read from it is tested through a
  local.
- **Smaller fixes:** selecting indicators with `--indicators`, report naming, a percentage the
  scorecard printed for an unmeasured reading, the L1.20 failure line, a `/media` web path
  reported as a machine path, and a much faster walk past ignored `node_modules`.

**Not brought along.** The Rust port (`tools/slop-audit-rs`) has not been updated to match. Where
this fork changed the Python reference's rules, the port still reads the old ones. Only its
generated language tables were regenerated, where a commit changed the table they come from.

**License.** Apache License 2.0, as upstream; see `LICENSE`. In line with section 4(b), files
changed in this fork are modified from the original Slop Audit files. `git log 81a4200..` lists
each change and the files it touched.

**Matching the required checks locally.** Ubuntu pytest, cargo, in-tree parity, and gitleaks
gate a pull request. The commands, working directories, and the Windows `PYTHONUTF8=1` note
are in [CONTRIBUTING.md](CONTRIBUTING.md). The workflow files under `.github/workflows/`
remain the source of truth.

---

A **slop audit** is an open standard for measuring whether a codebase can be exhaustively verified, not just tested. Code coverage tells you how many lines a test executed. It cannot tell you whether verifying the code's behaviour is even possible. The Slop Audit measures that directly, through finite-testability indicators (mutable-state ratio, decision-space coverage, test determinism) and an eighteen-dimension compliance mapping. It is not a detector of AI-generated text and it is not a slang term.

The methodology is documents, and it is runnable by an assessor from those documents alone. Layer 1 is also a tool: twenty indicators over git history, source and the target's own test run, across nine languages, in a Python reference implementation and a single-file portable binary. [Jump to running it](#run-it-on-a-repo).

> ### ▶ Try it on your own code
> Paste any public GitHub repo at **[try.slopaudit.org](https://try.slopaudit.org)** and get its finite-testability scorecard in seconds. Nothing is installed, and your code is never executed.
>
> **What not running your tests costs the report.** Two of the twenty indicators need the suite to run, and this one does not run it. L1.19 reports how many decision points exist, not what fraction your tests reach. L1.20, test determinism, reports nothing at all. Everything else on the scorecard is static and complete.
>
> So the grade answers whether the code **can** be exhaustively verified, which is a property of how it is built. It does not answer whether it **is** verified, which is a property of your test suite. A repository with no tests at all can grade A here, and that is not a bug in the grade: the two questions are separate, and the first one is the one nobody else measures. Run the tool locally, without `--no-exec`, to answer the second.

**About.** The Slop Audit is an open, reproducible measurement instrument that scores an existing production codebase across eighteen enterprise production readiness dimensions, mapped to six compliance frameworks (see `spec/04-compliance-frameworks.md`), calibrated to detect the failure modes of AI-generated code at deployment scale. Four-layer judgment model, runnable by a trained assessor from these documents alone. It is one of the three open standards governed by the Open Honest Foundation, alongside the Honest Framework and MÉTRON. It is not a social-media account, a band, or a slang term. By **Adam Zachary Wasserman** ([ORCID](https://orcid.org/0009-0002-8865-6583), [OSF](https://osf.io/user/8t64r)), founder of the [Open Honest Foundation](https://openhonest.org).

**Companion standard.** [Honest Framework](https://github.com/openhonest/honest-framework) is the other half of the same idea, pointed the other way. The Slop Audit measures whether a codebase can be exhaustively verified; the Honest Framework is the architectural discipline that makes the answer yes by construction: no Big State, pure-function dispatch tables in place of classes, no hidden state. The connection is not thematic, it is mechanical. L1.18 measures the mutable state the framework's rules forbid, and L1.19 measures the decision space those rules keep finite. A codebase built to the framework scores well on the audit because the audit measures what the framework eliminates. Read the audit first if you have inherited a codebase and need to know what you have; read the framework first if you are writing one and want to avoid needing the audit.

**Companion instrument.** [Umbra](https://github.com/openhonest/umbra) applies the same discipline at the level of a single module and its tests: it reports what a test suite is structurally unable to see and proves each gap with a real failing test, across six languages. Where the Slop Audit scores a whole codebase, Umbra is the module-level tool you point at the code an assistant just wrote.

## The third consumer: an agent, mid-edit

The two readers above are a trained assessor working through the documents, and someone pasting a repository into the web form. There is a third, and it is the one this standard is being built toward.

Guardrails on AI-written code are inspection. They run after the model has produced its output and sort the good from the bad, and the generator is untouched, so tomorrow it writes the same defect again. Deming's rule is that you cannot inspect quality into a product. You have to build it in.

A slop audit is the other thing. It measures **how the code is built** rather than judging what came out. Can its state be enumerated? Is every decision branch reachable by a test? Does the suite give the same answer twice? Those are properties of the process, and a process can be brought under control.

So the unit under control is not the team's quarterly practice. **It is the agent's edit loop, and every write to a file is a sample.** A file audits in under a second, which is fast enough to return a corrective signal while the code is still being written, and a signal that arrives at the moment of writing is the only one we have seen change behaviour.

Two properties this places on the tool, both of which are requirements rather than niceties. The output has to be deterministic instruction an agent can act on without interpretation. And a run that finds nothing new must be **byte-identical** to the last one, because a number that moves when nothing changed is noise an optimizer will climb.

That work is in progress and is not yet part of the standard. What exists:

| Document | What it settles |
|---|---|
| [research/candidates/ai-consumer-instruction-contract.md](research/candidates/ai-consumer-instruction-contract.md) | The output contract for an agent consumer, written for edit-loop tempo rather than for a report |
| [research/candidates/layer1-longitudinal-method.md](research/candidates/layer1-longitudinal-method.md) | Reading Layer 1 as a control chart: control limits against specification limits, common cause against special cause |
| [research/candidates/layer1-longitudinal-reporting.md](research/candidates/layer1-longitudinal-reporting.md) | How to report a longitudinal reading without inviting the tampering it warns against |
| [research/candidates/silence-index-for-finite-testability.md](research/candidates/silence-index-for-finite-testability.md) | Reporting what the analyzer could not read as silence, beside the grade and never inside it |
| [tools/variance-decomposition/](tools/variance-decomposition/) | Within-repository against between-repository variance, which decides whether a single measurement characterizes a repository at all |
| [tools/edit-replay/](tools/edit-replay/) | Reconstructing the saved states of a file from an agent's transcript, because a control chart needs candidate states and a repository only keeps accepted ones |

Everything in `research/candidates/` is exactly that: candidate, unapproved, and not part of the standard until it is moved out of that directory.

## Run it on a repo

Layer 1 is mechanical, so it ships as a tool. Three ways to run it, in the order most auditors will want them.

### 1. The portable binary

One self-contained file. No interpreter, no install, no network, and no shipped grammar libraries: the nine tree-sitter grammars are linked into the binary. This is what to carry to a client site or a machine you are not allowed to install on.

```bash
git clone https://github.com/openhonest/slop-audit && cd slop-audit/tools/slop-audit-rs
cargo build --release
./target/release/slop-audit-rs /path/to/repo
```

The primary language is detected from the repo's file counts. Override it with `--lang`, which takes `python`, `rust`, `c`, `java`, `typescript`, `csharp`, `javascript`, `ruby` or `go`. Add `--tsv` for one tab-separated row per indicator.

**Build it from the repository above.** There is no binary to download today. [`.github/workflows/release.yml`](.github/workflows/release.yml) cross-builds a static Linux binary, a Windows binary and a macOS binary on a tagged release, attaches them with a `SHA256SUMS`, and fails the release if the Linux and macOS panels disagree by one byte. No tag has run it yet, so the releases page carries no binaries and sending you there would waste your time.

### 2. Docker

For a machine with neither Python nor Rust. Mount the repo read-only; the panel comes back on stdout.

```bash
cd slop-audit                       # the repo root, where the Dockerfile is
docker build -t slop-audit .
docker run --rm -v "/path/to/repo:/repo:ro" slop-audit
```

### 3. The Python reference

**Version 1.0.0.** The tool is versioned separately from the methodology, and only the tool is at 1.0. The flags, the `--format json` document, and the exit codes are stable from here; see [`tools/l1_analyzer/CHANGELOG.md`](tools/l1_analyzer/CHANGELOG.md) for what that covers and what it does not. The methodology itself is still a v0 frame draft: the eighteen-dimension catalog in `spec/dimensions/` is a stub, which its own README says.

The canonical instrument. It computes every indicator the portable binary does, plus the finite-testability analysis (L1.18, L1.18b), the runtime indicators (L1.19 coverage, L1.20 determinism), the additive thread-surface and path-cover checks, and the opt-in prove loops.

```bash
cd tools/l1_analyzer
uv sync --extra dev                             # Python 3.13, pinned by .python-version
uv run slop-audit-l1 /path/to/repo              # report card
uv run slop-audit-l1 /path/to/repo --no-exec    # skip running the target's test suite
uv run slop-audit-l1 /path/to/repo --format json
```

L1.19 and L1.20 run the target repo's own test suite under the target's own runtime, which the tool detects from the repo (`.venv`, rustup, `go.mod`, `global.json`, nvm, rbenv). Pass `--no-exec` to skip that half. Nothing else in Layer 1 executes the code under audit.

### L1.21, the Honest Code conformity check: optional, and strict

**Nothing above runs it.** L1.21 is not part of the audit, it is not in the grade, and no panel includes it. It runs only when you ask for it by name:

```bash
uv run slop-audit-l1 --honest-code path/to/file.py [more files ...]
uv run slop-audit-l1 path/to/repo --honest-code-clauses    # the per-clause panel
```

**It holds your code to the Honest Code and Honest Framework standards, not to a general one.** Nineteen clauses, one for each principle: no classes holding only data, no methods that should be free functions, I/O only at the boundary, no swallowed exceptions, no implicit defaults, no dispatch table left open, and the rest. Those are opinions about how software should be built, and the two standards state them. Every other indicator in this repository grades a stranger's codebase against a published band and hedges where it cannot decide. This one does not hedge, because nobody meets it who has not chosen it.

**So it is deliberately harsh, and it fails.** A violation exits non-zero in every output format, which makes it usable as a commit hook or a build step. Clause 1 will tell you that two three-line functions differing by one word are two rows of a table you wrote as code. That is the standard, stated plainly, and it is the reason this is opt-in.

**Code in another language, held inside your file, is read too.** A Python file holding a JavaScript widget in a string used to score full marks while the JavaScript in it carried a dispatch chain and a swallowed error. Every clause that can read the block now runs on it, and the findings come back attached to the block, at the block's own lines.

**If you consume the JSON, key on the findings and never on the language name.** The name is a guess and it is often wrong: twelve lines of SQL inside a database driver are accepted whole by the Ruby grammar, there is no SQL grammar, so that block is reported as Ruby and always will be. It fires no clause, because it is not Ruby. That empty findings list is the only signal that the name is wrong. `also_accepted_by` is empty there too, so a single-grammar misidentification looks exactly as confident as a correct one. Findings are evidence; the name is not.

**Where you disagree, say so in the file.** A comment `# honest-code-allow: L1.21.N - <your reason>` withholds one finding, and the reason is required. Withheld findings are still reported, separately, so a reader can audit the reasons instead of discovering silence.

**What it can read.** Eight of the nineteen clauses read all nine languages. Two read the file's text. The remaining nine read Python only and report `unreadable` with a reason on anything else, so a score is always over the clauses that actually read your file, never over nineteen.

### What each one measures today

The two tools measure the same set, so the table below carries no exceptions. The count of Layer 1 indicators is stated once, in the catalog at `spec/03-layer1-indicators.md`, and nothing repeats it here.

| | Portable binary | Python reference |
|---|---|---|
| L1.1 to L1.11 git history and config | yes | yes |
| L1.12 dead code, L1.13 duplication, L1.14 secrets | yes | yes |
| L1.15, L1.16, L1.17 source density | yes | yes |
| L1.18, L1.18b finite testability | yes | yes |
| L1.19 decision points, statically and at run time | yes | yes |
| L1.20 test determinism | yes | yes |
| Additive: absolute paths, thread surface, path cover, interleaving robustness | yes | yes |

The portable binary is a certified-equivalent redistribution, not a second opinion. Every indicator is validated equal to the Python reference across thirteen pinned open-source repositories covering all nine languages, and [`.github/workflows/parity.yml`](.github/workflows/parity.yml) fails the build if the two ever disagree. Where they ever differ, the Python instrument is canonical.

Requiring `vulture`, `jscpd` and `gitleaks` for three indicators was a defect, not a design, and it cost the instrument a whole indicator: L1.13 returned `n/a` on every repository this methodology had measured, because jscpd was installed on none of the machines that ran it, and `n/a` is excluded from both halves of the slop-signal fraction. All three are native in the Python reference as of 2026-08-19, and the canon defines each as an algorithm rather than as a tool invocation. Neither tool asks you to install anything for them.

## What one run produces

The report card, on this repository, regenerated 2026-08-19:

```
# Slop Audit — slop-audit (python)

**Grade: A** — 100% of its state is finitely testable

This code definitely CAN be exhaustively tested.

None of the data this code keeps can grow without limit, so a fixed number of tests
can check every case. The Slop Audit worked out the fewest test runs that reach every
path: 1,643 runs cover them all.

- Finitely testable: 0
- Provably unbounded: 0
- Undecided by the analyzer (silence): 0
- test runs cover every path through the code, both sides of every yes-or-no: 1,643

## How it maps to your audit

| Check | Value | Band | Counts toward |
|---|---|---|---|
| L1.15 · type-escape density | 0.0/kloc | Clean | Dependency injection · 4.12 · NIST SA-11 · ISO/IEC 25010 (testability) |
| L1.17 · god-file concentration | 0.0% | Clean | Tech-debt management · 4.17 · NIST CM-8 / SA-15 · SOC 2 CC7.1 |
| L1.16 · trailing-whitespace density | 0.0% | Clean | SDLC with AI safeguards · 4.16 · NIST SA-3 / SA-8 · SOC 2 CC8.1 |
| L1.10 · CI/CD pipelines | 5 | Clean | CI/CD · 4.10 · NIST SA-11 / SA-15 / CM-3 · SOC 2 CC8.1 · SSDF PW.7 |
| L1.11 · containerization | present and parameterized | Clean | Containerization · 4.11 · NIST SP 800-190 |
| L1.9 · pre-commit hooks | present | Clean | CI/CD · 4.10 + SDLC safeguards · 4.16 · NIST SA-11 |

## Thread-safety surface — clean

No concurrency escape hatches found. Nothing overrides or bypasses the language's own
thread-safety guarantee.
```

Every row carries the compliance clause it feeds, because the point of a Layer 1 number is the evidence it becomes.

The portable binary prints the raw panel instead, one line per indicator, bands and all. The same repository:

```
primary language: python
L1.1      doc-only-commits         9.5          Not Healthy
L1.2      code-only-commits        57.1         Healthy
L1.3      mixed-commits            31.0         Healthy
L1.4      doc-line-ratio           24.2         Not Healthy  7051 doc / 29190 total lines added
L1.5      delete-add-ratio         11.0         Slop
L1.6      net-negative-commits     3.6          Slop
L1.7      high-delete-commits      17.9         Not Healthy
L1.8      test-to-prod-ratio       0.52         Healthy      5877 test / 11233 production LOC
L1.9      pre-commit hooks         present      Healthy
L1.10     CI/CD pipelines          5            Healthy
L1.11     containerization         present      Healthy
L1.15     type-escapes             0.0          Healthy      0 escapes in ~9kLOC
L1.16     trailing-whitespace      0.0          Healthy      0 lines with trailing ws
L1.17     god-files                0.0          Healthy      0/48 files >1k LOC, 0 >4k LOC
L1.19     decision-space           1499         n/a          1499 finite decision points across 53 files
abs-paths absolute-paths           0            Healthy      no hardcoded machine-specific absolute paths
```

The L1.19 row was re-measured on 2026-08-17, after the decision-space enumerator was corrected; the rows around it are from the earlier run. The old enumerator counted the unnamed `if` keyword token alongside the `if_statement` node that contains it, so every `if` counted twice, and it missed most switch and match arms. On this tree the old rule gives 3042 and the corrected rule gives 1499. A decision point is now defined as a construct at which control can take more than one path: an `if`, an `elif`, an `unless` or a ternary counts one; an `else` counts nothing, being the other path of the `if` that already counted; each arm of a switch or match counts one, including the default arm, and the container counts nothing.

### Five bands come back short of Healthy, and they stay

Two read Slop, three read Not Healthy, and all five are printed rather than exempted. A standard that scores everyone else and quietly excuses itself is not a standard, so every threshold here was applied to this repo on the same terms it applies to a client's.

**L1.5, L1.6 and L1.7 measure deletion, and this repository accumulates.** That is a true reading of the behaviour and a poor reading of the health, which is worth separating. The deletion indicators are calibrated against production enterprise codebases, where accumulated dead code is the sediment of unsupervised generation. This repository is mostly a methodology canon: prose that is written once, revised in place and rarely deleted, alongside two tool packages. A canon that deleted 15 percent of its own commits would not be healthier, it would be unstable. The indicator is measuring something real against the wrong baseline, which is exactly the kind of finding Layer 4 judgment exists to resolve and Layer 1 cannot. Naming that is more useful than hiding it, and it is a calibration note the validation program owes an answer to.

**L1.1 and L1.4 land just under the line in a repository that is three quarters prose,** which looks like a contradiction and is not. Both count documentation against a commit, and here the prose usually changes in the same commit as the code it describes. A mixed commit is neither doc-only nor a doc-line majority, so a repo that documents everything it does scores like one that documents nothing. That is a measurement artefact worth knowing about before it is read as a verdict.

What would be dishonest is moving the numbers. Writing commits shaped to shift a ratio is the failure this audit exists to detect, and no instrument, this one included, can tell that apart from the real thing. The readings change when the behaviour changes.

## Reading order

| # | File | Contents | Lines |
|---|---|---|---|
| 0 | [Frontmatter](spec/00-frontmatter.md) | Title, status, confidentiality statement | ~14 |
| 1 | [Purpose and scope](spec/01-purpose-and-scope.md) | What the audit produces, who runs it, scope of one audit | ~28 |
| 2 | [Four-layer model](spec/02-four-layer-model.md) | Layer 1 through Layer 4 definitions, composition, why the model exists, Phase 0/Phase 1 boundary | ~135 |
| 3 | [Layer 1 indicators](spec/03-layer1-indicators.md) | Twenty quantitative indicators (seventeen git-history + three finite-testability), reporting format, automation, limitations | ~314 |
| 4 | [Dimensions](spec/dimensions/) | The 18 per-dimension entries (Layer 2 + Layer 3 + Layer 4 for each) | ~1,700 |
| 5 | [Conducting an audit](spec/05-conducting-audit.md) | The 5-day operational walkthrough, prerequisites, common time-budget failures | ~90 |
| 6 | [Slop Report template](spec/06-slop-report-template.md) | Report structure, SOC 2 deliverable extraction, length/tone guidance | ~214 |
| 7 | [Validation](spec/07-validation.md) | Validation set, cross-rater test, "would the auditor agree" test | ~38 |
| 8 | [Training](spec/08-training.md) | Curriculum tracks, certification levels, cross-rater calibration, recertification | ~182 |
| 9 | [TODO and attribution](spec/09-todo-and-attribution.md) | Outstanding work items, source attribution, future extensions backlog | ~95 |

## Dimensions index

Each dimension is a self-contained file in `dimensions/`. An assessor can reference one dimension at a time during an audit.

| # | File | Dimension | Lifecycle category |
|---|---|---|---|
| — | [Quick reference](spec/dimensions/00-quick-reference.md) | The one-row-per-dimension lookup table for mid-audit use | — |
| 4.1 | [01-entitlement.md](spec/dimensions/01-entitlement.md) | Entitlement system | Security architecture |
| 4.2 | [02-authentication.md](spec/dimensions/02-authentication.md) | Authentication | Security architecture |
| 4.3 | [03-inter-service-security.md](spec/dimensions/03-inter-service-security.md) | Inter-service security | Security architecture |
| 4.4 | [04-multi-tenancy.md](spec/dimensions/04-multi-tenancy.md) | Multi-tenancy | Data architecture |
| 4.5 | [05-audit-infrastructure.md](spec/dimensions/05-audit-infrastructure.md) | Audit infrastructure | Compliance engineering |
| 4.6 | [06-rate-limiting.md](spec/dimensions/06-rate-limiting.md) | Rate limiting | Operational security |
| 4.7 | [07-configuration-secrets.md](spec/dimensions/07-configuration-secrets.md) | Configuration and secrets | Operational security |
| 4.8 | [08-caching.md](spec/dimensions/08-caching.md) | Caching | Performance engineering |
| 4.9 | [09-notifications.md](spec/dimensions/09-notifications.md) | Notifications | Operations |
| 4.10 | [10-cicd.md](spec/dimensions/10-cicd.md) | CI/CD | DevOps |
| 4.11 | [11-containerization.md](spec/dimensions/11-containerization.md) | Containerization | Infrastructure |
| 4.12 | [12-dependency-injection.md](spec/dimensions/12-dependency-injection.md) | Dependency injection | Software architecture |
| 4.13 | [13-pattern-sophistication.md](spec/dimensions/13-pattern-sophistication.md) | Pattern sophistication | Software architecture |
| 4.14 | [14-architectural-philosophy.md](spec/dimensions/14-architectural-philosophy.md) | Architectural philosophy | Software architecture |
| 4.15 | [15-live-documentation.md](spec/dimensions/15-live-documentation.md) | Live documentation | Governance |
| 4.16 | [16-sdlc-ai-safeguards.md](spec/dimensions/16-sdlc-ai-safeguards.md) | SDLC with AI safeguards | Process engineering |
| 4.17 | [17-tech-debt-management.md](spec/dimensions/17-tech-debt-management.md) | Tech debt management | Lifecycle management |
| 4.18 | [18-ux-from-code.md](spec/dimensions/18-ux-from-code.md) | UX from code | Software development |

## Other methodology files

| File | Contents |
|---|---|
| [validation/protocol.md](validation/protocol.md) | Validation protocol details |
| [research/amendments/](research/amendments/) | Every accepted change to a measure definition, dated |
| [research/candidates/](research/candidates/) | Proposed measures and methods, unapproved until they leave that directory |

The registered studies are not in this repository. The preregistrations, the measurement arms and their data moved to a study repository of their own on 2026-11-30, so that an assessor reproducing a score does not receive the author's answers along with the instrument. Paper A's protocol is public as OSF registration `dbsyg` at <https://osf.io/dbsyg/overview>.

## Tools

The methodology is stack-agnostic. A tool here demonstrates how to mechanise part of an audit; it is never a requirement to use that tool. The one exception is `l1_analyzer`, which is the canonical implementation of the Layer 1 indicators: where a number produced by any other implementation disagrees with it, it is the other implementation that is wrong.

| Tool | Purpose |
|---|---|
| [tools/l1_analyzer/](tools/l1_analyzer/) | **Canonical.** The Python implementation of L1.1 through L1.20, the additive checks (finite-testability classification, thread surface, path cover, absolute paths, interleaving robustness) and the opt-in prove loops, which generate a runnable failing test for an uncovered branch or a concurrency hazard. Git indicators are language-agnostic; source indicators use tree-sitter across nine languages; the runtime indicators execute the target's own suite under the target's own detected runtime. |
| [tools/slop-audit-rs/](tools/slop-audit-rs/) | The portable redistribution: one static binary per platform with the nine grammars linked in, no interpreter and no shipped `.so`. Ported indicator by indicator and validated equal to the canonical instrument on a repository in each language, with a CI job that fails on any disagreement. Cross-builds to macOS, Linux and Windows. |
| [tools/ui-audit/](tools/ui-audit/) | One example implementation for stacks that use the playground/enhance component pattern. Compares playground controls against the component library's enhance functions and reports dead controls, hidden features, and wiring mismatches. Maps to one aspect of dimension 4.18 (UX from code). |

## License

Apache License 2.0. See [LICENSE](LICENSE).
