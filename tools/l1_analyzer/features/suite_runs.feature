Feature: suite_runs — the five randomized runs of one repository's own test suite
  One scenario per function. The scenario names the single behaviour the function
  stands on, so the count of scenarios is this module's directly-counted
  function-point size (honest-gherkin section 9).

  Written from tools/l1_analyzer/suite_runs.hd and from nothing else. Every scenario below
  traces to the card of the same name in that declaration, and each card cites the section of
  tools/l1_analyzer/specs/01-test-harness.md that settles the sentence it rests on. Fourteen
  function scenarios stand for the fourteen declared cards: declared_runner, test_names,
  fresh_seed, now, shuffled, command_for, verdict_of, run_record, passing, record_of, execute,
  keep, five_runs and measure_determinism. The undecidable scenario makes fifteen.

  The declaration has no implementation, so every scenario carries @pending. That tag is what
  separates a specification waiting for its code from a specification nobody noticed had rotted
  when its code was deleted.

  The module runs one repository's own suite five times, each run in its own order from its own
  fresh seed, and keeps everything the five runs produced. It computes no share, because section
  2 leaves every published value to the audit, and it writes no verdict about whose fault a
  failure was, because section 8 leaves that to a person reading the record later.

  One run has three outcomes and not two, which are the three members of RunVerdict: passed,
  the suite ran and the runner said it passed; failed, the suite ran and the runner said it did
  not pass; never_built, the build produced no suite so there was nothing to run. Section 6
  settles that the third is not a failed run, because scoring a broken build as a totally flaky
  suite is what ruling slop-audit-dq5 calls wrong.

  A runner that will neither shuffle for itself nor accept an order handed to it gets no
  determinism reading at all, which section 6 settles and section 11 lists as the thirteenth of
  Adam's thirteen answers. The harness can get a random order into such a run by neither route,
  and no published determinism figure comes from runs that were not genuinely shuffled.

  # The undecidable case. Every feature carries exactly one, and the gate requires it, because
  # a measure that meets a construct it has no rule for must say so rather than return a verdict.
  # Section 6's GAPS line owes three determinations and none of them is a decision Adam owes:
  # which runners will accept an explicit order, which exit status means passed, failed and
  # never built for each runner, and which generator turns a seed into an order. The first two
  # are read by running each runner rather than from its documentation. suite_runs.hd declares
  # no card that collects the shape of what it could not read, so this scenario states the case
  # and stops there rather than inventing the offer the other features in this directory make.
  @pending @undecidable
  Scenario: undecidable what section 6 still owes about a runner's order and its statuses
    Given a runner for which it is undetermined whether it will accept an order handed to it, an exit status whose meaning among passed, failed and never built is undetermined for that runner, and a seed that no named generator turns into an order
    When command_for reaches the side that chose the order, verdict_of reaches the choice among the three verdicts, and shuffled turns a seed into an order
    Then none of the three can be settled here, because what fills Runner's two flags, what an exit status means to a given runner, and which generator produced an order are exactly what is undetermined
    And the declaration leaves each of them undeclared rather than guessing: Runner's two flags defer to section 6, verdict_of says no mapping is assumed here, and shuffled names no generator
    And the first two are read by running each runner rather than from its documentation, while the third is owed because publishing the seeds buys a reader nothing unless the generator is named alongside them, and that generator must give the same order on a different machine and under a later version of the language it runs in
    But no value is published from this module either way, since it writes no share and names no culprit

  @pending
  Scenario: declared_runner reads which test runner the repository actually uses
    Given repository: Repository
    When declared_runner is called
    Then it returns the Runner the repository's own checkout names, read from file:repo
    And that answer decides how every one of the five commands is built, because section 3 settles that a repository is measured through the runner it actually uses
    And the runner's name is an open string and not a vocabulary, since any runner may appear and not only the four the registration names
    But it returns a Fault, carrying what went wrong and what to do instead, when the checkout names no runner it can recognize

  @pending
  Scenario: test_names collects the names of the tests the suite declares
    Given repository: Repository
    When test_names is called
    Then it returns the names of the tests the repository's suite declares, read from file:repo
    And section 6 requires them for a runner that cannot shuffle: the harness lists the tests itself, shuffles the list, and hands the runner an order
    But it returns a Fault when the names cannot be collected

  @pending
  Scenario: fresh_seed draws one new seed for one run
    Given no parameter, and the random source the module declares as an input
    When fresh_seed is called
    Then it returns one new random seed, drawn from random
    And every one of the five runs draws its own, so no seed is reused and none is fixed in advance
    And section 6 settles that the record keeps all five and the paper publishes them

  @pending
  Scenario: now reads the wall clock either side of a run
    Given no parameter, and the wall clock the module declares as an input
    When now is called
    Then it returns the wall clock reading, read from clock
    And it is read once before a run starts and once after it finishes, because section 8 keeps the time of everything the harness did

  Scenario: shuffled puts the test names in the order one seed produces
    Given names: list<str> and seed: int
    When shuffled is called
    Then it returns the same test names in the order that seed produces
    And the same seed always gives the same order, which is what lets a reader replay the exact five orders a repository was measured in
    But it declares no side effect, so the order follows from the names and the seed alone

  Scenario: command_for builds one run's command and records which side chose the order
    Given runner: Runner and names: list<str> and seed: int
    When command_for is called
    Then it returns the Command for one run: the program, its arguments, and the side that chose the order that run executes in
    And a runner that randomizes for itself is given the seed and shuffles its own order, and the command records that the runner chose
    And a runner that cannot randomize is handed the test names shuffled from the seed by shuffled, and the command records that the harness chose
    But every command records one of those two sides, because section 6 makes the harness's shuffle the one place the harness chooses what runs when

  @pending
  Scenario: verdict_of reads which of the three things happened on one run
    Given runner: Runner and execution: Execution
    When verdict_of is called
    Then it returns one member of RunVerdict, read from the status the runner exited with and from the output it wrote: passed when the suite ran and the runner said it passed, failed when the suite ran and the runner said it did not pass, never_built when the build produced no suite and there was nothing to run
    And it is given both the status and the output because one exit status can cover two different events: a build that produced no suite and a suite that ran and failed leave the same status behind in several build systems, and ruling slop-audit-dq5 requires those two to be told apart
    And section 6 settles that a build which produced no suite is not a failed run, so this card has three answers and not two
    But which exit status means which, for a given runner, is a determination section 6 still owes, and no mapping is assumed here

  Scenario: run_record gathers one finished run into the record of it
    Given seed: int and command: Command and execution: Execution and verdict: RunVerdict and started: float and finished: float
    When run_record is called
    Then it returns the RunRecord holding every one of them: the seed the run drew, the command it ran, the status and output that came back, which of the three things happened, and the clock readings either side
    And section 8 settles that all of those are kept, so this is where a run stops being live and becomes evidence
    But it trims neither the exit status nor the output, because a value the harness held and did not write down is a defect

  Scenario: passing counts the runs that carry the verdict passed
    Given runs: list<RunRecord>
    When passing is called
    Then it returns how many of the five runs carry the verdict passed
    And a run that never built is counted as neither a pass nor a failure, and stays in the record as what it was
    But it returns a count and never a share, because passing runs divided by five is a published value and section 2 leaves published values to the audit

  Scenario: record_of assembles the record of all five runs
    Given repository: Repository and runs: list<RunRecord>
    When record_of is called
    Then it returns the Record: the repository it measured, every run entire, and the count of passing runs from passing
    And the runs come back in the order they ran, first to fifth, because the record is evidence of a sequence and a scrambled list loses which run was which
    And the record holds its own copy of them, so a later caller cannot reach in and change what was kept
    But it discards nothing it was given, it carries no share and no band, and it adds no judgement about why a run failed, because section 2 leaves every published value to the audit and section 8 leaves the culprit to a person reading the record later

  @pending
  Scenario: execute runs one command to completion in the repository's checkout
    Given repository: Repository and command: Command
    When execute is called
    Then it returns the Execution of that command: the status it exited with and the whole of its output, over process:suite
    And section 6 settles that there is no time limit at all, so it never stops a run for running too long, and a run that needs six hours gets six hours
    But it trims neither the status nor the output, because section 8 forbids trimming either

  @pending
  Scenario: keep writes the record of the five runs and says whether the write landed
    Given record: Record
    When keep is called
    Then it writes the record of the five runs to file:record
    And it answers whether that write landed, so a caller that got no record on disk is not told the runs were kept
    And section 8 settles that the record carries everything the runs produced and throws nothing away
    But it names no culprit, because a verdict written while the run is happening destroys the evidence it came from

  @pending
  Scenario: five_runs runs the suite five times, or refuses a runner that will take no order
    Given repository: Repository
    When five_runs is called
    Then it reads the repository's runner with declared_runner and its test names with test_names
    And it refuses a runner that will neither shuffle for itself nor accept an order handed to it, with a Fault saying that the runner would take no order, because section 6 settles that no determinism figure comes from runs that were not genuinely shuffled
    And otherwise, for each of five runs, it draws a fresh seed with fresh_seed, builds that run's command with command_for, notes the time with now, runs the command to completion with execute, notes the time again, reads which of the three things happened with verdict_of, and gathers that run with run_record
    And it keeps every run whatever status that run exited with
    And it assembles the record of all five with record_of and writes it with keep
    But each of its three faults stops the five runs before any command is built, and nothing is written: a Fault from declared_runner, a Fault from test_names, and the refusal of a runner that will take no order

  @pending
  Scenario: measure_determinism is the one way in to one repository's five runs
    Given repository: Repository
    When measure_determinism is called
    Then it hands the repository to five_runs and returns the Record of the five runs
    And it returns a Fault instead when the runs could not be attempted at all, as when the repository's runner cannot be read
    And the caller is the panel that measures the corpus one repository at a time, reaching this function through the declared entry import:l1_analyzer
