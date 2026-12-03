{#
  Producción mensual por pozo, en unidades de origen y convertidas:
  - petróleo: 1 m³ = 6,2898 bbl;
  - gas: 1.000 m³ = var('mmbtu_por_mil_m3') MMBtu (36,6214 por defecto, poder calorífico
    de referencia de 9.300 kcal/m³).
  `idempresa` es la operadora de ese mes (un pozo puede cambiar de manos).
#}
select
    idpozo,
    make_date(anio, mes, 1) as mes,
    idempresa,
    idareayacimiento,
    prod_pet as petroleo_m3,
    prod_pet * 6.2898 as petroleo_bbl,
    prod_gas as gas_mil_m3,
    prod_gas * {{ var('mmbtu_por_mil_m3', 36.6214) }} as gas_mmbtu,
    prod_agua as agua_m3
from {{ ref('produccion_pozo_mensual') }}
