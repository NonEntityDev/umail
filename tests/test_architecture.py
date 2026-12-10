"""The layering rules: commands orchestrate, services act, views present."""

import ast
from pathlib import Path

SRC = Path(__file__).parent.parent / "src" / "umail"


def imports(path: Path) -> set[str]:
    """Every module name imported by ``path`` (``a.b`` for ``from a.b import c``)."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found.add(node.module)
            found.update(f"{node.module}.{alias.name}" for alias in node.names)
    return found


def files(pattern: str) -> list[Path]:
    return sorted(SRC.glob(pattern))


def offenders(paths: list[Path], forbidden: tuple[str, ...]) -> list[str]:
    bad: list[str] = []
    for path in paths:
        for name in sorted(imports(path)):
            if any(name == f or name.startswith(f + ".") for f in forbidden):
                bad.append(f"{path.relative_to(SRC)} imports {name}")
    return bad


def test_the_layers_exist() -> None:
    assert files("services/*.py") and files("views/*.py") and files("**/command.py")


def test_services_know_nothing_about_the_terminal() -> None:
    assert offenders(files("services/*.py"), ("typer", "rich", "umail.views")) == []


def test_services_do_not_print_or_prompt() -> None:
    bad = [
        str(p.relative_to(SRC))
        for p in files("services/*.py")
        if "umail.infra.console" in imports(p) or "umail.prompts" in imports(p)
    ]
    assert bad == []


def test_views_do_not_call_services_or_protocols() -> None:
    forbidden = ("umail.services", "imaplib", "smtplib", "umail.smtp")
    assert offenders(files("views/*.py"), forbidden) == []


def test_commands_do_not_speak_imap_or_smtp() -> None:
    forbidden = ("imaplib", "smtplib", "umail.imap", "umail.smtp")
    paths = files("**/command.py") + files("email/*_flow.py")
    paths += files("email/workflow/actions.py")

    assert offenders(paths, forbidden) == []


def is_group(path: Path) -> bool:
    return "add_typer" in path.read_text(encoding="utf-8")


def test_commands_do_not_import_each_other() -> None:
    """Only a group may import commands, and only those of its own package."""
    bad: list[str] = []
    for path in files("**/command.py"):
        package = "umail." + ".".join(path.relative_to(SRC).parent.parts)
        for name in sorted(imports(path)):
            if not (name.startswith("umail.") and name.endswith(".command")):
                continue
            if not (is_group(path) and name.startswith(package + ".")):
                bad.append(f"{path.relative_to(SRC)} imports {name}")
    assert bad == []


def test_errors_are_printed_in_one_place() -> None:
    calls = [
        str(p.relative_to(SRC))
        for p in files("**/*.py")
        if "fail(" in p.read_text(encoding="utf-8")
    ]
    assert calls == []


def test_every_command_runs_behind_the_error_boundary() -> None:
    bad = [
        str(p.relative_to(SRC))
        for p in files("**/command.py")
        if not is_group(p) and "@handled" not in p.read_text(encoding="utf-8")
    ]
    assert bad == []
