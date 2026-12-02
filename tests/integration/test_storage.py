import pytest

pytestmark = pytest.mark.integration

B = "landing-drop"


def test_list_glob_y_etag(store, drop_prefix):
    store.put(B, f"{drop_prefix}produccion-2021.csv", b"a\n1\n")
    store.put(B, f"{drop_prefix}otro.txt", b"x")
    [o] = store.list(B, f"{drop_prefix}produccion-*.csv")
    assert o.key == f"{drop_prefix}produccion-2021.csv"
    assert o.etag and '"' not in o.etag
    assert o.size == 4


def test_list_ordena_por_clave(store, drop_prefix):
    for anio in (2022, 2020, 2021):
        store.put(B, f"{drop_prefix}produccion-{anio}.csv", b"a\n")
    keys = [o.key for o in store.list(B, f"{drop_prefix}produccion-*.csv")]
    assert keys == sorted(keys) and len(keys) == 3


def test_list_sin_coincidencias(store, drop_prefix):
    assert store.list(B, f"{drop_prefix}nada-*.csv") == []


def test_copy_conserva_los_bytes(store, drop_prefix):
    data = "idpozo,empresa\n1,Compañía Añelo\n".encode()
    store.put(B, f"{drop_prefix}a.csv", data)
    store.copy(B, f"{drop_prefix}a.csv", B, f"{drop_prefix}copia/a.csv")
    assert store.read(B, f"{drop_prefix}copia/a.csv") == data
    with store.open(B, f"{drop_prefix}copia/a.csv") as f:
        assert f.read() == data


def test_etag_cambia_si_cambia_el_contenido(store, drop_prefix):
    key = f"{drop_prefix}a.csv"
    store.put(B, key, b"v1")
    [v1] = store.list(B, key)
    store.put(B, key, b"v2")
    [v2] = store.list(B, key)
    assert v1.etag != v2.etag
