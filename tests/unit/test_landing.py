from datetime import date

from ducto.io.landing import landing_key


def test_landing_key():
    assert (
        landing_key("energia_x", date(2026, 12, 2), "b1", "produccion-2021.csv")
        == "energia_x/2026-12-02/b1/produccion-2021.csv"
    )
