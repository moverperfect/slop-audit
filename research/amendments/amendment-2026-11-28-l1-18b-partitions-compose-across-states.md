# Amendment, 2026-11-28: L1.18b composes partitions across states, so a case count exists

## What changes

`state_partition.roll_up` composes the reaching partition of one piece of state from its own references. It does not compose across pieces of state. Its docstring says so: "Two states that decide the same branch multiply, and this version does not compose across states at all; within one state it sums the distinct discriminators, which is a lower bound on the true partition."

L1.18b now also publishes the product. For one function, the case count is the product of the partitions of the states whose references reach that function's decisions. For a repository, the case counts of its functions are summed, because each function is covered exhaustively on its own.

## Why

Adam ruled on 2026-11-28 that the question the audit answers is whether a repository can be exhaustively tested, and that the count of what blocks it matters because it says how hard the repository would be to fix. The panel already answers the first part. `report.grade_summary` publishes a verdict of CAN, COARSE or CANNOT and grades CANNOT as F and COARSE as D. `state_bounds.classify` resolves every piece of state to one of three verdicts. `state_partition.Partition` carries the class count, whether the domain is ordered, and whether the count could be recovered at all.

What no reading says is how many test cases exhaustive coverage would take. A function whose decisions read four states of three classes each needs 81 cases. The panel reports four partitions of three and never the 81.

The coarseness grade carries the same hole. D is decided one state at a time, so a repository of a thousand states each eight classes wide passes any per-state bound of ten while needing more cases than there are atoms. No reading taken before this amendment would say so.

## What it costs to compute

Spec section 4 puts the analysis scope at the class or module and not the function, because instance-state writers are the methods of a class and are enumerable with no whole-program pass. So the classifier does not keep which function each reference sits in. `state_bounds._analyze_file` visits every reference and `state_partition.Reach` records each one, which makes the enclosing function available where a reach is built and nowhere else afterwards.

The change is therefore two parts. A reach carries its enclosing function. A pass over the findings groups the reaches by function, multiplies the partitions within each group, and sums the products.

## Two bounds, and neither is the figure

The product is a lower bound, because the within-state roll-up sums where the truth multiplies. Under-counting is the safe direction for a measure that only ever accuses.

The product is an upper bound in the other direction, because it assumes every combination of classes is reachable and some combinations are not.

Both are published. A reader who is handed one number and told it is the count has been told something no run can support.

## What moves

No published number moves. L1.18b runs behind the `classify_state_bounds` gate and is off for the pre-registered experiments, so no figure in a registered arm is touched. The product is a new field on an existing row rather than a new indicator, so the shared definition in `honest-framework/specs/finite-testability.md` is unchanged and its fifteen conformance vectors still hold.

The coarseness grade D can move once the per-function product is available, because a bound over a product is a different test from a bound over one state. That is a reporting decision and it stays with whoever publishes the grade, as `unordered_class_bound` already does.

## What was registered first

`spec/03-layer1-indicators.md` section 3.6 did not exist before 2026-11-28. The panel published ten keys the specification accounted for nowhere, among them L1.18b itself, and three tests had been failing on that absence. Section 3.6 now registers all ten and records this amendment's missing product before the code computes it.
