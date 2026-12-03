"""Motor de corridas.

- Sources: extraen unidades, las escriben en bronze y guardan el estado después.
- Sinks: leen gold, publican si cambió desde la última vez y guardan la huella después.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime

from pyiceberg.catalog import Catalog

from ducto.config import Profile
from ducto.connectors import RunContext, get_connector
from ducto.errors import DuctoError, SourceError, SpecError
from ducto.io.bronze import BronzeWriter
from ducto.io.catalog import load_catalog
from ducto.io.gold import GoldReader, connect_lake
from ducto.io.storage import ObjectStore
from ducto.sinks import SinkContext, get_sink
from ducto.spec import Project
from ducto.spec.models import Sink
from ducto.state.dead_letter import DeadLetter
from ducto.state.runs import RunLog, RunRecord, new_run_id
from ducto.state.store import StateStore

# Filas por lote al leer gold para un sink sin batch_size propio (sink file).
FILE_BATCH_ROWS = 65_536


def connect_catalog(profile: Profile) -> Catalog:
    try:
        return load_catalog(profile)
    except DuctoError:
        raise
    except Exception as e:  # noqa: BLE001 — cualquier falla de red se informa igual
        raise SourceError(
            f"no se pudo conectar al catálogo Iceberg en {profile.catalog.uri}: {e}"
        ) from e


def run_source(
    project: Project,
    profile: Profile,
    name: str,
    *,
    now: datetime | None = None,
    from_: date | None = None,
    to: date | None = None,
) -> RunRecord:
    """Corre un source. Una falla de datos queda registrada como `failed` (no lanza); las
    unidades ya commiteadas quedan, con su estado guardado."""
    spec = project.sources.get(name)
    if spec is None:
        available = ", ".join(sorted(project.sources)) or "ninguno"
        raise SpecError([f"no existe el source {name!r}; disponibles: {available}"])
    if (from_ or to) and getattr(spec, "incremental", None) is None:
        raise SpecError([f"--from/--to solo aplican a sources con incremental ({name} no tiene)"])

    started = now or datetime.now(UTC)
    run_id = new_run_id(started)
    catalog = connect_catalog(profile)
    meta_ns = profile.catalog.meta_namespace
    states = StateStore(catalog, meta_ns)
    runs = RunLog(catalog, meta_ns)
    writer = BronzeWriter(catalog)
    store = ObjectStore(profile.storage)
    ctx = RunContext(
        run_id=run_id,
        run_date=started.date(),
        project=project,
        profile=profile,
        store=store,
        window_from=from_,
        window_to=to,
    )

    rows = units = 0
    error: str | None = None
    origin = None
    try:
        state = states.get(spec.name)
        for unit in get_connector(spec.type).extract(spec, state, ctx):
            origin = unit.origin
            rows += writer.write(
                spec.target.table,
                unit.batches,
                {"_source": spec.name, "_batch_id": run_id, **unit.meta},
                spec.schema_contract,
            )
            states.save(spec.name, unit.state_after, run_id)
            units += 1
            origin = None
    except Exception as e:  # noqa: BLE001 — se registra la corrida como fallida
        where = f"{origin}: " if origin else ""
        error = f"{where}{type(e).__name__}: {e}"

    record = RunRecord(
        run_id=run_id,
        kind="source",
        name=spec.name,
        started_at=started,
        finished_at=datetime.now(UTC),
        status="failed" if error else "success",
        rows=rows,
        units=units,
        error=error,
    )
    try:
        runs.record(record)
    except Exception as e:  # noqa: BLE001
        raise SourceError(f"no se pudo registrar la corrida {run_id}: {e}") from e
    return record


def state_key(project: Project, name: str) -> str:
    """Clave en `<meta>.state`: el nombre del source, o `sink:<nombre>` para un sink."""
    if name in project.sources:
        return name
    if name in project.sinks:
        return f"sink:{name}"
    available = ", ".join(sorted([*project.sources, *project.sinks])) or "ninguno"
    raise SpecError([f"no existe el source o sink {name!r}; disponibles: {available}"])


def sink_fingerprint(data_fingerprint: str, spec: Sink, project: Project) -> str:
    """Huella de una publicación: los datos y la configuración del sink y de su conexión.
    Cambiar el mapeo, el destino o el formato no cuenta como "sin cambios"."""
    conn = project.connections[spec.connection]
    config = spec.model_dump_json() + conn.model_dump_json()
    return f"{data_fingerprint}:{hashlib.sha256(config.encode()).hexdigest()[:16]}"


def run_sink(
    project: Project,
    profile: Profile,
    name: str,
    *,
    now: datetime | None = None,
    force: bool = False,
) -> RunRecord:
    """Publica un modelo gold con un sink. Estados: `success`, `skipped` (lo mismo que la
    última publicación; `force` publica igual) o `failed` (no lanza; los lotes que no se
    pudieron enviar quedan en `<meta>.dead_letter` y la huella no se guarda)."""
    spec = project.sinks.get(name)
    if spec is None:
        available = ", ".join(sorted(project.sinks)) or "ninguno"
        raise SpecError([f"no existe el sink {name!r}; disponibles: {available}"])

    started = now or datetime.now(UTC)
    run_id = new_run_id(started)
    catalog = connect_catalog(profile)
    meta_ns = profile.catalog.meta_namespace
    states = StateStore(catalog, meta_ns)
    runs = RunLog(catalog, meta_ns)
    key = state_key(project, name)
    ctx = SinkContext(
        run_id=run_id,
        run_date=started.date(),
        project=project,
        profile=profile,
        store=ObjectStore(profile.storage),
    )

    status, rows, units, error = "success", 0, 0, None
    con = None
    try:
        con = connect_lake(profile)
        reader = GoldReader(con)
        sel = reader.select(spec.model, spec.filter, getattr(spec, "fields", None))
        fingerprint = sink_fingerprint(sel.fingerprint, spec, project)
        if not force and states.get(key).get("fingerprint") == fingerprint:
            status = "skipped"
        else:
            size = getattr(spec, "batch_size", FILE_BATCH_ROWS)
            result = get_sink(spec.type).publish(spec, reader.batches(sel, size), ctx)
            rows, units = result.rows, result.units
            if result.failed:
                DeadLetter(catalog, meta_ns).record(result.failed)
                status = "failed"
                error = f"{len(result.failed)} lotes a dead letter: {result.failed[0].error}"
            else:
                states.save(
                    key,
                    {"fingerprint": fingerprint, "period": sel.period, "rows": sel.rows},
                    run_id,
                )
    except Exception as e:  # noqa: BLE001 — se registra la corrida como fallida
        status, error = "failed", f"{type(e).__name__}: {e}"
    finally:
        if con is not None:
            con.close()

    record = RunRecord(
        run_id=run_id,
        kind="sink",
        name=spec.name,
        started_at=started,
        finished_at=datetime.now(UTC),
        status=status,
        rows=rows,
        units=units,
        error=error,
    )
    try:
        runs.record(record)
    except Exception as e:  # noqa: BLE001
        raise SourceError(f"no se pudo registrar la corrida {run_id}: {e}") from e
    return record
