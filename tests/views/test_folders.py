from io import StringIO

import pytest
from rich.console import Console

from umail.models import (
    FolderDeletionPlan,
    FolderInfo,
    FolderRenameResult,
    FolderToDelete,
)
from umail.views import folders as view


def one(messages: int) -> FolderDeletionPlan:
    return FolderDeletionPlan((FolderToDelete("Old", "Old", messages),))


TREE = FolderDeletionPlan(
    (FolderToDelete("W/C", "W/C", 1), FolderToDelete("W", "W", 0))
)


def test_flags_are_green_when_special_and_dim_otherwise() -> None:
    text = view.render_flags(("\\Sent", "\\HasChildren"))

    assert text.plain == "\\Sent \\HasChildren"
    assert [str(s.style) for s in text.spans] == ["green", "dim"]


def test_folders_are_shown_in_a_table(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_folders(
        [FolderInfo("INBOX", "/", ()), FolderInfo("Sent", "/", ("\\Sent",))]
    )

    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["Folder", "Flags"]
    assert set(lines[1].replace(" ", "")) == {"─"}
    assert lines[2].split() == ["INBOX"]
    assert lines[3].split() == ["Sent", "\\Sent"]
    assert lines[4] == lines[1].rstrip()
    assert lines[5] == "2 folders found."


def test_count_line_is_singular_for_one_folder() -> None:
    assert view.count_line(1) == "1 folder found."
    assert view.count_line(6) == "6 folders found."


def test_count_line_is_gray(monkeypatch: pytest.MonkeyPatch) -> None:
    buffer = StringIO()
    console = Console(
        file=buffer, force_terminal=True, color_system="standard", highlight=False
    )
    monkeypatch.setattr(view, "out", console)

    view.show_folders([FolderInfo("INBOX", "/", ())])

    assert "\x1b[90m1 folder found.\x1b[0m" in buffer.getvalue()


def test_no_folders(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_folders([])

    assert capsys.readouterr().out == "No folders found.\n"


def test_created_names_are_printed_literally(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_created(["A", "A/[bold]B[/]"])

    assert capsys.readouterr().out == "Created folder A\nCreated folder A/[bold]B[/]\n"


def test_single_plan(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_deletion_plan(one(42))

    assert capsys.readouterr().out == (
        "Folder:   Old\nMessages: 42\n"
        + "These messages will be deleted permanently (they do not go to Trash).\n"
    )


def test_empty_single_plan(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_deletion_plan(one(0))

    assert (
        capsys.readouterr().out == "Folder:   Old\nMessages: 0\nThe folder is empty.\n"
    )


def test_tree_plan_counts_messages_in_singular_and_plural(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_deletion_plan(TREE)

    assert capsys.readouterr().out == (
        "Folders to delete, deepest first:\n  W/C (1 message)\n  W (0 messages)\n"
        + "These messages will be deleted permanently (they do not go to Trash).\n"
    )


def test_questions() -> None:
    assert view.deletion_question(one(1)) == "Delete this folder?"
    assert (
        view.deletion_question(TREE) == "Delete these 2 folders and their 1 messages?"
    )


def test_deleted(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_deleted(TREE.folders)

    assert capsys.readouterr().out == (
        "Deleted folder W/C (1 message)\nDeleted folder W (0 messages)\n"
    )


def test_aborted_goes_to_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_aborted()

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "Aborted. Nothing was changed.\n"


def test_table_header_is_cyan() -> None:
    table = view.render_folders([FolderInfo("INBOX", "/", ())])

    assert [str(c.header_style) for c in table.columns] == [""] * 2
    assert str(table.header_style) == "bold cyan"


def test_created_folder_names_are_purple(monkeypatch: pytest.MonkeyPatch) -> None:
    buffer = StringIO()
    console = Console(
        file=buffer, force_terminal=True, color_system="standard", highlight=False
    )
    monkeypatch.setattr(view, "out", console)

    view.show_created(["Work", "Work/Clients"])

    assert buffer.getvalue() == (
        "Created folder \x1b[35mWork\x1b[0m\n"
        + "Created folder \x1b[35mWork/Clients\x1b[0m\n"
    )


def test_renamed_names_are_purple_and_subfolders_are_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buffer = StringIO()
    console = Console(
        file=buffer, force_terminal=True, color_system="standard", highlight=False
    )
    monkeypatch.setattr(view, "out", console)

    view.show_renamed(FolderRenameResult("Work", "Archive/Jobs", ("Archive",), 2))

    assert buffer.getvalue() == (
        "Created folder \x1b[35mArchive\x1b[0m\n"
        + "Renamed folder \x1b[35mWork\x1b[0m to \x1b[35mArchive/Jobs\x1b[0m"
        + " (with 2 subfolders).\n"
    )


def test_renamed_plain_and_singular(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_renamed(FolderRenameResult("A", "B", (), 0))
    view.show_renamed(FolderRenameResult("A", "[bold]C[/]", (), 1))

    assert capsys.readouterr().out == (
        "Renamed folder A to B.\n"
        + "Renamed folder A to [bold]C[/] (with 1 subfolder).\n"
    )
