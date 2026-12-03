from datetime import date

import pytest

from ducto.connectors.incremental import Window, advance_watermark, compute_window, render_params
from ducto.errors import SpecError
from ducto.spec import Incremental

INC = Incremental(field="fecha", initial=date(2018, 1, 1), lookback="7d")
HOY = date(2026, 12, 3)


def test_primera_corrida_usa_initial():
    assert compute_window(INC, {}, HOY) == Window(date(2018, 1, 1), HOY)


def test_aplica_lookback():
    w = compute_window(INC, {"watermark": "2026-11-30"}, HOY)
    assert w == Window(date(2026, 11, 23), HOY)


def test_watermark_con_hora_usa_la_fecha():
    w = compute_window(INC, {"watermark": "2026-11-30T15:00:00"}, HOY)
    assert w.start == date(2026, 11, 23)


def test_lookback_no_baja_de_initial():
    w = compute_window(INC, {"watermark": "2018-01-03"}, HOY)
    assert w.start == date(2018, 1, 1)


def test_backfill_from_to():
    w = compute_window(INC, {"watermark": "2026-11-30"}, HOY, date(2019, 1, 1), date(2019, 12, 31))
    assert w == Window(date(2019, 1, 1), date(2019, 12, 31))


def test_start_mayor_que_end_falla():
    with pytest.raises(SpecError, match="2020-01-01"):
        compute_window(INC, {}, HOY, date(2020, 1, 1), date(2019, 1, 1))


def test_render_params():
    w = Window(date(2026, 11, 23), date(2026, 12, 3))
    params = {
        "desde": "{{ incremental.start }}",
        "hasta": "{{incremental.end}}",
        "hoy": "{{ run.date }}",
        "fijo": "x",
    }
    assert render_params(params, w, HOY) == {
        "desde": "2026-11-23",
        "hasta": "2026-12-03",
        "hoy": "2026-12-03",
        "fijo": "x",
    }


def test_render_params_sin_ventana():
    assert render_params({"hoy": "{{ run.date }}"}, None, HOY) == {"hoy": "2026-12-03"}


def test_watermark_avanza():
    assert advance_watermark({"watermark": "2026-11-30"}, ["2026-12-01", "2026-11-29"]) == {
        "watermark": "2026-12-01"
    }


def test_watermark_no_retrocede():
    assert advance_watermark({"watermark": "2026-11-30"}, ["2019-01-01"]) == {
        "watermark": "2026-11-30"
    }


def test_watermark_ignora_nulos():
    assert advance_watermark({}, [None, "2024-01-02", None]) == {"watermark": "2024-01-02"}


def test_watermark_sin_valores_no_cambia():
    assert advance_watermark({}, []) == {}
    assert advance_watermark({"watermark": "x"}, [None]) == {"watermark": "x"}
