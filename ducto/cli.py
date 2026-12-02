"""CLI `ducto`.

Los errores esperables se muestran en una línea (`DUCTO_DEBUG=1` muestra el traceback).
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path

import typer

from ducto import __version__
from ducto.errors import DuctoError
from ducto.spec import SCHEMA_PATH, build_json_schema, load_project

app = typer.Typer(help="ducto: ingesta y egreso declarativos.", no_args_is_help=True)

ProjectDir = typer.Option(
    Path("."), "--project-dir", help="Raíz del proyecto (pipelines/, profiles/)."
)


def _guard[T](fn: Callable[[], T]) -> T:
    """Corre `fn`; un DuctoError sale con código 1 y un mensaje claro."""
    try:
        return fn()
    except DuctoError as e:
        if os.environ.get("DUCTO_DEBUG") == "1":
            raise
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(1) from None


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


@app.command()
def validate(project_dir: Path = ProjectDir) -> None:
    """Valida todos los YAML de pipelines/."""
    project = _guard(lambda: load_project(project_dir))
    typer.echo(f"OK: {len(project.connections)} conexiones, {len(project.sources)} sources")


@app.command("list")
def list_(project_dir: Path = ProjectDir) -> None:
    """Lista los sources declarados."""
    project = _guard(lambda: load_project(project_dir))
    for name, src in sorted(project.sources.items()):
        typer.echo(f"{name}  {src.type}  {src.target.table}")


@app.command()
def schema(
    project_dir: Path = ProjectDir,
    check: bool = typer.Option(False, "--check", help="Falla si el archivo está desactualizado."),
) -> None:
    """Escribe (o verifica) el JSON Schema de los YAML."""
    path = project_dir / SCHEMA_PATH
    expected = build_json_schema()
    if check:
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            current = None
        if current != expected:
            typer.echo(f"error: {SCHEMA_PATH} está desactualizado; corré `ducto schema`", err=True)
            raise typer.Exit(1)
        typer.echo(f"OK: {SCHEMA_PATH} al día")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(expected, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    typer.echo(f"escrito {SCHEMA_PATH}")
