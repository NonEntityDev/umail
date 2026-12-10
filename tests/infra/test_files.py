import stat
from pathlib import Path

import pytest

from umail.infra.files import write_private


def test_writes_with_mode_0600(tmp_path: Path) -> None:
    target = tmp_path / "a.bin"

    write_private(target, b"data", overwrite=False)

    assert target.read_bytes() == b"data"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_existing_file_is_an_error_without_overwrite(tmp_path: Path) -> None:
    target = tmp_path / "a.bin"
    _ = target.write_bytes(b"old")

    with pytest.raises(FileExistsError):
        write_private(target, b"new", overwrite=False)

    assert target.read_bytes() == b"old"


def test_overwrite_replaces_the_content(tmp_path: Path) -> None:
    target = tmp_path / "a.bin"
    _ = target.write_bytes(b"old content")

    write_private(target, b"new", overwrite=True)

    assert target.read_bytes() == b"new"


def test_never_follows_a_symlink(tmp_path: Path) -> None:
    victim = tmp_path / "victim"
    _ = victim.write_bytes(b"keep")
    link = tmp_path / "link"
    link.symlink_to(victim)

    with pytest.raises(OSError):
        write_private(link, b"evil", overwrite=True)

    assert victim.read_bytes() == b"keep"
