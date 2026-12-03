---
title: Recurso renovable
---

Radiación solar y viento diarios (reanálisis de [Open-Meteo](https://open-meteo.com)) en cuatro sitios con parques eólicos y solares. Es el **recurso**, no la energía generada: no hay datos de capacidad instalada ni curvas de potencia. Esta fuente se sumó al pipeline solo con dos archivos YAML (ver la guía *Agregar una fuente en 5 minutos* del repo).

```sql sitios
select distinct sitio, provincia, tecnologia from caudal.renovables_mensual order by tecnologia, sitio
```

<DataTable data={sitios}>
    <Column id=sitio title="Sitio" />
    <Column id=provincia title="Provincia" />
    <Column id=tecnologia title="Tecnología" />
</DataTable>

```sql mensual
select mes, sitio, radiacion_media_mj_m2, viento_100m_medio_kmh, temperatura_media_c, dias_con_dato
from caudal.renovables_mensual
order by mes, sitio
```

## Radiación solar (MJ/m² por día, promedio del mes)

<LineChart data={mensual} x=mes y=radiacion_media_mj_m2 series=sitio yFmt="#,##0.0" />

## Viento a 100 m (km/h, promedio del mes)

La altura de 100 m es la típica del buje de un aerogenerador.

<LineChart data={mensual} x=mes y=viento_100m_medio_kmh series=sitio yFmt="#,##0.0" />

## Estacionalidad

```sql estacional
select month(mes) as mes_del_anio, sitio,
    avg(radiacion_media_mj_m2) as radiacion,
    avg(viento_100m_medio_kmh) as viento
from caudal.renovables_mensual
where dias_con_dato >= 28
group by all
order by mes_del_anio, sitio
```

Promedio de cada mes del año (solo meses con al menos 28 días con dato).

<LineChart data={estacional} x=mes_del_anio y=radiacion series=sitio title="Radiación (MJ/m² por día)" xFmt="0" />
<LineChart data={estacional} x=mes_del_anio y=viento series=sitio title="Viento a 100 m (km/h)" xFmt="0" />
