Feature: csharp_trace — the L1.19 and L1.20 runtime harness for C# repositories
  One scenario per function. The scenario names the single behaviour the function
  stands on, so the count of scenarios is this module's directly-counted
  function-point size (honest-gherkin section 9).

  # The undecidable case. Every feature carries exactly one, and the gate requires it, because
  # a measure that meets a construct it has no rule for must say so rather than return a verdict.
  # The collection half is specified in research/candidates/collecting-unmeasured-constructs.md
  # and is NOT built. Today a project that targets several frameworks runs its suite once per
  # framework, each writing its report into its own run directory, and the first path in sort
  # order is read; the frameworks compile different conditional regions, so a run identifier
  # rather than the code decides which branch counts get published.
  @undecidable @not-implemented
  Scenario: undecidable a project that targets several frameworks in one run
    Given a test project naming more than one target framework, whose conditional compilation directives include different code in each, so the run wrote one report per framework
    When decision_space_coverage sorts the reports it found and reads the branch counts out of the first
    Then it is recorded as unread rather than scored from whichever framework's report sorted first, so a percentage means read-and-clean and never not-looked-at
    And the parse-tree shape around it is offered for collection: node types and nesting, every leaf value stripped
    And the operator opts in for that run only, after the whole payload is printed rather than summarised
    But nothing leaves the machine when the operator declines, and the run says nothing further about it

  Scenario: _dotnet finds the SDK command the measurement would run under
    Given the executable search path of the machine running the audit
    When _dotnet looks for the dotnet command
    Then it returns it when it is installed
    But it returns nothing otherwise, and both measurements then return an explicit not-applicable naming the missing SDK, never a zero

  Scenario: _sdk names the SDK version that measured the repository
    Given the dotnet command, the repository, and a timeout
    When _sdk asks dotnet for its version from inside the repository
    Then it returns that version prefixed with the word dotnet, so the result says which environment measured it
    And the probe runs inside the repository, so the repository's own SDK pin selects the version rather than whatever launched the analyzer
    But a probe that fails or times out yields the phrase "an unknown dotnet SDK", because naming the SDK is never the measurement

  Scenario: _coverage_verdict decides L1.19 from a finished run and the Cobertura branch counts
    Given the covered and valid branch counts the coverage report carried, or the fact that no report was written at all, together with the run's exit status and the name of the SDK that ran it
    When _coverage_verdict reads them
    Then a run that finished yields covered over valid as a percentage, banded Healthy above 90, Not Healthy from 60 to 90 and Slop below 60, with the detail naming the counts, whether the suite passed and the SDK
    And a run that ran out of time says so, and a run that wrote no coverage report says the collector is not referenced by the test project rather than reporting nothing covered
    But no valid branches at all is not-applicable carrying its remedy, never a percentage, because nothing had a branch to cover and that is absent rather than zero

  Scenario: decision_space_coverage measures C# branch coverage from a Cobertura report
    Given a repository, a timeout, and a runtime override that C# ignores because the repository selects its own SDK
    When decision_space_coverage runs the test suite with the cross-platform coverage collector and reads the branch counts out of the report it wrote
    Then it returns covered branches over valid branches as a percentage, Healthy above 90, Not Healthy from 60 to 90, and Slop below 60, naming the SDK and whether the suite passed
    And it reads the first report it finds when several projects each wrote one, so a multi-project repository is scored on one project's branches
    But a missing SDK, a suite that timed out, a report that was never written because the collector is not referenced, a report carrying no branch counts, and a report where nothing had a branch to cover each return an explicit not-applicable with its remedy, never a zero that would read as real but terrible coverage

  Scenario: _ran_tests tells a real determinism data point from a suite that never executed
    Given the combined output of one test run
    When _ran_tests looks for the banners the test runner prints only when it executed a suite
    Then it answers yes when any of them is present
    But a build error, or a project with no discovered tests, prints none of them and it answers no, which is what stops a suite that never ran from being scored as failing

  Scenario: _determinism_verdict decides L1.20 from the outcome of every repeated run
    Given the exit status and combined output of each repeated run, in the order they were made, and the name of the SDK that ran them
    When _determinism_verdict reads them
    Then it returns the count of clean runs over the count of runs made, banded Healthy when every run passed, Not Healthy at one short and Slop below that, and it says the order was varied by the scheduler rather than controlled by a seed
    And each run that failed is named by its number with the first line of its output, up to three of them, so a low score arrives carrying its own reason instead of a bare score
    But the first run that ran out of time, and the first run where the suite never executed, each stop the count and return not-applicable naming that run, and no runs at all is not-applicable too, because none clean out of none is absent and not a clean sweep

  Scenario: test_determinism counts the repeated runs where the whole C# suite passes
    Given a repository, a number of runs, a timeout, and a runtime override the repository ignores
    When test_determinism runs the suite that many times and counts the runs that passed
    Then it returns the count of clean runs out of the total, Healthy only when every run passed, Not Healthy when exactly one failed, and Slop below that
    And the detail says the order was varied by the scheduler rather than controlled by a seed, because the runner takes no seed, and it quotes the first line of up to three failing runs
    But a missing SDK, a run that timed out, and any run where the suite did not actually execute each return an explicit not-applicable with its reason rather than a misleading count of zero

  Scenario: _branch_totals reads the two branch counts a Cobertura report carries
    Given the text of a Cobertura coverage report
    When _branch_totals reads the branch attributes off its top-level element
    Then it hands back the covered count first and the valid count second, because the verdict takes them that way round and the report writes them the other
    But a report carrying neither attribute hands back nothing at all, since that is a schema this reader does not know rather than a project with no branches, and reading it as zero would publish a grade on coverage nobody measured

  Scenario: _collector puts coverlet's data collector on the machine so no test project has to reference it
    Given nothing but the version pinned for coverlet
    When _collector fetches the package, checks it against the digest pinned for it, unpacks it and looks for the adapter directory inside
    Then it returns the directory the test platform should be pointed at, fetched and unpacked once and reused by every later repository
    And the folder chosen is the one the test platform can load under any host, so nothing has to guess which framework the project targets
    But a package that cannot be fetched, whose digest does not match, that cannot be unpacked, or that carries no adapter directory comes back as a reason naming this harness rather than the project, because a collector the harness could not supply is no coverage for any C# repository in the sample and a message naming the package would send a reader to add a reference that was never missing
