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

run_app = typer.Typer(help="Corre un source o un sink.", no_args_is_help=True)
state_app = typer.Typer(
    help="Estado de un source (incremental) o de un sink (huella).", no_args_is_help=True
)
dead_letter_app = typer.Typer(help="Lotes que un sink no pudo publicar.", no_args_is_help=True)
app.add_typer(run_app, name="run")
app.add_typer(state_app, name="state")
app.add_typer(dead_letter_app, name="dead-letter")


def _load(project_dir: Path, profile: str | None):
    from ducto.config import load_profile

    return load_project(project_dir), load_profile(project_dir, profile)


def _state_store(project_dir: Path, profile_name: str | None, name: str):
    """(StateStore, clave del source o sink)."""
    from ducto.engine import connect_catalog, state_key
    from ducto.state.store import StateStore

    project, profile = _load(project_dir, profile_name)
    key = state_key(project, name)
    return StateStore(connect_catalog(profile), profile.catalog.meta_namespace), key


def _dead_letter(project_dir: Path, profile_name: str | None):
    from ducto.config import load_profile
    from ducto.engine import connect_catalog
    from ducto.state.dead_letter import DeadLetter

    profile = load_profile(project_dir, profile_name)
    return DeadLetter(connect_catalog(profile), profile.catalog.meta_namespace)


def _json_line(record, **extra) -> str:
    return json.dumps(
        {
            "name": record.name,
            "run_id": record.run_id,
            "status": record.status,
            "rows": record.rows,
            "units": record.units,
            "error": record.error,
            **extra,
        },
        ensure_ascii=False,
    )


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
        typer.echo(_json_line(record))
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


@run_app.command("sink")
def run_sink_cmd(
    name: str,
    project_dir: Path = ProjectDir,
    profile: str | None = ProfileOpt,
    force: bool = typer.Option(False, "--force", help="Publica aunque gold no haya cambiado."),
    json_out: bool = typer.Option(
        False, "--json", help="Imprime el resultado como una línea JSON (para orquestadores)."
    ),
) -> None:
    """Corre un sink: gold → destino (lotes fallidos al dead letter)."""
    from ducto import engine

    project, prof = _guard(lambda: _load(project_dir, profile))
    record = _guard(lambda: engine.run_sink(project, prof, name, force=force))
    if json_out:
        typer.echo(_json_line(record, skipped=record.status == "skipped"))
        if record.status == "failed":
            raise typer.Exit(1)
        return
    if record.status == "skipped":
        typer.echo(f"{name}: sin cambios desde la última publicación (run {record.run_id})")
        return
    summary = f"{name}: {record.rows} filas en {record.units} lotes/archivos (run {record.run_id})"
    if record.status == "failed":
        typer.echo(summary, err=True)
        typer.echo(f"error: {record.error}", err=True)
        raise typer.Exit(1)
    typer.echo(summary)


@dead_letter_app.command("show")
def dead_letter_show(
    sink: str | None = typer.Argument(None, help="Solo este sink."),
    project_dir: Path = ProjectDir,
    profile: str | None = ProfileOpt,
    limit: int = typer.Option(20, "--limit", help="Cantidad máxima de lotes."),
) -> None:
    """Lista los lotes en dead letter, del más reciente al más viejo."""
    entries = _guard(lambda: _dead_letter(project_dir, profile).recent(sink, limit))
    if not entries:
        typer.echo("sin lotes en dead letter")
    for e in entries:
        typer.echo(
            f"{e.created_at:%Y-%m-%d %H:%M:%S}  {e.sink}  {e.run_id}  lote {e.batch}  "
            f"{e.rows} filas  {e.error}"
        )


@state_app.command("show")
def state_show(name: str, project_dir: Path = ProjectDir, profile: str | None = ProfileOpt) -> None:
    """Muestra el estado vigente (JSON) de un source o un sink."""
    store, key = _guard(lambda: _state_store(project_dir, profile, name))
    state = _guard(lambda: store.get(key))
    typer.echo(json.dumps(state, indent=2, ensure_ascii=False, sort_keys=True))


@state_app.command("reset")
def state_reset(
    name: str,
    project_dir: Path = ProjectDir,
    profile: str | None = ProfileOpt,
    yes: bool = typer.Option(False, "--yes", help="No pedir confirmación."),
) -> None:
    """Vuelve el estado a vacío: un source relee todo (silver deduplica); un sink vuelve a
    publicar en su próxima corrida."""
    from datetime import UTC, datetime

    from ducto.state.runs import new_run_id

    store, key = _guard(lambda: _state_store(project_dir, profile, name))
    if not yes:
        typer.confirm(f"¿Resetear el estado de {name}?", abort=True)
    _guard(lambda: store.reset(key, new_run_id(datetime.now(UTC))))
    typer.echo(f"estado de {name} reseteado")
