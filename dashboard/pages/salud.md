---
title: Salud del pipeline
---

Corridas de ingesta registradas por `ducto` en `ducto_meta.runs` al momento del snapshot (las **últimas 500**: los números de esta página cubren esa ventana).

```sql resumen
select
    count(*) as corridas,
    count(*) filter (where status = 'failed') as fallidas,
    coalesce(sum(rows), 0) as filas
from caudal.corridas
where run_id is not null
```

<BigValue data={resumen} value=corridas title="Corridas" />
<BigValue data={resumen} value=fallidas title="Fallidas" />
<BigValue data={resumen} value=filas title="Filas" fmt="#,##0" />

## Por source

```sql por_nombre
select name as nombre,
    count(*) as corridas,
    count(*) filter (where status = 'success') as exitosas,
    count(*) filter (where status = 'failed') as fallidas,
    sum(rows) as filas,
    max(started_at) as ultima
from caudal.corridas
where run_id is not null
group by all
order by nombre
```

<DataTable data={por_nombre}>
    <Column id=nombre title="Source" />
    <Column id=corridas title="Corridas" />
    <Column id=exitosas title="Exitosas" />
    <Column id=fallidas title="Fallidas" />
    <Column id=filas title="Filas" fmt="#,##0" />
    <Column id=ultima title="Última (UTC)" />
</DataTable>

## Últimas corridas

```sql ultimas
select started_at as inicio, name as nombre, status as estado, rows as filas,
    datediff('second', started_at, finished_at) as segundos, error
from caudal.corridas
where run_id is not null
order by started_at desc
limit 50
```

<DataTable data={ultimas} rows=15 search=true>
    <Column id=inicio title="Inicio (UTC)" />
    <Column id=nombre title="Source" />
    <Column id=estado title="Estado" />
    <Column id=filas title="Filas" fmt="#,##0" />
    <Column id=segundos title="Segundos" />
    <Column id=error title="Error" wrap=true />
</DataTable>
