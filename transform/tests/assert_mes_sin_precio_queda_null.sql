{# Sin precio o sin tipo de cambio, la valorización queda NULL: nunca se completa con 0. #}
select *
from {{ ref('fct_valorizacion_mensual') }}
where (precio_brent_usd_bbl is null and valor_petroleo_usd is not null)
   or (precio_hh_usd_mmbtu is null and valor_gas_usd is not null)
   or ((precio_brent_usd_bbl is null or precio_hh_usd_mmbtu is null) and valor_total_usd is not null)
   or (tipo_cambio_a3500 is null and coalesce(valor_petroleo_ars, valor_gas_ars, valor_total_ars) is not null)
