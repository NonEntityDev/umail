"""Command line interface for umail."""

import typer

app = typer.Typer(help="Read, reply and forward emails from IMAP accounts.")


@app.callback()
def main() -> None:
    """Read, reply and forward emails from IMAP accounts."""


@app.command("list")
def list_messages() -> None:
    """List messages (placeholder)."""
    typer.echo("Not implemented yet.")
