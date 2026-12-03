# scenario: directory_for decides the one directory a repository's downloads go to
# inherits: hd=tools/l1_analyzer/cache_archive.hd::directory_for -> feature=tools/l1_analyzer/features/cache_archive.feature::directory_for decides the one directory a repository's downloads go to
"""One repository's downloads go to one directory, and this is the card that says which.

The rule the rows below pin comes from section 9 of tools/l1_analyzer/specs/01-test-harness.md:
a repository is published as an owner and a name with a slash between them, so its cache
directory is two levels under the root, the owner and then the name. Flattening the slash into
another character was refused there, because two different repositories can flatten to one
name, and a directory shared by two repositories is the defect that section exists to remove.
"""

from l1_analyzer.cache_archive import directory_for

_ROWS = (
    (
        "a repository whose owner and name are both ordinary",
        {"name": "openjdk/jdk", "root": "/checkouts/openjdk-jdk"},
        "/caches",
        {"repository": "openjdk/jdk", "path": "/caches/openjdk/jdk"},
    ),
    (
        "a second repository under the same owner",
        {"name": "openjdk/jmh", "root": "/checkouts/openjdk-jmh"},
        "/caches",
        {"repository": "openjdk/jmh", "path": "/caches/openjdk/jmh"},
    ),
    (
        "two owners whose repositories share a name",
        {"name": "pytest-dev/pytest", "root": "/checkouts/pytest-dev-pytest"},
        "/caches",
        {"repository": "pytest-dev/pytest", "path": "/caches/pytest-dev/pytest"},
    ),
    (
        "the same name under a different owner, which must not collide with the row above",
        {"name": "someone-else/pytest", "root": "/checkouts/someone-else-pytest"},
        "/caches",
        {"repository": "someone-else/pytest", "path": "/caches/someone-else/pytest"},
    ),
    (
        "a root that is not the one the rows above use",
        {"name": "openjdk/jdk", "root": "/checkouts/openjdk-jdk"},
        "/mnt/bigdisk/caches",
        {"repository": "openjdk/jdk", "path": "/mnt/bigdisk/caches/openjdk/jdk"},
    ),
)


def probe_directory_for() -> list[str]:
    bad: list[str] = []
    for row, repository, root, expected in _ROWS:
        got = directory_for(repository, root)
        if got != expected:
            bad.append(f"directory_for({row}) -> {got!r}, expected {expected!r}")

    # No two of the five rows may land on one directory. A shared directory is the whole
    # reason the per-repository rule exists, so it is checked across the rows and not inside
    # any one of them.
    paths: dict[str, str] = {}
    for row, repository, root, _expected in _ROWS:
        path = directory_for(repository, root)["path"]
        if path in paths:
            bad.append(
                f"directory_for({row}) -> {path!r}, which directory_for({paths[path]}) "
                f"already holds; two repositories must never share a directory"
            )
        paths[path] = row
    return bad


def test_directory_for_decides_the_one_directory_a_repositorys_downloads_go_to() -> None:
    assert probe_directory_for() == []
