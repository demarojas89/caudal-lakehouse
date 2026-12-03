import json
from pathlib import Path

from scripts.energia.descargar_produccion import (
    elegir_capturas,
    elegir_recurso,
    parece_csv_de_produccion,
    tiene_filas,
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


class _Lento:
    """Stream que entrega 1 byte por lectura; cada lectura "tarda" 10 s en el reloj falso."""

    def __init__(self, reloj):
        self.reloj = reloj

    def read(self, n):
        self.reloj.t += 10
        return b"x"


class _Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_copiar_con_plazo_corta_una_descarga_que_no_termina():
    import io

    import pytest

    from scripts.energia.descargar_produccion import copiar_con_plazo

    reloj = _Reloj()
    with pytest.raises(TimeoutError, match="60"):
        copiar_con_plazo(_Lento(reloj), io.BytesIO(), plazo_s=60, reloj=reloj, ventana_s=10**9)


def test_copiar_con_plazo_copia_todo_si_alcanza():
    import io

    from scripts.energia.descargar_produccion import copiar_con_plazo

    destino = io.BytesIO()
    copiar_con_plazo(io.BytesIO(b"abc" * 1000), destino, plazo_s=60, reloj=_Reloj())
    assert destino.getvalue() == b"abc" * 1000


class _Goteo:
    """Entrega `n` bytes por lectura y cada lectura tarda `seg` segundos en el reloj falso."""

    def __init__(self, reloj, n, seg, total):
        self.reloj, self.n, self.seg, self.restante = reloj, n, seg, total

    def read(self, _):
        if self.restante <= 0:
            return b""
        self.reloj.t += self.seg
        self.restante -= self.n
        return b"x" * self.n


def test_copiar_con_plazo_corta_si_se_estanca():
    import io

    import pytest

    from scripts.energia.descargar_produccion import copiar_con_plazo

    reloj = _Reloj()
    # 10 KB cada 60 s: en una ventana de 300 s llegan 50 KB, menos que el mínimo de 1 MB.
    lento = _Goteo(reloj, 10_000, 60, 10**9)
    with pytest.raises(TimeoutError, match="estancada"):
        copiar_con_plazo(lento, io.BytesIO(), plazo_s=10**9, reloj=reloj)


def test_copiar_con_plazo_tolera_descargas_lentas_pero_constantes():
    import io

    from scripts.energia.descargar_produccion import copiar_con_plazo

    reloj = _Reloj()
    # 80 KB/s sostenidos durante 1 h: lento pero avanza.
    constante = _Goteo(reloj, 80_000, 1, 80_000 * 3600)
    destino = io.BytesIO()
    copiar_con_plazo(constante, destino, plazo_s=2 * 3600, reloj=reloj)
    assert len(destino.getvalue()) == 80_000 * 3600


def test_tiene_filas_rechaza_un_csv_con_solo_encabezado():
    # Captura de un año recién empezado: el portal publicaba el archivo vacío.
    assert not tiene_filas(b"\xef\xbb\xbfidempresa,anio,mes,idpozo\r\n")
    assert not tiene_filas(b"idempresa,anio,mes,idpozo")
    assert tiene_filas(b"idempresa,anio,mes,idpozo\nYPF,2024,1,145604\n")
