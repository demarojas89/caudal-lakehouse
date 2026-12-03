{#
  Precios de referencia diarios de la EIA: Brent (RBRTE, US$/bbl) y Henry Hub (RNGWHHD,
  US$/MMBtu). Una fila por (fecha, serie); gana el `_ingested_at` más reciente.
#}
{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key=['fecha', 'serie'],
    tags=['eia'],
) }}

with crudo as (
    select period, series, value, units, _ingested_at
    from {{ source('bronze', 'eia__brent_spot') }}
    union all by name
    select period, series, value, units, _ingested_at
    from {{ source('bronze', 'eia__henry_hub_spot') }}
),

nuevos as (
    select * from crudo
    {% if is_incremental() %}
    where _ingested_at > (select max(_ingested_at) from {{ this }})
    {% endif %}
)

select
    cast(period as date) as fecha,
    cast(series as varchar) as serie,
    try_cast(value as double) as precio_usd,
    cast(units as varchar) as unidad,
    _ingested_at
from nuevos
qualify row_number() over (
    partition by cast(period as date), series order by _ingested_at desc
) = 1
