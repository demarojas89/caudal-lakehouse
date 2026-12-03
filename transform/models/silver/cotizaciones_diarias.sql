{#
  Tipo de cambio mayorista Com. A 3500, una fila por fecha. Bronze recibe duplicados por el
  lookback de la ingesta; gana el `_ingested_at` más reciente.
#}
{{ config(materialized='incremental', incremental_strategy='merge', unique_key='fecha') }}

with nuevos as (
    select *
    from {{ source('bronze', 'bcra__tipo_cambio_a3500') }}
    {% if is_incremental() %}
    where _ingested_at > (select max(_ingested_at) from {{ this }})
    {% endif %}
)

select
    cast(fecha as date) as fecha,
    try_cast(valor as double) as tipo_cambio_a3500,
    _ingested_at
from nuevos
qualify row_number() over (partition by cast(fecha as date) order by _ingested_at desc) = 1
