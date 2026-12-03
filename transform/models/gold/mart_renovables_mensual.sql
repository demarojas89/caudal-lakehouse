{# Recurso renovable mensual por sitio (Open-Meteo). Solo meses con algún día con dato. #}
select
    cast(date_trunc('month', c.fecha) as date) as mes,
    c.sitio,
    s.provincia,
    s.tecnologia,
    avg(c.radiacion_mj_m2) as radiacion_media_mj_m2,
    sum(c.radiacion_mj_m2) as radiacion_total_mj_m2,
    avg(c.viento_100m_medio_kmh) as viento_100m_medio_kmh,
    max(c.viento_100m_max_kmh) as viento_100m_max_kmh,
    avg(c.temperatura_media_c) as temperatura_media_c,
    cast(count(*) filter (
        where c.radiacion_mj_m2 is not null or c.viento_100m_medio_kmh is not null
    ) as bigint) as dias_con_dato
from {{ ref('clima_renovables_diario') }} c
join {{ ref('sitios_renovables') }} s using (sitio)
group by all
having count(*) filter (
    where c.radiacion_mj_m2 is not null or c.viento_100m_medio_kmh is not null
) > 0
