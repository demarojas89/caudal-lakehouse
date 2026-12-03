{#
  mes_desde_inicio avanza con el calendario: entre dos filas seguidas de un pozo, la diferencia
  es la cantidad de meses calendario entre ellas (aunque haya meses sin informar en el medio).
#}
with filas as (
    select
        idpozo,
        mes,
        mes_desde_inicio,
        lag(mes) over (partition by idpozo order by mes) as mes_anterior,
        lag(mes_desde_inicio) over (partition by idpozo order by mes) as anterior
    from {{ ref('mart_declinacion_pozos') }}
)

select *
from filas
where anterior is not null
  and mes_desde_inicio - anterior != datediff('month', mes_anterior, mes)
