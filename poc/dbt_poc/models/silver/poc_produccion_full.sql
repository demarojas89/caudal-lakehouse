{{ config(materialized='iceberg_table') }}

select
    cast(idpozo as bigint) as idpozo,
    cast(anio as integer) as anio,
    cast(mes as integer) as mes,
    cast(empresa as varchar) as empresa,
    cast(yacimiento as varchar) as yacimiento,
    cast(cuenca as varchar) as cuenca,
    cast(prod_pet as double) as prod_pet,
    cast(prod_gas as double) as prod_gas,
    cast(prod_agua as double) as prod_agua
from {{ source('bronze', 'poc_produccion') }}
