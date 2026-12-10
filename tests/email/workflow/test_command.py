from pathlib import Path

import pytest

from tests.email.workflow.support import MENU, folder, log, run, said, world
from umail.imap.client import ImapError
from umail.infra.editor import EditorError
from umail.render import markdown

pytestmark = pytest.mark.usefixtures("utc")

READ_STATE = ("mark_seen", "mark_unseen", "move")


def test_skip_every_message_leaves_all_unread(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    output = run(monkeypatch, tmp_path, state, "s\ns\ns\n")

    assert output.startswith("exit: 0")
    assert log(state, "fetch") == [
        "fetch INBOX 103",
        "fetch INBOX 102",
        "fetch INBOX 101",
    ]
    assert len(log(state, "--- viewed")) == 3
    assert log(state, *READ_STATE) == []
    assert "No more unread messages." in said(output)


@pytest.mark.parametrize("stdin", ["q\n", "Q\n", ""])
def test_quit_and_end_of_input_stop_and_leave_unread(
    stdin: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    output = run(monkeypatch, tmp_path, state, stdin)

    assert output.startswith("exit: 0")
    assert log(state, "fetch") == ["fetch INBOX 103"]
    assert log(state, *READ_STATE) == []
    assert "Stopped." in said(output)


def test_limit_counts_skipped_messages(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    output = run(monkeypatch, tmp_path, state, "s\ns\n", "--limit", "2")

    assert len(log(state, "fetch")) == 2
    assert "Limit reached." in said(output)


def test_no_unread_messages(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    state = world()
    state.found = []

    output = run(monkeypatch, tmp_path, state, "")

    assert "No unread messages in INBOX." in said(output)
    assert log(state, "fetch", "--- viewed") == []


def test_unread_messages_are_listed_once_without_locations(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    _ = run(monkeypatch, tmp_path, state, "s\ns\ns\n")

    assert log(state, "search", "locate") == [
        "search INBOX unread limit=None sort=date desc"
    ]


def test_an_unknown_choice_shows_the_menu_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    output = run(monkeypatch, tmp_path, state, "x\n\nq\n")

    assert said(output).count(MENU) == 3
    assert len(log(state, "fetch")) == 1


def test_the_header_shows_position_uid_and_literal_text(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    output = run(monkeypatch, tmp_path, world(), "s\ns\nq\n")

    assert "[1/3] UID 103 · a@x.com · Newest" in said(output)
    assert "[3/3] UID 101 · c@x.com · [bold]Old[/]" in said(output)


@pytest.mark.parametrize(("key", "target"), [("d", "Trash"), ("p", "Spam")])
def test_delete_and_spam_mark_read_then_move_without_asking(
    key: str, target: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.find_result = target

    output = run(monkeypatch, tmp_path, state, f"{key}\nq\n")

    assert log(state, "find_folder", *READ_STATE) == [
        "mark_seen INBOX 103",
        f"find_folder {target}",
        f"move [103] -> {target}",
    ]
    assert f"Moved message 103 from INBOX to {target}." in said(output)
    assert log(state, "fetch")[-1] == "fetch INBOX 102"
    assert "[y/n]" not in output


@pytest.mark.parametrize(("key", "label"), [("d", "Trash"), ("p", "Junk")])
def test_without_the_special_folder_the_menu_returns(
    key: str, label: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.folders = [folder("INBOX")]

    output = run(monkeypatch, tmp_path, state, f"{key}\nq\n")

    assert f"Error: No folder is marked as {label} on this server" in said(output)
    assert said(output).count(MENU) == 2
    assert log(state, "fetch", *READ_STATE) == ["fetch INBOX 103"]


def test_delete_inside_trash_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    output = run(monkeypatch, tmp_path, state, "d\nq\n", "--folder", "Trash")

    assert "The message is already in Trash" in said(output)
    assert log(state, *READ_STATE) == []


def test_a_failed_move_marks_the_message_unread_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.move_error = ImapError("Could not copy message 103")

    output = run(monkeypatch, tmp_path, state, "d\nq\n")

    assert output.startswith("exit: 0")
    assert log(state, *READ_STATE) == [
        "mark_seen INBOX 103",
        "mark_unseen INBOX 103",
    ]
    assert "Error: Could not copy message 103" in said(output)
    assert said(output).count(MENU) == 2


def test_a_failed_move_and_a_failed_unmark_are_both_reported(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.move_error = ImapError("Could not copy message 103")
    state.unmark_error = ImapError("Could not mark message 103 as unread")

    output = run(monkeypatch, tmp_path, state, "d\nq\n")

    assert output.startswith("exit: 0")
    assert "Could not mark message 103 as unread" in said(output)
    assert "Could not copy message 103" in said(output)
    assert said(output).count(MENU) == 2


def test_a_message_that_is_gone_is_passed_over(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.gone = {103}

    output = run(monkeypatch, tmp_path, state, "q\n")

    assert "Message 103 is no longer in INBOX." in said(output)
    assert log(state, "fetch") == ["fetch INBOX 103", "fetch INBOX 102"]


def test_an_editor_failure_ends_the_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.editor_error = EditorError("vim exited with status 1")

    output = run(monkeypatch, tmp_path, state, "d\n")

    assert output.startswith("exit: 1")
    assert "vim exited with status 1" in said(output)
    assert log(state, *READ_STATE) == []
    assert MENU not in said(output)


def test_a_message_that_cannot_be_rendered_opens_raw(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def broken(*_args: object, **_kwargs: object) -> None:
        raise ValueError("bad charset")

    monkeypatch.setattr(markdown, "render", broken)
    state = world()

    output = run(monkeypatch, tmp_path, state, "q\n")

    assert output.startswith("exit: 0")
    assert log(state, "--- viewed")[0].startswith("--- viewed 103.eml ---")
    assert "could not be converted to Markdown" in said(output)
    assert MENU in said(output)


def test_move_with_one_match_moves_at_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    output = run(monkeypatch, tmp_path, state, "m\nclients\nq\n")

    assert log(state, "find_folder", *READ_STATE)[:2] == [
        "mark_seen INBOX 103",
        "find_folder Work/Clients",
    ]
    assert len(log(state, "move")) == 1
    assert "Moved message 103 from INBOX to Work/Clients." in said(output)
    assert log(state, "fetch")[-1] == "fetch INBOX 102"


def test_move_with_several_matches_asks_which(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    output = run(monkeypatch, tmp_path, state, "m\nwor\n2\nq\n")

    assert "1 Work 2 Work/Clients" in " ".join(said(output).split())
    assert log(state, "find_folder") == ["find_folder Work/Clients"]


def test_a_bad_pick_is_asked_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    output = run(monkeypatch, tmp_path, state, "m\nwor\n0\n9\nabc\n1\nq\n")

    assert output.startswith("exit: 0")
    assert log(state, "find_folder") == ["find_folder Work"]
    assert len(log(state, "move")) == 1


def test_no_match_then_all_folders_then_back_to_the_menu(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    output = run(monkeypatch, tmp_path, state, "m\nzzz\n?\n\nq\n")

    text = said(output)
    assert "No folder matches zzz." in text
    for name in ("Drafts", "Sent", "Spam", "Trash", "Work/Clients", "Entrada ções"):
        assert name in text
    assert "All Mail" not in text
    assert text.count(MENU) == 2
    assert log(state, *READ_STATE) == []


@pytest.mark.parametrize("stdin", ["m\nwor\n\nq\n", "m\n"])
def test_leaving_the_move_prompts_moves_nothing(
    stdin: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    output = run(monkeypatch, tmp_path, state, stdin)

    assert "Stopped." in said(output)
    assert log(state, *READ_STATE) == []


def test_typed_text_matches_whatever_the_case(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    _ = run(monkeypatch, tmp_path, state, "m\nentrada\nq\n")

    assert log(state, "find_folder") == ["find_folder Entrada ções"]
