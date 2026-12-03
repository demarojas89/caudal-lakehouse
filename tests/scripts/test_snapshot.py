from datetime import UTC, datetime

import duckdb
import pyarrow.parquet as pq
import pytest

from scripts.dashboard.snapshot import CONSULTAS, SnapshotError, exportar

GENERADO = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


@pytest.fixture
def con():
    """`lake` en memoria con versiones chicas de gold y de ducto_meta.runs."""
    c = duckdb.connect()
    c.execute("attach ':memory:' as lake; create schema lake.gold; create schema lake.ducto_meta")
    c.execute(
        "create table lake.gold.dim_pozo as select * from (values "
        "('P1', 'NEUQUINA', true, true, date '2018-01-01'), "
        "('P2', 'NEUQUINA', true, false, date '2019-03-01'), "
        "('P3', 'GOLFO SAN JORGE', false, false, date '2018-01-01'), "
        "('P4', 'NEUQUINA', true, true, date '2019-05-01'), "
        "('P5', 'GOLFO SAN JORGE', false, false, date '2018-11-01')) "
        "t(idpozo, cuenca, es_no_convencional, es_vaca_muerta, primer_mes)"
    )
    c.execute(
        "create table lake.gold.dim_empresa as select * from (values "
        "('YPF', 'YPF S.A.'), ('PAE', 'PAN AMERICAN')) t(idempresa, empresa)"
    )
    c.execute(
        "create table lake.gold.mart_produccion_cuenca as select * from (values "
        "(date '2023-11-01', 'NEUQUINA', true, true, 100.04, 629.2, 50.0, 1830.0, 10.0, 2), "
        "(date '2023-11-01', 'NEUQUINA', true, false, 20.0, 125.8, 5.0, 183.0, 1.0, 1), "
        "(date '2023-12-01', 'NEUQUINA', true, true, 110.0, 691.9, 55.0, 2013.0, 11.0, 2), "
        "(date '2023-12-01', 'GOLFO SAN JORGE', false, false, 30.0, 188.7, 1.0, 36.6, 90.0, 1)) "
        "t(mes, cuenca, es_no_convencional, es_vaca_muerta, petroleo_m3, petroleo_bbl, "
        "gas_mil_m3, gas_mmbtu, agua_m3, pozos_activos)"
    )
    c.execute(
        "create table lake.gold.mart_produccion_operadora as select * from (values "
        "(date '2023-12-01', 'YPF', 'YPF S.A.', 110.0, 691.9, 55.0, 2013.0, 11.0, 2), "
        "(date '2023-12-01', 'PAE', 'PAN AMERICAN', 30.0, 188.7, 1.0, 36.6, 90.0, 1)) "
        "t(mes, idempresa, empresa, petroleo_m3, petroleo_bbl, gas_mil_m3, gas_mmbtu, "
        "agua_m3, pozos_activos)"
    )
    c.execute(
        "create table lake.gold.fct_valorizacion_mensual as select * from (values "
        "('P1', date '2023-12-01', 'YPF', 80.0, 2.5, 350.0, 1000.0, 200.0, 1200.0, "
        "350000.0, 70000.0, 420000.0), "
        "('P4', date '2023-12-01', 'YPF', 80.0, 2.5, 350.0, 500.0, 100.0, 600.0, "
        "175000.0, 35000.0, 210000.0), "
        "('P3', date '2023-12-01', 'PAE', 80.0, 2.5, 350.0, 300.0, 0.0, 300.0, "
        "105000.0, 0.0, 105000.0)) "
        "t(idpozo, mes, idempresa, precio_brent_usd_bbl, precio_hh_usd_mmbtu, "
        "tipo_cambio_a3500, valor_petroleo_usd, valor_gas_usd, valor_total_usd, "
        "valor_petroleo_ars, valor_gas_ars, valor_total_ars)"
    )
    # P1 producía antes de la ventana y P3 figuraba desde el primer mes sin producir (se
    # reactiva en 2018-06): los dos son pozos viejos, censurados. P5 aparece en 2018-11 y
    # produce desde 2018-12: pozo nuevo.
    c.execute(
        "create table lake.gold.mart_declinacion_pozos as select * from (values "
        "('P1', date '2018-01-01', date '2018-01-01', 0, 1.0, 1.0), "
        "('P1', date '2018-02-01', date '2018-01-01', 1, 0.8, 0.9), "
        "('P2', date '2019-03-01', date '2019-03-01', 0, 1.0, 1.0), "
        "('P2', date '2019-04-01', date '2019-03-01', 1, 0.6, 0.7), "
        "('P4', date '2019-05-01', date '2019-05-01', 0, 0.5, 1.0), "
        "('P4', date '2019-06-01', date '2019-05-01', 1, 1.0, 0.5), "
        "('P3', date '2018-06-01', date '2018-06-01', 0, 1.0, null), "
        "('P3', date '2018-05-01', date '2018-06-01', null, 0.0, null), "
        "('P5', date '2018-11-01', date '2018-12-01', null, 0.0, null), "
        "('P5', date '2018-12-01', date '2018-12-01', 0, 1.0, null), "
        "('P5', date '2019-01-01', date '2018-12-01', 1, 0.7, null)) "
        "t(idpozo, mes, primer_mes_productivo, mes_desde_inicio, petroleo_relativo_pico, "
        "gas_relativo_pico)"
    )
    c.execute(
        "create table lake.gold.mart_renovables_mensual as select * from (values "
        "(date '2025-12-01', 'Rawson', 'Chubut', 'eólica', 30.754, 61.5, 31.04, 60.0, 18.5, 2)) "
        "t(mes, sitio, provincia, tecnologia, radiacion_media_mj_m2, radiacion_total_mj_m2, "
        "viento_100m_medio_kmh, viento_100m_max_kmh, temperatura_media_c, dias_con_dato)"
    )
    c.execute(
        "create table lake.ducto_meta.runs as select * from (values "
        "('r1', 'source', 'bcra', timestamptz '2026-12-03 10:00:00+00', "
        "timestamptz '2026-12-03 10:00:05+00', 'success', 6, 1, null), "
        "('r2', 'sink', 'reporte', timestamptz '2026-12-03 11:00:00+00', "
        "timestamptz '2026-12-03 11:00:02+00', 'skipped', 0, 0, null)) "
        "t(run_id, kind, name, started_at, finished_at, status, rows, units, error)"
    )
    return c


def leer(destino, nombre) -> list[dict]:
    return pq.read_table(destino / f"{nombre}.parquet").to_pylist()


def test_escribe_un_parquet_por_consulta(con, tmp_path):
    filas = exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    assert set(filas) == set(CONSULTAS)
    assert {p.stem for p in tmp_path.glob("*.parquet")} == set(CONSULTAS)
    assert not [p for p in tmp_path.iterdir() if p.is_dir()]


def test_produccion_cuenca_agrega(con, tmp_path):
    exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    filas = leer(tmp_path, "produccion_cuenca")
    assert filas[0] == {
        "mes": datetime(2023, 11, 1).date(),
        "cuenca": "NEUQUINA",
        "tipo": "No convencional (otras)",
        "petroleo_m3": 20.0,
        "petroleo_bbl": 125.8,
        "gas_mil_m3": 5.0,
        "agua_m3": 1.0,
        "pozos_activos": 1,
    }
    assert [f["tipo"] for f in filas if f["mes"].month == 12] == ["Convencional", "Vaca Muerta"]
    assert filas[1]["petroleo_m3"] == 100.0  # redondeo a 1 decimal


def test_valorizacion_cuenca_suma_usd_y_ars(con, tmp_path):
    exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    filas = {f["cuenca"]: f for f in leer(tmp_path, "valorizacion_cuenca")}
    assert filas["NEUQUINA"]["valor_total_usd"] == 1800.0
    assert filas["NEUQUINA"]["valor_total_ars"] == 630000.0
    assert filas["NEUQUINA"]["tipo"] == "Vaca Muerta"
    assert filas["GOLFO SAN JORGE"]["valor_petroleo_usd"] == 300.0


def test_valorizacion_operadora_y_precios(con, tmp_path):
    exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    ops = {f["empresa"]: f["valor_total_usd"] for f in leer(tmp_path, "valorizacion_operadora")}
    assert ops == {"YPF S.A.": 1800.0, "PAN AMERICAN": 300.0}
    [precio] = leer(tmp_path, "precios_mensuales")
    assert (precio["brent_usd_bbl"], precio["hh_usd_mmbtu"], precio["tipo_cambio_a3500"]) == (
        80.0,
        2.5,
        350.0,
    )


def test_declinacion_excluye_pozos_censurados(con, tmp_path):
    exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    filas = leer(tmp_path, "declinacion_cohortes")
    assert {f["cohorte"] for f in filas} == {2018, 2019}
    assert all(f["pozos"] >= 1 for f in filas)
    # Convencional 2018 es solo P5 (P3 es una reactivación de un pozo viejo).
    conv = [f for f in filas if f["tipo"] == "Convencional"]
    assert [(f["cohorte"], f["mes_desde_inicio"], f["petroleo_relativo"]) for f in conv] == [
        (2018, 0, 1.0),
        (2018, 1, 0.7),
    ]
    assert conv[0]["pozos_gas"] == 0 and conv[0]["pozos_petroleo"] == 1
    # P1 (Vaca Muerta, inicio en el primer mes de datos) no entra: VM 2019 es solo P4.
    vm = [f for f in filas if f["tipo"] == "Vaca Muerta"]
    assert [(f["cohorte"], f["mes_desde_inicio"], f["petroleo_relativo"]) for f in vm] == [
        (2019, 0, 0.5),
        (2019, 1, 1.0),
    ]


def test_declinacion_tipos(con, tmp_path):
    exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    tipos = {f["tipo"] for f in leer(tmp_path, "declinacion_cohortes")}
    assert tipos == {"Vaca Muerta", "No convencional (otras)", "Convencional"}


def test_corridas_ultimas_500(con, tmp_path):
    con.execute(
        "insert into lake.ducto_meta.runs select 'x' || i, 'source', 'bcra', "
        "timestamptz '2026-01-01 00:00:00+00' + to_minutes(i), null, 'success', 1, 1, null "
        "from range(600) t(i)"
    )
    exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    filas = leer(tmp_path, "corridas")
    assert len(filas) == 500
    assert filas[0]["run_id"] == "r2"  # la más reciente primero


def test_dead_letter_ausente_lista_los_sinks_en_cero(con, tmp_path):
    exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    t = pq.read_table(tmp_path / "dead_letter.parquet")
    assert t.schema.names == ["sink", "lotes", "filas", "ultimo"]
    assert t.to_pylist() == [{"sink": "reporte", "lotes": 0, "filas": 0, "ultimo": None}]


def test_tabla_vacia_lleva_una_fila_de_nulos(con, tmp_path):
    # Evidence no puede leer un Parquet de fuente sin filas: el build estricto falla.
    con.execute("delete from lake.ducto_meta.runs")
    exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    for nombre in ("corridas", "dead_letter"):
        t = pq.read_table(tmp_path / f"{nombre}.parquet")
        assert t.num_rows == 1, nombre
        assert all(v is None for v in t.to_pylist()[0].values()), nombre


def test_dead_letter_sin_payload(con, tmp_path):
    con.execute(
        "create table lake.ducto_meta.dead_letter as select * from (values "
        "('reporte', 'r2', 1, 50, 'HTTP 503', '[{\"secreto\": 1}]', "
        "timestamptz '2026-12-03 11:00:00+00'), "
        "('reporte', 'r2', 2, 30, 'HTTP 503', '[]', timestamptz '2026-12-03 11:00:01+00')) "
        "t(sink, run_id, batch, rows, error, payload, created_at)"
    )
    con.execute(
        "insert into lake.ducto_meta.dead_letter values "
        "('otro', 'r3', 1, 5, 'HTTP 422', '[]', timestamptz '2026-12-03 12:00:00+00')"
    )
    exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    otro, fila = leer(tmp_path, "dead_letter")
    assert (fila["sink"], fila["lotes"], fila["filas"]) == ("reporte", 2, 80)
    assert (otro["sink"], otro["lotes"]) == ("otro", 1)
    assert "payload" not in fila


def test_modelo_faltante_nombra_el_modelo_y_no_escribe(con, tmp_path):
    con.execute("drop table lake.gold.fct_valorizacion_mensual")
    (tmp_path / "produccion_cuenca.parquet").write_bytes(b"anterior")
    with pytest.raises(SnapshotError, match="fct_valorizacion_mensual"):
        exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    assert (tmp_path / "produccion_cuenca.parquet").read_bytes() == b"anterior"
    assert [p.name for p in tmp_path.iterdir()] == ["produccion_cuenca.parquet"]


def test_limite_de_filas(con, tmp_path):
    with pytest.raises(SnapshotError, match="produccion_cuenca: 4 filas"):
        exportar(con, tmp_path, "ducto_meta", generado=GENERADO, max_filas=1)


def test_snapshot_informa_ultimo_mes(con, tmp_path):
    exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    [s] = leer(tmp_path, "snapshot")
    assert s["generado_en"] == GENERADO
    assert s["ultimo_mes_produccion"] == datetime(2023, 12, 1).date()
    assert s["ultimo_mes_valorizacion"] == datetime(2023, 12, 1).date()


def test_renovables_mensual(con, tmp_path):
    exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    [fila] = leer(tmp_path, "renovables_mensual")
    assert (fila["sitio"], fila["tecnologia"], fila["dias_con_dato"]) == ("Rawson", "eólica", 2)
    assert (fila["radiacion_media_mj_m2"], fila["viento_100m_medio_kmh"]) == (30.75, 31.0)
