{#
  Sitios de la fuente de clima para renovables (Open-Meteo): coordenadas aproximadas de parques
  existentes. Tienen que coincidir con los parámetros de
  pipelines/sources/open_meteo_clima_diario.yaml (silver asigna cada registro al sitio más
  cercano, porque Open-Meteo devuelve las coordenadas ajustadas a su grilla).
#}
{{ config(materialized='iceberg_table') }}

select
    sitio,
    provincia,
    tecnologia,
    cast(latitud as double) as latitud,
    cast(longitud as double) as longitud
from (values
    ('Rawson', 'Chubut', 'eólica', -43.30, -65.10),
    ('Bahía Blanca', 'Buenos Aires', 'eólica', -38.72, -62.27),
    ('Cauchari', 'Jujuy', 'solar', -23.10, -66.65),
    ('Ullum', 'San Juan', 'solar', -31.43, -68.67)
) as t(sitio, provincia, tecnologia, latitud, longitud)
