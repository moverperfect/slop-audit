"""One repository's package cache directory and the archive it becomes, as far as it is settled.

Written from tools/l1_analyzer/cache_archive.hd, its feature file, and its four red tests, and
from nothing else. The declaration holds fourteen cards and this file holds three of them: the
pure core, `directory_for`, `archive_name_for` and `stored_record`, plus the records they are
written in terms of.

The other eleven cards are absent rather than stubbed. `cache_on_disk` and `archive_in_storage`
ask the filesystem and object storage; `compress`, `upload`, `remove_local`, `download` and
`unpack` move bytes; `send_away` and `bring_back` sequence them; `send_to_storage` and
`restore_from_storage` are the two doors that read the three storage settings out of the
environment. None of the eleven can be written until the one thing section 9 of
tools/l1_analyzer/specs/01-test-harness.md still owes is read: which environment variable points
each package manager at a given directory. A placeholder for any of them would answer a question
that specification says nobody has answered.

Every record here is a TypedDict, which section 1 of that specification settles.

Nothing in this file reads or writes anything. All four cards decide a name or gather what they
were told, and the cards that touch the disk and the network are the eleven that are not here.
"""

from __future__ import annotations

from typing import TypedDict


class Repository(TypedDict):
    """One repository under measurement.

    The same two fields the suite_runs module declares, deliberately spelled the same, because
    a reader who meets Repository in both places must meet one record and not two."""

    name: str
    root: str


class CacheDirectory(TypedDict):
    """Where one repository's downloads go.

    Section 9 settles that the directory is named for the repository and that the harness sets
    it, rather than inheriting whatever the measuring machine's shell already pointed at, which
    is how 400 repositories came to share one folder."""

    repository: str
    path: str


class Archive(TypedDict):
    """The compressed copy of one repository's directory.

    The size is kept because section 8 keeps everything a run produced, and because nothing yet
    knows what 400 of these come to."""

    repository: str
    path: str
    bytes: int


class Stored(TypedDict):
    """What happened when one repository's directory went away.

    `local_removed` is its own field because an archive that went up while the local copy stayed
    is not the same event as one that went up and freed the disk."""

    repository: str
    key: str
    bytes: int
    local_removed: bool


# inherits: hd=tools/l1_analyzer/cache_archive.hd::directory_for -> feature=tools/l1_analyzer/features/cache_archive.feature::directory_for decides the one directory a repository's downloads go to -> test=tools/l1_analyzer/tests/test_cache_archive_directory_for.py::probe_directory_for
# hd: directory_for
def directory_for(repository: Repository, root: str) -> CacheDirectory:
    """The one directory a repository's downloads go to.

    A repository is published as an owner and a name with a slash between them, so its directory
    is two levels under the root, the owner and then the name. Section 9 settles that and refuses
    the alternative: flattening the slash into another character lets two different repositories
    flatten to one name, and a directory shared by two repositories is the defect that section
    exists to remove. The repository's own name is therefore carried through untouched."""
    return {"repository": repository["name"], "path": f"{root}/{repository['name']}"}


# inherits: hd=tools/l1_analyzer/cache_archive.hd::archive_name_for -> feature=tools/l1_analyzer/features/cache_archive.feature::archive_name_for decides the name a compressed directory is kept under -> test=tools/l1_analyzer/tests/test_cache_archive_archive_name_for.py::probe_archive_name_for
# hd: archive_name_for
def archive_name_for(base: str) -> str:
    """The name a compressed directory is kept under: what it was made from, plus one suffix.

    It serves both places a compressed directory needs a name, and the caller's argument is what
    makes each one correct. The directory's own path gives a file beside that directory and never
    inside it, because a compressor writing into the tree it reads finds its own output. The
    repository's own name gives a storage key that begins with no slash, because a key that
    begins with one makes an empty first segment in storage.

    There were two cards here, one per caller, until the slop audit found they left one shape
    behind once every name and quoted string was erased."""
    return f"{base}{_SUFFIX}"


# What a compressed directory is called, in one place, because the path on disk and the key in
# storage have to agree: an archive written under one name and fetched under another is an
# archive nobody can bring back.
_SUFFIX = ".tar.zst"


# inherits: hd=tools/l1_analyzer/cache_archive.hd::stored_record -> feature=tools/l1_analyzer/features/cache_archive.feature::stored_record gathers what happened when a directory went away -> test=tools/l1_analyzer/tests/test_cache_archive_stored_record.py::probe_stored_record
# hd: stored_record
def stored_record(
    repository: Repository, key: str, archive: Archive, local_removed: bool
) -> Stored:
    """The four facts about one directory going away, gathered and not judged.

    Which repository it was, the name the archive went up under, how large it was, and whether
    the local directory was really removed afterwards. Nothing here checks any of the four, and
    nothing decides what they mean."""
    return {
        "repository": repository["name"],
        "key": key,
        "bytes": archive["bytes"],
        "local_removed": local_removed,
    }
