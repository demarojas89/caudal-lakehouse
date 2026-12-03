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
    typer.echo(
        f"OK: {len(project.connections)} conexiones, {len(project.sources)} sources, "
        f"{len(project.sinks)} sinks"
    )


@app.command("list")
def list_(project_dir: Path = ProjectDir) -> None:
    """Lista los sources y sinks declarados."""
    project = _guard(lambda: load_project(project_dir))
    for name, src in sorted(project.sources.items()):
        typer.echo(f"{name}  {src.type}  {src.target.table}")
    for name, sink in sorted(project.sinks.items()):
        typer.echo(f"{name}  sink:{sink.type}  {sink.model}")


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


ProfileOpt = typer.Option(None, "--profile", help="Perfil (por defecto DUCTO_PROFILE o local).")

run_app = typer.Typer(help="Corre un source (o, más adelante, un sink).", no_args_is_help=True)
state_app = typer.Typer(help="Estado incremental de un source.", no_args_is_help=True)
app.add_typer(run_app, name="run")
app.add_typer(state_app, name="state")


def _load(project_dir: Path, profile: str | None):
    from ducto.config import load_profile

    return load_project(project_dir), load_profile(project_dir, profile)


def _state_store(project_dir: Path, profile_name: str | None, name: str):
    from ducto.engine import connect_catalog
    from ducto.errors import SpecError
    from ducto.state.store import StateStore

    project, profile = _load(project_dir, profile_name)
    if name not in project.sources:
        raise SpecError(
            [f"no existe el source {name!r}; disponibles: {', '.join(project.sources)}"]
        )
    return StateStore(connect_catalog(profile), profile.catalog.meta_namespace)


def _parse_date(value: str | None, option: str):
    from datetime import date

    from ducto.errors import SpecError

    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise SpecError([f"{option}: fecha inválida {value!r} (se espera AAAA-MM-DD)"]) from None


@run_app.command("source")
def run_source_cmd(
    name: str,
    project_dir: Path = ProjectDir,
    profile: str | None = ProfileOpt,
    from_: str | None = typer.Option(None, "--from", help="Backfill: desde (AAAA-MM-DD)."),
    to: str | None = typer.Option(None, "--to", help="Backfill: hasta (AAAA-MM-DD)."),
    json_out: bool = typer.Option(
        False, "--json", help="Imprime el resultado como una línea JSON (para orquestadores)."
    ),
) -> None:
    """Corre un source: landing → bronze → estado."""
    from ducto.engine import run_source

    start = _guard(lambda: _parse_date(from_, "--from"))
    end = _guard(lambda: _parse_date(to, "--to"))
    project, prof = _guard(lambda: _load(project_dir, profile))
    record = _guard(lambda: run_source(project, prof, name, from_=start, to=end))
    if json_out:
        typer.echo(
            json.dumps(
                {
                    "name": record.name,
                    "run_id": record.run_id,
                    "status": record.status,
                    "rows": record.rows,
                    "units": record.units,
                    "error": record.error,
                },
                ensure_ascii=False,
            )
        )
        if record.status == "failed":
            raise typer.Exit(1)
        return
    kind = project.sources[name].type
    units = f"{record.units} archivos, " if kind == "file" else ""
    summary = f"{name}: {units}{record.rows} filas (run {record.run_id})"
    if record.status == "failed":
        typer.echo(summary, err=True)
        typer.echo(f"error: {record.error}", err=True)
        raise typer.Exit(1)
    typer.echo(summary)


@state_app.command("show")
def state_show(name: str, project_dir: Path = ProjectDir, profile: str | None = ProfileOpt) -> None:
    """Muestra el estado incremental vigente (JSON)."""
    state = _guard(lambda: _state_store(project_dir, profile, name).get(name))
    typer.echo(json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True))


@state_app.command("reset")
def state_reset(
    name: str,
    project_dir: Path = ProjectDir,
    profile: str | None = ProfileOpt,
    yes: bool = typer.Option(False, "--yes", help="No pedir confirmación."),
) -> None:
    """Vuelve el estado a vacío: la próxima corrida relee todo (silver deduplica)."""
    from datetime import UTC, datetime

    from ducto.state.runs import new_run_id

    store = _guard(lambda: _state_store(project_dir, profile, name))
    if not yes:
        typer.confirm(f"¿Resetear el estado de {name}?", abort=True)
    _guard(lambda: store.reset(name, new_run_id(datetime.now(UTC))))
    typer.echo(f"estado de {name} reseteado")
