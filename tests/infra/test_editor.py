import sys
import tempfile
from pathlib import Path

import pytest

from umail.infra.editor import EditorError, editor_command, open_in_editor


@pytest.fixture(autouse=True)
def _clean_editor_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EDITOR", raising=False)
    monkeypatch.delenv("VISUAL", raising=False)


def fake_editor(tmp_path: Path, body: str) -> str:
    """An 'editor' script; returns the value to put in $EDITOR."""
    script = tmp_path / "editor.py"
    script.write_text(body, encoding="utf-8")
    return f"{sys.executable} {script}"


def test_editor_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    assert editor_command() == ["vi"]

    monkeypatch.setenv("VISUAL", "nano")
    assert editor_command() == ["nano"]

    monkeypatch.setenv("EDITOR", "vim")
    assert editor_command() == ["vim"]


def test_editor_with_arguments_and_blank_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EDITOR", "   ")
    monkeypatch.setenv("VISUAL", 'code --wait --profile "My Profile"')

    assert editor_command() == ["code", "--wait", "--profile", "My Profile"]


def test_invalid_editor_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDITOR", 'vim "unterminated')

    with pytest.raises(EditorError, match="Invalid EDITOR"):
        editor_command()


def test_editor_sees_a_private_read_only_copy_that_is_removed_afterwards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = tmp_path / "report.txt"
    script = """
import os, stat, sys
path = sys.argv[1]
mode = stat.S_IMODE(os.stat(path).st_mode)
dir_mode = stat.S_IMODE(os.stat(os.path.dirname(path)).st_mode)
content = open(path, "rb").read().decode("latin-1")
open(REPORT, "w").write(f"{path}|{mode:o}|{dir_mode:o}|" + content)
""".replace("REPORT", repr(str(report)))
    monkeypatch.setenv("EDITOR", fake_editor(tmp_path, script))

    open_in_editor(b"Subject: Hi\r\n\r\ncaf\xc3\xa9\r\n", "123.eml")

    path, mode, dir_mode, content = report.read_bytes().decode("utf-8").split("|", 3)
    assert Path(path).name == "123.eml"
    assert Path(path).parent.parent == Path(tempfile.gettempdir())
    assert mode == "400"
    assert dir_mode == "700"
    assert content == "Subject: Hi\r\n\r\ncaf\xc3\xa9\r\n"
    assert not Path(path).exists()
    assert not Path(path).parent.exists()


def test_file_name_cannot_escape_the_temp_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = tmp_path / "report.txt"
    monkeypatch.setenv(
        "EDITOR",
        fake_editor(
            tmp_path, f"import sys; open({str(report)!r}, 'w').write(sys.argv[1])"
        ),
    )

    open_in_editor(b"x", "../../etc/evil.eml")

    assert Path(report.read_text(encoding="utf-8")).name == "evil.eml"


def test_editor_failure_is_an_error_and_still_cleans_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = tmp_path / "report.txt"
    monkeypatch.setenv(
        "EDITOR",
        fake_editor(
            tmp_path,
            f"import sys; open({str(report)!r}, 'w').write(sys.argv[1]); sys.exit(3)",
        ),
    )

    with pytest.raises(EditorError, match="exited with status 3"):
        open_in_editor(b"x", "1.eml")

    assert not Path(report.read_text(encoding="utf-8")).parent.exists()


def test_missing_editor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDITOR", "definitely-not-an-editor-xyz")

    with pytest.raises(EditorError, match="Editor not found"):
        open_in_editor(b"x", "1.eml")


def test_no_shell_is_involved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    marker = tmp_path / "pwned"
    monkeypatch.setenv("EDITOR", f"true ; touch {marker}")

    open_in_editor(b"x", "1.eml")  # `true` ignores its arguments

    assert not marker.exists()
