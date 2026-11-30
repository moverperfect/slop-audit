# scenario: archive_name_for decides the name a compressed directory is kept under
# inherits: hd=tools/l1_analyzer/cache_archive.hd::archive_name_for -> feature=tools/l1_analyzer/features/cache_archive.feature::archive_name_for decides the name a compressed directory is kept under
"""The name a compressed directory is kept under, in both places one is needed.

There were two cards here, one for the path beside the directory and one for the storage key,
until the slop audit found that they left one shape behind once every name and quoted string
was erased. One card now takes what the archive is made from and returns its name, and the
caller's argument is what makes each use correct.

The rows pin four things and no suffix, because nothing settles a suffix. The thing it was made
from survives into the answer, at the front, so a path stays beside its directory and a
repository's name stays a key with no leading slash. The answer is never the base itself, so
nothing is ever compressed over the top of what it was made from. One base always gives one
name, so a second measurement asks storage for the object the first one wrote. And two bases
never give one name, so one repository's archive cannot overwrite another's.
"""

from l1_analyzer.cache_archive import archive_name_for

_BASES = (
    ("a cache directory's own path", "/caches/openjdk/jdk"),
    ("its sibling under one owner", "/caches/openjdk/jmh"),
    ("the same repository name under another owner", "/caches/someone-else/jdk"),
    ("a directory under a different root", "/mnt/bigdisk/caches/openjdk/jdk"),
    ("a repository's published name, which is what a storage key is made from", "openjdk/jdk"),
    ("another repository's published name", "pytest-dev/pytest"),
    ("a published name whose last segment another owner also uses", "someone-else/pytest"),
)


def probe_archive_name_for() -> list[str]:
    bad: list[str] = []
    for row, base in _BASES:
        got = archive_name_for(base)

        if not got.startswith(base):
            bad.append(
                f"archive_name_for({row}) -> {got!r}, which does not begin with {base!r}; what "
                f"the archive was made from has to survive into its name, or a path leaves its "
                f"directory and a key grows a segment nobody asked for"
            )
        if got == base:
            bad.append(
                f"archive_name_for({row}) -> {got!r}, which is the base itself; an archive "
                f"named after the thing it was made from is written over that thing"
            )
        again = archive_name_for(base)
        if again != got:
            bad.append(
                f"archive_name_for({row}) -> {got!r} on the first call and {again!r} on the "
                f"second; a second measurement must ask storage for the first one's object"
            )

    seen: dict[str, str] = {}
    for row, base in _BASES:
        got = archive_name_for(base)
        if got in seen:
            bad.append(
                f"archive_name_for({row}) -> {got!r}, which archive_name_for({seen[got]}) "
                f"already holds; one archive would be written over another"
            )
        seen[got] = row
    return bad


def test_archive_name_for_decides_the_name_a_compressed_directory_is_kept_under() -> None:
    assert probe_archive_name_for() == []
