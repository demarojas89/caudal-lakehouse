"""Snapshot agregado de gold para el dashboard Evidence (spec 7.4).

GitHub Pages no llega al lakehouse: este comando lee gold y `ducto_meta` con DuckDB y escribe un
Parquet chico por tabla en `dashboard/sources/caudal/data/`. Se corre a mano y el autor commitea
el resultado; el pipeline nunca escribe en git.

Uso (desde la raíz del repo, con las variables de .env):
    set -a && . ./.env && set +a
    uv run python -m scripts.dashboard.snapshot [--profile local] [--destino <dir>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pyarrow as pa

DESTINO = Path("dashboard/sources/caudal/data")
MAX_FILAS = 50_000

_TIPO = (
    "case when {p}.es_vaca_muerta then 'Vaca Muerta' "
    "when {p}.es_no_convencional then 'No convencional (otras)' else 'Convencional' end"
)

# Nombre de la tabla en Evidence → consulta. `{meta}` es el namespace de metadatos del perfil.
CONSULTAS: dict[str, str] = {
    "produccion_cuenca": f"""
        select mes, cuenca, {_TIPO.format(p="c")} as tipo,
            round(sum(petroleo_m3)::double, 1) as petroleo_m3,
            round(sum(petroleo_bbl)::double, 1) as petroleo_bbl,
            round(sum(gas_mil_m3)::double, 1) as gas_mil_m3,
            round(sum(agua_m3)::double, 1) as agua_m3,
            sum(pozos_activos)::bigint as pozos_activos
        from lake.gold.mart_produccion_cuenca c
        group by all order by mes, cuenca, tipo""",
    "produccion_operadora": """
        select mes, empresa,
            round(sum(petroleo_m3)::double, 1) as petroleo_m3,
            round(sum(gas_mil_m3)::double, 1) as gas_mil_m3,
            sum(pozos_activos)::bigint as pozos_activos
        from lake.gold.mart_produccion_operadora
        group by all order by mes, empresa""",
    "valorizacion_cuenca": f"""
        select v.mes, p.cuenca, {_TIPO.format(p="p")} as tipo,
            round(sum(v.valor_petroleo_usd)::double, 0) as valor_petroleo_usd,
            round(sum(v.valor_gas_usd)::double, 0) as valor_gas_usd,
            round(sum(v.valor_total_usd)::double, 0) as valor_total_usd,
            round(sum(v.valor_petroleo_ars)::double, 0) as valor_petroleo_ars,
            round(sum(v.valor_gas_ars)::double, 0) as valor_gas_ars,
            round(sum(v.valor_total_ars)::double, 0) as valor_total_ars
        from lake.gold.fct_valorizacion_mensual v
        join lake.gold.dim_pozo p using (idpozo)
        group by all order by v.mes, p.cuenca, tipo""",
    "valorizacion_operadora": """
        select v.mes, e.empresa,
            round(sum(v.valor_total_usd)::double, 0) as valor_total_usd,
            round(sum(v.valor_total_ars)::double, 0) as valor_total_ars
        from lake.gold.fct_valorizacion_mensual v
        left join lake.gold.dim_empresa e using (idempresa)
        group by all order by v.mes, e.empresa""",
    "precios_mensuales": """
        select mes,
            round(avg(precio_brent_usd_bbl)::double, 2) as brent_usd_bbl,
            round(avg(precio_hh_usd_mmbtu)::double, 3) as hh_usd_mmbtu,
            round(avg(tipo_cambio_a3500)::double, 2) as tipo_cambio_a3500
        from lake.gold.fct_valorizacion_mensual
        group by mes order by mes""",
    # Solo pozos que aparecen por primera vez después del primer mes de datos: los que ya figuran
    # ese mes (produzcan o no) son pozos viejos, y su "inicio" sería falso o una reactivación
    # (censura por izquierda). `pozos_*` cuenta los pozos con valor, para ponderar cohortes.
    "declinacion_cohortes": f"""
        select year(d.primer_mes_productivo)::integer as cohorte,
            {_TIPO.format(p="p")} as tipo,
            d.mes_desde_inicio,
            round(median(d.petroleo_relativo_pico)::double, 4) as petroleo_relativo,
            round(median(d.gas_relativo_pico)::double, 4) as gas_relativo,
            count(*)::bigint as pozos,
            count(d.petroleo_relativo_pico)::bigint as pozos_petroleo,
            count(d.gas_relativo_pico)::bigint as pozos_gas
        from lake.gold.mart_declinacion_pozos d
        join lake.gold.dim_pozo p using (idpozo)
        where p.primer_mes > (select min(mes) from lake.gold.mart_declinacion_pozos)
            and d.mes_desde_inicio between 0 and 59
        group by all order by cohorte, tipo, d.mes_desde_inicio""",
    "renovables_mensual": """
        select mes, sitio, provincia, tecnologia,
            round(radiacion_media_mj_m2::double, 2) as radiacion_media_mj_m2,
            round(viento_100m_medio_kmh::double, 1) as viento_100m_medio_kmh,
            round(viento_100m_max_kmh::double, 1) as viento_100m_max_kmh,
            round(temperatura_media_c::double, 1) as temperatura_media_c,
            dias_con_dato::bigint as dias_con_dato
        from lake.gold.mart_renovables_mensual
        order by mes, sitio""",
    "corridas": """
        select run_id, kind, name, started_at, finished_at, status, rows, units, error
        from lake.{meta}.runs
        order by started_at desc, run_id desc
        limit 500""",
    # Un renglón por sink que corrió alguna vez o tiene lotes; sin payloads.
    "dead_letter": """
        with dl as (
            select sink, count(*)::bigint as lotes, sum(rows)::bigint as filas,
                max(created_at) as ultimo
            from lake.{meta}.dead_letter group by sink
        ),
        sinks as (
            select name as sink from lake.{meta}.runs where kind = 'sink'
            union select sink from dl
        )
        select s.sink, coalesce(dl.lotes, 0)::bigint as lotes,
            coalesce(dl.filas, 0)::bigint as filas, dl.ultimo
        from sinks s left join dl using (sink)
        order by s.sink""",
    "snapshot": """
        select $generado::timestamptz as generado_en,
            (select max(mes) from lake.gold.mart_produccion_cuenca) as ultimo_mes_produccion,
            (select max(mes) from lake.gold.fct_valorizacion_mensual)
                as ultimo_mes_valorizacion""",
}

# Tablas que pueden no existir todavía: `dead_letter` aparece con el primer lote fallido.
_SI_FALTA = {
    "dead_letter": "select distinct name as sink, 0::bigint as lotes, 0::bigint as filas, "
    "null::timestamptz as ultimo from lake.{meta}.runs where kind = 'sink' order by sink",
}


class SnapshotError(Exception):
    pass


def _no_vacia(tabla: pa.Table) -> pa.Table:
    """Evidence no puede leer un Parquet de fuente sin filas (el build estricto falla): una
    tabla vacía se escribe con una fila de nulos, que las páginas filtran."""
    if tabla.num_rows:
        return tabla
    return pa.Table.from_pylist([dict.fromkeys(tabla.schema.names)], schema=tabla.schema)


def _consultar(
    con: duckdb.DuckDBPyConnection, nombre: str, sql: str, generado: datetime, meta_ns: str
):
    params = {"generado": generado} if "$generado" in sql else None
    try:
        return con.sql(sql, params=params).to_arrow_table()
    except duckdb.CatalogException as e:
        if nombre in _SI_FALTA:
            return con.sql(_SI_FALTA[nombre].replace("{meta}", meta_ns)).to_arrow_table()
        raise SnapshotError(f"{nombre}: {e}") from None


def exportar(
    con: duckdb.DuckDBPyConnection,
    destino: Path,
    meta_ns: str,
    *,
    generado: datetime | None = None,
    max_filas: int = MAX_FILAS,
) -> dict[str, int]:
    """Escribe `<destino>/<nombre>.parquet` por consulta y devuelve las filas de cada una.

    Si una consulta falla o pasa de `max_filas`, no se toca ningún archivo de `destino`."""
    import pyarrow.parquet as pq

    generado = generado or datetime.now(UTC)
    destino.mkdir(parents=True, exist_ok=True)
    filas: dict[str, int] = {}
    # El temporal va al lado de `destino` (mismo filesystem), no adentro: si el proceso muere,
    # no queda nada que se pueda commitear junto con el snapshot.
    with tempfile.TemporaryDirectory(dir=destino.parent, prefix=".snapshot-") as tmp:
        for nombre, sql in CONSULTAS.items():
            tabla = _consultar(con, nombre, sql.replace("{meta}", meta_ns), generado, meta_ns)
            if tabla.num_rows > max_filas:
                raise SnapshotError(
                    f"{nombre}: {tabla.num_rows} filas, más que el máximo de {max_filas} "
                    "(el snapshot tiene que ser agregado)"
                )
            pq.write_table(_no_vacia(tabla), Path(tmp) / f"{nombre}.parquet", compression="zstd")
            filas[nombre] = tabla.num_rows
        for nombre in CONSULTAS:
            shutil.move(Path(tmp) / f"{nombre}.parquet", destino / f"{nombre}.parquet")
    return filas


def main(argv: list[str] | None = None) -> int:
    from ducto.config import load_profile
    from ducto.io.gold import connect_lake

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", default=None, help="perfil de ducto (por defecto local)")
    parser.add_argument("--destino", type=Path, default=DESTINO)
    args = parser.parse_args(argv)

    profile = load_profile(Path("."), args.profile)
    con = connect_lake(profile)
    try:
        con.execute(f"set memory_limit = '{os.environ.get('DBT_DUCKDB_MEMORY_LIMIT', '3GB')}'")
        filas = exportar(con, args.destino, profile.catalog.meta_namespace)
    except SnapshotError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    finally:
        con.close()
    for nombre, n in filas.items():
        print(f"{nombre}: {n} filas")
    total = sum(p.stat().st_size for p in args.destino.glob("*.parquet"))
    print(f"snapshot en {args.destino} ({total / 1024:.0f} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
