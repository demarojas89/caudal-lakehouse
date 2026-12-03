{#
  Producción mensual por pozo: una fila por (idpozo, anio, mes), última versión publicada.
  Cada corrida procesa solo lo ingerido en bronze después de la última corrida y, ante
  duplicados de clave, gana el `_ingested_at` más reciente. Un año republicado (rectificación)
  reemplaza las filas existentes vía merge.
#}
{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key=['idpozo', 'anio', 'mes'],
    on_schema_change='append_new_columns',
) }}

with nuevos as (
    select *
    from {{ source('bronze', 'energia__produccion_pozos') }}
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
    cast(idempresa as varchar) as idempresa,
    cast(empresa as varchar) as empresa,
    cast(sigla as varchar) as sigla,
    cast(idareayacimiento as varchar) as idareayacimiento,
    cast(areayacimiento as varchar) as areayacimiento,
    cast(cuenca as varchar) as cuenca,
    cast(provincia as varchar) as provincia,
    cast(tipo_de_recurso as varchar) as tipo_de_recurso,
    cast(sub_tipo_recurso as varchar) as sub_tipo_recurso,
    cast(tipopozo as varchar) as tipopozo,
    cast(tipoextraccion as varchar) as tipoextraccion,
    cast(prod_pet as double) as prod_pet,
    cast(prod_gas as double) as prod_gas,
    cast(prod_agua as double) as prod_agua,
    cast(fecha_data as date) as fecha_data,
    cast(_file as varchar) as _file,
    cast(_batch_id as varchar) as _batch_id,
    _ingested_at
from ultima_version
