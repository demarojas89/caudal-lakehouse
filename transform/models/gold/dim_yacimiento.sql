{# Un área/yacimiento por fila, con los últimos datos informados. #}
select
    idareayacimiento,
    areayacimiento,
    cuenca,
    provincia
from {{ ref('produccion_pozo_mensual') }}
where idareayacimiento is not null
qualify row_number() over (partition by idareayacimiento order by anio desc, mes desc) = 1
