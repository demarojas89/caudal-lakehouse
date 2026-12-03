{#
  Valorización indicativa de la producción mensual por pozo (ver supuestos en gold.yml).
  Precios y tipo de cambio: promedio simple de los días con dato en el mes. Un mes sin precio
  o sin tipo de cambio queda NULL (left join), nunca 0.
  Total: NULL si falta el precio de Brent o de Henry Hub; si están los dos, suma los valores
  informados (un pozo sin gas informado vale su petróleo). NULL si no informó ninguno.
#}
{{ config(tags=['eia']) }}

with precios as (
    select
        date_trunc('month', fecha)::date as mes,
        avg(precio_usd) filter (where serie = 'RBRTE') as precio_brent_usd_bbl,
        avg(precio_usd) filter (where serie = 'RNGWHHD') as precio_hh_usd_mmbtu
    from {{ ref('precios_commodities_diarios') }}
    group by 1
),

cambio as (
    select date_trunc('month', fecha)::date as mes, avg(tipo_cambio_a3500) as tipo_cambio_a3500
    from {{ ref('cotizaciones_diarias') }}
    group by 1
),

valores as (
    select
        p.idpozo,
        p.mes,
        p.idempresa,
        pr.precio_brent_usd_bbl,
        pr.precio_hh_usd_mmbtu,
        c.tipo_cambio_a3500,
        p.petroleo_bbl * pr.precio_brent_usd_bbl as valor_petroleo_usd,
        p.gas_mmbtu * pr.precio_hh_usd_mmbtu as valor_gas_usd,
        case
            when pr.precio_brent_usd_bbl is not null
                and pr.precio_hh_usd_mmbtu is not null
                and (p.petroleo_bbl is not null or p.gas_mmbtu is not null)
            then coalesce(p.petroleo_bbl * pr.precio_brent_usd_bbl, 0)
                + coalesce(p.gas_mmbtu * pr.precio_hh_usd_mmbtu, 0)
        end as valor_total_usd
    from {{ ref('fct_produccion_mensual') }} p
    left join precios pr on pr.mes = p.mes
    left join cambio c on c.mes = p.mes
)

select
    idpozo,
    mes,
    idempresa,
    precio_brent_usd_bbl,
    precio_hh_usd_mmbtu,
    tipo_cambio_a3500,
    valor_petroleo_usd,
    valor_gas_usd,
    valor_total_usd,
    valor_petroleo_usd * tipo_cambio_a3500 as valor_petroleo_ars,
    valor_gas_usd * tipo_cambio_a3500 as valor_gas_ars,
    valor_total_usd * tipo_cambio_a3500 as valor_total_ars
from valores
