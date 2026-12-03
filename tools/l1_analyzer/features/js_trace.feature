Feature: js_trace — running a JavaScript or TypeScript project's own suite to measure branch coverage and order determinism
  One scenario per function. The scenario names the single behaviour the function
  stands on, so the count of scenarios is this module's directly-counted
  function-point size (honest-gherkin section 9).

  # The undecidable case. Every feature carries exactly one, and the gate requires it, because
  # a measure that meets a construct it has no rule for must say so rather than return a verdict.
  # The collection half is specified in research/candidates/collecting-unmeasured-constructs.md
  # and is NOT built. Today the manifest's test script is split on whitespace and handed to the
  # coverage tool as one argument vector, so a script only a shell can run is neither refused nor
  # understood: its operators arrive as filenames, and whatever the first command did is measured.
  @undecidable @not-implemented
  Scenario: undecidable a test script that is a shell line rather than one command
    Given a package whose test script joins two commands with a shell operator, redirects its output, or carries an environment prefix that only a shell resolves
    When decision_space_coverage splits that script into words and runs it under the coverage tool as a single argument vector
    Then it is recorded as unread rather than measured from whichever part of the line ran first, so a percentage means read-and-clean and never not-looked-at
    And the parse-tree shape around it is offered for collection: node types and nesting, every leaf value stripped
    And the operator opts in for that run only, after the whole payload is printed rather than summarised
    But nothing leaves the machine when the operator declines, and the run says nothing further about it

  Scenario: _node finds the Node runtime the harness needs before anything else runs
    Given the current search path
    When _node looks for the node program on it
    Then it returns the path to node
    But it returns nothing when node is not installed, and every measurement above it turns that into a not-applicable naming Node as the missing tool

  Scenario: _nvm_dir finds the nvm install, which cannot be found the way a program is found
    Given the nvm directory named in the environment, or the default one in the home directory
    When _nvm_dir checks whether that directory holds the nvm script
    Then it returns the directory
    But it returns nothing when the script is absent, because nvm lives inside the shell rather than on the search path and there is nowhere else for it to be

  Scenario: _wrap makes a command run under the node version the target repository pins
    Given a repository and a command to run in it
    When _wrap prepares that command
    Then with nvm installed it returns the command wrapped in a shell that loads nvm, selects the version the repository's version file names, and then hands over to the command
    And without nvm it returns the command untouched, so the ambient node runs it
    But it never installs a version, so a pinned version nvm does not already hold simply does not get selected

  Scenario: _using_nvm supplies the words that tell a reader nvm chose the runtime
    Given the presence or absence of an nvm install
    When _using_nvm is asked how the runtime was selected
    Then it returns a short phrase naming nvm when nvm is installed, and an empty phrase otherwise
    And every measured result carries that phrase, so no reader has to guess which node was measured

  Scenario: _node_version asks the selected node what version it is
    Given a repository and a time limit
    When _node_version runs node's version probe in that repository, under a limit no longer than thirty seconds
    Then it returns the first line of the answer
    But a probe that fails returns the words "an unknown node runtime" rather than a blank, so the result still says something true about what measured it

  Scenario: _runtime_name names the runtime and the pin together for the result line
    Given a repository and a time limit
    When _runtime_name joins the resolved node version, the nvm phrase, and the version the repository pins
    Then it returns one phrase naming all three
    And a repository with no version file, or one that cannot be read, contributes no pin and the phrase names only the runtime
    But it reports the pin as written rather than checking that the running node matches it

  Scenario: _node_modules_present asks whether the project's dependencies are installed
    Given a repository
    When _node_modules_present looks for the installed-dependencies directory in it
    Then it answers yes only when that directory exists
    And a no stops both measurements with a not-applicable telling the reader to run the project's own install first, because this harness never installs anything on the subject's behalf

  Scenario: _package_json reads the project manifest that names the test command and the dependencies
    Given a repository
    When _package_json reads and parses the manifest at its root
    Then it returns the manifest contents
    But an unreadable or malformed manifest returns nothing, which both measurements turn into a not-applicable rather than a guess

  Scenario: _test_command takes the project's own test command from its manifest
    Given a parsed manifest
    When _test_command reads the test entry of its scripts
    Then it returns that command
    But it returns nothing when the entry is missing, blank, or the placeholder a new project ships with, since that placeholder is a real command that runs no tests and would otherwise be measured as a suite

  Scenario: _installed_major reads the major version of a package as installed in this repository
    Given a repository and a package name
    When _installed_major reads the version from that package's own installed manifest and takes the leading number
    Then it returns that number
    And it reads the target's installed copy rather than any globally installed one, so the answer describes the code that will actually run
    But an unknown version comes back with the reason it is unknown, since the caller's guard read "not none and below thirty" and so drove jest --seed at a version nobody could identify

  Scenario: _coverage_verdict decides L1.19 from a finished run and the coverage tool's branch totals
    Given the branch totals the coverage tool wrote, the exit code of the test command, and the name of the runtime that ran it
    When _coverage_verdict reads them
    Then a run that finished yields the branch percentage the tool measured, banded Healthy above ninety, Not Healthy from sixty to ninety, and Slop below sixty
    And a run that exited non-zero is still measured, with that exit named in the detail line, because tests that fail still exercise branches
    And a run that ran out of time is a not-applicable naming the timeout, decided before any total is read, because a run that was killed wrote none
    But a tree with no countable branches is a not-applicable, never zero percent, since a share of no branches is absent and not zero

  Scenario: decision_space_coverage reports branch coverage measured by the engine's own coverage tool
    Given a repository, a time limit, and a runtime override
    When decision_space_coverage runs the project's own test command under the coverage tool and reads the branch percentage from the summary report
    Then it returns that percentage with a band that is Healthy above ninety, Not Healthy from sixty to ninety, and Slop below sixty, and a detail line naming the suite outcome and the runtime that measured it
    And the runtime override is accepted and ignored, because the project's own node selects itself and its runner
    But a missing node, missing dependencies, an unreadable manifest, no test command, a missing coverage tool, a timed-out suite, a summary that was never written, a summary with no branch totals, or a tree with no countable branches each returns a not-applicable naming that exact reason, never a zero that would read as real but terrible coverage

  Scenario: _detect_runner names the test runner the project uses
    Given a parsed manifest
    When _detect_runner looks through the project's dependencies and its test command for a runner it knows
    Then it returns the name of a runner it can drive into a random order when it finds one
    And it returns the name of a runner it recognises but cannot randomize when it finds one of those instead, so the not-applicable can say what was detected
    But it returns nothing when no runner it knows appears, and determinism is then declined rather than scored

  Scenario: _suite_ran decides whether the runner actually executed a suite
    Given a runner name and the combined output of one run
    When _suite_ran looks for that runner's own summary markers in the output
    Then it answers yes only when a marker appears
    And this is what separates failing tests from a runner that never ran, so a build error or an empty suite is never counted as a failing run

  Scenario: _failure_summary pulls out a line a reader can act on when a run fails
    Given the combined output of a failed run
    When _failure_summary looks for the runner's own FAIL line, then its summary count of failures, then any other line mentioning a failure
    Then it returns the first it finds, trimmed to two hundred characters
    And a line the runner printed for a passing test is never the one, whatever the test is called
    But when no line mentions failure it returns the first non-blank line, so the reason is never empty

  Scenario: _determinism_verdict decides L1.20 from the outcome of every shuffled-order run
    Given the exit code and combined output of each seeded run, in the order the runs were made, the runner that made them, and the runtime that ran them
    When _determinism_verdict reads them
    Then it returns the count of clean runs over the count of runs it was handed, banded Healthy when every run passed, Not Healthy at one short, and Slop below that
    And each run that failed is named by its seed with the line that names its failure, up to three of them, so a low score arrives carrying its own reason rather than as a bare number
    And the first run that ran out of time, and the first run whose runner executed no suite at all, each stop the count and return a not-applicable naming that seed, rather than the misleading score of zero passes
    But no runs at all is a not-applicable too, because none clean out of none is absent and not a clean sweep

  Scenario: test_determinism counts how many shuffled-order runs of the project's own suite pass
    Given a repository, a number of runs, a time limit, and a runtime override
    When test_determinism runs the project's runner once per run with a different seed and a shuffled order, counting the runs where every test passes
    Then it returns the passing count over the total, banded Healthy when all pass, Not Healthy when one short, and Slop below that, with the failing seeds' reasons in the detail line
    And the runtime override is accepted and ignored
    But a missing node, missing dependencies, an unreadable manifest, no runner it can randomize, a jest older than the version that accepts a seed, a run that times out, or a run whose suite never executed each returns a not-applicable naming that reason, rather than the misleading score of zero passes

  Scenario: _toolchain resolves this repo's Node toolchain once, or refuses
    Given a repository and the time budget for probing it
    When _toolchain confirms node is on PATH, that node_modules is installed, and reads package.json
    Then it returns a refusal and no package.json, or the parsed package.json and no refusal, so exactly one of the two is ever populated
    And both L1.19 and L1.20 ask it, so the two indicators cannot come to hold different preconditions for the same repo


  Scenario: pin_in reads the version an .nvmrc selects
    Given the text of an .nvmrc file
    When pin_in takes its first line
    Then that is the version nvm selected for this repository
    But an empty file pins nothing, which is what an absent one says too

  Scenario: major_in reads the major version an installed package.json declares
    Given the text of a package.json inside node_modules
    When major_in parses it and strips any range marker from the version
    Then the major number comes back, or nothing with a reason naming the package
    But a reason is always given, because a version nobody could read once proceeded to the measurement

  Scenario: _read_installed hands back an installed package.json's text
    Given the path of a package inside node_modules
    When _read_installed reads it at the boundary
    Then the text comes back for the decider to parse
    But a file that cannot be read comes back as nothing, and the caller names that as the reason

  Scenario: version_in decides which version a manifest declares, and says why it cannot
    Given the text of an installed package's own manifest
    When version_in reads the version it declares
    Then it returns that version as written, because what matters is what is on disk about to run and not what the project declared it wanted
    And it touches nothing, so it can be exercised on text alone and the declared reader beside it can be exercised on a file
    But a manifest that is not valid data, that declares no version, or that declares one not written as text comes back empty WITH the reason it is empty, because an empty answer alone reports success for a manifest nobody could read and the run would then fail minutes later with a sentence about coverage instead

  Scenario: _supply puts the coverage tool this route needs into the project's installed dependencies
    Given a repository, the test runner this project uses and a time limit
    When _supply works out which coverage tool that route needs and installs it without saving it to the project's manifest
    Then it returns what went in, so the measured result can name the tool version that produced it
    And a runner that carries its own coverage in the box needs nothing, and nothing is installed and nothing is reported
    And the wrapper tool is version-pinned, because it wraps any command and an instrument whose version moves between repositories is not one instrument
    And the runner's own provider is not pinned, because that provider declares one exact runner version as its peer and a pinned one would refuse to load on every project not on that release, so it tracks whatever the project installed
    But a tool already installed is left alone, with the package's bare name read apart from its version spec because a scoped package begins with the same character that separates the two; and a route whose tool could not be worked out returns the reason instead, which the measured result carries, while an install that fails is not raised here because the route runs anyway and the absence arrives as a run that produced no coverage data
