{# Una operadora por fila, con el último nombre informado. #}
select
    idempresa,
    empresa
from {{ ref('produccion_pozo_mensual') }}
where idempresa is not null
qualify row_number() over (partition by idempresa order by anio desc, mes desc) = 1
