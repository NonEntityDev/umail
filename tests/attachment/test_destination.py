from pathlib import Path

import pytest

from umail.attachment.save_attachment.command import resolve_destination
from umail.errors import InvalidInput


def test_a_directory_keeps_the_attachment_name(tmp_path: Path) -> None:
    assert resolve_destination(tmp_path, "a.pdf") == tmp_path / "a.pdf"


def test_hostile_names_are_reduced_to_their_last_component(tmp_path: Path) -> None:
    assert resolve_destination(tmp_path, "../../etc/passwd") == tmp_path / "passwd"
    assert resolve_destination(tmp_path, "..\\..\\evil.exe") == tmp_path / "evil.exe"


@pytest.mark.parametrize("name", ["", ".", "..", "dir/.."])
def test_unusable_names_are_refused(tmp_path: Path, name: str) -> None:
    with pytest.raises(InvalidInput, match="no usable file name"):
        _ = resolve_destination(tmp_path, name)


def test_a_new_file_path_is_used_as_is(tmp_path: Path) -> None:
    assert resolve_destination(tmp_path / "new.bin", "a.pdf") == tmp_path / "new.bin"


def test_the_parent_directory_must_exist(tmp_path: Path) -> None:
    with pytest.raises(InvalidInput, match="does not exist"):
        _ = resolve_destination(tmp_path / "nope" / "x", "a.pdf")
