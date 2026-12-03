{# Producción mensual por cuenca, separando no convencional y Vaca Muerta (atributos de dim_pozo). #}
select
    f.mes,
    p.cuenca,
    p.es_no_convencional,
    p.es_vaca_muerta,
    sum(f.petroleo_m3) as petroleo_m3,
    sum(f.petroleo_bbl) as petroleo_bbl,
    sum(f.gas_mil_m3) as gas_mil_m3,
    sum(f.gas_mmbtu) as gas_mmbtu,
    sum(f.agua_m3) as agua_m3,
    cast(count(distinct f.idpozo) filter (
        where coalesce(f.petroleo_m3, 0) > 0 or coalesce(f.gas_mil_m3, 0) > 0
    ) as bigint) as pozos_activos
from {{ ref('fct_produccion_mensual') }} f
join {{ ref('dim_pozo') }} p using (idpozo)
group by all
