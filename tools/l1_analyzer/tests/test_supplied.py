"""supplied — the fetch and unpack this harness does for the tools it supplies.

Nothing here replaces a name inside the package. The fetch is exercised against real files on
disk and a real archive built in the test, which is what the module's own callers do.
"""

import hashlib
import zipfile

import pytest
from l1_analyzer import supplied


def test_one_directory_per_tool_and_version(tmp_path):
    # The version is in the directory name rather than inside it, so a pinned version that
    # changes leaves the earlier download alone and two runs of two versions can be compared.
    one = supplied.cache_dir("jacoco", "0.8.16")
    two = supplied.cache_dir("jacoco", "0.8.17")
    assert one != two
    assert one.name == "jacoco-0.8.16" and two.name == "jacoco-0.8.17"


def test_a_digest_is_computed_the_way_its_publisher_writes_it():
    # Maven Central publishes hex and NuGet publishes base64, so the comparison is made in
    # the form the caller pinned rather than converted.
    assert supplied._digest(b"abc", "sha1") == hashlib.sha1(b"abc").hexdigest()
    assert supplied._digest(b"abc", "sha512-base64").endswith("==")


def test_an_unknown_digest_name_is_refused_rather_than_skipped():
    # Silently accepting an unknown name would skip the check the pinning exists to make.
    with pytest.raises(ValueError):
        supplied._digest(b"abc", "crc32")


def test_a_file_already_on_disk_is_not_fetched_again(tmp_path):
    # The download happens once per machine, not once per repository: three hundred
    # repositories would otherwise fetch the same jar three hundred times. The address here
    # is unreachable on purpose, so a second fetch would fail loudly.
    already = tmp_path / "tool.jar"
    already.write_bytes(b"the bytes from last time")
    assert supplied.fetched("https://0.0.0.0/never", already, "ignored", "sha1") == already
    assert already.read_bytes() == b"the bytes from last time"


def test_a_file_that_cannot_be_fetched_names_the_address(tmp_path):
    # The callers turn this into a not-applicable about the harness rather than the project.
    reason = supplied.fetched("https://0.0.0.0/never", tmp_path / "x.jar", "d", "sha1")
    assert isinstance(reason, str)
    assert "could not be fetched" in reason


def test_a_file_on_disk_whose_archive_is_wanted_is_unpacked_once(tmp_path):
    archive = tmp_path / "pkg.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("build/netstandard2.0/collector.dll", "bytes")
    into = tmp_path / "unpacked"
    got = supplied.unpacked(archive, into, "build/netstandard2.0")
    assert got == into / "build" / "netstandard2.0"
    assert (got / "collector.dll").exists()
    # Second call returns the same directory without extracting again.
    assert supplied.unpacked(archive, into, "build/netstandard2.0") == got


def test_an_archive_member_that_climbs_out_of_the_destination_is_refused(tmp_path):
    # These archives arrive from a package registry over the network, and an archive that can
    # write outside the directory it was given is the one thing an extraction must not permit.
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("../escaped.txt", "owned")
    reason = supplied.unpacked(archive, tmp_path / "unpacked", ".")
    assert isinstance(reason, str)
    assert "writes outside the directory" in reason
    assert not (tmp_path / "escaped.txt").exists()


def test_an_archive_with_no_such_inner_directory_says_so(tmp_path):
    archive = tmp_path / "pkg.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("build/net8.0/collector.dll", "bytes")
    reason = supplied.unpacked(archive, tmp_path / "unpacked", "build/netstandard2.0")
    assert isinstance(reason, str)
    assert "carries no build/netstandard2.0 directory" in reason


def test_an_unreadable_archive_is_a_reason_not_an_exception(tmp_path):
    archive = tmp_path / "pkg.zip"
    archive.write_bytes(b"not a zip at all")
    reason = supplied.unpacked(archive, tmp_path / "unpacked", ".")
    assert isinstance(reason, str)
    assert "could not be unpacked" in reason


def test_discarding_a_tool_that_was_never_fetched_is_not_an_error():
    # The state asked for is the state already held.
    supplied.discard("a-tool-nobody-fetched", "0.0.0")
