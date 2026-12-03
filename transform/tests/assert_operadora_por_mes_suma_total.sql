{# La producción del hecho repartida por operadora suma lo mismo que silver en cada mes. #}
with por_operadora as (
    select mes, sum(coalesce(petroleo_m3, 0)) as pet, sum(coalesce(gas_mil_m3, 0)) as gas
    from {{ ref('fct_produccion_mensual') }}
    group by mes
),

total as (
    select
        make_date(anio, mes, 1) as mes,
        sum(coalesce(prod_pet, 0)) as pet,
        sum(coalesce(prod_gas, 0)) as gas
    from {{ ref('produccion_pozo_mensual') }}
    group by 1
)

select *
from total t
full join por_operadora o using (mes)
where abs(coalesce(t.pet, 0) - coalesce(o.pet, 0)) > 0.001
   or abs(coalesce(t.gas, 0) - coalesce(o.gas, 0)) > 0.001
