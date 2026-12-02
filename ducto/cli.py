"""CLI `ducto`."""

from __future__ import annotations

import typer

from ducto import __version__

app = typer.Typer(help="ducto: ingesta y egreso declarativos.", no_args_is_help=True)


def _version(value: bool) -> None:
    if value:
        typer.echo(f"ducto {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", callback=_version, is_eager=True, help="Muestra la versión."
    ),
) -> None:
    """ducto: ingesta y egreso declarativos."""
