# Amendment, 2026-11-27: the path measure is not the registered L1.19

**Status: a draft awaiting Adam's ruling. Nothing has been published under it.**

## What the registration says

The pre-registration of Paper A defines L1.19 in one paragraph:

> **L1.19 Decision-space coverage.** Percentage of finitely enumerable decision points (dispatch table keys, match/case arms, enum variants used in branching, explicit configuration flag values) that are exercised by at least one test case. Computed by: (a) enumerate all dispatch tables, match statements, and enum-driven branches in the production tree; (b) count the total number of distinct keys/arms/variants; (c) run the test suite with branch-level tracing; (d) count how many of those keys/arms/variants were exercised. The ratio (d)/(b) is the decision-space coverage.

## What the rulings say

Adam ruled on 2026-11-24 that exhaustive testability can only be determined through a combination of L1.18, L1.19 and L1.20.

He ruled on 2026-11-27 that the measure is a percentage of the possible paths traced through a function's abstract syntax tree, and not a count of its if statements.

He ruled on the same day that recursion and iteration do not by themselves make a path count unlimited, because a function that recurses without limit still has a finite set of paths through its own body.

## These are not the same measure

Three differences, and each one alone is enough.

The denominator differs. The registration counts dispatch table keys, match arms, enum variants and configuration flag values. The rulings count paths through the control flow graph. A function with six sequential boolean tests and no dispatch table contributes nothing to the registered denominator and sixty-four paths to the new one.

The numerator differs. The registration counts the decision points a test suite actually reached, which is a fact about the tests somebody wrote. The rulings count the paths a unit test of that function could steer, which is a fact about the code's shape and holds whether or not a test exists.

The method differs. The registration runs the suite under branch-level tracing. The new measure runs nothing and reads source files, so it needs no install, no toolchain and no passing build.

## The registration already contradicts itself here

Two lines apart, the registration says L1.19 is computed by running the suite with branch-level tracing, and then says that L1.18 and L1.19 "are static analysis only". Both sentences are in the registered document. The second is true of the measure the rulings describe and false of the measure the registration defines.

## Two ways to proceed

**Publish both, under two names.** The registered L1.19 is computed as registered and reported as registered. The path measure is reported beside it under its own name, with its definition published, and no result can falsify a hypothesis because no threshold was set for it in advance. This is exactly what L1.18p does, and the precedent is already in the paper.

**Replace L1.19 with the path measure and amend the registration.** This is a departure, and it has to be declared as one, with the registered definition quoted and the reason given. A reader then knows the indicator changed after the corpus was drawn.

The recommendation is the first. A pre-registration exists so that a measure cannot be chosen after the data are seen, and the corpus has been drawn, cloned and partly measured.

## What was measured on 2026-11-27 that bears on this

The path counter was built and run over this analyzer's own package, which is 1,388 functions of Python.

One function holds 21,600 of the package's 32,982 paths. Half of every path in the package sits in that one function, so a repository's path share is a reading of its largest function more than a reading of the repository.

Three corrections to the walk ran that night, each removing a real over-fire, and the two candidate headlines moved by different orders. The share of paths moved from 11.19 per cent to 25.61 per cent to 96.51 per cent, a factor of 8.6. The share of functions that are fully steerable moved from 73.7 per cent to 90.2 per cent to 93.5 per cent, a factor of 1.27.

So the path share is sensitive to a judgement call about which method names read the world. A list of such names is a per-language table somebody writes down, and the paper has to publish it beside the number.

## Added 2026-11-28, after two further rulings

Adam ruled that a decision is not enumerable when its input is unbounded, and that a decision reading a promiscuously mutated variable is therefore not enumerable either. He ruled separately that an undecidable function is not exhaustively testable, because the phrase carries an assurance and no reading leaves no assurance.

Those rulings move the measure toward the registration rather than away from it. The registration's own adjective is "finitely enumerable", and its four examples are dispatch table keys, match and case arms, enum variants used in branching, and explicit configuration flag values. All four are bounded domains. The rulings read that adjective strictly and apply it to every decision in a function, not only to the four shapes the registration lists.

What still differs is the question asked of that set. The registration asks how many of those decision points the existing suite reached, by running it under branch-level tracing. The new measure asks how many cases exhaustive coverage of a function would need, and runs nothing.

The path share this amendment reported is also withdrawn. Adam ruled that exhaustive testing is the point, and exhaustive testing does not average, so a percentage of routes is the wrong shape for the reading. The measure is now a verdict and a case count per function. The design is `research/drafts/exhaustive-testability-design.md`.

The recommendation to publish both under two names stands, and it is stronger for sharing a denominator concept with the registration.
