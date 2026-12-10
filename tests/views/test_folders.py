import pytest

from tests.helpers import content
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


def test_flags_are_written_with_spaces_between() -> None:
    text = view.render_flags(("\\Sent", "\\HasChildren"))

    assert text.plain == "\\Sent \\HasChildren"


def test_folders_are_listed_with_their_flags_and_counted(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_folders(
        [FolderInfo("INBOX", "/", ()), FolderInfo("Sent", "/", ("\\Sent",))]
    )

    assert content(capsys.readouterr().out) == [
        "Folders",
        "Name Flags",
        "INBOX",
        "Sent \\Sent",
        "2 folders found.",
    ]


def test_the_count_is_whole_when_the_table_is_narrower_than_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_folders([FolderInfo("A", "/", ())])

    assert "1 folder found." in content(capsys.readouterr().out)


def test_count_line_is_singular_for_one_folder() -> None:
    assert view.count_line(1) == "1 folder found."
    assert view.count_line(6) == "6 folders found."


def test_no_folders(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_folders([])

    assert content(capsys.readouterr().out) == ["No folders found."]


def test_created_names_are_printed_literally(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_created(["A", "A/[bold]B[/]"])

    assert content(capsys.readouterr().out) == [
        "Created folder A",
        "Created folder A/[bold]B[/]",
    ]


def test_single_plan(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_deletion_plan(one(42))

    assert content(capsys.readouterr().out) == [
        "Folder: Old",
        "Messages: 42",
        "These messages will be deleted permanently (they do not go to Trash).",
    ]


def test_empty_single_plan(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_deletion_plan(one(0))

    assert content(capsys.readouterr().out) == [
        "Folder: Old",
        "Messages: 0",
        "The folder is empty.",
    ]


def test_tree_plan_counts_messages_in_singular_and_plural(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_deletion_plan(TREE)

    assert content(capsys.readouterr().out) == [
        "Folders to delete, deepest first:",
        "W/C (1 message)",
        "W (0 messages)",
        "These messages will be deleted permanently (they do not go to Trash).",
    ]


def test_questions() -> None:
    assert view.deletion_question(one(1)) == "Delete this folder?"
    assert (
        view.deletion_question(TREE) == "Delete these 2 folders and their 1 messages?"
    )


def test_deleted(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_deleted(TREE.folders)

    assert content(capsys.readouterr().out) == [
        "Deleted folder W/C (1 message)",
        "Deleted folder W (0 messages)",
    ]


def test_aborted_goes_to_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_aborted()

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "Aborted. Nothing was changed.\n"


def test_renamed_plain_and_singular(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_renamed(FolderRenameResult("A", "B", (), 0))
    view.show_renamed(FolderRenameResult("A", "[bold]C[/]", (), 1))

    assert content(capsys.readouterr().out) == [
        "Renamed folder A to B.",
        "Renamed folder A to [bold]C[/] (with 1 subfolder).",
    ]


def test_renamed_lists_the_parents_it_created_and_counts_subfolders(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_renamed(FolderRenameResult("Work", "Archive/Jobs", ("Archive",), 2))

    assert content(capsys.readouterr().out) == [
        "Created folder Archive",
        "Renamed folder Work to Archive/Jobs (with 2 subfolders).",
    ]
