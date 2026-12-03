from datetime import date

import pyarrow as pa
import pytest

from ducto.io.gold import GoldReader, connect_lake
from ducto.spec import FilterLatest

pytestmark = pytest.mark.integration


def test_lee_tabla_iceberg(catalog, test_ns, profile):
    datos = pa.table(
        {
            "mes": [date(2023, 11, 1), date(2023, 12, 1), date(2023, 12, 1)],
            "empresa": ["A", "A", "B"],
            "valor": [1.0, 2.0, 3.0],
        }
    )
    catalog.create_table(f"{test_ns}.mart", schema=datos.schema).append(datos)
    con = connect_lake(profile)
    try:
        r = GoldReader(con)
        sel = r.select(f"{test_ns}.mart", FilterLatest(type="latest", field="mes"))
        assert sel.rows == 2
        assert sel.period == "2023-12-01"
        filas = [f for b in r.batches(sel, 10) for f in b.to_pylist()]
        assert sorted(f["empresa"] for f in filas) == ["A", "B"]
    finally:
        con.close()
