{#
  Producción mensual por operadora (la operadora de cada mes). Un pozo activo es uno con
  petróleo o gas > 0 en el mes. Sin valorización: la página de valorización del dashboard lee
  fct_valorizacion_mensual, así este mart no depende de la EIA.
#}
select
    f.mes,
    f.idempresa,
    e.empresa,
    sum(f.petroleo_m3) as petroleo_m3,
    sum(f.petroleo_bbl) as petroleo_bbl,
    sum(f.gas_mil_m3) as gas_mil_m3,
    sum(f.gas_mmbtu) as gas_mmbtu,
    sum(f.agua_m3) as agua_m3,
    cast(count(distinct f.idpozo) filter (
        where coalesce(f.petroleo_m3, 0) > 0 or coalesce(f.gas_mil_m3, 0) > 0
    ) as bigint) as pozos_activos
from {{ ref('fct_produccion_mensual') }} f
left join {{ ref('dim_empresa') }} e using (idempresa)
group by all
