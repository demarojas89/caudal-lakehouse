{# Un mes por fila, del primer al último mes con producción informada. #}
with rango as (
    select min(make_date(anio, mes, 1)) as desde, max(make_date(anio, mes, 1)) as hasta
    from {{ ref('produccion_pozo_mensual') }}
)

select
    cast(m.mes as date) as mes,
    cast(year(m.mes) as integer) as anio,
    cast(month(m.mes) as integer) as mes_num,
    cast(quarter(m.mes) as integer) as trimestre
from rango, generate_series(rango.desde, rango.hasta, interval 1 month) as m(mes)
