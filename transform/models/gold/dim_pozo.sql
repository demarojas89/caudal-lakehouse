{# Un pozo por fila: atributos del último mes informado más banderas de análisis. #}
select
    idpozo,
    sigla,
    idempresa,
    empresa,
    idareayacimiento,
    areayacimiento,
    cuenca,
    provincia,
    tipo_de_recurso,
    sub_tipo_recurso,
    formacion,
    tipopozo,
    profundidad,
    coalesce(upper(tipo_de_recurso) = 'NO CONVENCIONAL', false) as es_no_convencional,
    coalesce(lower(trim(formacion)) = 'vaca muerta', false) as es_vaca_muerta,
    primer_mes,
    ultimo_mes
from {{ ref('pozos') }}
