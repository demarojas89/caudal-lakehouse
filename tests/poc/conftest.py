import pytest
from pyiceberg.exceptions import NoSuchTableError

from poc.settings import Settings, load_catalog

POC_TABLES = ("bronze.poc_produccion", "silver.poc_produccion", "silver.poc_produccion_full")


@pytest.fixture
def catalog():
    cat = load_catalog(Settings.from_env())
    for table in POC_TABLES:
        try:
            cat.purge_table(table)
        except NoSuchTableError:
            pass
    return cat
