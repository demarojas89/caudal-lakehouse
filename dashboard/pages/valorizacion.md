---
title: Valorización
---

<Alert status="info">
Valorización <b>indicativa</b>: producción × precio de referencia promedio del mes (Brent para el petróleo, Henry Hub para el gas), convertida a pesos con el tipo de cambio mayorista A 3500. No son precios realizados ni incluye regalías, retenciones ni costos.
</Alert>

<ButtonGroup name=moneda title="Moneda">
    <ButtonGroupItem valueLabel="USD" value="usd" default />
    <ButtonGroupItem valueLabel="ARS" value="ars" />
</ButtonGroup>

```sql por_tipo
select mes, tipo,
    sum(case when '${inputs.moneda}' = 'ars' then valor_total_ars else valor_total_usd end) / 1e6 as valor_millones
from caudal.valorizacion_cuenca
group by all
order by mes, tipo
```

```sql por_producto
select mes,
    sum(case when '${inputs.moneda}' = 'ars' then valor_petroleo_ars else valor_petroleo_usd end) / 1e6 as petroleo,
    sum(case when '${inputs.moneda}' = 'ars' then valor_gas_ars else valor_gas_usd end) / 1e6 as gas
from caudal.valorizacion_cuenca
group by mes
order by mes
```

```sql anual
select year(mes) as anio,
    sum(valor_total_usd) / 1e9 as usd_miles_de_millones,
    sum(valor_total_ars) / 1e9 as ars_miles_de_millones,
    count(distinct mes) as meses
from caudal.valorizacion_cuenca
group by anio
order by anio
```

## Valor mensual por tipo de recurso (millones de {inputs.moneda === "ars" ? "ARS" : "USD"})

<AreaChart data={por_tipo} x=mes y=valor_millones series=tipo yFmt="#,##0" />

## Petróleo y gas (millones de {inputs.moneda === "ars" ? "ARS" : "USD"})

<LineChart data={por_producto} x=mes y={['petroleo', 'gas']} yFmt="#,##0" />

## Total anual (miles de millones)

<DataTable data={anual}>
    <Column id=anio title="Año" fmt="0" />
    <Column id=usd_miles_de_millones title="USD" fmt="#,##0.00" />
    <Column id=ars_miles_de_millones title="ARS" fmt="#,##0" />
    <Column id=meses title="Meses con datos" />
</DataTable>

## Precios de referencia y tipo de cambio

```sql precios
select * from caudal.precios_mensuales order by mes
```

<LineChart data={precios} x=mes y=brent_usd_bbl title="Brent (USD/bbl)" yFmt="#,##0.0" />
<LineChart data={precios} x=mes y=hh_usd_mmbtu title="Henry Hub (USD/MMBtu)" yFmt="#,##0.00" />
<LineChart data={precios} x=mes y=tipo_cambio_a3500 title="Tipo de cambio A 3500 (ARS/USD)" yFmt="#,##0" />

## Operadoras

```sql top_operadoras
select empresa,
    sum(valor_total_usd) / 1e6 as usd_millones,
    sum(valor_total_ars) / 1e6 as ars_millones
from caudal.valorizacion_operadora
where year(mes) = (select max(anio) from (select year(mes) as anio from caudal.valorizacion_operadora group by 1 having count(distinct mes) = 12 and max(mes) < (select max(mes) from caudal.valorizacion_operadora)))
group by empresa
order by usd_millones desc
limit 10
```

Las diez operadoras con más valor producido en el último año completo.

<DataTable data={top_operadoras}>
    <Column id=empresa title="Operadora" />
    <Column id=usd_millones title="USD (millones)" fmt="#,##0" />
    <Column id=ars_millones title="ARS (millones)" fmt="#,##0" />
</DataTable>
