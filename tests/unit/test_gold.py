import duckdb
import pytest

from ducto.errors import SourceError
from ducto.io.gold import GoldReader, Selection
from ducto.spec import FilterAll, FilterLatest


@pytest.fixture
def con():
    """`lake` en memoria con el mismo esquema de nombres que el catálogo Iceberg."""
    c = duckdb.connect()
    c.execute("attach ':memory:' as lake; create schema lake.gold")
    c.execute(
        "create table lake.gold.mart as select * from (values "
        "(date '2023-11-01', 'A', 1.5), (date '2023-11-01', 'B', 2.0), "
        "(date '2023-12-01', 'A', 3.0), (date '2023-12-01', 'B', 4.0)) t(mes, empresa, valor)"
    )
    c.execute("create table lake.gold.vacia (mes date, valor double)")
    return c


def leer(reader: GoldReader, sel: Selection, size: int = 100) -> list[dict]:
    return [r for b in reader.batches(sel, size) for r in b.to_pylist()]


def test_all_trae_todo(con):
    r = GoldReader(con)
    sel = r.select("gold.mart", FilterAll())
    assert sel.rows == 4
    assert sel.period is None
    assert len(leer(r, sel)) == 4


def test_latest_filtra_el_ultimo_periodo(con):
    r = GoldReader(con)
    sel = r.select("gold.mart", FilterLatest(type="latest", field="mes"))
    assert sel.rows == 2
    assert sel.period == "2023-12-01"
    assert {f["empresa"] for f in leer(r, sel)} == {"A", "B"}
    assert {str(f["mes"]) for f in leer(r, sel)} == {"2023-12-01"}


def test_fields_renombra_y_proyecta(con):
    r = GoldReader(con)
    sel = r.select("gold.mart", FilterAll(), {"periodo": "mes", "operadora": "empresa"})
    filas = leer(r, sel)
    assert set(filas[0]) == {"periodo", "operadora"}


def test_huella_estable(con):
    r = GoldReader(con)
    assert (
        r.select("gold.mart", FilterAll()).fingerprint
        == r.select("gold.mart", FilterAll()).fingerprint
    )


def test_huella_cambia_si_cambia_un_valor(con):
    r = GoldReader(con)
    antes = r.select("gold.mart", FilterAll()).fingerprint
    con.execute("update lake.gold.mart set valor = 9.9 where empresa = 'A' and mes = '2023-12-01'")
    assert r.select("gold.mart", FilterAll()).fingerprint != antes


def test_huella_ignora_el_ruido_de_coma_flotante(con):
    # dbt reconstruye gold con sum() de dobles en otro orden: cambian los últimos bits
    # (98.32 → 98.32000000000001) y no debe contar como dato nuevo.
    con.execute(
        "create table lake.gold.dobles as select * from (values "
        "('A', 98.32::double, 1.5::float), ('B', 6543742.796412602::double, 2.5::float)) "
        "t(empresa, gas, agua)"
    )
    r = GoldReader(con)
    antes = r.select("gold.dobles", FilterAll()).fingerprint
    con.execute("update lake.gold.dobles set gas = 98.32000000000001 where empresa = 'A'")
    con.execute("update lake.gold.dobles set gas = 6543742.7964126 where empresa = 'B'")
    assert r.select("gold.dobles", FilterAll()).fingerprint == antes
    con.execute("update lake.gold.dobles set gas = 98.33 where empresa = 'A'")
    assert r.select("gold.dobles", FilterAll()).fingerprint != antes


def test_huella_depende_del_filtro(con):
    r = GoldReader(con)
    todo = r.select("gold.mart", FilterAll()).fingerprint
    ultimo = r.select("gold.mart", FilterLatest(type="latest", field="mes")).fingerprint
    assert todo != ultimo


def test_modelo_vacio(con):
    r = GoldReader(con)
    sel = r.select("gold.vacia", FilterLatest(type="latest", field="mes"))
    assert sel.rows == 0
    assert sel.period is None
    assert leer(r, sel) == []


def test_modelo_inexistente_nombra_el_modelo(con):
    with pytest.raises(SourceError, match="no existe el modelo gold.nada"):
        GoldReader(con).select("gold.nada", FilterAll())


def test_columna_inexistente_nombra_la_columna(con):
    with pytest.raises(SourceError, match="'periodo_x'"):
        GoldReader(con).select("gold.mart", FilterAll(), {"p": "periodo_x"})
    with pytest.raises(SourceError, match="'fecha'"):
        GoldReader(con).select("gold.mart", FilterLatest(type="latest", field="fecha"))


def test_identificadores_con_comillas(con):
    con.execute('create table lake.gold."raro" as select 1 as "col ""x"""')
    r = GoldReader(con)
    sel = r.select("gold.raro", FilterAll(), {"y": 'col "x"'})
    assert leer(r, sel) == [{"y": 1}]


def test_batches_respeta_el_tamanio(con):
    con.execute("create table lake.gold.diez as select range as n from range(10)")
    r = GoldReader(con)
    sel = r.select("gold.diez", FilterAll())
    assert [b.num_rows for b in r.batches(sel, 4)] == [4, 4, 2]
