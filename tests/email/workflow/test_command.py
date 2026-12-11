import imaplib
from pathlib import Path

import pytest

from tests.email.workflow.support import MENU, folder, log, run, said, world
from tests.golden.harness import World, make_raw
from umail.imap.client import ImapError
from umail.infra.editor import EditorError
from umail.render import markdown, unsubscribe
from umail.smtp.client import SendError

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


def write_reply(text: str) -> str:
    return text.replace("\n\n\n>", "\n\nThanks, will do.\n\n>", 1)


def add_recipient(text: str) -> str:
    return text.replace("to: []", "to:\n  - ana@x.com", 1)


def unchanged(text: str) -> str:
    return text


def raw_message(sender: str, to: str = "Andre <andre@example.com>") -> bytes:
    return (
        f"From: {sender}\r\nTo: {to}\r\nSubject: Hi\r\n"
        + "Message-ID: <one@x.com>\r\n\r\nHello\r\n"
    ).encode()


def sent(state: World) -> str:
    return next(iter(log(state, "--- sent ---")), "")


QUESTION = "Reply to (s)ender or (a)ll? [s]"


@pytest.mark.parametrize(
    ("answer", "copied"),
    [("", False), ("s", False), ("a", True), ("x\na", True)],
)
def test_reply_asks_sender_or_all_when_others_are_on_it(
    answer: str,
    copied: bool,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    state = world()
    state.edits = [write_reply]

    output = run(monkeypatch, tmp_path, state, f"r\n{answer}\n\ny\nq\n")

    assert QUESTION in said(output)
    assert ("carol@x.com" in sent(state)) is copied
    assert "To: patricia@x.com" not in sent(state)  # the name is kept
    assert "patricia@x.com" in sent(state)


def test_reply_to_a_message_only_to_me_asks_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.raw = raw_message("Bob <bob@x.com>")
    state.edits = [write_reply]

    output = run(monkeypatch, tmp_path, state, "r\n\ny\nq\n")

    assert QUESTION not in said(output)
    assert "To: Bob <bob@x.com>" in sent(state)
    assert log(state, "mark_answered", "mark_seen") == [
        "mark_answered INBOX 103",
        "mark_seen INBOX 103",
    ]
    assert log(state, "fetch")[-1] == "fetch INBOX 102"


def test_a_reply_saved_as_draft_moves_on_without_marking_answered(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.raw = raw_message("Bob <bob@x.com>")
    state.edits = [write_reply]

    output = run(monkeypatch, tmp_path, state, "r\n\nn\nq\n")

    assert "Saved to Drafts. Not sent." in said(output)
    assert log(state, "--- sent", "mark_answered") == []
    assert log(state, "mark_seen") == ["mark_seen INBOX 103"]
    assert log(state, "fetch")[-1] == "fetch INBOX 102"


@pytest.mark.parametrize(("key", "raw"), [("r", True), ("f", False)])
def test_an_abandoned_note_returns_to_the_menu(
    key: str, raw: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    if raw:
        state.raw = raw_message("Bob <bob@x.com>")
    state.edits = [unchanged]

    output = run(monkeypatch, tmp_path, state, f"{key}\n\nq\n")

    assert said(output).count(MENU) == 2
    assert log(state, "mark_seen", "--- sent", "--- appended") == []


def test_leaving_the_reply_question_returns_to_the_menu(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    output = run(monkeypatch, tmp_path, state, "r\n")

    assert "Stopped." in said(output)
    assert log(state, "--- editor opened", "mark_seen") == []


def test_forward_sends_with_attachments_and_marks_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.raw = make_raw(attachments=[("a.pdf", b"%PDF")])
    state.edits = [add_recipient]

    output = run(monkeypatch, tmp_path, state, "f\n\ny\nq\n")

    assert output.startswith("exit: 0")
    assert "attachment: a.pdf" in sent(state)
    assert log(state, "mark_seen") == ["mark_seen INBOX 103"]
    assert log(state, "fetch")[-1] == "fetch INBOX 102"


def test_a_failed_send_returns_to_the_menu_and_keeps_the_text(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.edits = [add_recipient]
    state.send_error = SendError("Cannot connect to smtp.example.com:587: refused")

    output = run(monkeypatch, tmp_path, state, "f\n\ny\nq\n")

    assert output.startswith("exit: 0")
    assert "Your message was saved to" in said(output)
    assert said(output).count(MENU) == 2
    assert log(state, "mark_seen") == []


def test_a_failed_answered_flag_warns_and_moves_on(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.raw = raw_message("Bob <bob@x.com>")
    state.edits = [write_reply]
    state.mark_error = ImapError("Could not mark message 103 as answered")

    output = run(monkeypatch, tmp_path, state, "r\n\ny\nq\n")

    assert "the reply was sent" in said(output)
    assert log(state, "mark_seen") == ["mark_seen INBOX 103"]
    assert log(state, "fetch")[-1] == "fetch INBOX 102"


def test_a_failed_read_mark_after_sending_still_moves_on(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.edits = [add_recipient]
    state.seen_error = ImapError("Could not mark message 103 as read")

    output = run(monkeypatch, tmp_path, state, "f\n\ny\nq\n")

    assert "Error: Could not mark message 103 as read" in said(output)
    assert log(state, "fetch")[-1] == "fetch INBOX 102"


def test_replying_to_an_unreadable_sender_returns_to_the_menu(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.raw = raw_message("nobody")

    output = run(monkeypatch, tmp_path, state, "r\nq\n")

    assert output.startswith("exit: 0")
    assert "Error: Invalid address: nobody" in said(output)
    assert said(output).count(MENU) == 2


def test_replying_to_a_sender_the_parser_refuses_works(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.raw = raw_message("=?utf-8?q?Eve=0Ax?= <e@x.y>")
    state.edits = [write_reply]

    output = run(monkeypatch, tmp_path, state, "r\n\ny\nq\n")

    assert output.startswith("exit: 0")
    assert "e@x.y" in sent(state)


@pytest.mark.parametrize(
    "error", [imaplib.IMAP4.abort("socket error"), TimeoutError("timed out")]
)
def test_a_dropped_connection_returns_to_the_menu_and_unmarks(
    error: Exception, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.move_error = error

    output = run(monkeypatch, tmp_path, state, "d\nq\n")

    assert output.startswith("exit: 0")
    assert f"Error: Connection to the mail server failed: {error}" in said(output)
    assert said(output).count(MENU) == 2
    assert log(state, *READ_STATE) == [
        "mark_seen INBOX 103",
        "mark_unseen INBOX 103",
    ]


def test_ctrl_c_during_a_move_unmarks_before_leaving(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.move_error = KeyboardInterrupt()

    output = run(monkeypatch, tmp_path, state, "d\n")

    assert not output.startswith("exit: 0")
    assert log(state, *READ_STATE) == [
        "mark_seen INBOX 103",
        "mark_unseen INBOX 103",
    ]


def test_no_answer_to_the_send_question_keeps_the_text_and_the_menu(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.edits = [add_recipient]

    output = run(monkeypatch, tmp_path, state, "f\n\n")

    assert output.startswith("exit: 0")
    assert "Not sent. Your message was saved to" in said(output)
    assert "--- saved draft ---" in output
    assert "ana@x.com" in output.split("--- saved draft ---")[1]
    assert log(state, "mark_seen", "--- sent") == []



ASK = "Attach file (Enter to continue):"


def a_file(tmp_path: Path, name: str, size: int = 2048) -> Path:
    path = tmp_path / name
    _ = path.write_bytes(b"x" * size)
    return path


@pytest.mark.parametrize(("key", "answers"), [("r", "r\n\n"), ("f", "f\n")])
def test_files_typed_at_the_prompt_are_attached(
    key: str, answers: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    one = a_file(tmp_path, "my report.pdf")
    two = a_file(tmp_path, "chart.png", 3)
    state = world()
    state.edits = [write_reply if key == "r" else add_recipient]

    output = run(
        monkeypatch, tmp_path, state, f"{answers}{one}\n'{two}'\n\ny\nq\n"
    )

    assert output.startswith("exit: 0")
    assert said(output).count(ASK) == 3
    assert "Added my report.pdf (2.0 KB)" in said(output)
    assert "Added chart.png (3 B)" in said(output)
    assert "attachment: my report.pdf" in sent(state)
    assert "attachment: chart.png" in sent(state)
    assert "my report.pdf" in log(state, "--- editor opened")[0]


def test_added_files_join_the_attachments_of_a_forward(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    extra = a_file(tmp_path, "extra.txt")
    state = world()
    state.raw = make_raw(attachments=[("original.pdf", b"%PDF")])
    state.edits = [add_recipient]

    _ = run(monkeypatch, tmp_path, state, f"f\n{extra}\n\ny\nq\n")

    assert "attachment: original.pdf" in sent(state)
    assert "attachment: extra.txt" in sent(state)


def test_a_wrong_path_is_reported_and_asked_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    good = a_file(tmp_path, "good.txt")
    state = world()
    state.edits = [add_recipient]
    missing = tmp_path / "nope.txt"

    output = run(
        monkeypatch,
        tmp_path,
        state,
        f"f\n{missing}\n{tmp_path}\n{good}\n\ny\nq\n",
    )

    text = said(output)
    assert "Attachment not found" in text
    assert "Attachment is not a file" in text
    assert text.count(ASK) == 4
    assert "attachment: good.txt" in sent(state)
    assert "nope.txt" not in sent(state)


@pytest.mark.parametrize("keys", ["r\n\n", "f\n"])
def test_leaving_the_attach_prompt_returns_to_the_menu(
    keys: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()

    output = run(monkeypatch, tmp_path, state, keys)

    assert ASK in said(output)
    assert "Stopped." in said(output)
    assert log(state, "--- editor opened", "mark_seen", "--- sent") == []


LINK = "https://news.example.com/unsubscribe?id=7"


def subscribed() -> bytes:
    return b"List-Unsubscribe: <" + LINK.encode() + b">\r\n" + make_raw()


@pytest.mark.parametrize("key", ["u", "U"])
def test_unsubscribe_shows_the_link_and_keeps_the_message(
    key: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.raw = subscribed()

    output = run(monkeypatch, tmp_path, state, f"{key}\nq\n")

    assert output.startswith("exit: 0")
    assert LINK in said(output)
    assert said(output).count(MENU) == 2
    assert log(state, *READ_STATE) == []
    assert "Stopped." in said(output)


def test_the_message_can_be_deleted_after_unsubscribe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = world()
    state.raw = subscribed()
    state.find_result = "Trash"

    _ = run(monkeypatch, tmp_path, state, "u\nd\nq\n")

    assert log(state, *READ_STATE) == ["mark_seen INBOX 103", "move [103] -> Trash"]


def test_unsubscribe_without_a_link_says_so_and_returns(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    output = run(monkeypatch, tmp_path, world(), "u\nq\n")

    assert "No unsubscribe link found in message 103." in said(output)
    assert said(output).count(MENU) == 2


def test_a_failed_unsubscribe_search_returns_to_the_menu(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def broken(*_args: object, **_kwargs: object) -> None:
        raise ValueError("bad header")

    monkeypatch.setattr(unsubscribe, "_header_links", broken)

    output = run(monkeypatch, tmp_path, world(), "u\nq\n")

    assert output.startswith("exit: 0")
    assert "Could not read message 103 (bad header)" in said(output)
    assert said(output).count(MENU) == 2
