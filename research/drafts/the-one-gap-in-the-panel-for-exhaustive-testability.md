# The panel already answers the exhaustive-testability question, except for one number

Written 2026-11-28. It replaces a design document that proposed building what the panel already has.

## What is already there

The repository verdict exists. `report.grade_summary(results, unordered_class_bound)` is the single source of the published A to F grade, and its status field takes one of four values: `can`, `coarse`, `cannot`, `na`. Verifiability comes first in the rule. CANNOT is F, COARSE is D, and A, B or C is the weighted health of the audit checks once every piece of state is finitely testable and coverable.

The three verdicts exist. `state_bounds.classify` is L1.18b, it implements `honest-framework/specs/finite-testability.md` section 1, and it resolves every piece of state to NEUTRAL, PROMISCUOUS or UNRESOLVED with a drives-a-decision flag beside it.

The class counts exist. `state_partition.Partition` carries `classes`, `ordered` and `counted` for every state, and `state_partition.roll_up` computes them from the per-reference reaches.

Limit testing is already the reason `ordered` is there. A 64-bit integer compared against three constants induces four intervals and boundary selection covers them with a handful of values, so cardinality alone is the wrong test. What limit testing cannot defeat is a wide unordered partition, because no string sits just above another string. A comparison arm is ordered; a membership test against a closed set and a literal-keyed read are not.

An unrecoverable count is already silence rather than a finding. `counted` carries that, and `coarse_states` excludes an uncounted finding, because an unknown count is a limit of ours and the D grade is a claim about the audited code.

The threshold is already policy rather than a measurement. `unordered_class_bound` is passed into `grade_summary` instead of read inside it, and `None` is the explicit "no bound configured" case that switches D off. `state_partition.partition_summary` publishes the cardinality distribution as raw sorted lists of ordered and unordered class counts, on the stated ground that a bound has to be set from a distribution and a mean cannot answer where real code sits.

The ranked repair list exists. `coarse_states` returns the states that made the verdict coarse, sorted widest first.

The disclosure exists. `state_partition.silence_summary` publishes the count, the fraction, the breakdown by reason and the individual sites, each site carrying the line of the silent reference rather than the line of the state's binding. Above the silence floor `grade_summary` issues no grade at all.

Every ruling Adam gave on 2026-11-27 and 2026-11-28 is in that list, including partition count rather than value count, undecidable counting against testability, the verdict belonging to the repository, and the refusal of a bare headline scalar.

## The one gap

`state_partition.roll_up` composes within one piece of state and not across states. Its own docstring says so: "Two states that decide the same branch multiply, and this version does not compose across states at all; within one state it sums the distinct discriminators, which is a lower bound on the true partition."

So the panel can say whether a repository is finitely testable, and it cannot say how many test cases that would take.

Two consequences follow.

A function whose decisions read four states of three classes each reads as four partitions of three, where exhaustive coverage of that function needs 81 cases. The panel reports the four and never the 81.

COARSE is decided one state at a time. A repository of a thousand states each eight classes wide passes any per-state bound of ten and needs more cases than there are atoms. No reading the panel takes today would say so.

## What closing it takes

Multiply the partitions of the states whose references reach one function's decisions, then sum those products across the repository's functions.

The classifier works at class or module scope, which section 4 of the spec requires, so it does not currently keep which function each reference sits in. `state_bounds._analyze_file` already visits every reference and `state_partition.Reach` already records each one, so the enclosing function is available where the reach is built and nowhere else afterwards. That is the change: carry the enclosing function on the reach, and add a composition pass over the findings.

Two properties of the result need stating when it is published.

It is a lower bound, for the reason already in the docstring, because the within-state roll-up sums where the truth multiplies. Under-counting is the safe direction for a measure that only accuses.

It is an upper bound in a different direction, because the product assumes every combination of classes is reachable and some combinations are not. Both bounds get published, and neither is presented as the figure.

## What this means for the beads

No new indicator and no new pre-registration. The composition pass is an amendment to L1.18b, which already runs behind the `classify_state_bounds` gate and is already outside the pre-registered experiments.

`slop-audit-557b` keeps only its real content: the registered L1.19 contradicts itself two lines apart, where line 113 says it runs the suite with branch-level tracing and line 115 says L1.18 and L1.19 are static analysis only. That needs an erratum.

The framework reading is a panel run over a pinned commit, not a new instrument. The pinned commit is `52eb43ebea3641bffd68ec9324851dd12ffd1a29`, the head of origin/main at 2026-11-25 21:10. honest-design, honest-type and honest-parse pass their conformance suites and are safe to read. honest-persist, honest-alerts and honest-observe are mid-rewrite and stay out. honest-check goes in as the stress case, because it reads other people's Python and should read worse for a legitimate reason.

`paths.py` answers a question the panel does not ask. Its control-flow construction stays, because `path_cover.py` now calls it instead of carrying a second copy and that removal uncovered a `raise` falling through to the following statement in a published indicator. Its steerability layer, its four shapes, its share and the two test files named for the invented word all go.
