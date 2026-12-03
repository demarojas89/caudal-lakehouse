---
title: Producción
---

```sql cuencas
select 'Todas' as cuenca, 0 as orden
union all
select distinct cuenca, 1 as orden from caudal.produccion_cuenca where cuenca is not null
order by orden, cuenca
```

<Dropdown name=cuenca data={cuencas} value=cuenca title="Cuenca" defaultValue="Todas" />

```sql por_tipo
select mes, tipo,
    sum(petroleo_m3) as petroleo_m3,
    sum(gas_mil_m3) as gas_mil_m3,
    sum(pozos_activos) as pozos_activos
from caudal.produccion_cuenca
where '${inputs.cuenca.value}' = 'Todas' or cuenca = '${inputs.cuenca.value}'
group by all
order by mes, tipo
```

## Petróleo (m³ por mes)

Convencional, no convencional y Vaca Muerta (no convencional en la formación Vaca Muerta).

<AreaChart data={por_tipo} x=mes y=petroleo_m3 series=tipo yFmt="#,##0" />

## Gas (miles de m³ por mes)

<AreaChart data={por_tipo} x=mes y=gas_mil_m3 series=tipo yFmt="#,##0" />

## Pozos activos

<LineChart data={por_tipo} x=mes y=pozos_activos series=tipo yFmt="#,##0" />

## Por cuenca

```sql por_cuenca
select mes, cuenca, sum(petroleo_m3) as petroleo_m3, sum(gas_mil_m3) as gas_mil_m3
from caudal.produccion_cuenca
where cuenca is not null
group by all
order by mes, cuenca
```

<BarChart data={por_cuenca} x=mes y=petroleo_m3 series=cuenca yFmt="#,##0" title="Petróleo por cuenca (m³)" />

## Operadoras

```sql anio_operadoras
select (select max(anio) from (select year(mes) as anio from caudal.produccion_operadora group by 1 having count(distinct mes) = 12 and max(mes) < (select max(mes) from caudal.produccion_operadora))) as anio
```

Las diez operadoras con más petróleo en {anio_operadoras[0].anio}, el último año completo (12 meses, sin contar el año del último mes publicado, que puede estar incompleto).

```sql top_operadoras
select empresa,
    sum(petroleo_m3) as petroleo_m3,
    sum(gas_mil_m3) as gas_mil_m3,
    sum(petroleo_m3) / sum(sum(petroleo_m3)) over () as participacion
from caudal.produccion_operadora
where year(mes) = (select max(anio) from (select year(mes) as anio from caudal.produccion_operadora group by 1 having count(distinct mes) = 12 and max(mes) < (select max(mes) from caudal.produccion_operadora)))
group by empresa
order by petroleo_m3 desc
limit 10
```

<DataTable data={top_operadoras}>
    <Column id=empresa title="Operadora" />
    <Column id=petroleo_m3 title="Petróleo (m³)" fmt="#,##0" />
    <Column id=gas_mil_m3 title="Gas (miles de m³)" fmt="#,##0" />
    <Column id=participacion title="Participación en petróleo" fmt=pct1 />
</DataTable>
