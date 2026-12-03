"""La materialización `iceberg_table` respeta los contratos de dbt (`contract.enforced`)."""

import shutil
from pathlib import Path

from dbt.cli.main import dbtRunner

MACROS = Path(__file__).resolve().parents[2] / "transform" / "macros"


def _proyecto(tmp_path: Path, data_type: str) -> Path:
    shutil.copytree(MACROS, tmp_path / "macros")
    (tmp_path / "models").mkdir()
    (tmp_path / "dbt_project.yml").write_text(
        "name: contrato\nversion: '1.0'\nconfig-version: 2\nprofile: contrato\n"
    )
    (tmp_path / "profiles.yml").write_text(
        "contrato:\n  target: t\n  outputs:\n    t:\n      type: duckdb\n"
        f"      path: {tmp_path / 'c.duckdb'}\n"
    )
    (tmp_path / "models" / "m.sql").write_text(
        "{{ config(materialized='iceberg_table', contract={'enforced': true}) }}\n"
        "select 1::integer as a"
    )
    (tmp_path / "models" / "m.yml").write_text(
        f"version: 2\nmodels:\n  - name: m\n    columns:\n      - name: a\n"
        f"        data_type: {data_type}\n"
    )
    return tmp_path


def _run(project: Path):
    return dbtRunner().invoke(
        ["run", "--project-dir", str(project), "--profiles-dir", str(project)]
    )


def test_iceberg_table_con_contrato_correcto_construye(tmp_path):
    assert _run(_proyecto(tmp_path, "integer")).success


def test_iceberg_table_con_tipo_distinto_al_contrato_falla(tmp_path):
    result = _run(_proyecto(tmp_path, "varchar"))
    assert not result.success
    [r] = result.result.results
    assert "contract" in r.message.lower()
