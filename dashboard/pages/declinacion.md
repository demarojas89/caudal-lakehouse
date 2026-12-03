---
title: Declinación de pozos
---

Curvas tipo: para cada pozo, la producción de cada mes se divide por su pico y se cuenta el tiempo en meses desde el primer mes con producción. La curva es la **mediana** entre los pozos de cada grupo.

<Alert status="warning">
Solo entran los pozos que aparecen por primera vez <b>después</b> del primer mes de datos (enero de 2018): los que ya figuran ese mes son pozos viejos, produzcan o no, y su "inicio" sería falso o una reactivación. El mes 0 suele ser un mes parcial. Los pozos que empezaron en 2023 tienen curvas cortas.
</Alert>

```sql cohortes
select 'Todas' as cohorte, 0 as orden
union all
select distinct cohorte::varchar, 1 as orden from caudal.declinacion_cohortes
order by orden, cohorte
```

<Dropdown name=cohorte data={cohortes} value=cohorte title="Año de inicio" defaultValue="Todas" />

```sql curvas
select tipo, mes_desde_inicio,
    sum(petroleo_relativo * pozos_petroleo) / nullif(sum(pozos_petroleo), 0) as petroleo_relativo,
    sum(gas_relativo * pozos_gas) / nullif(sum(pozos_gas), 0) as gas_relativo,
    sum(pozos) as pozos
from caudal.declinacion_cohortes
where '${inputs.cohorte.value}' = 'Todas' or cohorte::varchar = '${inputs.cohorte.value}'
group by all
order by tipo, mes_desde_inicio
```

Con "Todas", cada punto es el promedio de las medianas de cada cohorte, ponderado por la cantidad de pozos con dato (un pozo sin gas no pesa en la curva de gas).

## Petróleo relativo al pico

<LineChart data={curvas} x=mes_desde_inicio y=petroleo_relativo series=tipo yFmt=pct0 xAxisTitle="Meses desde el inicio" />

## Gas relativo al pico

<LineChart data={curvas} x=mes_desde_inicio y=gas_relativo series=tipo yFmt=pct0 xAxisTitle="Meses desde el inicio" />

## Pozos por punto

<LineChart data={curvas} x=mes_desde_inicio y=pozos series=tipo yFmt="#,##0" xAxisTitle="Meses desde el inicio" />

## Pozos por cohorte

```sql pozos_cohorte
select cohorte, tipo, max(pozos) as pozos
from caudal.declinacion_cohortes
where mes_desde_inicio = 0
group by all
order by cohorte, tipo
```

<BarChart data={pozos_cohorte} x=cohorte y=pozos series=tipo xFmt="0" yFmt="#,##0" />
