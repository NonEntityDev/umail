import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from umail.infra.editor import (
    EditorError,
    edit_in_editor,
    editor_command,
    open_in_editor,
)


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


def _wait_for(path: Path, timeout: float = 15.0) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists() and path.read_text(encoding="utf-8").endswith("\n"):
            return path.read_text(encoding="utf-8")
        time.sleep(0.02)
    raise AssertionError(f"{path} was not written in time")


def _process_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize("name", ["SIGHUP", "SIGTERM"])
def test_termination_signals_remove_the_file_and_stop_the_editor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    number = signal.Signals[name]
    marker = tmp_path / "marker.txt"
    # An "editor" that reports where its file is, then keeps running.
    monkeypatch.setenv(
        "EDITOR",
        fake_editor(
            tmp_path,
            "import os, sys, time\n"
            + f"report = open({str(marker)!r}, 'w')\n"
            + "report.write(sys.argv[1] + '|' + str(os.getpid()) + '\\n')\n"
            + "report.close()\n"
            + "time.sleep(60)\n",
        ),
    )
    runner = tmp_path / "runner.py"
    runner.write_text(
        "from umail.infra.editor import open_in_editor\n"
        + "open_in_editor(b'secret mail', '1.eml')\n",
        encoding="utf-8",
    )

    process = subprocess.Popen([sys.executable, str(runner)])  # noqa: S603
    try:
        path_text, editor_pid = _wait_for(marker).strip().split("|")
        path = Path(path_text)
        assert path.read_bytes() == b"secret mail"

        process.send_signal(number)
        assert process.wait(timeout=15) == 128 + number
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    assert not path.exists()
    assert not path.parent.exists()
    assert not _process_exists(int(editor_pid))


def test_signal_handlers_are_restored_afterwards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EDITOR", "true")
    before = {s: signal.getsignal(s) for s in (signal.SIGHUP, signal.SIGTERM)}

    open_in_editor(b"x", "1.eml")

    assert {s: signal.getsignal(s) for s in before} == before


def test_signal_handlers_are_restored_after_a_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EDITOR", "false")
    before = signal.getsignal(signal.SIGTERM)

    with pytest.raises(EditorError):
        open_in_editor(b"x", "1.eml")

    assert signal.getsignal(signal.SIGTERM) == before


def test_works_outside_the_main_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDITOR", "true")
    errors: list[BaseException] = []

    def target() -> None:
        try:
            open_in_editor(b"x", "1.eml")
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    thread = threading.Thread(target=target)
    thread.start()
    thread.join(timeout=15)

    assert errors == []


def test_edit_returns_the_saved_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(
        "EDITOR",
        fake_editor(
            tmp_path,
            "import sys\nopen(sys.argv[1], 'ab').write(b'\\nadded')\n",
        ),
    )

    assert edit_in_editor(b"start", "new.md") == b"start\nadded"


def test_edit_removes_the_file_and_keeps_it_private(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = tmp_path / "report.txt"
    monkeypatch.setenv(
        "EDITOR",
        fake_editor(
            tmp_path,
            "import os, stat, sys\n"
            + "p = sys.argv[1]\n"
            + f"open({str(report)!r}, 'w').write(\n"
            + "    p + '|' + oct(stat.S_IMODE(os.stat(p).st_mode)) + '|'\n"
            + "    + oct(stat.S_IMODE(os.stat(os.path.dirname(p)).st_mode)))\n",
        ),
    )

    _ = edit_in_editor(b"x", "new.md")

    path, file_mode, dir_mode = report.read_text(encoding="utf-8").split("|")
    assert file_mode == "0o600"
    assert dir_mode == "0o700"
    assert not Path(path).exists()
    assert not Path(path).parent.exists()


def test_edit_failing_editor_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDITOR", "false")

    with pytest.raises(EditorError, match="exited with status 1"):
        _ = edit_in_editor(b"x", "new.md")
