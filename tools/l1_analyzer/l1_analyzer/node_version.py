"""Which Node a JavaScript project asked for, and which of this machine's Nodes answers it.

THE VERSION A PROJECT PINS IS PART OF HOW IT SHIPS. docusaurus asks for node >=26.13,
directus for 26, trpc for ^24.0.0, and a suite run under node 22 because node 22 is what was
on PATH is not that project's suite. On 2026-11-11 the TypeScript panel ran every one of its
75 repositories under the one node on the auditor's PATH, and the rows said things like "The
CJS build of Vite's Node API is deprecated" and "coverage produced no data", which read as
facts about those projects and were facts about this machine.

`js_trace` already sourced nvm and ran `nvm use`, which works where nvm is installed and does
nothing anywhere else. The research host carries five Nodes under fnm, which is not a shell
function and keeps its versions in a directory anybody can read. So this module reads the
directories instead of asking a shell: the version managers all lay their installs out the
same way, one directory per version with a `bin` inside it.

Three questions, in the order a project answers them: `.nvmrc` and `.node-version`, which say
one version and are written for exactly this purpose, and then `engines.node`, which says a
range and is what npm itself enforces. The range language is npm's, and the part of it node
engines actually use is implemented here: `^`, `~`, the comparisons, `x` in place of a number,
`||` between alternatives, and a space between comparisons that must all hold.

Nothing here refuses. A project whose pin this machine cannot satisfy is still measured, under
the node that is there, and the choice says what was asked for and what it got so the row can
print both. An unreadable pin is its own answer, never a silent fall back to the ambient node.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import TypedDict

from l1_analyzer.boundary import boundary, text_or_empty

# One version, as three numbers. A pin is text and a comparison is arithmetic, so the text is
# turned into numbers once, at the edge of this module, and never compared as text: "9.0.0"
# sorts above "10.0.0" in every string comparison and below it in every real one.
Version = tuple[int, int, int]

# Where the version managers keep their installs. fnm puts a node under
# `node-versions/<version>/installation/bin`, nvm under `versions/node/<version>/bin`, and
# both name the directory after the version, which is the whole reason this can read them.
_MANAGERS = (("FNM_DIR", Path.home() / ".fnm", Path("node-versions"), Path("installation/bin")),
             ("NVM_DIR", Path.home() / ".nvm", Path("versions/node"), Path("bin")))


class Choice(TypedDict):
    """The node one run gets, what the project asked for, and why it is not what was asked.

    `directory` is absent rather than None-and-ignored: a caller that reads a path out of a
    choice that has none would put the string "None" on PATH, and the run would then fail
    for a reason that has nothing to do with the project. `why` is empty when the choice
    answers the pin, which is the only case where a reader needs no explanation."""
    directory: Path | None
    version: str
    pin: str
    source: str
    why: str


def _given(text: str) -> list[int] | None:
    """The numbers a version actually spells, or nothing when it spells none this can read.

    `[]` and `None` are two answers. `24.x` gives one number and a wildcard, `*` gives a
    range with no opinion at all, and `lts/*` gives a name only nvm can resolve. The first
    two are ranges this module can evaluate; the third is a pin it must say it cannot read."""
    core = text.strip().lstrip("v=").split("-", 1)[0].split("+", 1)[0]
    if core in ("*", "x", "X"):
        return []
    if not core:
        # No version at all is not "any version". A comparison written with nothing after it
        # cannot be read, and reading it as a wildcard would admit every node on the machine.
        return None
    numbers: list[int] = []
    for piece in core.split(".")[:3]:
        if piece in ("x", "X", "*"):
            break
        if not piece.isdigit():
            return None
        numbers.append(int(piece))
    return numbers or None


def _padded(given: list[int]) -> Version:
    """A version from the numbers that were written, the unwritten ones being zero."""
    filled = [*given, 0, 0, 0]
    return (filled[0], filled[1], filled[2])


def _bumped(given: list[int], place: int) -> Version:
    """The version one above `given` at `place`: the open end of a `^`, `~` or partial range.

    `^20.19.0` admits everything below 21.0.0 and `~20.19.0` everything below 20.20.0, which
    is the same arithmetic at two places."""
    filled = [*given, 0, 0, 0][:3]
    filled[place] += 1
    for later in range(place + 1, 3):
        filled[later] = 0
    return (filled[0], filled[1], filled[2])


def _comparator(token: str) -> tuple[Version, Version] | None:
    """The half-open window one comparison allows, or nothing when it cannot be read.

    Every operator in the range language is a window: `>=20.19.0` is [20.19.0, infinity),
    `^20.19.0` is [20.19.0, 21.0.0), `24.x` is [24.0.0, 25.0.0). Expressing them all one way
    means the intersection below is two comparisons rather than a table of operator pairs."""
    highest_possible: Version = (10_000, 0, 0)
    for operator in (">=", "<=", "==", "=", "^", "~", ">", "<"):
        if token.startswith(operator):
            given = _given(token[len(operator):])
            if given is None:
                return None
            if operator == "^":
                return _padded(given), _bumped(given, 0)
            if operator == "~":
                return _padded(given), _bumped(given, min(len(given), 2) - 1)
            # The comparisons read a partial version the way npm does, by filling the
            # missing numbers with zero: `>20` is `>20.0.0`, which 20.0.1 satisfies, and not
            # "above every 20". So the open end of `>` and the closed end of `<=` are both
            # one patch above the filled-in version.
            filled = [*given, 0, 0, 0][:3]
            if operator in (">=", ">"):
                return (_padded(given) if operator == ">="
                        else _bumped(filled, 2)), highest_possible
            if operator in ("<", "<="):
                return (0, 0, 0), (_padded(given) if operator == "<"
                                   else _bumped(filled, 2))
            return _padded(given), _bumped(given, len(given) - 1)
    given = _given(token)
    if given is None:
        return None
    # A bare version is a range as wide as the numbers it left out: `24` and `24.x` admit
    # every 24, `24.1` every 24.1, and `24.1.0` only itself. npm reads them the same way.
    return ((0, 0, 0), highest_possible) if given == [] else (
        _padded(given), _bumped(given, max(len(given) - 1, 0)))


# An operator and its version, written with a space between them. `">= 22 <27"` is two
# comparisons and splitting it on whitespace makes four tokens, two of them an operator with
# nothing after it. grafana writes it that way and so do five other repositories in the panel.
_LOOSE_OPERATOR = re.compile(r"([<>=~^]+)\s+")


def _tokens(group: str) -> list[str]:
    """The comparisons one alternative is made of, with the space npm tolerates between an
    operator and its version closed up."""
    return [token for token in _LOOSE_OPERATOR.sub(r"\1", group.strip()).split() if token]


def allows(wanted: str, version: Version) -> bool:
    """Whether a range admits a version. False when the range cannot be read at all, so a
    caller never treats "I could not read this pin" as "every version will do"."""
    for group in wanted.split("||"):
        windows = [_comparator(token) for token in _tokens(group)]
        if not windows or any(window is None for window in windows):
            continue
        if all(window is not None and window[0] <= version < window[1]
               for window in windows):
            return True
    return False


def readable(wanted: str) -> bool:
    """Whether any alternative in a range could be read. A pin nobody can read is a pin to
    report, not a pin to ignore: `lts/*` names a version only nvm resolves."""
    return any(_tokens(group)
               and all(_comparator(token) is not None for token in _tokens(group))
               for group in wanted.split("||"))


@boundary
def _installed() -> list[tuple[str, Path]]:
    """Every node this machine has under a version manager, newest first, each with its bin
    directory. The ambient node is not among them: it has no version directory to read."""
    found: list[tuple[Version, str, Path]] = []
    for variable, default, versions, inside in _MANAGERS:
        root = Path(os.environ.get(variable) or default) / versions
        try:
            entries = sorted(root.iterdir())
        except OSError:
            continue
        for entry in entries:
            given = _given(entry.name)
            if given is not None and given != [] and (entry / inside / "node").exists():
                found.append((_padded(given), entry.name, entry / inside))
    return [(name, directory) for _numbers, name, directory in sorted(found, reverse=True)]


def pin_of(nvmrc: str, node_version_file: str, engines: str) -> tuple[str, str]:
    """What the project asks for, and the file that asked. Both empty when it asks nothing.

    The order is the order of intent. `.nvmrc` and `.node-version` exist only to pin a
    version, so they are asked first; `engines.node` is a range the project will also accept
    and is what npm enforces, so it is asked last."""
    for text, source in ((nvmrc, ".nvmrc"), (node_version_file, ".node-version")):
        if text.strip():
            return text.strip(), source
    return (engines.strip(), "engines.node") if engines.strip() else ("", "")


def majors_in(wanted: str) -> set[int]:
    """The major lines a range asks about: the major of the lowest version each alternative
    admits. `>=22.22.3 <23 || >=24.15.0` asks about 22 and 24.

    Read for the near miss below, never for a match. A project pinning an exact 24.18.1 has
    asked for the 24 line, and a machine carrying 24.22.2 can answer that much."""
    majors = set()
    for group in wanted.split("||"):
        windows = [_comparator(token) for token in _tokens(group)]
        if windows and all(window is not None for window in windows):
            majors.add(max(window[0][0] for window in windows if window is not None))
    return majors


def chosen(pin: str, source: str, installed: list[tuple[str, Path]]) -> Choice:
    """The node to run under, from a pin and the versions this machine has.

    Pure, so the whole table of pins can be asserted against a fixed list of installs. The
    highest satisfying version is taken rather than the lowest: a project saying `>=22` is
    saying 22 is the floor, and the newest node is what its users have.

    A pin nothing satisfies gets the newest node on the major line it asked for, and the
    reason says so. cherry-studio's `.nvmrc` reads 24.18.1 and this machine carries 24.22.2:
    refusing the near miss would run the suite under node 22, which is further from what the
    project asked for and was what every row got before any of this existed."""
    if not pin:
        return {"directory": None, "version": "", "pin": "", "source": "",
                "why": "the project pins no node version"}
    if not readable(pin):
        return {"directory": None, "version": "", "pin": pin, "source": source,
                "why": f"the {source} pin {pin!r} is not a version range this harness reads"}
    numbered = [(name, directory, _given(name)) for name, directory in installed]
    usable = [(name, directory, given) for name, directory, given in numbered
              if given is not None and given != []]
    for name, directory, given in usable:
        if allows(pin, _padded(given)):
            return {"directory": directory, "version": name, "pin": pin, "source": source,
                    "why": ""}
    lines = majors_in(pin)
    for name, directory, given in usable:
        if given[0] in lines:
            return {"directory": directory, "version": name, "pin": pin, "source": source,
                    "why": f"no node here is exactly {pin!r}, and {name} is the newest on "
                           "the major line it asks for"}
    return {"directory": None, "version": "", "pin": pin, "source": source,
            "why": f"no node this machine has installed satisfies {source} {pin!r}"}


def for_project(nvmrc: str, node_version_file: str, engines: str) -> Choice:
    """The node one project gets: its pin, read from the three files that carry one, against
    the versions this machine has."""
    pin, source = pin_of(nvmrc, node_version_file, engines)
    return chosen(pin, source, _installed())


def for_repo(repo: Path, engines: str) -> Choice:
    """The node a repository's run gets: its own pin files, read here, and the `engines.node`
    range its caller read out of the manifest.

    THE VERSION A PROJECT PINS IS PART OF HOW IT SHIPS, and until 2026-11-11 the JavaScript
    harness honoured the pin only where nvm was installed, because sourcing nvm was the whole
    mechanism. Every one of the 75 TypeScript repositories in the panel was measured under
    the one node on PATH: node 22, for docusaurus, which asks for >=26.13, and for directus,
    which asks for 26."""
    return for_project(text_or_empty(repo / ".nvmrc"),
                       text_or_empty(repo / ".node-version"), engines)


def note(choice: Choice) -> str:
    """What a result owes its reader about the version pin: which file asked for what, and,
    when this machine could not answer it, that it could not.

    A pin that was met is still printed. A reader comparing two rows has to be able to see
    that one suite ran on the node its project asks for and the other did not."""
    if not choice["pin"]:
        return ""
    if choice["why"]:
        return f" ({choice['source']} asks for {choice['pin']}; {choice['why']})"
    return f" (for {choice['source']} {choice['pin']})"


def for_manifest(repo: Path) -> Choice:
    """The node a repository gets, reading its `engines.node` here as well as its pin files.

    `for_repo` takes the engines range from its caller, because `js_trace` has already
    parsed the manifest and parsing it twice would be two readings that can disagree.
    Nothing else has, so a caller holding only a path needs this one, and the driver that
    starts every measurement is exactly that caller.
    """
    try:
        declared = json.loads((repo / "package.json").read_text())
        engines = str((declared.get("engines") or {}).get("node") or "")
    # honest-code-allow: L1.21.8 - a repository with no readable manifest declares no engines range, which is this read's whole question, and `for_repo` then answers from the pin files alone
    except (OSError, json.JSONDecodeError, AttributeError, TypeError):
        engines = ""
    return for_repo(repo, engines)


def as_data(choice: Choice) -> dict[str, str | None]:
    """One choice as the four facts a caller outside this process needs, ready for JSON.

    THE DRIVER ASKS THIS ACROSS A PROCESS BOUNDARY, which is the whole reason the shape is
    written down here rather than assembled by whoever prints it. `run_panel` cannot import
    this package - its environment has no `l1_analyzer` - and making it a path dependency
    would couple the driver's lockfile to the analyzer's, so the driver that starts every
    measurement could be broken by a change to an analyzer dependency. It already talks to
    this package as a subprocess at the boundary, and this is one more question asked the
    same way.

    `directory` is null rather than absent when there is no answer, because a caller
    reading a missing key and a caller reading a null are the same caller written twice,
    and the second one puts the string "None" on PATH.
    """
    return {"directory": choice["directory"].as_posix() if choice["directory"] is not None else None,
            "version": choice["version"] or None,
            "pin": choice["pin"] or None,
            "source": choice["source"] or None,
            "why": choice["why"] or None}


def able_to_shuffle(choice: Choice, floor: int, installed: list[tuple[str, Path]]) -> Choice:
    """The same choice, or the oldest installed node that can shuffle when the project
    expressed no preference.

    NODE'S OWN TEST RUNNER TAKES `--test-randomize` FROM NODE 24, so L1.20 cannot be measured
    on a repository running it under an older node. Eugeny/tabby ships no `.nvmrc`, no
    `.node-version` and no `engines`, so it ran on this machine's ambient node 22.23.4 and
    its row read "node's own test runner takes --test-randomize from node 24 and this run is
    on v22.23.4" while 24.22.2 and 26.13.0 sat installed beside it (2026-11-12). That refusal
    was this harness choosing a runtime and then blaming the result on the project.

    ONLY WHERE THE PROJECT ASKED FOR NOTHING. A pin is a fact about how the project ships and
    this does not touch one: a project pinning node 18 keeps node 18 and keeps the refusal,
    with its reason, because running its suite on a node it never claimed to support would
    measure something it does not publish. The oldest that can shuffle rather than the
    newest, for the reason `chosen` takes the newest a RANGE admits and this is not a range:
    nobody asked, so the smallest step from the ambient default is the least this harness can
    impose.
    """
    if choice["pin"]:
        return choice
    for name, directory in sorted(installed, key=lambda one: _padded(_given(one[0]) or [0])):
        given = _given(name)
        if given is not None and given != [] and given[0] >= floor:
            return {"directory": directory, "version": name, "pin": "", "source": "",
                    "why": f"the project pins no node version, and node's own test runner "
                           f"takes --test-randomize from node {floor}, so this harness ran "
                           f"the oldest installed node that can shuffle"}
    return choice


def for_repo_against(repo: Path, engines: str,
                     installed: list[tuple[str, Path]]) -> Choice:
    """The node a repository gets, decided against a handed-in list of installs.

    `for_repo` reads this machine's installs itself, which is right for a caller that only
    wants an answer and wrong for one that must decide TWICE about the same repository: a
    choice resolved against the real machine and then adjusted against a handed-in list is
    one fact with two sources, and a test that hands in five nodes while the resolution reads
    a machine with none gets a pin resolved to nothing. Found by that test on 2026-11-12.

    The pin files are still read here, because reading them is this module's job and a
    caller holding only a path should not have to know their names."""
    pin, source = pin_of(text_or_empty(repo / ".nvmrc"),
                         text_or_empty(repo / ".node-version"), engines)
    return chosen(pin, source, installed)


def installs() -> list[tuple[str, Path]]:
    """Every node this machine has under a version manager, for a caller that will hand the
    list to a decision rather than let the decision reach for it.

    The boundary read, named, because `_installed` is private and a caller outside this
    module needs it: `node_host.node_choice` takes the installs as an argument so it can be
    exercised on plain values, which is this package's rule and the one its own test
    enforces."""
    return _installed()
