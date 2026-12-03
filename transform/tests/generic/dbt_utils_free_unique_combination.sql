{#- Unicidad de una combinación de columnas (sin depender del paquete dbt_utils). -#}
{% test dbt_utils_free_unique_combination(model, columns) %}
    select {{ columns | join(', ') }}, count(*) as n
    from {{ model }}
    group by {{ columns | join(', ') }}
    having count(*) > 1
{% endtest %}
