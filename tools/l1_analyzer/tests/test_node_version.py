"""Which node a project asked for, and which of this machine's nodes answers it.

Every range here is one a repository in the Paper A TypeScript panel actually writes, which
is why they are odd: `>= 22 <27` from grafana, `^20.19.0 || ^22.12.0 || >=23` from
chrome-devtools-mcp, `24.x` from reactive-resume, a bare `26` from directus. The panel ran all
75 of them under one node, because the only version selection this harness had was sourcing
nvm, and the research host uses fnm.

Pure throughout, apart from the two tests that read a directory, so the whole table can be
asserted on plain values rather than by installing five nodes.
"""

import json
from pathlib import Path

import pytest
from l1_analyzer import node_version


@pytest.mark.parametrize("wanted,version,admitted", [
    # The alternatives are separated by ||, and the comparisons inside one must all hold.
    ("^20.19.0 || ^22.12.0 || >=23", (20, 19, 0), True),
    ("^20.19.0 || ^22.12.0 || >=23", (20, 18, 0), False),
    ("^20.19.0 || ^22.12.0 || >=23", (21, 0, 0), False),
    ("^20.19.0 || ^22.12.0 || >=23", (26, 13, 0), True),
    (">=22.22.3 <23 || >=24.11", (22, 23, 4), True),
    (">=22.22.3 <23 || >=24.11", (23, 0, 0), False),
    (">=22.22.3 <23 || >=24.11", (26, 13, 0), True),
    # A space between an operator and its version is one comparison, not two. grafana writes
    # `>= 22 <27`, and splitting it on whitespace made four tokens, two of them an operator
    # with nothing after it, and read the range as "any version at all, below 23".
    (">= 22 <27", (26, 13, 0), True),
    (">= 22 <27", (27, 0, 0), False),
    (">= 14", (26, 0, 0), True),
    # A bare version is as wide as the numbers it leaves out, which is how npm reads it too.
    ("26", (26, 13, 0), True),
    ("26", (25, 9, 9), False),
    ("24.x", (24, 0, 0), True),
    ("24.x", (25, 0, 0), False),
    ("v24", (24, 1, 0), True),
    ("^26.5.1", (26, 5, 0), False),
    ("^26.5.1", (26, 9, 9), True),
    ("~20.19.0", (20, 19, 9), True),
    ("~20.19.0", (20, 20, 0), False),
    (">=22.19", (22, 18, 9), False),
    (">22.19.0", (22, 19, 1), True),
    (">22.19.0", (22, 19, 0), False),
    ("<=22.19.0", (22, 19, 0), True),
    ("<=22.19.0", (22, 19, 1), False),
    ("*", (26, 0, 0), True),
])
def test_the_ranges_the_panel_actually_writes(wanted, version, admitted):
    assert node_version.allows(wanted, version) is admitted


@pytest.mark.parametrize("wanted", ["lts/*", "node", "iron", ">=", "", "   "])
def test_a_pin_this_cannot_read_is_not_a_pin_that_admits_everything(wanted):
    """`lts/*` names a version only nvm can resolve. Reading it as a wildcard would run the
    newest node on the machine and report it as the version the project asked for, which is
    the silent substitution this whole module exists to stop."""
    assert node_version.readable(wanted) is False
    assert node_version.allows(wanted, (26, 0, 0)) is False


def test_a_range_is_readable_when_any_alternative_is():
    assert node_version.readable(">=20 || lts/*") is True


@pytest.mark.parametrize("nvmrc,node_version_file,engines,expected", [
    # The order is the order of intent: the two files exist only to pin a version, and
    # engines.node is a range the project will also accept.
    ("v24\n", "22", ">=20", ("v24", ".nvmrc")),
    ("", "22\n", ">=20", ("22", ".node-version")),
    ("", "", ">=20.19.0 <23", (">=20.19.0 <23", "engines.node")),
    ("  \n", "", "", ("", "")),
])
def test_where_a_project_says_which_node_it_wants(nvmrc, node_version_file, engines, expected):
    assert node_version.pin_of(nvmrc, node_version_file, engines) == expected


def test_the_highest_satisfying_node_is_the_one_chosen():
    """A project saying `>=22` is saying 22 is the floor, and the newest node is what its
    users have. The versions arrive newest first, the way the installed list reports them."""
    installed = [("v26.13.0", Path("/n/26/bin")), ("v24.22.2", Path("/n/24/bin")),
                 ("v22.23.4", Path("/n/22/bin"))]
    chosen = node_version.chosen(">=22", "engines.node", installed)
    assert chosen["version"] == "v26.13.0" and chosen["directory"] == Path("/n/26/bin")
    assert chosen["why"] == ""
    assert node_version.chosen("22.x", "engines.node", installed)["version"] == "v22.23.4"


def test_a_pin_no_installed_node_answers_is_a_reason_rather_than_a_substitution():
    installed = [("v22.23.4", Path("/n/22/bin"))]
    chosen = node_version.chosen(">=26", "engines.node", installed)
    assert chosen["directory"] is None
    assert chosen["why"] == ("no node this machine has installed satisfies "
                             "engines.node '>=26'")
    # The pin is still carried, because the row has to be able to print what was asked for.
    assert chosen["pin"] == ">=26" and chosen["source"] == "engines.node"


def test_a_project_that_pins_nothing_says_so():
    chosen = node_version.chosen("", "", [("v22.23.4", Path("/n/22/bin"))])
    assert chosen["directory"] is None and chosen["why"] == "the project pins no node version"


def test_an_unreadable_pin_is_reported_before_any_version_is_compared():
    chosen = node_version.chosen("lts/*", ".nvmrc", [("v26.13.0", Path("/n/26/bin"))])
    assert chosen["directory"] is None
    assert "not a version range this harness reads" in chosen["why"]


def test_the_note_a_row_carries_says_what_was_asked_and_what_happened():
    met: node_version.Choice = {"directory": Path("/n/26/bin"), "version": "v26.13.0",
                                "pin": "26", "source": "engines.node", "why": ""}
    assert node_version.note(met) == " (for engines.node 26)"
    unmet: node_version.Choice = {"directory": None, "version": "", "pin": ">=26",
                                 "source": "engines.node", "why": "no node this machine has"}
    assert node_version.note(unmet) == \
        " (engines.node asks for >=26; no node this machine has)"
    nothing: node_version.Choice = {"directory": None, "version": "", "pin": "", "source": "",
                                   "why": "the project pins no node version"}
    assert node_version.note(nothing) == ""


def test_the_version_managers_installs_are_read_from_their_own_directories(tmp_path,
                                                                           monkeypatch):
    """fnm is not a shell function and keeps its versions in a directory anybody can read,
    which is what makes this work without sourcing anything. nvm's layout is read the same
    way, so a machine with either is honoured."""
    for version in ("v22.23.4", "v26.13.0"):
        (tmp_path / "fnm" / "node-versions" / version / "installation" / "bin").mkdir(parents=True)
        (tmp_path / "fnm" / "node-versions" / version / "installation" / "bin"
         / "node").write_text("#!/bin/sh\n")
    (tmp_path / "nvm" / "versions" / "node" / "v18.20.8" / "bin").mkdir(parents=True)
    (tmp_path / "nvm" / "versions" / "node" / "v18.20.8" / "bin" / "node").write_text("")
    monkeypatch.setenv("FNM_DIR", str(tmp_path / "fnm"))
    monkeypatch.setenv("NVM_DIR", str(tmp_path / "nvm"))
    found = node_version._installed()
    # Newest first, so the choice is the newest version the pin admits.
    assert [name for name, _directory in found] == ["v26.13.0", "v22.23.4", "v18.20.8"]
    assert found[0][1] == (tmp_path / "fnm" / "node-versions" / "v26.13.0" / "installation"
                           / "bin")


def test_a_version_directory_with_no_node_in_it_is_not_a_node(tmp_path, monkeypatch):
    # A half-removed install is a directory named after a version with nothing to run. Taking
    # it would put a PATH entry in front of the real node and the suite would find nothing.
    (tmp_path / "fnm" / "node-versions" / "v24.0.0" / "installation" / "bin").mkdir(parents=True)
    monkeypatch.setenv("FNM_DIR", str(tmp_path / "fnm"))
    monkeypatch.setenv("NVM_DIR", str(tmp_path / "absent"))
    assert node_version._installed() == []


def test_an_exact_pin_nothing_matches_gets_the_newest_node_on_that_major_line():
    """cherry-studio's `.nvmrc` reads 24.18.1 and the research host carries 24.22.2. Refusing
    the near miss ran the suite under node 22, which is further from what the project asked
    for, and the row then said the pin was unmet without saying what it got instead."""
    installed = [("v26.13.0", Path("/n/26/bin")), ("v24.22.2", Path("/n/24/bin")),
                 ("v22.23.4", Path("/n/22/bin"))]
    chosen = node_version.chosen("24.18.1", ".nvmrc", installed)
    assert chosen["directory"] == Path("/n/24/bin") and chosen["version"] == "v24.22.2"
    assert "newest on the major line it asks for" in chosen["why"]


def test_a_pin_whose_major_line_this_machine_does_not_have_is_still_refused():
    chosen = node_version.chosen(">=30", "engines.node", [("v26.13.0", Path("/n/26/bin"))])
    assert chosen["directory"] is None and "satisfies" in chosen["why"]


@pytest.mark.parametrize("wanted,lines", [
    ("24.18.1", {24}),
    (">=22.22.3 <23 || >=24.15.0", {22, 24}),
    ("^20.19.0 || ^22.12.0 || >=23", {20, 22, 23}),
    ("<26", {0}),
])
def test_the_major_lines_a_range_asks_about(wanted, lines):
    assert node_version.majors_in(wanted) == lines


# --- The query a caller outside this process asks -------------------------


def test_the_engines_range_is_read_here_when_the_caller_holds_only_a_path(tmp_path):
    """`for_repo` takes the range from a caller that has already parsed the manifest. The
    panel driver has not parsed anything, so `for_manifest` reads it, and the two must
    agree about the same project."""
    (tmp_path / "package.json").write_text(json.dumps({"engines": {"node": ">=24"}}))
    assert node_version.for_manifest(tmp_path)["pin"] == ">=24"
    assert node_version.for_manifest(tmp_path)["source"] == "engines.node"


def test_a_pin_file_still_beats_the_engines_range(tmp_path):
    """The order of intent is `for_repo`'s and this must not invent its own: a project that
    ships a pin file has named an exact version, and engines is what it will also accept."""
    (tmp_path / "package.json").write_text(json.dumps({"engines": {"node": ">=18"}}))
    (tmp_path / ".nvmrc").write_text("24.22.2\n")
    assert node_version.for_manifest(tmp_path)["pin"] == "24.22.2"
    assert node_version.for_manifest(tmp_path)["source"] == ".nvmrc"


def test_a_manifest_nobody_can_parse_leaves_the_pin_files_to_answer(tmp_path):
    """A repository with no readable manifest declares no engines range, which is all this
    read is asked for. AdGuardHome carries no root package.json at all."""
    (tmp_path / "package.json").write_text("{not json")
    (tmp_path / ".node-version").write_text("22\n")
    assert node_version.for_manifest(tmp_path)["pin"] == "22"
    (tmp_path / ".node-version").unlink()
    assert node_version.for_manifest(tmp_path)["pin"] == ""


def test_a_manifest_with_no_engines_table_is_not_an_error(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({"name": "x", "engines": None}))
    assert node_version.for_manifest(tmp_path)["why"] == "the project pins no node version"


def test_the_four_facts_a_caller_across_a_process_boundary_needs():
    """The driver cannot import this package, so it reads the answer as JSON. Every field is
    present and null rather than absent when there is nothing to say: a caller reading a
    missing key and a caller reading a null are the same caller written twice, and the
    second one puts the string "None" on PATH."""
    answered: node_version.Choice = {"directory": Path("/fnm/v24/bin"), "version": "v24.22.2",
                                     "pin": ">=24", "source": "engines.node", "why": ""}
    assert node_version.as_data(answered) == {
        "directory": "/fnm/v24/bin", "version": "v24.22.2", "pin": ">=24",
        "source": "engines.node", "why": None}
    unanswered: node_version.Choice = {"directory": None, "version": "", "pin": "stable",
                                       "source": ".node-version",
                                       "why": "the .node-version pin 'stable' is not a "
                                              "version range this harness reads"}
    as_data = node_version.as_data(unanswered)
    assert as_data["directory"] is None and as_data["version"] is None
    assert "not a version range" in str(as_data["why"])
    assert set(as_data) == {"directory", "version", "pin", "source", "why"}


# --- A node this harness chose is not a fact about the project ------------


_INSTALLED = [("v26.13.0", Path("/fnm/26/bin")), ("v24.22.2", Path("/fnm/24/bin")),
              ("v22.23.4", Path("/fnm/22/bin")), ("v18.20.8", Path("/fnm/18/bin"))]


def test_a_project_that_pins_nothing_gets_a_node_that_can_shuffle():
    """Eugeny/tabby ships no .nvmrc, no .node-version and no engines, so it ran on the
    ambient node 22.23.4 and L1.20 refused because node's own runner takes --test-randomize
    from 24, while 24.22.2 and 26.13.0 sat installed (2026-11-12). That refusal was this
    harness choosing a runtime and blaming the result on the project."""
    unpinned: node_version.Choice = {"directory": None, "version": "", "pin": "",
                                     "source": "", "why": "the project pins no node version"}
    got = node_version.able_to_shuffle(unpinned, 24, _INSTALLED)
    # The OLDEST that can shuffle, not the newest: nobody asked, so the smallest step from
    # the ambient default is the least this harness can impose.
    assert got["version"] == "v24.22.2"
    assert got["directory"] == Path("/fnm/24/bin")
    assert "takes --test-randomize from node 24" in got["why"]


def test_a_pin_is_never_overridden_to_make_an_indicator_measurable():
    """A project pinning node 18 keeps node 18 and keeps the refusal with its reason, because
    running its suite on a node it never claimed to support measures something it does not
    publish."""
    pinned: node_version.Choice = {"directory": Path("/fnm/18/bin"), "version": "v18.20.8",
                                   "pin": "18", "source": "engines.node", "why": ""}
    assert node_version.able_to_shuffle(pinned, 24, _INSTALLED) == pinned
    # Including a pin this machine could not satisfy: the reason belongs to the pin, not to
    # whatever would make the indicator report.
    unmet: node_version.Choice = {"directory": None, "version": "", "pin": "lts/*",
                                  "source": ".nvmrc",
                                  "why": "not a version range this harness reads"}
    assert node_version.able_to_shuffle(unmet, 24, _INSTALLED) == unmet


def test_a_machine_with_nothing_new_enough_keeps_its_refusal():
    unpinned: node_version.Choice = {"directory": None, "version": "", "pin": "",
                                     "source": "", "why": "the project pins no node version"}
    older = [("v22.23.4", Path("/fnm/22/bin")), ("v18.20.8", Path("/fnm/18/bin"))]
    assert node_version.able_to_shuffle(unpinned, 24, older) == unpinned
