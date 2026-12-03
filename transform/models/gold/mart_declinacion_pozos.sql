{#
  Curva de declinación por pozo. mes_desde_inicio cuenta meses calendario desde el primer mes
  con petróleo o gas > 0 (NULL antes de ese mes o si el pozo nunca produjo). La producción
  relativa al pico divide por el máximo del pozo (NULL si el pico es 0 o no hay dato).
#}
with base as (
    select
        idpozo,
        mes,
        petroleo_m3,
        gas_mil_m3,
        min(mes) filter (
            where coalesce(petroleo_m3, 0) > 0 or coalesce(gas_mil_m3, 0) > 0
        ) over (partition by idpozo) as primer_mes_productivo,
        max(petroleo_m3) over (partition by idpozo) as pico_petroleo,
        max(gas_mil_m3) over (partition by idpozo) as pico_gas
    from {{ ref('fct_produccion_mensual') }}
)

select
    idpozo,
    mes,
    primer_mes_productivo,
    case when mes >= primer_mes_productivo
        then cast(datediff('month', primer_mes_productivo, mes) as integer)
    end as mes_desde_inicio,
    petroleo_m3,
    gas_mil_m3,
    petroleo_m3 / nullif(pico_petroleo, 0) as petroleo_relativo_pico,
    gas_mil_m3 / nullif(pico_gas, 0) as gas_relativo_pico
from base
