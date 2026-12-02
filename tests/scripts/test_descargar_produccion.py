import json
from pathlib import Path

from scripts.energia.descargar_produccion import (
    elegir_capturas,
    elegir_recurso,
    parece_csv_de_produccion,
)

FIX = Path(__file__).parent / "fixtures"
PKG = json.loads((FIX / "ckan_package.json").read_text(encoding="utf-8"))
CDX = json.loads((FIX / "cdx.json").read_text(encoding="utf-8"))


def test_elegir_recurso_excluye_ddjj():
    url = elegir_recurso(PKG, 2021)
    assert url.endswith("/r2/download/produccin-de-pozos-de-gas-y-petrleo-2021.csv")


def test_elegir_recurso_anio_ausente():
    assert elegir_recurso(PKG, 2030) is None


def test_elegir_capturas_de_la_mas_nueva_a_la_mas_vieja_solo_200():
    assert elegir_capturas(CDX, 2021) == [
        "https://web.archive.org/web/20220608205736id_/http://portal.example/dataset/d/resource/b/download/produccin-de-pozos-de-gas-y-petrleo-2021.csv",
        "https://web.archive.org/web/20210101000000id_/http://portal.example/dataset/d/resource/b/download/produccin-de-pozos-de-gas-y-petrleo-2021.csv",
    ]


def test_elegir_capturas_ignora_no_200():
    assert elegir_capturas(CDX, 2024) == []


def test_parece_csv_con_bom():
    assert parece_csv_de_produccion(b"\xef\xbb\xbfidempresa,anio,mes,idpozo,prod_pet")


def test_no_parece_csv():
    assert not parece_csv_de_produccion(b"<!DOCTYPE html><html>")
    assert not parece_csv_de_produccion(b"")
