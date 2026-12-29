# Changelog — slop-audit-l1

This is the Python reference implementation. It is versioned separately from the Slop Audit methodology, which is still a v0 draft (all eighteen dimension entries in `spec/dimensions/` are drafted and awaiting calibration). A 1.0 here is a promise about this instrument, not about the standard it implements.

## Unreleased (post-1.0.0)

- **Added `L1.18p` (promiscuous state mutation):** Measures classes holding mutable fields with ≥2 public mutators across Java, C#, TypeScript, and Python (refuses the other five languages by name).
- **Expanded `L1.21` (`--honest-code`) to 22 clauses with zero Python-AST-only clauses:** 18 multi-language tree-sitter clauses across all 9 languages, 2 browser text clauses (`js`/`html`/`ts`), 1 whole-repository clause, and 1 undecidable clause.
- **Major multi-language runtime harness upgrades (`L1.19` and `L1.20`):**
  - **Java:** Added Gradle (Jupiter + JUnit 4 vintage replay), Ant, Bazel, and make+jtreg support, harness-supplied JaCoCo `0.8.16` agent injection, and multi-JDK step-down (`JAVA_8_HOME`..`JAVA_26_HOME`).
  - **C#:** Added harness-supplied Coverlet (collector + console driver), Microsoft.Testing.Platform (MTP) support, multi-SDK probing, and per-project fallback.
  - **JS / TypeScript:** Added monorepo manifest-tree discovery, `fnm`/`nvm` Node version resolution, native Vitest (`--coverage.reportOnFailure`) and Jest V8 preference, Jest custom sequencer, and `node --test` shuffling.
  - **Python:** Added `--continue-on-collection-errors`, symptom-gated arg/import-mode repair, and workspace/folder fallback collection.
  - **C:** Added best-effort `Makefile` (`test`/`check`) + `gcov`/`lcov` line coverage for `L1.19`.
- **Reliability & CLI additions:** Disambiguated child exit code `124` from harness timeouts (`1124`); added git commit build stamp in `--version` (`1.0.0+g<sha>`); added `--facets`, `--prove-facet`, `--call-map`, `--node-for`, `--workers`, `--cargo-arg`, and `--race`; raised `report.SILENCE_FLOOR` to `0.52` (52%).

## 1.0.0

The first release that promises a stable surface.

**What is stable from here.** The `slop-audit-l1` command's flags and their meanings. The JSON document from `--format json`: its top-level keys, the `results` map keyed by indicator code, and `analyzer_version`, which reads from this package so the JSON and the package can never disagree. The exit codes: 0 for a completed run, 1 for a gate that failed, 2 for a refused argument. Breaking any of those means 2.0.0.

**L1.21 is outside the promise, and it moves.** The Honest Code conformity check is opt-in, states an opinion, and is still being built out. Its output shape and its exit behaviour changed twice on the day 1.0.0 shipped, both times additively. Treat its JSON as unstable and read the README section before consuming it.

**What is not covered by the promise.** The prose in reports and cards, which is written for a person and will keep improving. The `research/candidates/` directory, which is candidate work by definition. Anything behind `--prove`, which calls a model and is opt-in.

**What this version could and could not read at 1.0.0.** Twenty-five indicators across nine languages. At 1.0.0, the opt-in `L1.21` Honest Code assessment carried nineteen initial clauses (later expanded to 22 multi-language clauses above), reporting `unreadable` with a reason wherever a clause could not read a file so shares were always computed over readable clauses only.

**Known, measured, and open.** Run against itself, the package holds 855 of 868 clause-readings, or 98.5%. Every failure is clause 4, I/O below the boundary, at 21 sites in 13 of 62 modules. They are listed by running the tool on itself and are not suppressed.

**Fixed on the way to this release.**

- The documented install did not work. `uv sync` could resolve a free-threaded Python 3.14, which satisfies `requires-python`, and none of the nine tree-sitter grammars build there. `.python-version` now pins the interpreter the suite is tested against. CI had no pin either, so a passing build was never evidence the documented path worked.
- `--indicators banana` selected nothing and exited 0. A caller could not tell a typo from an audit that found nothing. The valid set is one table now, and an unknown value is refused with the value named and the working form shown.
- The card's disclosure of what it could not read was written in this project's own vocabulary. It now says what was counted, how many were not opened, why not, and that the grade counts those neither way.

## 0.1.0

Initial public implementation.
