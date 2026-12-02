{#- Usa el schema configurado tal cual (bronze/silver/gold = namespaces Iceberg),
    sin el prefijo del target que dbt agrega por defecto (p. ej. main_silver). -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ (custom_schema_name or target.schema) | trim }}
{%- endmacro %}
