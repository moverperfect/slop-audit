# Decision required: the L1.18 free-variable correction

**Date:** 2026-08-16
**Owner:** Adam Zachary Wasserman
**Prepared by:** root-cause analysis of the L1.18 blind spot, 2026-08-16

## Background

L1.18 is the finite-testability indicator. The shared definition it implements (`../honest-framework/specs/finite-testability.md` §5) requires the meter to fail closed: anything it cannot prove becomes UNRESOLVED and is disclosed, never silence. The implementation instead recognises state as a hand-maintained list of six declaration-site kinds. A name that is not one of those six produces no site, no finding, and no verdict.

## Current situation

A closure that mutates a captured accumulator is not one of the six kinds, so the meter returns zero for it. Measured on a two-function fixture: `{'value': 0.0, 'band': 'Healthy', '0/2 functions reference unbounded external mutable state'}`. The same zero comes back for a captured list, a captured dict, a captured `itertools.count`, a default-argument accumulator, and a `global` whose module binding is uppercase. Every language has the closure hole: JavaScript, TypeScript, Go, Ruby, Rust, Java and C#.

The analyzer self-scores 0 of 591 functions, band Healthy. An independent AST scan of the same 591 finds 29 carrying closure state, and that 4.9% is a floor.

The number is already published. *Finite Testability of Enterprise Software*, Zenodo DOI 10.5281/zenodo.20385346, reports the L1.18 measurement across 200 public codebases. Every value in it is a lower bound by an unmeasured amount.

The v2 arm makes the exposure precise. Across 50 Python repositories (`arms/paper-a-v2-2026-08-02/summary.json` in the study repository, which held this arm twice under two names until 2026-11-30): v1 median 54.8%, and v2 classifying 150,047 state items as 60.0% neutral, 3.4% promiscuous, 36.6% unresolved, with a resolvable fraction of 0.8. That 36.6% reads as an honest bound, but it is computed over a universe that excludes closure state entirely, so the true unmeasured share is higher than 36.6% by an amount the disclosure cannot report, and the 0.8 overstates coverage.

The correction is not neutral to the hypotheses. Paper A predicts a median above 50% and is falsified below 30%. Its own pilot places Saleor at 29.3%, at the falsification line. Counting closure state raises every ratio, which moves the corpus away from falsification and toward the predicted result.

The pre-registration's letter already covers the construct. It defines the measure over "variables not declared in the function's parameter list or local scope"; a `nonlocal` free variable is one. Its parenthetical then lists only instance variables, class variables, globals and module state, and the implementation implemented the parenthetical.

## Options

| Option | Costs | Buys |
|---|---|---|
| A. Fix as a defect, no notice | 1 day Python, 4 days for nine languages | Correct meter, fastest |
| B. Amendment, re-run, dual report | A, plus 2 days re-run and writeup, plus a Zenodo correction notice | Correct meter and an auditable record of why the number moved |
| C. Fresh pre-registration first | B, plus 2 weeks before any re-run | Immunity to the charge that the definition widened after seeing the data |

Option A in its strongest form: the predicate's own words already cover free variables, so this is the implementation being brought to the specification, and a bug fix needs no ceremony. Option C in its strongest form: the correction demonstrably favours the author's own hypotheses, and a reviewer who notices that will not be satisfied by a self-issued amendment.

## Recommendation

Take B. Ship the free-variable walk as a documented amendment, re-run the corpus, publish the old and new numbers side by side, and file a correction notice against DOI 10.5281/zenodo.20385346. If that is wrong, the cost is a reviewer demanding the two weeks that C would have spent.

## Cost of no action

Every L1.18 figure stays a lower bound of unknown size, and the published 200-codebase deposit stays uncorrected. The v2 disclosure keeps reporting a 36.6% unresolved share and a 0.8 resolvable fraction that both understate the gap. The analyzer keeps certifying itself at 0 of 591 against a floor of 29. Three further papers (B, C, F) take L1.18 as an input, so the error compounds into each. The two side defects found alongside it stay live: an uninitialised module declaration is invisible in five languages, and C reports a 100.0 ratio with an empty culprit list.

**Not assessed by any checker:** whether B follows from the situation, whether these are the real options, and whether the costs above are the true ones.
