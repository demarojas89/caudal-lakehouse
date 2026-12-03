{#
  Atributos de cada pozo según el último mes informado (un pozo puede cambiar de operadora:
  la operadora de cada mes está en produccion_pozo_mensual). Lee bronze porque silver de
  producción no guarda todos los atributos.
#}
{{ config(materialized='iceberg_table') }}

with base as (
    select
        *,
        make_date(cast(anio as integer), cast(mes as integer), 1) as mes_fecha
    from {{ source('bronze', 'energia__produccion_pozos') }}
),

rango as (
    select idpozo, min(mes_fecha) as primer_mes, max(mes_fecha) as ultimo_mes
    from base
    group by idpozo
),

ultimo as (
    select *
    from base
    qualify row_number() over (
        partition by idpozo order by mes_fecha desc, _ingested_at desc
    ) = 1
)

select
    cast(u.idpozo as bigint) as idpozo,
    cast(u.sigla as varchar) as sigla,
    cast(u.idempresa as varchar) as idempresa,
    cast(u.empresa as varchar) as empresa,
    cast(u.idareayacimiento as varchar) as idareayacimiento,
    cast(u.areayacimiento as varchar) as areayacimiento,
    cast(u.cuenca as varchar) as cuenca,
    cast(u.provincia as varchar) as provincia,
    cast(u.tipo_de_recurso as varchar) as tipo_de_recurso,
    cast(u.sub_tipo_recurso as varchar) as sub_tipo_recurso,
    cast(u.formacion as varchar) as formacion,
    cast(u.tipopozo as varchar) as tipopozo,
    try_cast(u.profundidad as double) as profundidad,
    cast(u.proyecto as varchar) as proyecto,
    cast(u.clasificacion as varchar) as clasificacion,
    r.primer_mes,
    r.ultimo_mes
from ultimo u
join rango r using (idpozo)
