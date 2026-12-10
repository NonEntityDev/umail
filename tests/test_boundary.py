from collections.abc import Callable

import typer
from typer.testing import CliRunner

from umail.boundary import handled
from umail.errors import NotFound, PartialFailure

runner = CliRunner()


def make_app(function: Callable[..., None]) -> typer.Typer:
    app = typer.Typer()
    app.command("go")(function)
    return app


def test_a_mailbox_error_prints_the_error_line_and_exits_1() -> None:
    @handled
    def go() -> None:
        raise NotFound("Folder x does not exist")

    result = runner.invoke(make_app(go), [])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr == "Error: Folder x does not exist\n"


def test_markup_in_the_message_is_printed_literally() -> None:
    @handled
    def go() -> None:
        raise NotFound("Cannot create [bold]x[/]: refused")

    result = runner.invoke(make_app(go), [])

    assert result.stderr == "Error: Cannot create [bold]x[/]: refused\n"


def test_partial_failures_are_reported_like_any_error() -> None:
    @handled
    def go() -> None:
        raise PartialFailure("Cannot delete B. Already deleted: A", ("A",))

    result = runner.invoke(make_app(go), [])

    assert result.exit_code == 1
    assert result.stderr == "Error: Cannot delete B. Already deleted: A\n"


def test_typer_exit_passes_through() -> None:
    @handled
    def go() -> None:
        raise typer.Exit(code=0)

    assert runner.invoke(make_app(go), []).exit_code == 0

    @handled
    def abort() -> None:
        raise typer.Exit(code=1)

    assert runner.invoke(make_app(abort), []).exit_code == 1


def test_the_signature_is_kept_for_typer() -> None:
    @handled
    def go(name: str, times: int = 2, loud: bool = False) -> None:
        typer.echo(f"{name} {times} {loud}")

    result = runner.invoke(make_app(go), ["bob", "--times", "3", "--loud"])

    assert result.stdout == "bob 3 True\n"
    assert "Usage" in runner.invoke(make_app(go), ["--help"]).stdout


def test_other_exceptions_are_not_swallowed() -> None:
    @handled
    def go() -> None:
        raise KeyError("bug")

    result = runner.invoke(make_app(go), [])

    assert isinstance(result.exception, KeyError)
