import hashlib

import pytest

from harnesskit import hashing

ABC = hashlib.sha256(b"abc").hexdigest()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_sha256_file(tmp_path):
    assert hashing.sha256_file(write(tmp_path / "a", "abc")) == ABC


def test_read_manifest(tmp_path):
    manifest = write(tmp_path / "m.sha256", f"{ABC}  sub/a b.txt\n\n")
    assert hashing.read_manifest(manifest) == (
        hashing.ManifestEntry(sha256=ABC, path="sub/a b.txt"),
    )


@pytest.mark.parametrize(
    "line", ["nothex  a", f"{ABC} a", f"{ABC}  /etc/passwd", f"{ABC}  "]
)
def test_read_manifest_rejects_bad_lines(tmp_path, line):
    manifest = write(tmp_path / "m.sha256", line + "\n")
    with pytest.raises(hashing.HashError, match="line 1"):
        hashing.read_manifest(manifest)


def test_read_manifest_rejects_repeats_and_empty(tmp_path):
    twice = write(tmp_path / "m", f"{ABC}  a\n{ABC}  a\n")
    with pytest.raises(hashing.HashError, match="listed twice"):
        hashing.read_manifest(twice)
    with pytest.raises(hashing.HashError, match="no files"):
        hashing.read_manifest(write(tmp_path / "e", "\n"))


def test_verify_manifest(tmp_path):
    write(tmp_path / "a", "abc")
    write(tmp_path / "b", "changed")
    manifest = write(tmp_path / "m", f"{ABC}  a\n{ABC}  b\n{ABC}  c\n")
    assert hashing.verify_manifest(manifest) == ["b: changed", "c: missing"]


def test_hash_files_ignores_order_and_sees_names_and_content(tmp_path):
    write(tmp_path / "a", "1")
    write(tmp_path / "b", "2")
    first = hashing.hash_files(tmp_path, ["a", "b"])
    assert hashing.hash_files(tmp_path, ["b", "a"]) == first
    write(tmp_path / "c", "2")
    assert hashing.hash_files(tmp_path, ["a", "c"]) != first
    write(tmp_path / "b", "3")
    assert hashing.hash_files(tmp_path, ["a", "b"]) != first


def test_hash_mapping_ignores_order():
    assert hashing.hash_data({"a": 1, "b": 2}) == hashing.hash_data({"b": 2, "a": 1})
