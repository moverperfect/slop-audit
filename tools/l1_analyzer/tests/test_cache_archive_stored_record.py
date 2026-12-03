# scenario: stored_record gathers what happened when a directory went away
# inherits: hd=tools/l1_analyzer/cache_archive.hd::stored_record -> feature=tools/l1_analyzer/features/cache_archive.feature::stored_record gathers what happened when a directory went away
"""Four facts about one directory going away, gathered and not judged.

An archive that went up while the local copy stayed is not the same event as one that went up
and freed the disk, which is why whether the local copy was really removed is its own field.
The rows below pin all four values coming back unchanged, both answers to that last one, and
nothing added.
"""

from l1_analyzer.cache_archive import stored_record

_ROWS = (
    (
        "an archive that went up and freed the disk",
        {"name": "openjdk/jdk", "root": "/checkouts/openjdk-jdk"},
        "openjdk/jdk.tar.zst",
        {"repository": "openjdk/jdk", "path": "/caches/openjdk/jdk.tar.zst", "bytes": 4_823_662_144},
        True,
        {
            "repository": "openjdk/jdk",
            "key": "openjdk/jdk.tar.zst",
            "bytes": 4_823_662_144,
            "local_removed": True,
        },
    ),
    (
        "an archive that went up while the local copy stayed",
        {"name": "pytest-dev/pytest", "root": "/checkouts/pytest-dev-pytest"},
        "pytest-dev/pytest.tar.zst",
        {"repository": "pytest-dev/pytest", "path": "/caches/pytest-dev/pytest.tar.zst", "bytes": 91_204},
        False,
        {
            "repository": "pytest-dev/pytest",
            "key": "pytest-dev/pytest.tar.zst",
            "bytes": 91_204,
            "local_removed": False,
        },
    ),
    (
        "a repository whose directory compressed to nothing at all",
        {"name": "Unity-Technologies/ml-agents", "root": "/checkouts/unity-ml-agents"},
        "Unity-Technologies/ml-agents.tar.zst",
        {
            "repository": "Unity-Technologies/ml-agents",
            "path": "/caches/Unity-Technologies/ml-agents.tar.zst",
            "bytes": 0,
        },
        True,
        {
            "repository": "Unity-Technologies/ml-agents",
            "key": "Unity-Technologies/ml-agents.tar.zst",
            "bytes": 0,
            "local_removed": True,
        },
    ),
)


def probe_stored_record() -> list[str]:
    bad: list[str] = []
    for row, repository, key, archive, local_removed, expected in _ROWS:
        got = stored_record(repository, key, archive, local_removed)
        if got != expected:
            bad.append(f"stored_record({row}) -> {got!r}, expected {expected!r}")
    return bad


def test_stored_record_gathers_what_happened_when_a_directory_went_away() -> None:
    assert probe_stored_record() == []
