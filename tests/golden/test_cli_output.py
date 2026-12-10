"""Every command's exact output (both streams) and its effects on the lower layers.

Regenerate the expected files with ``UMAIL_UPDATE_GOLDEN=1 pytest tests/golden``
only when an output change is intended; a diff there means the output changed.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tests.golden.harness import World, assert_golden, make_raw, run_scenario
from umail.imap.client import Folder, FolderRename, FolderToDelete, ImapError
from umail.imap.locate import Location
from umail.infra.editor import EditorError
from umail.smtp.client import SendError

pytestmark = pytest.mark.usefixtures("utc")

Setup = Callable[[World], None]


def nothing(_world: World) -> None:
    pass


@dataclass(frozen=True)
class Scenario:
    name: str
    args: tuple[str, ...]
    stdin: str = ""
    setup: Setup = field(default=nothing)
    config: str = "valid"


def compose(world: World, *edits: Callable[[str], str | bytes]) -> None:
    world.edits.extend(edits)


def setup_declined(world: World) -> None:
    world.folders.append(Folder("Drafts", "/", ("\\Drafts",)))
    compose(world, fill_new)


def fill_new(text: str) -> str:
    return (
        text.replace("to: []", "to:\n  - ana@x.com", 1).replace(
            "subject: ''", "subject: Hello", 1
        )
        + "Hi **there**\nsecond line\n"
    )


def fill_quoted(text: str) -> str:
    return text.replace("to: []", "to:\n  - ana@x.com", 1).replace(
        "\n\n\n>", "\n\nFYI, see below.\n\n>", 1
    )


def setup_no_folders_found(world: World) -> None:
    world.folders = []


def setup_scattered_messages(world: World) -> None:
    world.where = {
        103: [Location("INBOX", 13), Location("Folders/Receipts", 7)],
        102: [],
    }


def setup_unsubscribe_header(world: World) -> None:
    world.raw = b"List-Unsubscribe: <https://x.com/u>\r\n" + make_raw()


def setup_no_all_folder(world: World) -> None:
    world.all_folder = ImapError(
        "Could not find the All Mail folder (no folder has the \\All attribute); "
        + "use --folder to say which folder to search"
    )


def setup_no_messages(world: World) -> None:
    world.found = []


def setup_create_exists(world: World) -> None:
    world.create_result = ImapError("Folder Work/Clients already exists")


def setup_create_refused(world: World) -> None:
    world.create_result = ImapError("Cannot create Receipts: invalid mailbox name")


def setup_plan_tree(world: World) -> None:
    world.plan = [
        FolderToDelete("Work/Clients/Acme", "Work/Clients/Acme", 2),
        FolderToDelete("Work/Clients", "Work/Clients", 0),
        FolderToDelete("Work", "Work", 3),
    ]


def setup_plan_empty(world: World) -> None:
    world.plan = [FolderToDelete("Empty", "Empty", 0)]


def setup_plan_inbox(world: World) -> None:
    world.plan = ImapError("INBOX cannot be deleted")


def setup_plan_subfolders(world: World) -> None:
    world.plan = ImapError(
        "Folder Work has subfolders: Work/Clients; use --recursive to delete them too"
    )


def setup_partial(world: World) -> None:
    setup_plan_tree(world)
    world.delete_fails_on = "Work/Clients"


def setup_rename_with_parents(world: World) -> None:
    world.rename_result = FolderRename(
        "Work/Clients", "Archive/2026/Clients", ("Archive", "Archive/2026"), 2
    )


def setup_rename_exists(world: World) -> None:
    world.rename_result = ImapError("Folder Archive/Clients already exists")


def setup_rename_refused(world: World) -> None:
    world.rename_result = ImapError("INBOX cannot be renamed")


def setup_move_missing_destination(world: World) -> None:
    world.find_result = ImapError(
        "Folder Nope does not exist; create it with `umail folder create Nope`"
    )


def setup_move_same(world: World) -> None:
    world.find_result = "INBOX"


def setup_editor_failure(world: World) -> None:
    world.editor_error = EditorError("vim exited with status 1")


def setup_invalid_then_valid(world: World) -> None:
    compose(
        world,
        lambda t: t.replace("to: []", "to: not-an-address", 1) + "Long text\n",
        fill_new,
    )


def setup_send_failure(world: World) -> None:
    compose(world, fill_new)
    world.send_error = SendError("Cannot connect to smtp.example.com:587: refused")


def setup_reply_flag_failure(world: World) -> None:
    compose(world, lambda t: t.replace("\n\n\n>", "\n\nThanks.\n\n>", 1))
    world.mark_error = ImapError("Could not mark message 103 as answered")


def setup_attachments(world: World) -> None:
    world.raw = make_raw(
        attachments=[("Budget 2027.pdf", b"%PDF" * 500), ("photos.zip", b"x" * 3000)]
    )


def setup_forward_inline(world: World) -> None:
    setup_attachments(world)
    compose(world, fill_quoted)


def setup_duplicate_attachments(world: World) -> None:
    world.raw = make_raw(
        attachments=[("a.txt", b"first"), ("b.txt", b"x"), ("a.txt", b"second")]
    )


def setup_connect_error(world: World) -> None:
    world.connect_error = ImapError("Cannot connect to imap.example.com:993: refused")


SCENARIOS = [
    # config init
    Scenario("config_init_created", ("config", "init", "{tmp}/new.yaml")),
    Scenario("config_init_exists", ("config", "init")),
    Scenario("config_init_force", ("config", "init", "--force")),
    # folder list / create / delete
    Scenario("folder_list", ("folder", "list")),
    Scenario("folder_list_empty", ("folder", "list"), setup=setup_no_folders_found),
    Scenario("folder_create", ("folder", "create", "Work/New")),
    Scenario(
        "folder_create_exists",
        ("folder", "create", "Work/Clients"),
        setup=setup_create_exists,
    ),
    Scenario(
        "folder_create_refused",
        ("folder", "create", "Receipts"),
        setup=setup_create_refused,
    ),
    Scenario("folder_delete_confirmed", ("folder", "delete", "Old"), "y\n"),
    Scenario("folder_delete_declined", ("folder", "delete", "Old"), "n\n"),
    Scenario("folder_delete_default_answer", ("folder", "delete", "Old"), "\n"),
    Scenario("folder_delete_force", ("folder", "delete", "Old", "--force")),
    Scenario(
        "folder_delete_empty_folder",
        ("folder", "delete", "Empty"),
        "y\n",
        setup_plan_empty,
    ),
    Scenario(
        "folder_delete_recursive",
        ("folder", "delete", "Work", "--recursive"),
        "y\n",
        setup_plan_tree,
    ),
    Scenario(
        "folder_delete_recursive_declined",
        ("folder", "delete", "Work", "--recursive"),
        "n\n",
        setup_plan_tree,
    ),
    Scenario(
        "folder_delete_inbox",
        ("folder", "delete", "INBOX", "--force"),
        setup=setup_plan_inbox,
    ),
    Scenario(
        "folder_delete_subfolders",
        ("folder", "delete", "Work", "--force"),
        setup=setup_plan_subfolders,
    ),
    Scenario(
        "folder_delete_partial_failure",
        ("folder", "delete", "Work", "--recursive", "--force"),
        setup=setup_partial,
    ),
    Scenario("folder_rename", ("folder", "rename", "Work/Clients", "Archive/Clients")),
    Scenario(
        "folder_rename_creating_parents",
        ("folder", "rename", "Work/Clients", "Archive/2026/Clients"),
        setup=setup_rename_with_parents,
    ),
    Scenario(
        "folder_rename_target_exists",
        ("folder", "rename", "Work/Clients", "Archive/Clients"),
        setup=setup_rename_exists,
    ),
    Scenario(
        "folder_rename_inbox",
        ("folder", "rename", "INBOX", "Mail"),
        setup=setup_rename_refused,
    ),
    # email list
    Scenario("search_default", ("email", "list")),
    Scenario("mailbox_default", ("email", "list"), config="two-mailboxes"),
    Scenario(
        "mailbox_by_name",
        ("--mailbox", "work", "email", "list"),
        config="two-mailboxes",
    ),
    Scenario(
        "mailbox_short_option_unknown",
        ("-m", "home", "folder", "list"),
        config="two-mailboxes",
    ),
    Scenario("list_output_uid", ("email", "list", "--output", "uid")),
    Scenario(
        "search_all_limited", ("email", "list", "--status", "all", "--limit", "2")
    ),
    Scenario("search_sorted_by_sender", ("email", "list", "--sort-by", "from")),
    Scenario(
        "search_oldest_first_limited",
        ("email", "list", "--order", "asc", "--limit", "1"),
    ),
    Scenario(
        "search_date_range",
        ("email", "list", "--after", "2026-12-01", "--before", "2026-12-10"),
    ),
    Scenario(
        "search_empty_date_range",
        ("email", "list", "--after", "2026-12-10", "--before", "2026-12-10"),
    ),
    Scenario("search_other_folder", ("email", "list", "-f", "Work")),
    Scenario("search_none", ("email", "list"), setup=setup_no_messages),
    # email search
    Scenario("content_search_free_text", ("email", "search", "netflix")),
    Scenario(
        "content_search_output_uid", ("email", "search", "netflix", "--output", "uid")
    ),
    Scenario(
        "content_search_field_wildcard_in_a_folder",
        ("email", "search", "subject:*netflix*", "--folder", "Work", "-n", "1"),
    ),
    Scenario(
        "content_search_regex_with_range_and_sort",
        (
            "email",
            "search",
            "from:/^an+a@/",
            "--after",
            "2026-12-01",
            "--before",
            "2026-12-10",
            "--sort-by",
            "subject",
            "--order",
            "asc",
        ),
    ),  # fmt: skip
    Scenario(
        "content_search_nothing_found",
        ("email", "search", "zzz"),
        setup=setup_no_messages,
    ),
    Scenario(
        "content_search_shows_where_each_message_is",
        ("email", "search", "x"),
        setup=setup_scattered_messages,
    ),
    Scenario("content_search_bad_regex", ("email", "search", "subject:/(/")),
    Scenario("content_search_empty_term", ("email", "search", " ")),
    Scenario(
        "content_search_without_an_all_folder",
        ("email", "search", "x"),
        setup=setup_no_all_folder,
    ),
    # email delete
    Scenario("delete_to_trash_confirmed", ("email", "delete", "103"), "y\n"),
    Scenario("delete_declined", ("email", "delete", "103"), "n\n"),
    Scenario("delete_hard", ("email", "delete", "103", "--hard"), "y\n"),
    Scenario("delete_force_several", ("email", "delete", "103", "101", "--force")),
    Scenario("delete_missing_uid", ("email", "delete", "103", "999", "--force")),
    # email move
    Scenario("move_one", ("email", "move", "103", "Work")),
    Scenario(
        "move_several", ("email", "move", "103", "102", "Work", "--folder", "INBOX")
    ),
    Scenario(
        "move_missing_destination",
        ("email", "move", "103", "Nope"),
        setup=setup_move_missing_destination,
    ),
    Scenario(
        "move_same_folder", ("email", "move", "103", "inbox"), setup=setup_move_same
    ),
    Scenario("move_missing_uid", ("email", "move", "999", "Work")),
    # email unsubscribe
    Scenario(
        "unsubscribe_header",
        ("email", "unsubscribe", "103", "--folder", "Work"),
        setup=setup_unsubscribe_header,
    ),
    Scenario("unsubscribe_none", ("email", "unsubscribe", "103")),
    # email read
    Scenario("read_frontmatter", ("email", "read", "103")),
    Scenario(
        "read_raw_keep_unread",
        ("email", "read", "103", "--format", "raw", "--keep-unread"),
    ),
    Scenario(
        "read_with_attachments", ("email", "read", "103"), setup=setup_attachments
    ),
    Scenario(
        "read_editor_failure", ("email", "read", "103"), setup=setup_editor_failure
    ),
    # email new
    Scenario(
        "new_sent",
        ("email", "new", "--cc", "bob@x.com", "--bcc", "eve@x.com"),
        "y\n",
        lambda w: compose(w, fill_new),
    ),
    Scenario("new_declined", ("email", "new"), "n\n", setup_declined),
    Scenario(
        "new_declined_without_drafts_folder",
        ("email", "new"),
        "n\n",
        lambda w: compose(w, fill_new),
    ),
    Scenario("new_unchanged_cancels", ("email", "new")),
    Scenario("workflow_skip_and_quit", ("email", "workflow"), "s\nq\n"),
    Scenario(
        "new_invalid_address_retry", ("email", "new"), "y\n", setup_invalid_then_valid
    ),
    Scenario(
        "new_send_failure_saves_draft", ("email", "new"), "y\n", setup_send_failure
    ),
    Scenario("new_invalid_option", ("email", "new", "--to", "nope")),
    # email forward
    Scenario(
        "forward_inline",
        ("email", "forward", "103"),
        "y\n",
        setup_forward_inline,
    ),
    Scenario(
        "forward_as_attachment",
        ("email", "forward", "103", "--as-attachment", "--to", "ana@x.com"),
        "y\n",
        setup_attachments,
    ),
    Scenario(
        "forward_conflicting_options",
        ("email", "forward", "103", "--as-attachment", "--no-attachments"),
    ),
    # email reply
    Scenario(
        "reply_plain",
        ("email", "reply", "103"),
        "y\n",
        lambda w: compose(w, lambda t: t.replace("\n\n\n>", "\n\nThanks.\n\n>", 1)),
    ),
    Scenario(
        "reply_all_no_quote",
        ("email", "reply", "103", "--all", "--no-quote"),
        "y\n",
        lambda w: compose(w, lambda t: t + "Short.\n"),
    ),
    Scenario(
        "reply_flag_failure_is_a_warning",
        ("email", "reply", "103"),
        "y\n",
        setup_reply_flag_failure,
    ),
    # attachments
    Scenario("attachment_list", ("attachment", "list", "103"), setup=setup_attachments),
    Scenario("attachment_list_none", ("attachment", "list", "103")),
    Scenario(
        "attachment_save_into_dir",
        ("attachment", "save", "103", "photos.zip", "{tmp}"),
        setup=setup_attachments,
    ),
    Scenario(
        "attachment_save_unknown_name",
        ("attachment", "save", "103", "nope.pdf", "{tmp}"),
        setup=setup_attachments,
    ),
    Scenario(
        "attachment_save_duplicate_names",
        ("attachment", "save", "103", "a.txt", "{tmp}/out"),
        setup=setup_duplicate_attachments,
    ),
    Scenario(
        "attachment_save_missing_directory",
        ("attachment", "save", "103", "photos.zip", "{tmp}/nope/x.zip"),
        setup=setup_attachments,
    ),
    # errors
    Scenario("error_config_missing", ("folder", "list"), config="missing"),
    Scenario(
        "error_password_command", ("folder", "list"), config="bad-password-command"
    ),
    Scenario("error_connect_failure", ("email", "list"), setup=setup_connect_error),
]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s.name for s in SCENARIOS])
def test_output(
    scenario: Scenario, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    world = World()
    scenario.setup(world)

    text = run_scenario(
        monkeypatch,
        tmp_path,
        world,
        scenario.args,
        stdin=scenario.stdin,
        config=scenario.config,
    )

    assert_golden(scenario.name, text)
