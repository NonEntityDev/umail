"""Driving ``umail email workflow`` with only the lower layers faked."""

from pathlib import Path

import pytest

from tests.golden.harness import World, run_scenario
from umail.imap.client import Folder

MENU = "(r)eply (f)orward (m)ove s(p)am (d)elete (u)nsubscribe (s)kip (q)uit"


def folder(name: str, *flags: str) -> Folder:
    return Folder(name, "/", flags)


def world() -> World:
    """Three messages (103, 102, 101) and one folder of every special kind."""
    return World(
        folders=[
            folder("INBOX"),
            folder("Sent", "\\Sent"),
            folder("Trash", "\\Trash"),
            folder("Spam", "\\Junk"),
            folder("Drafts", "\\Drafts"),
            folder("All Mail", "\\All"),
            folder("Work"),
            folder("Work/Clients"),
            folder("Entrada ções"),
        ]
    )


def run(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    state: World,
    stdin: str,
    *args: str,
) -> str:
    return run_scenario(
        monkeypatch, tmp_path, state, ("email", "workflow", *args), stdin=stdin
    )


def said(output: str) -> str:
    """What was printed on both streams, without the lower layers' log."""
    return output.split("--- lower layers ---")[0]


def log(state: World, *prefixes: str) -> list[str]:
    """The calls on the lower layers that start with one of ``prefixes``."""
    return [entry for entry in state.log if entry.startswith(prefixes)]
