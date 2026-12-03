{#
  Clima diario por sitio (Open-Meteo). Bronze guarda un registro por sitio y carga, con las
  series diarias como arreglos JSON en `daily`. Cada carga trae la ventana completa: por sitio
  gana la carga más reciente, y el merge por (sitio, fecha) conserva los días de cargas
  anteriores. El sitio sale de la coordenada pedida más cercana (tolerancia 0,25°); un registro
  sin sitio rompe el test not_null.
#}
{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key=['sitio', 'fecha'],
) }}

with cargas as (
    select
        try_cast(latitude as double) as lat,
        try_cast(longitude as double) as lon,
        daily,
        _ingested_at
    from {{ source('bronze', 'open_meteo__clima_diario') }}
    {% if is_incremental() %}
    where _ingested_at > (select max(_ingested_at) from {{ this }})
    {% endif %}
),

ultima as (
    select c.*, s.sitio
    from cargas c
    left join {{ ref('sitios_renovables') }} s
        on abs(s.latitud - c.lat) < 0.25 and abs(s.longitud - c.lon) < 0.25
    qualify row_number() over (
        partition by coalesce(s.sitio, c.lat::varchar || ',' || c.lon::varchar)
        order by c._ingested_at desc
    ) = 1
),

series as (
    select
        sitio,
        _ingested_at,
        json_transform(daily, '{
            "time": ["DATE"],
            "shortwave_radiation_sum": ["DOUBLE"],
            "wind_speed_100m_mean": ["DOUBLE"],
            "wind_speed_100m_max": ["DOUBLE"],
            "temperature_2m_mean": ["DOUBLE"]
        }') as d
    from ultima
)

select
    sitio,
    unnest(d.time) as fecha,
    unnest(d.shortwave_radiation_sum) as radiacion_mj_m2,
    unnest(d.wind_speed_100m_mean) as viento_100m_medio_kmh,
    unnest(d.wind_speed_100m_max) as viento_100m_max_kmh,
    unnest(d.temperature_2m_mean) as temperatura_media_c,
    _ingested_at
from series
