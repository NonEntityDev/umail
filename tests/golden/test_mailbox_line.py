"""Every command that uses a mailbox says which one, before anything else."""

from pathlib import Path

import pytest

from tests.golden.harness import World, run_scenario
from tests.golden.test_cli_output import SCENARIOS, Scenario
from umail.imap.client import ImapError

NAMING = {"Using mailbox mailbox.", "Using mailbox work."}

COMMANDS = {
    "email list", "email search", "email read", "email delete", "email move",
    "email new", "email reply", "email forward", "email workflow",
    "folder list", "folder create", "folder delete", "folder rename",
    "attachment list", "attachment save",
}  # fmt: skip


def command_of(scenario: Scenario) -> str:
    words = [w for w in scenario.args if w not in ("-m", "--mailbox")]
    if words != list(scenario.args):
        words = words[1:]  # the mailbox name that followed the option
    return " ".join(words[:2])


def section(text: str, name: str) -> list[str]:
    lines = text.splitlines()
    start = lines.index(f"--- {name} ---") + 1
    end = next(
        (i for i in range(start, len(lines)) if lines[i].startswith("--- ")), None
    )
    return lines[start:end]


def first_line(scenario: Scenario, monkeypatch: pytest.MonkeyPatch, tmp: Path) -> str:
    world = World()
    scenario.setup(world)
    text = run_scenario(
        monkeypatch,
        tmp,
        world,
        scenario.args,
        stdin=scenario.stdin,
        config=scenario.config,
    )
    if not text.startswith("exit: 0"):
        return ""
    stream = "stderr" if "uid" in scenario.args else "stdout"
    return next(iter(section(text, stream)), "")


@pytest.mark.parametrize("command", sorted(COMMANDS))
def test_a_successful_command_starts_by_naming_the_mailbox(
    command: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    scenarios = [s for s in SCENARIOS if command_of(s) == command]
    seen: list[tuple[str, str]] = []
    for number, scenario in enumerate(scenarios):
        directory = tmp_path / str(number)
        directory.mkdir()
        line = first_line(scenario, monkeypatch, directory)
        if line:
            seen.append((scenario.name, line))

    assert seen, f"no successful scenario for {command}"
    assert [(name, line) for name, line in seen if line not in NAMING] == []


@pytest.mark.parametrize(
    "args", [("email", "search", "x"), ("email", "search", "x", "-f", "INBOX")]
)
def test_search_names_the_mailbox_before_it_connects(
    args: tuple[str, ...], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    world = World()
    world.connect_error = ImapError("Cannot connect")

    text = run_scenario(monkeypatch, tmp_path, world, args)

    assert section(text, "stdout")[0] == "Using mailbox mailbox."
    assert "Error: Cannot connect" in section(text, "stderr")
