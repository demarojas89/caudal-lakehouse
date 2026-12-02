{#
  Silver incremental: última versión por clave natural (pozo, año, mes).
  Cada corrida procesa solo lo ingerido en bronze después de la última corrida y,
  ante duplicados de clave, gana el `_ingested_at` más reciente. Una rectificación
  (mismo pozo/año/mes en un lote posterior) reemplaza la fila existente.
#}
{{ config(
    materialized='incremental',
    incremental_strategy=var('silver_incremental_strategy', 'merge'),
    unique_key=['idpozo', 'anio', 'mes'],
) }}

with nuevos as (
    select *
    from {{ source('bronze', 'poc_produccion') }}
    {% if is_incremental() %}
    where _ingested_at > (select max(_ingested_at) from {{ this }})
    {% endif %}
),

ultima_version as (
    select *
    from nuevos
    qualify row_number() over (
        partition by idpozo, anio, mes
        order by _ingested_at desc
    ) = 1
)

select
    cast(idpozo as bigint) as idpozo,
    cast(anio as integer) as anio,
    cast(mes as integer) as mes,
    cast(empresa as varchar) as empresa,
    cast(yacimiento as varchar) as yacimiento,
    cast(cuenca as varchar) as cuenca,
    cast(prod_pet as double) as prod_pet,
    cast(prod_gas as double) as prod_gas,
    cast(prod_agua as double) as prod_agua,
    cast(_batch_id as varchar) as _batch_id,
    _ingested_at
from ultima_version
