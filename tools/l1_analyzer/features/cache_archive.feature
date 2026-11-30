Feature: cache_archive — one repository's own package cache directory, sent off the machine and brought back
  One scenario per function. The scenario names the single behaviour the function
  stands on, so the count of scenarios is this module's directly-counted
  function-point size (honest-gherkin section 9).

  Written from tools/l1_analyzer/cache_archive.hd and from nothing else. Every scenario below
  traces to the card of the same name in that declaration, and each card cites section 9 of
  tools/l1_analyzer/specs/01-test-harness.md, which settles the sentence it rests on. Fourteen
  function scenarios stand for the fourteen declared cards: directory_for, archive_name_for,
  stored_record, cache_on_disk, archive_in_storage, compress, upload, remove_local, download,
  unpack, send_away, bring_back, send_to_storage and restore_from_storage. The undecidable
  scenario makes fifteen.

  Three of the fourteen are implemented and carry no tag: directory_for, archive_name_for and
  stored_record. The other eleven carry @pending, which separates a specification waiting for its
  code from a specification nobody noticed had rotted when its code was deleted.

  One card names a compressed directory, and not two. The slop audit found that two cards here
  left one shape behind once every name and quoted string was erased, which is its
  lookup-polymorphism clause, so what separated them was words. archive_name_for took their place,
  and the caller's argument is what makes each use correct.

  The module moves one repository's directory about and nothing else. Section 9 says the harness
  starts nothing new when the volume fills, and the declaration leaves that to whatever decides to
  measure a repository, so no card here starts or stops work.

  A repository measured for the first time has no archive in storage at all. That is an ordinary
  answer and not a failure: it comes back as a Restored carrying an empty directory and
  came_from_storage false, rather than as a Fault.

  The local directory is removed only after storage has answered that the archive landed. Section 9
  promises that no bytes are discarded, and a directory deleted before its archive landed is the
  one way this module can lose bytes it promised to keep.

  The two doors, send_to_storage and restore_from_storage, are the only cards that read the
  environment. Each reads the same three settings, R2_ENDPOINT, R2_KEY_ID and R2_SECRET, resolves
  them into the Destination it hands inward, and comes straight back as a Fault naming which of the
  three the environment does not hold. Section 9 names Cloudflare R2 and forbids writing any of the
  three into this repository.

  # The undecidable case. Every feature carries exactly one, and the gate requires it, because
  # a measure that meets a construct it has no rule for must say so rather than return a verdict.
  # Section 9's GAPS line owes one determination, and it is not a decision Adam owes: which
  # environment variable points each package manager at a given directory. It is a fact about each
  # tool, read from that tool's own documentation rather than from the corpus. cache_archive.hd
  # declares no card that collects the shape of what it could not read, so this scenario states the
  # case and stops there rather than inventing the offer the other features in this directory make.
  @undecidable @not-implemented
  Scenario: undecidable which environment variable points a package manager at the directory
    Given a repository whose install runs under a package manager, and a CacheDirectory the harness has decided that package manager must download into
    When directory_for decides the one directory the repository's downloads go to, and every package manager the harness starts is pointed there
    Then which environment variable carries that directory to that package manager cannot be settled here, because the name differs by tool and section 9 records it as owed
    And the declaration names no such variable rather than guessing one: directory_for answers a CacheDirectory and says only that every package manager the harness starts is pointed at it
    And the harness has to set the variable rather than forward whatever the measuring machine's shell already set, which is how 400 repositories came to share one folder
    But the determination is read from each tool's own documentation and not from the corpus, so it is not blocked on the measuring machine

  Scenario: directory_for decides the one directory a repository's downloads go to
    Given repository: Repository and root: str
    When directory_for is called
    Then it returns the CacheDirectory for that repository: the repository it belongs to, and a path under the root it is given, named for the repository
    And it is the one place that decision is made, so two repositories never share a download and two lanes never write to one directory
    And every package manager the harness starts is pointed here, rather than at whatever the machine's shell already pointed at
    But it declares no side effect, so the answer follows from the repository and the root alone and nothing is read or written

  Scenario: archive_name_for names a compressed directory for both places one needs a name
    Given base: str
    When archive_name_for is called
    Then it returns the name a compressed directory is kept under, which is the thing it was made from plus one suffix
    And given the directory's own path it answers with a file beside that directory and never inside it, which matters because a compressor writing into the tree it reads finds its own output
    And given the repository's own published name it answers with a storage key that begins with no slash, which matters because a key beginning with a slash makes an empty first segment in storage
    And the caller's argument is what makes each use correct, so this one card serves both places a compressed directory needs a name
    And it is one card and not two, because the slop audit found that two cards here left one shape behind once every name and quoted string was erased, so what separated them was words
    But it declares no side effect, so it names a thing and reaches neither the disk nor storage to find out what is already there

  Scenario: stored_record gathers what happened when a directory went away
    Given repository: Repository and key: str and archive: Archive and local_removed: bool
    When stored_record is called
    Then it returns the Stored holding all four facts: which repository it was, the name the archive went up under, how large it was from the archive it is given, and whether the local directory was really removed afterwards
    And the last of those is kept separate from the rest, because an archive that went up while the local copy stayed is not the same event as one that went up and freed the disk
    But it declares no side effect, so it records what it was told and checks none of it

  @pending
  Scenario: cache_on_disk reads whether the repository's directory is there
    Given directory: CacheDirectory
    When cache_on_disk is called
    Then it returns whether the repository's directory is where it should be, read from cache:packages
    And that answer is taken before anything is compressed, because a send that compressed nothing would upload an empty archive and then delete a directory it never read

  @pending
  Scenario: archive_in_storage reads whether storage already holds that archive
    Given destination: Destination and key: str
    When archive_in_storage is called
    Then it returns whether storage already holds an archive under that name, read from HTTP at the destination it is given
    And a repository measured for the first time has none, and that answer sends the measurement off with an empty directory rather than with a fault

  @pending
  Scenario: compress compresses the repository's directory into the file it is given
    Given directory: CacheDirectory and into: str
    When compress is called
    Then it reads cache:packages, writes the compressed copy to file:archive at the path it is given, and returns the Archive: which repository it holds, where the compressed file sits, and how large it turned out
    And nothing in the directory is left out, because section 9 keeps the bytes so that a later measurement installs what the first one installed

  @pending
  Scenario: upload sends the compressed archive to storage under that name
    Given destination: Destination and archive: Archive and key: str
    When upload is called
    Then it reads the compressed copy from file:archive and writes it to HTTP at the destination it is given, under that name, and answers whether it landed
    And the caller waits for that answer before removing anything, because it is the only thing that says the bytes are off the machine
    But storage charges nothing to send data back out, so a later restore costs only the time it takes

  @pending
  Scenario: remove_local removes the directory from the measuring machine
    Given directory: CacheDirectory
    When remove_local is called
    Then it removes the repository's directory, writing cache:packages, and answers whether it went
    And it runs only after the upload has answered, because a directory deleted before its archive landed is the one way this module can lose bytes section 9 promised to keep

  @pending
  Scenario: download fetches the archive kept under that name
    Given destination: Destination and key: str and into: str
    When download is called
    Then it reads HTTP at the destination it is given, writes the archive kept under that name to file:archive at the path it is given, and answers with that Archive
    And the Destination it is given carries both the endpoint the archives are kept at and the credentials that reach it

  @pending
  Scenario: unpack unpacks the archive into the repository's own directory
    Given archive: Archive and into: CacheDirectory
    When unpack is called
    Then it reads file:archive, writes cache:packages, and answers whether it unpacked
    And the install that follows then reads the bytes the first measurement installed

  @pending
  Scenario: send_away compresses one repository's directory and sends it off the machine
    Given repository: Repository and destination: Destination and root: str
    When send_away is called
    Then it works out where the directory is with directory_for, and names both the archive file and the storage key with archive_name_for, the first from the directory's own path and the second from the repository's own name
    And it asks cache_on_disk whether the directory is there, and refuses with a Fault when it is not, carrying what went wrong and what to do instead
    And otherwise it compresses the directory with compress, sends the archive to storage with upload, and removes the local copy with remove_local only once upload has said the archive landed
    And it answers with the Stored that stored_record gathers, holding all four facts: the repository, the name the archive went up under, its size, and whether the local directory was really removed
    But an upload that does not land leaves the directory alone and comes back as a Fault, so nothing is removed on the strength of a send that did not finish

  @pending
  Scenario: bring_back brings one repository's directory back from storage
    Given repository: Repository and destination: Destination and root: str
    When bring_back is called
    Then it works out where the directory belongs with directory_for, and names both the file a downloaded archive goes into and the storage key it is kept under with archive_name_for, the first from the directory's own path and the second from the repository's own name
    And it asks archive_in_storage whether an archive exists, and answers with a Restored carrying that directory, empty, and came_from_storage false when none does, because a repository measured for the first time has no archive and that is an ordinary answer
    And when one does exist it fetches it with download, unpacks it into the directory with unpack, and answers with a Restored carrying that directory and came_from_storage true
    But a download that fails and an unpack that fails are each a Fault, because an install run against half an archive would measure a repository nobody can reproduce

  @pending
  Scenario: send_to_storage is the way in for a repository that has been measured
    Given repository: Repository and root: str
    When send_to_storage is called
    Then it reads the three storage settings here, at the one door allowed to touch the environment: env:R2_ENDPOINT, env:R2_KEY_ID and env:R2_SECRET
    And it resolves each one into the Destination it hands inward, and hands the repository, that Destination and the root to send_away
    And it answers with the Stored send_away returns, or with its Fault
    But a setting the environment does not hold comes straight back as a Fault naming which of the three is missing, because an archive cannot be sent to a destination nobody configured
    And the caller reaches it through the declared entry import:l1_analyzer.cache_archive.send_to_storage

  @pending
  Scenario: restore_from_storage is the way in for a repository about to be measured
    Given repository: Repository and root: str
    When restore_from_storage is called
    Then it reads the same three storage settings at the same wall, env:R2_ENDPOINT, env:R2_KEY_ID and env:R2_SECRET, and resolves them into a Destination
    And it hands the repository, that Destination and the root to bring_back, and answers where the repository's downloads go, whether or not anything was brought back into that directory
    And a missing setting is a Fault naming it, exactly as at the other door
    And the caller reaches it through the declared entry import:l1_analyzer.cache_archive.restore_from_storage
