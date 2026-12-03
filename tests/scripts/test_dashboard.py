"""Coherencia del proyecto Evidence con el snapshot, sin Node."""

import json
import re
from pathlib import Path

from scripts.dashboard.snapshot import CONSULTAS, DESTINO

DASHBOARD = Path(__file__).resolve().parents[2] / "dashboard"
FUENTE = DASHBOARD / "sources" / "caudal"


def test_fuente_y_snapshot_coinciden():
    sqls = {p.stem: p.read_text(encoding="utf-8") for p in FUENTE.glob("*.sql")}
    assert set(sqls) == set(CONSULTAS)
    for nombre, sql in sqls.items():
        assert f"read_parquet('sources/caudal/data/{nombre}.parquet')" in sql, nombre
    assert DESTINO.as_posix() == "dashboard/sources/caudal/data"


def test_paginas_usan_tablas_existentes():
    paginas = list((DASHBOARD / "pages").rglob("*.md"))
    assert paginas
    usadas = {
        m for p in paginas for m in re.findall(r"\bcaudal\.(\w+)", p.read_text(encoding="utf-8"))
    }
    assert usadas
    assert usadas <= set(CONSULTAS), usadas - set(CONSULTAS)


def test_dependencias_fijadas():
    paquete = json.loads((DASHBOARD / "package.json").read_text(encoding="utf-8"))
    deps = {**paquete["dependencies"], **paquete.get("overrides", {})}
    assert paquete["dependencies"]
    assert all(re.fullmatch(r"\d+\.\d+\.\d+", v) for v in deps.values()), deps
    assert (DASHBOARD / "package-lock.json").exists()


def test_snapshot_commiteado():
    assert {p.stem for p in (FUENTE / "data").glob("*.parquet")} == set(CONSULTAS)
