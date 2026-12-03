---
title: Salud del pipeline
---

Corridas registradas por `ducto` en `ducto_meta.runs` (ingesta de sources y publicación de sinks) al momento del snapshot (las **últimas 500**: los números de esta página cubren esa ventana). `skipped` significa que no había nada nuevo: un source sin archivos o datos nuevos, o un sink cuyo contenido no cambió desde la última publicación.

```sql resumen
select
    count(*) as corridas,
    count(*) filter (where status = 'failed') as fallidas,
    count(*) filter (where status = 'skipped') as salteadas,
    coalesce(sum(rows), 0) as filas
from caudal.corridas
where run_id is not null
```

<BigValue data={resumen} value=corridas title="Corridas" />
<BigValue data={resumen} value=fallidas title="Fallidas" />
<BigValue data={resumen} value=salteadas title="Sin cambios" />
<BigValue data={resumen} value=filas title="Filas" fmt="#,##0" />

## Por source y sink

```sql por_nombre
select kind as tipo, name as nombre,
    count(*) as corridas,
    count(*) filter (where status = 'success') as exitosas,
    count(*) filter (where status = 'failed') as fallidas,
    count(*) filter (where status = 'skipped') as sin_cambios,
    sum(rows) as filas,
    max(started_at) as ultima
from caudal.corridas
where run_id is not null
group by all
order by tipo, nombre
```

<DataTable data={por_nombre}>
    <Column id=tipo title="Tipo" />
    <Column id=nombre title="Nombre" />
    <Column id=corridas title="Corridas" />
    <Column id=exitosas title="Exitosas" />
    <Column id=fallidas title="Fallidas" />
    <Column id=sin_cambios title="Sin cambios" />
    <Column id=filas title="Filas" fmt="#,##0" />
    <Column id=ultima title="Última (UTC)" />
</DataTable>

## Últimas corridas

```sql ultimas
select started_at as inicio, kind as tipo, name as nombre, status as estado, rows as filas,
    datediff('second', started_at, finished_at) as segundos, error
from caudal.corridas
where run_id is not null
order by started_at desc
limit 50
```

<DataTable data={ultimas} rows=15 search=true>
    <Column id=inicio title="Inicio (UTC)" />
    <Column id=tipo title="Tipo" />
    <Column id=nombre title="Nombre" />
    <Column id=estado title="Estado" />
    <Column id=filas title="Filas" fmt="#,##0" />
    <Column id=segundos title="Segundos" />
    <Column id=error title="Error" wrap=true />
</DataTable>

## Dead letter

Lotes de un sink `rest_api` que no se pudieron entregar (agotaron los reintentos o el destino los rechazó). El contenido de los lotes no se publica.

```sql dead_letter
select sink, lotes, filas, ultimo from caudal.dead_letter where sink is not null order by sink
```

```sql en_dead_letter
select coalesce(sum(lotes), 0) as lotes from caudal.dead_letter
```

{#if en_dead_letter[0].lotes == 0}

Sin lotes en dead letter.

{:else}

<DataTable data={dead_letter}>
    <Column id=sink title="Sink" />
    <Column id=lotes title="Lotes" />
    <Column id=filas title="Filas" fmt="#,##0" />
    <Column id=ultimo title="Último (UTC)" />
</DataTable>

{/if}
