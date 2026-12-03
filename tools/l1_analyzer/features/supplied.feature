Feature: supplied — putting the coverage tools on the machine so no audited project has to ship them
  One scenario per function. The scenario names the single behaviour the function
  stands on, so the count of scenarios is this module's directly-counted
  function-point size (honest-gherkin section 9).

  # The undecidable case. Every feature carries exactly one, and the gate requires it, because
  # a measure that meets a construct it has no rule for must say so rather than return a verdict.
  # The collection half is specified in research/candidates/collecting-unmeasured-constructs.md
  # and is NOT built. A machine with no route to the package registry cannot be told apart from
  # a registry that has withdrawn the pinned version, because both arrive as a failed request.
  @undecidable @not-implemented
  Scenario: undecidable a pinned tool that cannot be reached and a pinned tool that no longer exists
    Given a machine whose request to the package registry fails, where a withdrawn version and a blocked network produce the same failure
    When fetched reports that the tool could not be fetched without saying which of the two happened
    Then it is recorded as unread rather than reported as a project without coverage, so a not-applicable names the harness and never the project
    And the shape around it is offered for collection: the request's own status and the pinned version, no credential and no path from this machine
    And the operator opts in for that run only, after the whole payload is printed rather than summarised
    But nothing leaves the machine when the operator declines, and the run says nothing further about it

  Scenario: cache_dir says where one version of one tool belongs on this machine
    Given a tool's name and the version pinned for it
    When cache_dir builds the path
    Then it returns one directory per tool and version, under the user's own cache, so a second language reader asking for the same tool finds the first one's download instead of fetching it again
    But the version is in the directory's name rather than inside it, so a pinned version that changes leaves the earlier download alone and two runs of two versions can still be compared

  Scenario: _digest computes a payload's digest the way its publisher writes it
    Given a payload and the name of a digest
    When _digest hashes the payload
    Then it returns the digest in the form the publisher publishes, hexadecimal for one registry and base64 for another, so the comparison is made in that form rather than converted
    But a digest this module does not implement is refused outright, because silently accepting an unknown name would skip the check the pinning exists to make

  Scenario: fetched puts a pinned file on the machine, or says why it could not
    Given a address to fetch from, the path the file belongs at, the digest pinned for it and which digest that is
    When fetched downloads the file and compares its digest against the pinned one
    Then a file already on disk is returned straight away, because the download happens once per machine and three hundred repositories would otherwise fetch the same jar three hundred times
    And a download whose digest matches is written to disk and its path returned
    But a download whose digest does not match returns a reason naming both digests and writes nothing, so a run that fetched the wrong bytes leaves nothing behind for the next run to trust; and a request that fails returns a reason naming the address, which the callers turn into a not-applicable about this harness rather than about the project

  Scenario: unpacked extracts a fetched archive and hands back the directory the caller asked for
    Given an archive on disk, the directory its contents belong in, and the path inside it the caller needs
    When unpacked reads the archive's member list, extracts it, and looks for that inner directory
    Then a destination already holding something is not extracted again, on the same once-per-machine rule as fetching, and the inner directory is returned
    And the inner path is required rather than defaulted, because every caller wants a particular directory out of the package and naming it here keeps the filesystem check in the one function that touches the filesystem
    But a member whose path climbs out of the destination stops the extraction with a reason naming that member, because these archives arrive from a package registry over the network and an archive that can write outside the directory it was given is the one thing an extraction must not permit, whoever published it; and an unreadable archive, or one carrying no such inner directory, returns a reason rather than an exception

  Scenario: discard throws away one tool's download so the next run fetches it again
    Given a tool's name and version
    When discard deletes that tool's cache directory
    Then the next request for that tool fetches and verifies it from the registry again
    And nothing in a measurement run calls this: it exists so a person who suspects the cached copy can clear one tool by name without touching the others
    But a tool that was never fetched is not an error to discard, because the state asked for is the state already held
