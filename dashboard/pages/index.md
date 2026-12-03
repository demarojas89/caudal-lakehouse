---
title: Producción de petróleo y gas de Argentina
---

```sql snapshot
select
    strftime(generado_en, '%d/%m/%Y %H:%M') as generado,
    strftime(ultimo_mes_produccion, '%m/%Y') as ultimo_mes,
    strftime(ultimo_mes_valorizacion, '%m/%Y') as ultimo_mes_valor
from caudal.snapshot
```

```sql totales
select
    sum(petroleo_m3) as petroleo_m3,
    sum(gas_mil_m3) as gas_mil_m3
from caudal.produccion_cuenca
where year(mes) = (select max(anio) from (select year(mes) as anio from caudal.produccion_cuenca group by 1 having count(distinct mes) = 12 and max(mes) < (select max(mes) from caudal.produccion_cuenca)))
```

Producción mensual por pozo de la Secretaría de Energía (Capítulo IV), valorizada en dólares y pesos con precios de referencia internacionales y el tipo de cambio mayorista oficial del BCRA (Comunicación A 3500). Los datos pasan por un lakehouse Iceberg armado con un motor de ingesta propio (`ducto`), dbt y Airflow; este sitio se construye desde un snapshot agregado de la capa gold.

<BigValue data={totales} value=petroleo_m3 title="Petróleo del último año completo (m³)" fmt="#,##0" />
<BigValue data={totales} value=gas_mil_m3 title="Gas del último año completo (miles de m³)" fmt="#,##0" />
<BigValue data={snapshot} value=ultimo_mes title="Último mes con datos" />

Snapshot generado el **{snapshot[0].generado}** (UTC). El último mes con datos ({snapshot[0].ultimo_mes}) puede estar **incompleto**: la Secretaría publica la producción con demora y las empresas rectifican meses anteriores.

## Páginas

- [Producción](/produccion): por cuenca y operadora, convencional vs. no convencional y Vaca Muerta.
- [Valorización](/valorizacion): producción × precios de referencia, en USD y ARS.
- [Declinación](/declinacion): curvas tipo de los pozos según el tipo de recurso.
- [Recurso renovable](/renovables): radiación solar y viento en sitios de parques eólicos y solares.
- [Salud del pipeline](/salud): últimas corridas de ingesta y egreso, y lotes en dead letter.

## Supuestos

- La **valorización es indicativa**: producción × precio de referencia promedio del mes (Brent para el petróleo, Henry Hub para el gas). No son precios realizados ni incluye regalías, retenciones ni costos.
- Conversión de petróleo: 1 m³ = 6,2898 barriles.
- Conversión de gas: 1.000 m³ = 36,6214 MMBtu (variable `mmbtu_por_mil_m3` del proyecto dbt). Es un supuesto: el poder calorífico real varía por yacimiento.
- Pesos: tipo de cambio mayorista A 3500, promedio mensual.
- Ventana: desde enero de 2018.
