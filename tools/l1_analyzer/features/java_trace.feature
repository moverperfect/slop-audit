Feature: java_trace — running a Java project's own test suite to measure branch coverage and determinism
  One scenario per function. The scenario names the single behaviour the function
  stands on, so the count of scenarios is this module's directly-counted
  function-point size (honest-gherkin section 9).

  # The undecidable case. Every feature carries exactly one, and the gate requires it, because
  # a measure that meets a construct it has no rule for must say so rather than return a verdict.
  # The collection half is specified in research/candidates/collecting-unmeasured-constructs.md
  # and is NOT built. The previous undecidable case here was a build writing one coverage report
  # per module, and it is measured now: every report the build writes is found and summed.
  # What is still unreadable is a project whose tests do not run under the name `test`.
  @undecidable @not-implemented
  Scenario: undecidable a project whose test suite runs under a task this harness does not name
    Given a project whose tests are bound to a task or phase of its own naming, so asking the build for "test" compiles the project and runs nothing
    When decision_space_coverage asks for "test" and the build reports success while executing no test at all
    Then it is recorded as unread rather than reported as a project whose tests reach no branches, so a not-applicable names what was never run and never a coverage figure the suite did not earn
    And the parse-tree shape around it is offered for collection: node types and nesting, every leaf value stripped
    And the operator opts in for that run only, after the whole payload is printed rather than summarised
    But nothing leaves the machine when the operator declines, and the run says nothing further about it

  Scenario: _command picks the build command this project should be driven with
    Given a repository directory and the row describing one build system
    When _command looks for the project's own wrapper for that system and then for the system's tool on the search path
    Then it returns the wrapper in the repository when there is one, because the wrapper pins the build version the project expects
    And it falls back to whatever tool of that name is on the search path
    But nothing at all comes back when neither exists, and the callers turn that into a stated reason rather than attempting a build

  Scenario: _build says which build runs this project, or exactly why none does
    Given a repository directory
    When _build reads the directory once against each build system's own build files, in the order the table lists them
    Then it returns the system, the command that drives it and the row describing how that system behaves, so nothing downstream has to know the system's name to act on it
    And Maven is answered first, because a project carrying both builds its releases with Maven and keeps Gradle for something else
    But a project whose build tool is missing returns that system's own reason naming both ways to supply one, and a directory with no build file of any kind is told every file name that would have counted, so a missing toolchain is always an explicit not-applicable and never a failed build reported as a bad score

  Scenario: _pin_jdk pins the Java runtime a version manager chose for this project
    Given a repository and a time limit
    When _pin_jdk asks the installed version managers which Java this directory resolves to
    Then it returns the environment settings that point the build at that runtime, together with a note naming the manager that chose it
    And pinning it this way is what stops a different Java sitting earlier on the search path from silently winning over the one the project pinned
    But when no version manager is installed or none resolves Java, it returns no settings and no note, and the build runs under whatever Java is ambient

  Scenario: _jdk names the Java runtime that measured the result
    Given a repository, a time limit and the environment settings the pinning step produced
    When _jdk runs the runtime's version probe from inside the repository
    Then it returns the version line, read from the error stream because that is where the probe prints it
    But a probe that fails or finds no Java returns the words "an unknown JDK", so the result still says honestly where it came from rather than naming a runtime that never ran

  Scenario: _branch_totals reads the project-wide branch counts out of the coverage report
    Given the text of a coverage report
    When _branch_totals looks for the report-level branch counter
    Then it returns the covered and missed branch counts, taken from the grand total across every package so no level is counted twice
    But a report carrying no branch counter yields zero and zero, which the caller treats as a project with no branches rather than as a project with none covered

  Scenario: _coverage_verdict decides L1.19 from a finished build and the report's branch counts
    Given the covered and missed branch counts the coverage report carried, or the fact that no report was written at all, together with the build's exit status and the name of the Java runtime that ran it
    When _coverage_verdict reads them
    Then a build that finished yields the covered share of branches as a percentage, banded Healthy above 90, Not Healthy from 60 to 90 and Slop below 60, with the detail naming the counts, whether the suite passed and the runtime
    And a build that ran out of time says so, and a run whose agent recorded none of the project's own classes says the suite did not compile or ran no tests, rather than reporting nothing covered or blaming a plugin this harness supplies itself
    But a report whose branch counts add to nothing is not-applicable, never a percentage, because a share of no branches is absent and not zero

  Scenario: decision_space_coverage measures the share of decision branches the suite exercises
    Given a repository, a time limit and a runtime override
    When decision_space_coverage runs the project's tests with coverage reporting and reads the report the build writes
    Then it returns the covered share of branches as a percentage, banded Healthy above 90, Not Healthy from 60 to 90, and Slop below 60
    And the detail line says these are real branch counts, whether the suite passed, and which Java runtime ran it
    But a suite that ran no tests at all returns not-applicable naming where the test results were looked for, never a share, because the agent still records every branch in the compiled classes and nothing covered: a zero reads as a project whose tests reach nothing and the truth is that no test ran, which is a fact about the build
    And an unsupported or unbuildable project, a missing build tool, a timed-out suite, a run whose agent recorded none of the project's classes, an unreadable report or a project with no branches at all returns not-applicable with the reason, never a zero that would read as real but terrible coverage; and the runtime override is accepted only to keep the harness signature uniform, because the project's own build picks the runtime

  Scenario: _ran_tests tells a real determinism data point from a suite that never executed
    Given what the test runner recorded about one build run
    When _ran_tests looks for the test runner's own summary marker
    Then it reports that tests ran only when that marker is present
    But a compilation failure, or a module with no tests, produces no marker and reports that nothing ran, which is the difference between a failing run and a run that never happened

  Scenario: _surefire_summary recovers the counts line from a build run
    Given what the test runner recorded about one build run
    When _surefire_summary looks for the test runner's summary lines
    Then it returns the last one, which carries that run's own counts of tests, failures and errors
    But a record with no summary line yields a plain note saying so, which keeps a failing run from reaching a reader with no reason attached

  Scenario: _reports finds every result file the test runner wrote, where that build writes them
    Given a repository the build has just run tests in, and the build system it uses
    When _reports looks where that system writes one result file per test class
    Then it returns all of them, in a settled order, so a build of many modules is counted across all of them and not only its root
    But the path comes from the build system's own row rather than being assumed, because one system writes them beside its compiled output and the other somewhere else entirely, and a reader that guessed would report every suite on the other system as never having run

  Scenario: _clear_reports throws away the results of the run before this one
    Given a repository carrying the result files of an earlier run, and the build system that wrote them
    When _clear_reports deletes them
    Then the next run starts with nothing on disk to inherit
    But without this a run that fails to compile would be read through the results of the run before it, and scored as a suite that ran and passed

  Scenario: _test_evidence reads what the test runner recorded, because the quiet build log does not say
    Given a repository the build has just run tests in, and the build system it uses
    When _test_evidence totals the tests, failures, errors and skips across every result file
    Then it returns them as the same counts line the build log would have carried, which is what tells a run that happened from a run that did not
    And the build is run quietly to keep an untrusted project's chatter out of the result, which deletes that line from the log, so the log cannot be the source and the result files are
    But a repository with no result files, or result files totalling no tests at all, reports that the suite did not run, and a result file that cannot be read reports that instead, because a measurement we could not take is not a project with no tests

  Scenario: _determinism_verdict decides L1.20 from the outcome of every randomized-order run
    Given the exit status and combined output of each randomized-order run, in the order they were made, and the name of the Java runtime that ran them
    When _determinism_verdict reads them
    Then it returns the count of clean runs over the count of runs made, banded Healthy when every run passed, Not Healthy at one short and Slop below that
    And each run that failed is named by its seed with that run's own counts of tests, failures and errors, up to three of them, so a low score arrives carrying its own reason instead of a bare score
    But the first run that ran out of time, and the first run that executed no tests at all, each stop the count and return not-applicable naming that seed, and no runs at all is not-applicable too, because none clean out of none is absent and not a clean sweep

  Scenario: test_determinism counts how many randomized-order runs pass cleanly
    Given a repository, how many runs to make, a time limit and a runtime override
    When test_determinism runs the project's tests that many times with the runner re-randomizing execution order each time
    Then it returns the passing count over the run count, banded Healthy when every run passes, Not Healthy at one short, and Slop below that
    And the runs that had failures are named in the detail line with their counts, up to three of them, so a low score carries its own explanation
    But an unsupported project, a missing build tool, a timed-out run, or any run that executed no tests at all returns not-applicable with the reason rather than a zero score that would read as flakiness; and unlike the other harnesses this one re-checks that tests ran on every run, not only the first

  Scenario: _toolchain resolves this repo's Maven toolchain once, or refuses
    Given a repository and the time budget for probing it
    When _toolchain looks for Maven, pin a JDK and name it with its provenance
    Then it returns a refusal and no tools, or tools and no refusal, so exactly one of the two is ever populated
    And both L1.19 and L1.20 ask it, so the two indicators cannot come to hold different preconditions for the same repo

  Scenario: _jacoco_jar puts the coverage tool on the machine so no project has to ship it
    Given which of the coverage tool's two jars is wanted
    When _jacoco_jar looks in its cache and, finding nothing, fetches that jar from the public package repository and checks it against the published checksum
    Then it returns the path to the jar, fetched once and reused by every later repository
    And the version is pinned, because an instrument whose version moves between repositories is not one instrument
    But a jar that cannot be fetched, or whose bytes do not match the published checksum, comes back as a reason naming the harness rather than the project, because one failed download is not seventy-five projects with untested code

  Scenario: _production_classes finds the compiled code the coverage report is computed over
    Given a repository the build has just compiled
    When _production_classes looks for each build system's own output directory, everywhere in the tree
    Then it returns all of them, in a settled order, so a build of many modules is reported across all of them and not only its root
    But the test code's own output is left out, because a report that counted it would credit the tests for covering themselves

  Scenario: _read_if_written returns a file's text, or says it was never written
    Given a path the coverage tool was asked to write
    When _read_if_written tries to read it
    Then it returns the text when the file is there
    But a missing file comes back as nothing rather than an error, because the coverage tool writes no report when the recorded data names no class it can find, and a reader needs that told apart from a report that said zero

  Scenario: _init_script writes the build-script fragment that carries the coverage tool into a Gradle build
    Given a scratch directory outside the repository
    When _init_script writes the fragment that applies the coverage plugin to every part of the project that compiles Java
    Then it returns the path to that fragment, which the build is then pointed at from the command line
    And it is written outside the repository, because writing it inside would edit the code under audit and this harness measures the project as published
    But the fragment pins the coverage tool's version, so the build cannot resolve a different one

  Scenario: _test_command builds the command that runs the project's own suite
    Given the build this project uses and a scratch directory
    When _test_command assembles the command from that build system's row
    Then it names the project's own suite and nothing else, because no coverage goal or task belongs on the line
    And a build system whose row calls for a script fragment gets one, written outside the repository and passed on the command line
    But the rest of the arguments come from the row as well, so the harness never compares a build system's name to decide what to pass

  Scenario: _agent_env hands the coverage agent to the build through the environment
    Given the build this project uses, the agent jar and the path the recorded data should be written to
    When _agent_env reads whether that build system takes its agent from the environment
    Then a build system whose test processes read the environment at start-up gets the agent named there, which no build file of the project can override
    And the recorded data is appended rather than replaced, because a build of many modules starts one test process per module and all of them write to it
    But a build system whose test workers do not inherit that environment gets nothing, because setting it would attach the agent to the build's own launcher instead of the processes that run the tests, and report a fraction of the project's real coverage

  Scenario: _exec_files collects every recording the run produced
    Given the build this project uses, the repository, and the path the harness chose for recorded data
    When _exec_files reads where that build system leaves its recordings
    Then a build system that wrote to the harness's own path yields that one file
    And a build system that writes one recording per test task yields all of them, because there is no appending to a shared path to be had and two tasks pointed at one would overwrite each other
    But an empty recording is left out, because a file with no execution data in it is not a measurement

  Scenario: _report_command builds the command that turns recordings into a readable report
    Given the coverage tool's reporting jar, every recording, every directory of compiled code, and where the report should be written
    When _report_command assembles the command
    Then it names the coverage tool's own reporting program rather than either build system's report task, so the arithmetic behind every published number is one piece of code
    And every directory of compiled code is named, because a single fixed path finds a fraction of a build of many modules
    But the Java it runs is named plainly, so the pinned runtime that ran the suite is the one that reads the recordings, and not whichever Java the analyzer's own shell would find

  Scenario: _failing_tests tells a test that failed from a build that did
    Given what the test runner recorded about one run
    When _failing_tests reads the failure and error counts out of it
    Then it reports a failing test only when one of those counts is above zero
    And a skipped test is not a failure, and the count of tests that ran is the denominator rather than a failure
    But it never reads the build's exit code, because a build of many modules whose tested module passes and whose next module fails to compile exits non-zero with every test green, and read that way one repository scored no clean runs out of five while thirty-one tests passed in every one of them
