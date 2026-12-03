# The test harness

## Status

Every section states what a source settles and cites that source by name. Adam answered thirteen questions on 2026-11-29, one at a time, and a fourteenth on 2026-11-30. Section 11 lists all fourteen. Each answer is recorded in the section it governs, with its date. A section whose answer follows from one of those twelve, rather than from a ruling of its own, says that it is derived.

The harness's present behavior is not evidence of a decision, because the harness was written before this document existed. Reading the harness to close a gap would make this specification a copy of the code, and every declaration, scenario and test generated from it would be a copy of the code too. Four questions were answered by reading the harness, and each one is marked: the single shared cache it inherited, the environment names it forwards, the formulas Homebrew publishes, and the modules that band as well as extract.

Two sources carry authority here, and nothing else does. The first is Paper A's finite-testability preregistration, frozen and timestamped as OSF registration `dbsyg` on 2026-04-12 at <https://osf.io/dbsyg/overview>. Its text left this repository on 2026-11-30 when the studies moved to their own repository, so the OSF registration is what a reader of this document checks. The second is the rulings filed as beads, each cited by its own identifier. The failure-mode register at `tools/failure-modes/FAILURE-MODES.md` is NOT a source, although it reads like one: its 573 entries are harvested out of the harness's own comments, so citing it would be citing the code through a generated document.

## 1. What the harness is

The harness obtains one repository's measurements. It finds the tools a repository needs, installs the repository, runs the repository's own test suite, and reads what that run wrote. It does file management and calling. It decides no published value.

Every record this document names is a TypedDict at runtime. The Honest Code principles require that in place of a class, so a reader of the harness's output and a writer of its code are reading the same shape.

The harness runs on two kinds of machine, and ruling `slop-audit-e7tg` settles that it must. The panel of record runs on a Debian server, and every run is proved first on a Mac against a subset that touches each language, build system and runner once. So a host fact the harness needs is read per operating system, and no module of the harness names one operating system's file. The instrument already meets this and the harness is two cards old, which is the cheapest moment it will ever be. The analyzer measured 397 repositories on macOS between 2026-11-27 and 2026-11-30, and its only reference to a process table sits in the one module written because macOS has none.

**GAPS.** None.

## 2. What the harness is not

The harness holds no audit logic whatsoever. It applies no band. It computes no share. It returns no verdict word. A number the harness obtained is handed to the audit, and the audit decides what the number means.

This is a rule and not a preference, and it has been broken twice in ways that cost readings. The two band rules lived in the Python driver. Every other language then imported the shared vocabulary of a measurement out of Python's own tracer, and a C# measurement does not depend on Python's. Separately, the coverage band was written out twice in two modules. Two copies of a threshold are two places for one language to start grading the same evidence differently from the rest.

Taking a number out of a report file is reading, and Adam settled that on 2026-11-29. The harness opens the report a run wrote, takes the counts out of it, and hands over integers. The audit never opens a report file and never learns one tool's format. Deciding that 61 covered branches of 74 is Not Healthy belongs to the audit, and the harness does not hold that threshold anywhere.

One module breaks this today. `jacoco` extracts the counts and then bands them, so it owes a split.

**GAPS.** None. Adam closed this section on 2026-11-29.

## 3. The languages

The harness serves nine languages: C, C#, Go, Java, JavaScript, Python, Ruby, Rust and TypeScript.

Adam settled this on 2026-11-29. All nine may contribute a number to a published Paper A figure. Four of the nine are the registered ones, named in the registration's section 2.5: Python, TypeScript, Java and C#. Five arrived after the registration was frozen: C, Go, JavaScript, Ruby and Rust. Every published row states which of those two groups its language belongs to, so a reader can tell a registered measurement from one added later. The registration owes an addendum naming the five.

The registration names one tool per measure for each of the four it registers. It names `pytest --randomly-seed=random` for Python, `jest --randomize` for TypeScript, `mvn test -Dsurefire.runOrder=random` for Java, and `dotnet test` with randomized ordering for C#.

Adam settled on 2026-11-29 that a repository is measured through the runner it actually uses. The registered tool is the usual case and not the only permitted one. A repository running its tests another way is measured that way, shuffled the way that runner shuffles, and the row records which runner ran and how the order was randomized.

A runner that cannot randomize the order at all is handled in section 6, which Adam settled the same day.

How the harness learns which runner a repository uses is not settled, and it cannot be settled from this document. The answer is which file a repository declares its runner in, which differs by language and by build system, and reading that out of the 400 repositories is the only way to know. The same holds for listing a repository's tests, which section 6 needs for a runner the harness must shuffle for: each runner lists its own tests its own way.

**GAPS.** How the harness learns which runner a repository uses, and how it lists that repository's tests, are both owed, and both are read from the panel's corpus rather than from documentation. The corpus is cloned on the Mac, so neither waits on bigvps.

## 4. Toolchain resolution

One decision is settled. A repository that ships its own build wrapper is measured with that wrapper, and the wrapper wins over whatever tool the measuring machine has. The reason is that the wrapper pins the version the project expects, and running the machine's tool measures a different build from the one the project describes. This is what makes a reading independent of the directory it was launched from.

A second is settled by ruling `slop-audit-ynn1`: a runtime the harness chose, rather than the one the repository asked for, is a limit of ours and not a property of the repository. Four repositories on node's own test runner were refused L1.20 for a node this harness picked.

Adam settled the third on 2026-11-29. The harness installs the version a repository asks for, and it installs that version with Homebrew. A machine missing the asked-for version acquires it, instead of measuring the repository on whatever it already has. The reading then belongs to the repository, which is what ruling `slop-audit-ynn1` demanded.

Homebrew carries one formula per major version it still supports, and no patch versions. Read on 2026-11-29, `brew search` returned node@20, node@22, node@24 and node@26, so a repository asking for node 18 cannot be served by Homebrew at all. Adam settled that case the same day. Homebrew is tried first, and a version Homebrew has dropped is installed the way the repository itself expects to install it, with the tool that still publishes that version. The repository is then measured on the version it asked for.

Three further questions follow from decisions already made, so they are derived here rather than ruled. What a resolution records about itself is section 8's answer: everything it had, discarded nowhere. A toolchain is resolved once per build and not once per repository, because a repository shipping two builds can have each build ask for a different version, and measuring both on one version measures a version one of them never asked for; ruling `slop-audit-qgy2` is the repository that shows this. Where the harness reads the asked-for version follows from that, at the directory each build runs in, and at the repository root only when the root is the build.

Where a version Homebrew installed then sits is settled here as an engineering determination. The harness asks Homebrew for the location instead of reading a path it was taught, because the prefix differs between the Mac and the Debian server while the question does not. A path written into the harness would be a host fact in the source, which ruling `slop-audit-e7tg` forbids.

Which installer stands in for Homebrew is settled per language by the file a repository uses to ask for its version. Five of the nine were read from the tools' own documentation on 2026-11-29. Node asks in `.nvmrc`, and `nvm install` takes a named version. Python asks in `.python-version`, and `pyenv install` takes a named version. Ruby asks in `.ruby-version`, and `rbenv install` takes a named version. Rust asks in `rust-toolchain.toml`, or in `rust-toolchain` on an older repository, and rustup's own override rules honour that file above the machine's default without being told to. C# asks in `global.json`, which carries a whole SDK version such as 10.0.100 and rejects a partial one, and Microsoft's own documentation says the CLI fails when the pinned SDK is absent and no rule lets it roll forward.

Java's declaration file was read from the corpus on 2026-11-30, and the answer is that there is no single file. Four Java repositories of the corpus declare their version four different ways: `<java.version>` as a Maven property, `maven.compiler.source` with `maven.compiler.target` beside it, a `<release>` element holding the variable `${java.minversion}`, and Gradle's `targetCompatibility = JavaVersion.VERSION_11`. Two things follow for the harness. A declared value can be a variable rather than a number, so the harness resolves the build file's own properties instead of reading an element and trusting it. And one repository can declare a source level and a target level that differ, so a single number is not what a Java build asks for.

One reading of `global.json` from the corpus corrects section 4's description of it. A repository can ship a `global.json` with no version key at all, which pins nothing, so the harness treats the file's presence and the key's presence as two separate questions.

**GAPS.** Which installer serves Java and Go when Homebrew has dropped the version is owed, and so is Go's declaration file. Java's declaration files are no longer owed and are listed above. The other two languages the harness serves, C and JavaScript, pin a toolchain the same way as the five above or not at all, and which of those is true for them is owed with Go.

## 5. Install

Ruling `slop-audit-qgy2` settles that an install which tries only Maven and Gradle leaves repositories with no install step at all, and that this is a defect in the harness. Ruling `slop-audit-z7s4` settles that a root install does not answer for a package that declares its own dependencies: three repositories had the test runner absent at the place the suite runs. Ruling `slop-audit-8kdw` settles that a package manager failing over a dependency's own build script is that manager's limit, and recording it as the repository's build failure is wrong.

An install reads and writes one repository's own cache directory and nothing else, which section 9 settles.

The harness does not decide whether an install failure belongs to the repository, to us, or to a package manager of its own. Section 8 carries that decision: the harness records what happened and a person assigns the cause later.

How many installs a repository is owed is derived rather than ruled. Every build the repository declares has its install attempted once, in the order the builds are found, and section 8 keeps the output of each attempt. A repository shipping three builds is owed three installs, which is what ruling `slop-audit-z7s4` asked for when a root install answered for a package that declared its own dependencies.

**GAPS.** Which build systems must have an install path is owed as an engineering determination from the corpus.

## 6. Running the suite

The registration's L1.20 is settled and frozen: run the full test suite five times with randomized execution order, count the passing runs, and report passing runs divided by five.

Four things around it are settled by ruling. `slop-audit-o2p8`: the panel of record runs serially, because a determinism count taken while four lanes share twenty-four cores records the machine's contention as the project's flakiness. `slop-audit-dq5`: a broken build is not a totally flaky suite, and scoring it as one is wrong. `slop-audit-mar1`: withholding the band must not throw the count away with it, because a suite that ran 2,270 tests and reported no count recorded nothing. Adam's panel ruling of 2026-11-14: the harness never overrides a project's own test skip, by any switch and in any spelling, and a project whose own build disables its own tests gets a row saying so.

Adam settled on 2026-11-29 that a run has no time limit at all. Every run finishes however long it takes, and the harness never stops one for running too long. One repository needed 20,997 seconds for a single randomized run, which ruling `slop-audit-5ci0` records, and that repository is owed the same time five times over. The timeout in ruling `slop-audit-7k29`, set from three durations of which two were never measured, goes away rather than being given a better number.

A run can still end without finishing, because a machine restarts or a tool dies under it. Section 8 governs what the harness writes down when that happens, and no part of it is a limit we imposed.

Adam settled the runners that cannot shuffle, on 2026-11-29. The harness collects the test names itself, shuffles them, and hands the runner a different order on each of the five runs. The order is then genuinely random for every repository, whatever its runner can do on its own.

This is the harness choosing what runs when, which no other part of it does. Section 8 governs the record, so the row holds the order the harness handed over and the fact that the harness chose it rather than the runner.

One run has three outcomes and not two, which is derived from ruling `slop-audit-dq5` rather than ruled separately. A run passed, a run failed, or the build never produced a suite to run. The third is not a failed run, because scoring a broken build as a totally flaky suite is what that ruling calls wrong, so a count of passing runs must be able to tell the three apart. Which exit status means which, for a given runner, is owed below.

Adam settled the seeds on 2026-11-29. Every run draws a fresh random seed, the row keeps all five of them, and the paper publishes them. A reader can therefore replay the exact five orders a repository was measured in. No seed is reused across repositories, so no repository is treated to an order that another repository was spared.

Adam settled the third kind of runner on 2026-11-29, after a red test found that his earlier answer did not reach it. A runner that can neither randomize for itself nor accept an order handed to it leaves the harness no way to get a random order into the run, and such a repository gets no determinism reading at all. The reason recorded is that the runner would take no order, and the repository keeps every other measurement it earned. No published determinism figure therefore comes from runs that were not genuinely shuffled.

The generator that turns a seed into an order is named here, because publishing a seed next to no generator replays nothing. The red test for the shuffle found the hole: it can pin that one seed always gives one order and that different seeds give different orders, and it cannot pin which order a seed gives.

The order is a Fisher-Yates shuffle driven by SHA-256, and it is written out rather than delegated to a language's own random number generator. Take the test names in the order the runner listed them. For i running from the last index down to 1, hash the seed written in decimal, then a comma, then i written in decimal, as ASCII; read the 32 bytes of that digest as one big-endian unsigned integer; reduce it modulo i plus one to get j; and swap the names at i and j. A language's own generator was refused for this because no language guarantees its shuffle across versions, and a seed published in a paper has to replay on a machine we do not own, years later, in a language we did not use.

**GAPS.** Which runners can accept an explicit test order is owed as an engineering determination rather than as a decision from Adam. Which exit status means passed, failed and never built, for each runner, is owed the same way, and is read by running each runner rather than from its documentation. Two statuses were tried as a general answer on 2026-11-29 and refused. A status of 126 or 127 is the shell saying it could not execute the command at all, so the runner is missing from the measuring machine, and reading those as a build that produced no suite would write our own missing runner into that repository's row. Ruling `slop-audit-j123` forbids exactly that. So no exit status has a settled meaning yet, the card that reads one stays unimplemented, and its test waits with its reason named rather than passing on an invented mapping.

## 7. Reading what the run wrote

The registration's L1.19 requires the suite to be run with branch-level tracing. The registration contradicts itself about this two lines later, where the parenthesis at line 119 calls L1.18 and L1.19 static analysis only. Bead `slop-audit-557b` records the contradiction and states that it needs an erratum whatever else happens.

Ruling `slop-audit-hqh9` settles that a coverage tool writing no report is a condition the harness must handle rather than a repository with no coverage: 68 of 75 C# repositories had no L1.19 reading for this reason. Ruling `slop-audit-k9rd` settles that a reader must not report a figure it took from the wrong artifact; a tool read compiled byte offsets against TypeScript source and two fabricated numbers were published.

A report that exists and covers nothing needs no decision from Adam, because two of his decisions already reach it. Section 2 puts extraction in the harness and meaning in the audit. Section 8 forbids the harness from writing a verdict while the run is happening. So the harness records that a report was found, where it was found, and the counts inside it, zero included. Whether zero of zero branches is a measurement of nothing or an absence of measurement is the audit's answer, read from the registration.

**GAPS.** Which report formats the harness reads per language, where it looks for each, and what it does when a suite wrote its report somewhere else, are all owed as engineering determinations from the corpus rather than as decisions from Adam.

## 8. Refusal

One rule is settled and it is the strongest thing in this document. Ruling `slop-audit-7dfo`: a counter that cannot see its own work must refuse, not proceed. An empty answer that reads as "nothing is there" is worse than no answer, because a consumer cannot tell it from a measurement.

Ruling `slop-audit-mar1` is the same rule facing the other way: a refusal must not discard a fact it did hold.

Adam settled on 2026-11-29 what a refusal carries. It carries everything the run produced and it throws nothing away.

The row does not say whose fault the failure was. That judgement is made later, by a person reading the record, and a verdict written at run time destroys the evidence it came from. So the harness keeps the command as it was run, the exit status, the whole output of whatever failed, the tool and the version of it that ran, the runtime it resolved and what asked for that runtime, and when each of those happened. Nothing on that list is the whole list, because the rule is that nothing is discarded rather than that these fields are the fields.

A value the harness held and did not write down is a defect, whatever else the row says. Ruling `slop-audit-mar1` is one case of it: a suite that ran 2,270 tests reported no count, so a fact we held never reached the record.

Where the record is written follows from section 9 rather than from a preference. One file holds one repository's record, it is named for that repository, and it sits in the panel's own record directory. It is never written inside the repository's checkout or inside the repository's cache directory, because the cache directory is archived off the machine and deleted, and a record kept there would be deleted with it. A record of a run that no longer exists anywhere is the defect this section exists to prevent.

**GAPS.** None.

## 9. Bounds

Ruling `slop-audit-veju` settles that the shared package cache must be bounded; it reached 299 GB of a 492 GB volume. Ruling `slop-audit-7n2b` settles what happens when it is not: the volume filled to zero bytes and every measurement in all four lanes failed instantly. Ruling `slop-audit-o3df` settles that a pool must not abort every child when one is signalled; a lane sat idle for 74 minutes. Ruling `slop-audit-qh8l` settles that a shared cache must not treat a write in progress as a finished one.

Adam settled the cache on 2026-11-29, and the answer removes the shared cache rather than bounding it. Each repository downloads into a directory of its own, named for that repository. The harness sets that directory, instead of inheriting one from whatever the machine's shell already pointed at. The directory survives the measurement, so a later run of the same repository installs the bytes the first run installed.

Two consequences follow without any further decision. The defect in ruling `slop-audit-qh8l` cannot recur, because no two lanes write into one directory again. An install that succeeds now proves the repository can install, because no earlier repository's download is sitting there to satisfy it.

Nothing bounds the total size any more. Four hundred dependency trees that share nothing between them hold more than the one shared folder held, and that folder reached 299 GB of a 492 GB volume. Ruling `slop-audit-7n2b` records what happened when the volume reached zero bytes: every measurement in all four lanes failed instantly.

Adam settled on 2026-11-29 where the directories live. A measured repository's directory is compressed and moved off the machine, and the local copy is then deleted. A repository measured a second time has its archive brought back and unpacked before the install runs. Local disk therefore holds only the repositories in flight, and no bytes are discarded.

Adam settled the destination on 2026-11-29. The archives go to Cloudflare R2, with the endpoint and credentials the machine already holds, and no credential is ever written into this repository. R2 charges nothing for sending data back out, so restoring an archive before a re-measurement costs only the time it takes. Cloudflare's published rate on 2026-11-29 is 10 GB a month free and then $0.015 per GB-month for standard storage.

A repository's name becomes its directory name by mirroring it, which is settled here as an engineering determination. A repository is published as an owner and a name with a slash between them, so its cache directory is two levels under the root, the owner then the name, and its archive is kept under that same two-level path with a suffix. Flattening the slash into another character was refused because two different repositories can flatten to one name, and a cache directory shared by two repositories is the defect this whole section exists to remove.

What the harness does if local disk fills anyway is derived rather than ruled. It starts nothing new and records that it stopped, because ruling `slop-audit-7n2b` holds the alternative: the volume reached zero bytes, every measurement in all four lanes failed at that moment, and all of those failures were ours.

No time bound exists at all, and section 6 carries that decision.

How the harness learns the free space it is required to check is settled here as an engineering determination. The standard library reports the free space of a given path on both machines, so the harness asks the library rather than running the system's own `df`, whose flags and output shape differ between the Mac and the Debian server. A harness that shelled out to `df` would refuse every repository on one of the two machines while reporting a disk problem, which is a limit of ours wearing a repository's name, and ruling `slop-audit-j123` forbids that.

**GAPS.** Which environment variable points each package manager at a given directory is owed. The harness has to set those variables rather than forward whatever the measuring machine's shell already set, and the name differs by tool. They are a fact about the tools and are read from the tools' own documentation rather than from the corpus.

How the harness learns which processes still hold a path is also owed. It has to know before it deletes a measured repository's cache directory, because deleting a directory a process is still writing into loses that write and can archive a half-written tree. The two operating systems answer that question in different ways and neither way is in the standard library, so this is read from each system's own documentation.

## 10. What the harness never does

Adam's ruling of 2026-11-14 settles two. The harness never overrides a project's own test skip. The harness does not buy a licence to cross a wall: two Unity repositories stay in the corpus with rows that record the wall.

Ruling `slop-audit-j123` settles a third, as an incident rather than as a rule: two of the harness's own configure flags were recorded as test failures belonging to `openjdk/jdk`. A limit of ours must never appear as a property of the repository.

A row never states whose limit ended a run. It states what ran, what it exited with, and what it wrote, and section 8 governs that record. Reading a verdict out of the record is a person's work and happens after the run.

The harness never decides whether the machine has room for another measurement. Ruling `slop-audit-o2p8` makes the panel of record serial, so the harness answers for one repository and whatever calls it decides how many run at once. A harness that waited for a load average to fall, or that read how much memory the machine had left, would be scheduling, and scheduling is neither file management nor calling.

Disk is the one resource the harness does refuse on, and section 9 carries that refusal. The difference is not a preference. A loaded machine can run the same measurement an hour later, so waiting is a schedule. A volume with no room cannot hold the measurement at all, so refusing is the answer, and ruling `slop-audit-7n2b` is what refusing prevents. The harness does not hold the number it refuses below, because no ruling sets one, and section 9 records what it saw instead of deciding against a floor it invented.

**GAPS.** None.

## 11. The gaps, gathered

Adam answered thirteen questions on 2026-11-29 and a fourteenth on 2026-11-30, and no decision of his is outstanding. The thirteenth came back to him because a red test found that his eleventh answer did not reach every runner. All fourteen, in the order he gave them:

1. All nine languages may publish, and every row says whether its language is one of the registered four or one of the five added after the freeze.
2. Taking numbers out of a report file is reading, so the harness does it and the audit bands them.
3. A failed measurement records everything and labels nothing, because the cause is assigned later by a person reading the record.
4. A run has no time limit.
5. Each repository downloads into a directory of its own, named for it, and that directory survives the measurement.
6. A measured repository's directory is compressed off the machine and restored if the repository is measured again.
7. The archives go to Cloudflare R2.
8. The version a repository asks for is installed with Homebrew.
9. A version Homebrew has dropped is installed the way the repository itself expects.
10. A repository is measured through the runner it actually uses, not through the registered one.
11. A runner that cannot shuffle is handed an order the harness shuffled itself.
12. Every run draws a fresh seed, and the paper publishes all five.
13. A runner that will neither shuffle nor accept an order gets no determinism reading, and the row records that the runner would take no order.
14. The harness runs on macOS as well as on the Debian server, and every run is proved on the Mac before bigvps takes it.

Two determinations were settled on 2026-11-30 and are recorded in the sections they govern rather than here. Free space is read from the standard library and not from the system's `df`, in section 9. The location of a version Homebrew installed is asked of Homebrew, in section 4.

Eight determinations are left and not one of them is a decision Adam owes. They fall into three kinds, by what answers them.

Three are answered by reading documentation. Which installer serves Java and Go when Homebrew has dropped the version, and which file a Go repository declares its version in, both in section 4. Which environment variable points each package manager at a given directory, in section 9. How each operating system reports which processes still hold a path, also in section 9.

Two are answered by running each tool and watching what it does. Which test runners will accept an order handed to them, and which exit status means passed, failed and never built for a given runner, both in section 6. Neither is in any documentation that was searched for it.

Three are answered only by reading the panel's own corpus. How the harness learns which runner a repository uses, and how it lists that repository's tests, both in section 3. Which build systems must have an install path, in section 5. Which report formats the harness reads per language and where it looks for each, in section 7. These three stopped waiting on bigvps on 2026-11-30: all 400 repositories of the corpus are cloned on the Mac at `/Users/adamw/panel/clones`, and section 4's Java answer above was read from them.

Each of the seven goes into a `.hd` as a question the declaration settles before any feature is written, and `hd-author`'s own discipline still refuses to invent a detail this specification does not state. Where a determination is still owed, the declaration leaves that part of the harness undeclared and the code leaves it unwritten, rather than guessing it.
