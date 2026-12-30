## 3. Layer 1. Quantitative panel (git history, AST, and live test execution)

### 3.1 Inputs and prerequisites

- Read access to the **full** git history of the target repository (do not use `--depth 1`; shallow clones break `L1.1`–`L1.7` and `git describe` during builds; remote access is not required after cloning)
- A defined assessment date range for `L1.1`–`L1.7` (typically the most recent 12 months of activity, or the full history if using `slop-audit-rs`, which omits `--since`)
- A working `git` installation and either shipped Layer 1 tool: the canonical Python CLI (`slop-audit-l1` in `tools/l1_analyzer/`) or the portable Rust binary (`slop-audit-rs` built from `tools/slop-audit-rs/`)
- For live runtime indicators (`L1.19` exercised coverage and `L1.20` 5× test determinism): the target repository's native build and test toolchain plus any required local services (see `spec/05b-live-execution-playbook.md`). Static checks (`L1.1`–`L1.18b`) run automatically *before* any test execution so test outputs never contaminate AST readings.

### 3.2 The twenty indicators

Each indicator is a single number derived from one of four mechanical sources: `git log` history (`L1.1`–`L1.8`), static configuration inspection (`L1.9`–`L1.11`), native `tree-sitter` AST/source analysis across nine languages (`L1.12`–`L1.18` and static `L1.19`), and **live execution** of the repository's unmodified test suite (`L1.19` runtime coverage and `L1.20` 5× randomized-order repeat passability). The threshold values for L1.1 through L1.11 are calibrated against the structured and unstructured conditions documented in Wasserman 2026 Section 4.8. L1.12 through L1.17 are calibrated against the GitClear 2024 analysis of AI-assisted code accumulation patterns (for L1.13 in particular, which formalizes GitClear's 8x copy-paste finding into a fuzzy-clone metric), against industry tool defaults, and against the observed trailing-whitespace and god-file patterns recorded in the author's working analysis.

**Mechanical does not mean deterministic.** An indicator belongs to this layer when a procedure produces it without a judgment call. It does not have to return the same number twice.

An indicator that does not is read as a floor rather than as a quantity, and it carries that reading wherever it is reported. The count of generated proofs is one. It asks a language model to write a test for each branch the suite never decides, runs each test under the target's own toolchain, and keeps only the tests that failed on their own assertion. Two runs over unchanged code can report different counts, so the number says that the run proved at least this many branches and a later run may prove more. An assessor never reads the difference between two such runs as a change in the code.

Each indicator is presented as two rows: a full-width lay-description row that explains in plain language why the indicator matters, followed by a data row with the operational definition and the threshold bands. The lay-description row spans all six columns. The format below uses inline HTML rather than pure Markdown because Markdown tables do not natively support row-spanning cells.

<table>
  <thead>
    <tr>
      <th>#</th>
      <th>Indicator</th>
      <th>Definition</th>
      <th>Healthy</th>
      <th>Not Healthy</th>
      <th>Slop</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>L1.1</td>
      <td>Doc-only commit ratio</td>
      <td>Percentage of commits touching only documentation files (<code>.md</code>, <code>.feature</code>, <code>.txt</code>, <code>.rst</code>, <code>.adoc</code>)</td>
      <td>≥10%</td>
      <td>1–10%</td>
      <td>&lt;1%</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> Teams that write specifications in their own commits are giving AI coding assistants the context they need to produce auditable code. The spec is the constraint that keeps generation aligned with intent.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> Teams with no spec commits are letting AI generate from one-off prompts alone, with nothing constraining what comes out. The published research associates this condition with audit failure across 16 of 18 enterprise production readiness dimensions.</td>
    </tr>
    <tr>
      <td>L1.2</td>
      <td>Code-only commit ratio</td>
      <td>Percentage of commits touching only code files (<code>.py</code>, <code>.js</code>, <code>.ts</code>, <code>.html</code>, <code>.css</code>, <code>.yaml</code>, <code>Dockerfile</code>)</td>
      <td>&lt;70%</td>
      <td>70–85%</td>
      <td>&gt;85%</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> When code commits routinely arrive alongside or after documentation updates, the codebase accumulates AI output at a rate the team can record, explain, and review. Auditors and future programmers have something to read against the code that is shipping.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> When every commit is code with no documentation update, AI output accumulates faster than anyone can record what it does or why. The system's explanation drifts out of sync with reality immediately, leaving auditors and future programmers nothing to read against the code that is actually shipping.</td>
    </tr>
    <tr>
      <td>L1.3</td>
      <td>Mixed (doc+code) commit ratio</td>
      <td>Percentage of commits touching both documentation and code in the same commit</td>
      <td>≥12%</td>
      <td>3–12%</td>
      <td>&lt;3%</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> Updating documentation alongside code in the same commit keeps the spec the AI is reading aligned with the code the AI is producing. Mixed commits are the visible signature of a team treating documentation as an active constraint on the AI rather than as deferred paperwork.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> When documentation and code never change together, the spec the AI reads diverges from the code it produces. Each subsequent generation drifts further from intent, and the codebase moves toward the gradient-mean failure mode the published research documents.</td>
    </tr>
    <tr>
      <td>L1.4</td>
      <td>Doc lines as % of total lines added</td>
      <td>Documentation line additions divided by total line additions across all commits in range</td>
      <td>≥25%</td>
      <td>5–25%</td>
      <td>&lt;5%</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> Under structured AI-assisted development the architect spends a quarter or more of all writing on specifications, BDD scenarios, and architecture documents that constrain what the AI generates next. The published natural experiment measured 41.6% documentation lines under the structured condition.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> Under unstructured AI-assisted development almost no writing is non-code, and the AI generates with nothing constraining it but the prompt of the moment. The published natural experiment measured 3.1% documentation lines under the unstructured condition.</td>
    </tr>
    <tr>
      <td>L1.5</td>
      <td>Code delete/add ratio</td>
      <td>Lines deleted divided by lines added across code files. A high value indicates sustained refactoring; a low value indicates accumulation without cleanup.</td>
      <td>≥60%</td>
      <td>30–60%</td>
      <td>&lt;30%</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> A high delete-to-add ratio is the signature of a team continuously eliminating AI-generated code that fails review. The team is keeping pace with AI output velocity by pruning aggressively, retaining only the portion that meets standards.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> AI coding assistants generate code roughly four times faster than humans by volume. A low delete-to-add ratio means that output is being kept regardless of quality, accumulating into a codebase nobody can review or audit, including the portions the published research found would be eliminated under structured oversight.</td>
    </tr>
    <tr>
      <td>L1.6</td>
      <td>Net-negative commit ratio</td>
      <td>Percentage of commits that delete more lines than they add</td>
      <td>≥15%</td>
      <td>5–15%</td>
      <td>&lt;5%</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> Net-negative commits are the visible signature of architectural review actively removing AI-generated code that does not meet standards. They appear regularly in codebases where the team treats AI output as a draft to be filtered, not as a finished product.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> Their absence means the team is keeping everything the AI produces, including the 90% that the published research shows would be eliminated under structured review. The natural experiment retained roughly 250,000 of 2.6 million AI-generated lines; everything else was deleted in net-negative commits.</td>
    </tr>
    <tr>
      <td>L1.7</td>
      <td>High-delete-ratio commit ratio</td>
      <td>Percentage of commits with delete/add ratio &gt;40%</td>
      <td>≥20%</td>
      <td>5–20%</td>
      <td>&lt;5%</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> Deep cleanup commits where deletions dominate are how a structured AI-assisted team eliminates bloat the AI produced in earlier passes. The published research documents 175,881 lines of AI-generated bloat eliminated in 9 commits during a single month after the structured AI SDLC was introduced on a single codebase.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> Their absence means the AI is producing code and nothing is removing it. Bloat from earlier generations stays in the codebase, compounds with each subsequent generation, and eventually contaminates the context the AI reads when generating new code.</td>
    </tr>
    <tr>
      <td>L1.8</td>
      <td>Test-to-production code ratio</td>
      <td>Lines of code in test files divided by lines of code in production files</td>
      <td>≥0.4</td>
      <td>0.1–0.4</td>
      <td>&lt;0.1</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> Teams that ask the AI to generate tests alongside production code end up with substantial test coverage at no additional cost. The published natural experiment's structured condition produced 68 test files with 100% coverage, generated by the same AI that produced the production code.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> Teams that ask the AI for production code without explicitly asking for tests end up with no tests at all. AI coding assistants skip tests by default. The published natural experiment's unstructured condition produced zero test files.</td>
    </tr>
    <tr>
      <td>L1.9</td>
      <td>Pre-commit hook configuration</td>
      <td>Presence and non-triviality of <code>.pre-commit-config.yaml</code>, <code>husky</code> config, or equivalent</td>
      <td>≥3 hooks active</td>
      <td>&lt;3 hooks</td>
      <td>Absent</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> Pre-commit hooks intercept AI-generated code before it enters the repository, catching the AI's most common failure modes (formatting violations, type errors, exposed secrets, test failures) at the earliest possible point and before they compound through subsequent generations.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> Without pre-commit hooks, every line the AI produces lands in the codebase regardless of formatting, type safety, secret exposure, or test status. The repository becomes the place where AI failure modes accumulate instead of the place where they are filtered out.</td>
    </tr>
    <tr>
      <td>L1.10</td>
      <td>CI/CD pipeline configuration</td>
      <td>Count of CI/CD gate categories the pipeline definitions cover, of six: <b>build</b> (compiles or bundles the application), <b>test</b> (runs an automated test suite), <b>static checks</b> (lint, type check, format check), <b>security scan</b> (dependency audit, SAST, secret scanning, container or IaC scanning), <b>deploy</b> (deploys to an environment) and <b>post-deploy verification</b> (smoke, end-to-end, health or visual checks against a deployed environment). Each counts once however many files, stages or jobs carry it. A step counts for the command it runs, never for its name, and an echo-only step counts for nothing. Definitions are read from <code>.github/workflows/*.yml</code>, <code>.gitlab-ci.yml</code>, <code>Jenkinsfile</code> and Azure Pipelines YAML, with the templates they include.</td>
      <td>5–6 categories</td>
      <td>1–4 categories</td>
      <td>0 (no pipeline, or pipelines that do nothing meaningful)</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> CI/CD pipelines apply automated quality gates to every change, including changes generated by AI: they build it, test it, check it statically, scan it for vulnerabilities, deploy it, and verify the deployment. The structured AI condition in the published natural experiment used 13 automated quality pipelines. What made them quality pipelines was the gates they ran, which is what this indicator counts.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> Without CI/CD gates, AI-generated code reaches production without the automated testing, security scanning, or integration validation that would catch the failure modes the published research documents. The unstructured AI condition used zero quality pipelines. A pipeline file that runs <code>echo "Build successful"</code> is no gate, and neither is the same gate split across more files: five workflows that each run the unit tests cover one category.</td>
    </tr>
    <tr style="background-color: #fef7e0;">
      <td colspan="6">⚠ <b>Amended 2026-11-13 in this fork: L1.10 counts gate categories, not files.</b> The row counted pipeline definition files, <code>≥5</code> Healthy. One well-staged pipeline that builds, tests, lints, scans, deploys and smoke-tests its deployment read 1 and Not Healthy, while the same gates split across five files read Healthy. File count rewards splitting, not coverage. The bands keep their numbers on the new unit. Full reasoning in <code>research/amendments/amendment-2026-11-13-l1-10-gate-categories.md</code>.</td>
    </tr>
    <tr>
      <td>L1.11</td>
      <td>Containerization configuration</td>
      <td>Presence of <code>Dockerfile</code>, <code>docker-compose.yml</code>, Helm charts, or Kubernetes manifests</td>
      <td>Present and parameterized</td>
      <td>Present and minimal</td>
      <td>Absent</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> Containers ensure that AI-generated code runs identically in development, testing, and production, regardless of which environmental assumptions the AI absorbed from its training data. The container is the constraint that makes the AI's environment-coupling tendency harmless.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> Without containers, AI generates against assumptions about the local environment that may not hold elsewhere. AI is particularly prone to this because its training data conflates many environments into a single statistical mean. The bugs that result surface only after deployment in places nobody can debug.</td>
    </tr>
    <tr>
      <td>L1.12</td>
      <td>Unreachable code ratio</td>
      <td>Lines of production code that nothing reaches, divided by total production lines of code. A line is flagged when it belongs to a definition no production or test file references by name, or to a statement no path can reach (after a <code>return</code>, <code>raise</code>, <code>break</code> or <code>continue</code> in the same block). A definition the analyzer cannot decide - reached only through reflection, a dynamic dispatch, or a name assembled at runtime - is excluded from the numerator and disclosed alongside the ratio, so the number reads as a lower bound rather than a verdict. Cross-check with a language-appropriate dead-code analyzer where one is available (<code>vulture</code>, <code>ts-prune</code>/<code>knip</code>, <code>staticcheck</code>, <code>error-prone</code>, Rust's <code>dead_code</code> lint, RuboCop's dead-code cops); the definition above is the measure, and the tool is a second opinion on it.</td>
      <td>&lt;1%</td>
      <td>1–5%</td>
      <td>&gt;5%</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> A codebase with almost no unreachable code is a codebase where someone is continuously removing the functions, imports, branches, and exports that the AI generated and the team never called. Dead-code analyzers are cheap to run and cheap to act on, and a team that acts on them keeps the reviewable surface area of the codebase bounded to what is actually in use.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> Unreachable code is the visible sediment of unsupervised AI generation. AI coding assistants routinely produce helper functions that are never called, imports that are never referenced, branches that are never taken, and exports that nothing consumes, because the AI optimizes for producing plausible code in the immediate vicinity of the prompt rather than for integrating with what already exists. When the team keeps all of it, the codebase fills with code that looks alive but is not, every reviewer wastes attention deciding whether each unreferenced symbol is a bug or a vestige, and the AI itself reads this sediment on the next generation and compounds the drift. Unreachable code above 5% is a high-confidence signal of pure-accumulation AI-assisted development.</td>
    </tr>
    <tr>
      <td>L1.13</td>
      <td>Near-duplicate code block ratio (fuzzy)</td>
      <td>Percentage of production LOC participating in a Type-2 or Type-3 clone class of ≥50 tokens. Reduce each file to the leaf tokens of its parse tree; replace every identifier with one symbol and every literal with one symbol, so a copy renamed throughout still matches; keep keywords, operators and punctuation as written, so the SHAPE of the code is what is compared. Any run of 50 consecutive symbols occurring at two or more distinct places is a clone, and a line is duplicated when a symbol of such a run sits on it. BOTH HALVES OF THE FRACTION COUNT THE SAME KIND OF LINE: the divisor is production lines carrying at least one code token, not every line of every file. Counting a clone's whole line RANGE against every line of the tree makes both halves generous, and because generosity in a divisor lowers a percentage, the mismatch understates duplication. It understated this methodology's own reference implementation by one band, 7.69% against 10.51%, and it credited one window of fifty tokens sitting on six lines with twenty-six, because a docstring is a single symbol spanning many lines and the window reached across it. Comments are dropped, and a container literal spanning 12 lines or more is skipped as a data table, on the same ground L1.17 discounts one: a table with a row per case is not a pile of logic. Cross-check with <code>pmd cpd --ignore-identifiers --ignore-literals --minimum-tokens 50</code> or <code>jscpd --mode weak</code>; NiCad and SourcererCC go further into gapped Type-3 clones than this definition does.</td>
      <td>&lt;3%</td>
      <td>3–10%</td>
      <td>&gt;10%</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> A codebase with near-zero fuzzy duplication is one where a reviewer has extracted recurring shapes into shared components and utility functions before merge. When the AI produces near-identical code across three screens, the reviewer collapses it into one component. The resulting codebase has one way to render an admin table, one way to validate a form, one way to paginate a list.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> AI coding assistants generate near-duplicate blocks across different files because each generation is local to the prompt context and does not see what already exists elsewhere. The same admin-table shape appears on the Users screen, the Products screen, and the Orders screen, each with renamed identifiers, slightly different field sets, and slightly modified handlers. A human would extract one <code>&lt;AdminTable/&gt;</code> component; unsupervised AI accumulates three parallel near-copies. GitClear 2024 documented an 8x increase in copy-pasted code blocks under AI assistance without safeguards. Exact-match clone detectors miss this pattern entirely because the blocks are not byte-identical; fuzzy Type-2 detection (identifier and literal normalization) catches it, and Type-3 detection catches it even when the AI added or removed a few lines between the duplicates.</td>
    </tr>
    <tr>
      <td>L1.14</td>
      <td>Secret scan hit count</td>
      <td>Number of distinct credential-shaped strings in the current tree: a value matching a known provider's key format, a password inside a connection string, a private-key block, or a high-entropy assignment to a name that reads as a credential. Placeholder values and environment-variable references are excluded, and each distinct secret counts once however many times it occurs. Report the count split by where it sits - production code, test tree, documentation - because a fixture credential and a production credential are not the same finding, and report whether any was validated against its issuer, because the Slop band's second arm turns on a confirmed true positive. In a regulated enterprise any non-zero count is disqualifying. Cross-check with <code>gitleaks detect --no-git</code>, <code>trufflehog filesystem .</code> or <code>detect-secrets scan</code>.</td>
      <td>0</td>
      <td>1–2 (review for false positives)</td>
      <td>≥3, or any confirmed true positive</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> Zero secrets committed. The team uses environment variables, a secrets manager, or a parameter store for all credentials. A secret scanner runs in CI and blocks merges that introduce credential-shaped strings. Pre-commit hooks catch the rest before they reach the remote.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> AI coding assistants embed API keys, database passwords, and service-account tokens directly in example code, test fixtures, and configuration files without recognizing them as sensitive. Without a secret scanner in CI, the credentials land on the default branch and eventually leak publicly when the repository is cloned, shared, or exposed. The cost of a single leaked production credential in a regulated enterprise typically exceeds the cost of the entire audit. L1.14 is a Layer 1 indicator precisely because the check is fast and the consequence of missing it is severe.</td>
    </tr>
    <tr>
      <td>L1.15</td>
      <td>Type-escape density</td>
      <td>Count of type-system escape hatches per thousand lines of production code in statically-typed files. Escapes include: <code>any</code> in TypeScript (excluding declaration files), <code># type: ignore</code> in Python under mypy/pyright, <code>interface{}</code> and <code>any</code> in Go, <code>dynamic</code> in C#, raw types and <code>@SuppressWarnings("unchecked")</code> in Java, <code>Any</code> in Kotlin and Swift. For codebases with no statically-typed files, this indicator is recorded as <b>n/a</b> and does not contribute to the slop signal count.</td>
      <td>&lt;1 per KLOC</td>
      <td>1–5 per KLOC</td>
      <td>&gt;5 per KLOC</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> In a statically-typed codebase the team resolves the real types rather than escaping the type system. When the AI produces code with <code>any</code> or <code>interface{}</code>, a reviewer replaces it with the actual type before merge. The type system remains a constraint that catches errors at compile time instead of at runtime.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> AI coding assistants default to type-system escape hatches when they cannot figure out what the real types should be. The code compiles, the tests pass on happy paths, and the type errors surface at runtime in production instead of at compile time where they could be caught. A codebase with a high <code>any</code> density is a codebase where the team has silently abandoned the type system as a constraint and is now running a dynamically-typed program wearing a statically-typed costume.</td>
    </tr>
    <tr>
      <td>L1.16</td>
      <td>Trailing-whitespace density</td>
      <td>Percentage of lines in production files that contain trailing whitespace, computed by <code>grep -rEn ' +$' --include=*.{py,js,ts,tsx,jsx,go,java,rb,rs,cs,kt,swift,php} . | wc -l</code> divided by total production LOC. <b>This is not a code-quality indicator.</b> Trailing whitespace does not affect program behavior. What it signals is that AI output has been committed without passing through any human editor or any formatter.</td>
      <td>&lt;0.5%</td>
      <td>0.5–3%</td>
      <td>&gt;3%</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> Near-zero trailing whitespace means every file has been touched by a human editor or by a formatter between generation and commit. Every modern editor (VS Code, JetBrains, Vim, Emacs) strips trailing whitespace on save by default, and every formatter (Prettier, Black, gofmt, rustfmt, rubocop) strips it as part of its standard rewrite. The file arriving on the default branch has been seen by at least one tool that cared enough to clean it up.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> AI coding assistants routinely emit trailing whitespace on a significant fraction of the lines they generate. A codebase with high trailing-whitespace density is a codebase where the AI's raw output is being written directly to disk and committed without a human editor or a formatter ever touching the file. The trailing whitespace itself is harmless — it is the <i>staleness signal</i> that matters. A codebase where nobody has opened the file in an editor between "AI wrote it" and "commit lands on main" is a codebase where nobody has reviewed the AI output either, regardless of what PR comments claim. Treat high L1.16 as an unreviewed-AI-output marker, not as a whitespace complaint.</td>
    </tr>
    <tr>
      <td>L1.17</td>
      <td>God-file count (large-file concentration)</td>
      <td>Percentage of production files exceeding 1000 lines of code. Computed by <code>find . -type f \( -name '*.py' -o -name '*.js' -o ... \) -exec wc -l {} +</code> filtered to the production tree. Excludes generated files (parsers, schema bindings, lockfiles, migration archives). <strong>Counts LOGIC lines.</strong> A large data literal is discounted, because a god-file is a pile of logic: nobody hand-piles into a lookup table and it carries no merge-conflict surface. A large block of TYPE DECLARATIONS is not discounted, and is not meant to be. The remedy for it is the remedy for a large data table: separate data from code and import it. Mixing the two is fine in a 400-line file, and this rule only bites at god-file scale, which is exactly the scale at which separating them is the standard answer. So a file whose LOGIC exceeds a thousand lines is a god-file however much declaration sits beside it, and a file that crosses the line only because its type shapes live inline should move them to a sibling module rather than ask for a discount.</td>
      <td>&lt;0.5% of files</td>
      <td>0.5–2% of files</td>
      <td>&gt;2% of files, OR any file &gt;4000 lines</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> A codebase with no god files is a codebase where every responsibility has a home proportional to its scope. When a file approaches 1000 lines the team splits it into smaller files before it becomes a hotspot that every feature touches. The file structure reflects the architecture; the architecture is visible from the file tree.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> AI coding assistants add new code to the largest file they can find, because the largest file offers the most context for the next generation. Without a reviewer insisting on a split, the file grows indefinitely and every feature PR touches it, producing merge conflicts and making incremental refactoring impossible. A 4000-line file that receives edits in every other PR is the signature of a codebase where nobody has the authority or the time to refactor, and the AI is actively reinforcing the pattern by feeding the god file into its own next prompt.</td>
    </tr>
    <!-- L1.18 Mutable state ratio -->
    <tr style="background-color: #f5f5f5;">
      <td colspan="6"><b>L1.18 Mutable state ratio.</b> What percentage of the codebase's functions depend on state that lives outside their parameter list? This indicator measures the proportion of code that is subject to state-space explosion: the mathematical property that makes exhaustive testing of mutable-state systems impossible. A pure function's behavior is determined entirely by its inputs; a method on a mutable class depends on instance variables, inherited state, global state, and the order of prior method calls. The higher the mutable state ratio, the larger the portion of the codebase that is mathematically untestable regardless of test budget.</td>
    </tr>
    <tr>
      <td>L1.18</td>
      <td>Mutable state ratio</td>
      <td>Percentage of functions/methods in the production tree that reference <b>unbounded</b> mutable state outside their parameter list. Computed by static AST analysis: count functions whose body reads or writes variables not declared in the function's parameter list or local scope (instance variables, class variables, global variables, module-level mutable state). Language-specific: Python (<code>self.</code> references in method bodies), TypeScript/JavaScript (<code>this.</code> references and module-level <code>let</code>/<code>var</code>; note that React hook/closure state such as <code>useState</code> is not counted by this AST walk), Java/C# (field access, with or without <code>this.</code>, for every field not declared <code>final</code>, <code>readonly</code> or <code>const</code>), Go (receiver mutation and package globals), Rust (<code>self.</code> and <code>static mut</code>), Ruby (<code>@ivar</code> and <code>$global</code>), C (file-scope and <code>extern</code> non-<code>const</code> globals). <b>Bound-aware:</b> a reference does not count when the finite-testability classifier (L1.18b) could bound the state it reaches, because a read keyed by a literal against a closed set is exhaustively testable and an unbounded accumulator is not. <b>No exclusion for I/O boundary functions</b> — route handlers, database adapters and CLI entry points are counted like any other function; see the note below.</td>
      <td>&lt;15% of functions</td>
      <td>15–40% of functions</td>
      <td>&gt;40% of functions</td>
    </tr>
    <tr style="background-color: #fff3cd;">
      <td colspan="6">⚠ <b>Withdrawn 2026-08-15: L1.18 does not exclude I/O boundary functions, and never did.</b> This row promised to exclude route handlers, database adapters and CLI entry points. What was implemented was a comment marker a function had to carry, which fired on no repository that had not adopted this project's private marker. Doing it by analysis was investigated on 2026-08-15 across seven trees (5,210 files, 77,576 functions) and the six pinned corpus repositories, and it cannot be done credibly. A route-handler decorator list reaches <b>7.2%</b> of production functions locally and <b>0%</b> of the corpus, and its match keys are variable names the programmer invents (<code>router.get</code>, <code>app.get</code> and <code>test_app.get</code> all appear; <code>.patch</code> cannot separate <code>@router.patch</code> from <code>@mock.patch</code>). "Database adapter" has no syntactic signature at all: one measured module holds 53 adapters and 6 pure functions with nothing distinguishing them. "CLI entry point" had no marker whatsoever; every one was an undecorated <code>main()</code>. The framework-agnostic alternative, "the function calls an I/O primitive", measured <b>45% false positives</b> at usable recall and <b>0% recall</b> on that adapter module at usable precision, and it reads dict-lookup dispatch as I/O. Seven repositories belonging to one person use roughly <b>20 distinct web, ORM, HTTP and CLI frameworks</b>, one of them in-house; an enumeration that misses one moves a score by an amount decided by which framework the authors chose. The marker was deleted with the claim, because an exclusion a subject opts into is a lever a subject controls. <b>Consequence for the reader: L1.18 includes boundary glue alongside core logic.</b> Stateful adapters can raise L1.18 above core-only rates, while stateless I/O wrappers (touching databases, networks, or filesystems without mutating <code>self</code>/<code>this</code> or globals) enter the denominator as clean. Full evidence in <code>research/amendments/amendment-2026-08-15-l1-18-corrected-ratio.md</code>.</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> A codebase where the vast majority of functions are pure: input in, output out, no side effects. Mutable state is confined to a thin I/O boundary layer (route handlers, database adapters, message queue consumers) that is small, visible, and separately tested (noting that those boundary functions still enter L1.18's numerator when stateful). The pure core is exhaustively testable. The I/O boundary is integration-tested. The two are clearly separated.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> Methods that read and write instance variables, call other methods that mutate shared state, inherit behavior from parent classes that also mutate state, and produce different results depending on the order they are called. The number of possible states is combinatorially explosive. No finite test suite can cover the state space. The code is not "hard to test." It is mathematically untestable. The test coverage number on the dashboard measures line execution, not state-space coverage, and gives a false sense of security.</td>
    </tr>
    <tr style="background-color: #fff3cd;">
      <td colspan="6">⚡ <b>What low L1.18 structurally eliminates.</b> When L1.18 approaches zero, the following defect categories become structurally impossible — not merely unlikely, but mathematically ruled out by the absence of shared mutable state: <b>race conditions</b> (no shared state to race on), <b>order-dependent test failures</b> (pure functions are evaluation-order-independent), <b>stale-cache bugs</b> (no mutable cache to go stale), <b>side-effect interference</b> (no implicit writes for other functions to read), <b>null-from-uninitialized-state</b> (no dependence on initialization order), and <b>state-space explosion in testing</b> (behavior domains are finite products of parameter domains). L1.18 is therefore not only a structural metric but a <i>defect-category predictor</i>: an assessor who observes L1.18 = 5% can report that these defect categories are confined to at most 5% of the codebase's functions. This framing also explains the cognitive dimension: humans systematically fail at the conditional logic that mutable-state code demands (Wason 1966; fewer than 10% correct on first attempt), and low L1.18 eliminates the "escape hatches from formal reasoning" that enable those cognitive failures.</td>
    </tr>
    <!-- L1.19 Decision-space coverage -->
    <tr style="background-color: #f5f5f5;">
      <td colspan="6"><b>L1.19 Decision-space coverage.</b> Of the decisions in the codebase that ARE finitely enumerable (dispatch table keys, match/case arms, explicit enum branches, configuration flag values), what percentage are actually exercised by at least one test? This is the "honest" version of test coverage: not "what percentage of lines were executed" but "what percentage of the enumerable decision space has been verified." A dispatch table with 12 keys where tests exercise 12 of 12 has 100% decision-space coverage. An if/elif/else chain with 12 branches where tests exercise 8 of 12 has 67%. Standard line-coverage tools do not report this metric; it requires counting decision points and matching them against test invocations.</td>
    </tr>
    <tr>
      <td>L1.19</td>
      <td>Decision-space coverage</td>
      <td>Percentage of instrumented production decision branches (operationalizing finitely enumerable decision points) exercised when the unmodified test suite runs live. <b>Two halves:</b> (1) Static enumeration walks the AST to count decision constructs (<code>if</code>, <code>elif</code>, <code>unless</code>, ternary, switch/match arms) without running code. (2) Live runtime execution invokes the repository's native test and coverage collector: <b>branch coverage</b> in Python (<code>coverage.py --branch</code>), Java (JaCoCo), C# (Coverlet Cobertura), JS/TS (Vitest/Jest V8 or <code>c8</code>), and Ruby (SimpleCov <code>:branch</code>); <b>region coverage</b> in Rust (<code>cargo llvm-cov</code> on stable); <b>statement coverage</b> in Go (<code>go test -coverprofile</code>); and <b>line coverage</b> in C (<code>gcov</code>/<code>lcov</code>). Single-hit CFG branch coverage tests a strictly weaker necessary condition than exhaustive path verification. When <code>--no-exec</code> is passed or runtime collection fails, <code>band</code> is <code>n/a</code> (never faked as <code>0%</code>), and the static decision count is disclosed separately with the exact refusal reason. See <code>spec/05b-live-execution-playbook.md</code> for collector quirks and per-language recipes.</td>
      <td>&gt;90%</td>
      <td>60–90%</td>
      <td>&lt;60%</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> Every key in every dispatch table has a corresponding test. Every branch of every match/case statement is exercised. The team can state with confidence: "every decision this code can make has been tested." This is only achievable when the decision space is finite and enumerable, which is why Honest Code uses dispatch tables instead of open-ended conditional chains.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> Line coverage is 85% but decision-space coverage is 40%. The test suite executes most lines of code but only exercises a fraction of the actual decisions the code can make. The remaining 60% of decision space is untested: the code will make those decisions in production, but nobody has verified what happens when it does. The team believes the code is well-tested because the coverage number is high. The coverage number is measuring the wrong thing.</td>
    </tr>
    <!-- L1.20 Test determinism -->
    <tr style="background-color: #f5f5f5;">
      <td colspan="6"><b>L1.20 Test determinism.</b> Do the tests produce the same results regardless of execution order? Pure-function tests are inherently order-independent because they share no mutable state. Tests that depend on mutable state (database fixtures, in-memory singletons, class-level setup/teardown) often produce different results when run in different orders, which means the test suite is not a reliable verification instrument. Test determinism is measurable by running the full test suite in randomized order multiple times and counting failures that appear only in some runs.</td>
    </tr>
    <tr>
      <td>L1.20</td>
      <td>Test determinism</td>
      <td>Run the full unmodified test suite 5 times with randomized or varied execution order (e.g., <code>pytest --randomly-seed=&lt;seed&gt;</code> for Python, <code>vitest run --sequence.shuffle --sequence.seed=&lt;seed&gt;</code> or <code>jest --randomize --seed=&lt;seed&gt;</code> for JS/TS, Maven Surefire <code>-Dsurefire.runOrder=random</code> + Jupiter random orderers for Java, <code>go test ./... -shuffle=&lt;seed&gt; -count=1</code> for Go). Count the number of clean passing runs: <code>(passing runs) / 5</code>. <b>Two regimes must be separated in reporting:</b> record Pass 0 <b>hermetic baseline passability (<code>L1.20a</code>)</b> (does the unmodified suite pass once in default order with local services provisioned?) alongside <b>conditional repeat stability (<code>L1.20b</code>)</b>, and disclose the exact ordering mechanism (<code>shuffled</code>, <code>seeded</code>, <code>scheduler-varied</code> for plain <code>dotnet test</code> / <code>cargo test</code>, or <code>unspecified</code>). Compile failures, 0-test runs, missing runners (such as C), or suite timeouts (default <code>300s</code>) MUST return <code>n/a</code>, never <code>0/5</code>. See <code>spec/05b-live-execution-playbook.md</code>.</td>
      <td>5/5 (100%)</td>
      <td>4/5 (80%)</td>
      <td>&lt;4/5 (&lt;80%)</td>
    </tr>
    <tr style="background-color: #e6f4ea;">
      <td colspan="6">✓ <b>Good pattern:</b> Every test passes regardless of execution order. Tests share no mutable state. Each test sets up its own context, runs a pure assertion, and tears down cleanly. The test suite is a reliable instrument: if it passes, the code is verified. If it fails, something is actually broken.</td>
    </tr>
    <tr style="background-color: #fce8e6;">
      <td colspan="6">✗ <b>Antipattern:</b> Tests pass when run in the default order but fail when randomized. Test A creates a database record that test B depends on. Test C sets a singleton value that test D reads. The test suite is not verifying the code; it is verifying one specific execution path through a shared mutable state space. A "passing" test suite that is order-dependent is not a passing test suite. It is a suite that has not yet been run in the order that reveals the failure.</td>
    </tr>
  </tbody>
</table>

**Calibration note.** All thresholds in this table are provisional single-practitioner cutoffs awaiting statistical derivation against defect and rework outcomes and expert-panel calibration. The initial values for L1.1 through L1.11 are seeded from a single structured-vs-unstructured comparison (Wasserman 2026). The "not healthy" middle band is anchored informally to industry-median codebases per GitClear 2025 (211M lines across Google, Microsoft, and Meta repositories), not statistically derived. L1.12 through L1.17 are seeded from industry tool defaults and GitClear 2024. L1.18 through L1.20 are the finite-testability indicators (mutable state ratio, decision-space coverage, and test determinism); their initial thresholds reflect single-practitioner opinion rather than empirically calibrated cutoffs<!-- DOUBLE-BLIND HOLD (Paper A under review): (see Paper E) and will be replaced by empirically derived boundaries through the Paper A/Paper E validation cycle (clustering analysis and rework correlation on a 200-repository corpus) -->. L1.18's 15/40 thresholds were set against the pre-2026-08-15 computation and have not yet been recalibrated since the four corrections of that date, which moved measured values by −4.9 to +12.7 points depending on language. A codebase scoring in the slop column on eleven or more of the twenty indicators is considered to exhibit the unstructured-condition pattern with high confidence. **Any** indicator that returns **n/a** (for example `L1.15` in a dynamically typed language, `L1.20` in C, or `L1.19`/`L1.20` under `--no-exec` or an environment hold) is excluded from both the numerator and the denominator of the slop-signal count.

### 3.3 Reporting format for Layer 1

The Layer 1 panel appears as page 1 of the Slop Report with this structure:

```
LAYER 1: QUANTITATIVE PANEL (GIT, AST, AND LIVE EXECUTION)
Repository: [name]
Branch / Commit SHA: [branch] @ [sha]
Date range: [start] to [end] (or full history)
Tool & version: [slop-audit-l1 v1.0.0 / slop-audit-rs (main)]
Total commits in range: [count]
Total lines added in range: [count]
Total lines deleted in range: [count]

Indicator                              Value      Threshold band
L1.1  Doc-only commit ratio            X.X%       [Healthy / Not Healthy / Slop]
L1.2  Code-only commit ratio           X.X%       [Healthy / Not Healthy / Slop]
[...]
L1.11 Containerization                 [present]  [Healthy / Not Healthy / Slop]
L1.12 Unreachable code ratio           X.X%       [Healthy / Not Healthy / Slop]
L1.13 Fuzzy duplication ratio          X.X%       [Healthy / Not Healthy / Slop]
L1.14 Secret scan hits                 X          [Healthy / Not Healthy / Slop]
L1.15 Type-escape density              X.X/KLOC   [Healthy / Not Healthy / Slop / n/a]
L1.16 Trailing-whitespace density      X.X%       [Healthy / Not Healthy / Slop]
L1.17 God-file concentration           X.X%       [Healthy / Not Healthy / Slop]
L1.18 Mutable state ratio              X.X%       [Healthy / Not Healthy / Slop]
L1.18b Finite-testability bounds       [verdict]  [per L1.18 / n/a]
L1.19 Decision-space coverage          X.X%       [Healthy / Not Healthy / Slop / n/a] (collector: [branch/region/stmt/line])
L1.20 Test determinism                 X/5        [Healthy / Not Healthy / Slop / n/a] (Pass 0: [pass/fail]; method: [shuffled/seeded/scheduler-varied])
[Additive rows: abs-paths, path_cover, thread_surface, interleaving_robustness]

Slop signal count: X of M measured indicators (M = 20 minus any n/a indicators)
Overall pattern: [Structured / Mixed / Unstructured]
```

The pattern classification at the bottom uses a simple rule over the 20 numbered indicators (`L1.1`–`L1.20`): 0–4 slop signals = Structured, 5–10 = Mixed, 11+ = Unstructured. When any indicator is recorded as `n/a` (such as `L1.15`, `L1.19`, or `L1.20`), the denominator shrinks to `M` and the thresholds scale proportionally. This classification appears in the Slop Report executive summary and is the single number a CPC member is most likely to remember.

### 3.4 Automation

Two shipped implementations automate the Layer 1 panel across all nine supported languages (`python`, `rust`, `c`, `java`, `typescript`, `csharp`, `javascript`, `ruby`, `go`), eliminating manual transcription errors and reducing panel collection from 60–90 minutes to minutes (plus target test-suite runtime):

- **Canonical Python reference (`tools/l1_analyzer/`, `slop-audit-l1 v1.0.0`):** Implements all 20 indicators, `L1.18b`, `L1.18p`, opt-in `L1.21`, additive checks, scorecard grading, `--format json`, `--since`/`--until` date ranges, `--timeout`, and expanded multi-language live execution harnesses (Maven/Gradle/Ant/Bazel/jtreg + supplied JaCoCo, supplied Coverlet + Microsoft.Testing.Platform, workspace JS/TS monorepos + `node --test`, pytest collection/workspace repair).
- **Portable Rust binary (`tools/slop-audit-rs/`):** Single self-contained executable with all nine `tree-sitter` grammars statically linked and zero interpreter dependency. Built from `main`, it emits 26 canonical rows (`L1.1`–`L1.20`, `L1.18b`, `L1.18p`, and 4 additive checks; excludes opt-in `L1.21`), executes target tests by default (`--no-exec` disables live execution), and prints progress timing to `stderr`. For complex multi-module, Gradle, monorepo, or MTP test suites, use `slop-audit-l1`.

#### Note on L1.12, L1.13 and L1.14

**A row defines an algorithm, never a tool.** Naming a tool is not a definition: an assessor without it has nothing to run, the indicator returns `n/a`, and `n/a` leaves both halves of the slop-signal fraction. A panel that says twenty indicators and measures nineteen is not a lenient panel; it is a panel with a column nobody has read.

Each of `L1.12`, `L1.13`, and `L1.14` therefore defines a native parse-tree or regex algorithm implemented directly in both `slop-audit-l1` and `slop-audit-rs`, without shelling out to `vulture`, `jscpd`, or `gitleaks`. External tools remain useful as independent cross-checks when available, because two implementations disagreeing is itself a finding.

### 3.5 Limitations of Layer 1

Layer 1 measures *structural preconditions and patterns of practice*. A codebase can have a healthy doc-to-code ratio and still fail enterprise compliance controls if the documentation is wrong, the tests are vacuous, or the CI pipelines do nothing meaningful. Layer 1 is necessary but not sufficient: it identifies whether the structural and test-execution foundations are sound, while Layers 2 and 3 prove compliance-control outcomes across the 18 dimensions.

Whether Layer 1 indicators also predict downstream defect density, rework ratio, and maintenance cost is the subject of separate empirical validation studies<!-- DOUBLE-BLIND HOLD (Paper A under review): Paper E tests whether L1.18 (mutable state ratio) predicts rework ratio across a 200-repository corpus. Paper G tests whether the full 20-indicator vector clusters into naturally occurring code health profiles that predict maintenance cost. -->. Until those predictive-validity studies complete, the conservative interpretation applies: Layer 1 measures verifiability preconditions and practice patterns; Layers 2 and 3 establish control outcomes.

This is why a Slop Report cannot consist of Layer 1 alone. The Layer 1 panel is the entry point. The Layer 2 and Layer 3 18-dimension scorecard is the body.

### 3.6 What the panel reports beside the twenty indicators

**The panel publishes eight measures alongside the twenty indicators, and they are not indicators.** Each one is named here because a reader has to be able to look up every number on the page. A number with no entry leaves "we decided this is not an indicator" and "nobody wrote it down" looking identical. None of the eight enters the slop-signal count of Section 3.2, and none of them changes the grade (except `L1.18b`, which governs the scorecard verdict in `slop-audit-l1`).

| Key on the panel | What it measures | What its value is | Does it band |
|---|---|---|---|
| `L1.18b` | Whether each piece of shared state can be sorted into a finite, enumerable set of cases, which is what decides whether exhaustive testing is possible at all. Refines L1.18 and feeds L1.18's bound-aware exclusion. | Per-site census (`neutral` / `promiscuous` / `unresolved`, rendered on the card as `finitely_testable` / `unbounded` / `undecided`), resolvable fraction / silence share, verdict (`CAN` / `COARSE` / `CANNOT` → scorecard grade `A`–`F` in `slop-audit-l1`), and case-count bounds. The share is absent rather than zero when the meter did not run. | Yes, and the band it carries is L1.18's (`n/a` in `slop-audit-rs` raw panel). |
| `L1.18p` | Promiscuous state mutation: a class holding mutable fields and exposing two or more public methods that write them. Counting public mutators shows how many states a class can reach (`n` mutators admit `n!` call orders), and counting unbounded parameter types shows when the reachable space is infinite. Implemented in `slop-audit-l1` and `slop-audit-rs`; reads Java, C#, TypeScript, and Python, and refuses the other five languages by name.<!-- DOUBLE-BLIND HOLD (Paper A under review): Adam Wasserman's term from "Cover or concealment?" of 2026-11-03 --> | Four numbers: the share of classes that qualify, the median mutator count per class, the share of those classes taking an unbounded parameter type, and the share of functions touching a field one of those methods writes, plus the language's access-control rule (enforced `private` in Java/C# vs. leading-underscore convention in TypeScript/Python). Returns a refusal string when unreadable. | No, and that is deliberate: no threshold band has been set in advance.<!-- DOUBLE-BLIND HOLD (Paper A under review): it was defined on 2026-11-05 after collection had begun, so no result can falsify it. --> |
| `path_cover` | How many runs from an entry point to an exit, each following real control flow, together traverse every branch at least once. Not the count of distinct paths. | A count of runs, with the number of functions it was summed over. | No. It reports `n/a` as its band on every run, and Python is the only language it reads. |
| `thread_surface` | How much of the code overrides a language's own thread-safety guarantee by hand, which is where a concurrency hazard can live. It never claims to have found a race. | A verdict of exposed, review, candidate, clean, unread or n/a, worst site winning, with the counts and the sites behind it. | No. The verdict is the reading. |
| `absolute_paths` | How many machine-specific absolute paths are written into the source. Each one ties the code to one filesystem and commits a user name or a home directory. | A count, with the paths. | Yes. Healthy at zero and Slop otherwise, because a hardcoded machine path is never correct. |
| `honest_code` | **Opt-in `L1.21` (excluded from general Slop Audits and from `slop-audit-rs`):** what share of the 22 Honest Code / Honest Framework clauses (`L1.21.1`–`L1.21.22`) a file obeys. Run only when explicitly requested via `--honest-code` or `--honest-code-clauses` on `slop-audit-l1`. | A percentage over clauses that read the file (18 multi-language tree clauses, 2 browser text clauses, 1 whole-repo clause, 1 undecidable), plus counts of undecided, unexamined, unreadable, and explicitly allowed (`# honest-code-allow: L1.21.N - <reason>`) findings. Exits non-zero on violation. | Yes. Healthy at 95 percent or above, Not Healthy at 75 or above, Slop below that, and n/a when the share is absent. |
| `interleaving_robustness` | How much of that threaded surface a model checker actually exercises. Surface no model reaches is state no test forces. | A verdict with the count of exposed-surface files no model touches. | No. The verdict is the reading. |
| `coverage_proofs` | How many branches the tests never decide, and how many of those got a generated test that then failed on its own assertion. | The number attempted and the number retained, per module, with each outcome. | No band yet. It is an indicator by the ruling of 2026-10-11 and is read as a floor, per Section 3.2. |

**Three further rows on the panel are not measures.** `race` and `proofs` record what a concurrency prove run attempted and what it found. `lang` records which language the audit read the repository as. Not one of the three is a number, so not one of them can become an indicator. They say where the panel came from rather than what the code is like.

**One check holds this list to the panel.** It lives at `tools/l1_analyzer/tests/test_every_published_measure_has_a_row_in_the_spec.py`. It reads the row labels out of Section 3.2 and the keys out of this section, then reads what the tool publishes. It fails when either side carries something the other does not. So adding a measure to the instrument fails the suite until somebody writes it down here.

---
