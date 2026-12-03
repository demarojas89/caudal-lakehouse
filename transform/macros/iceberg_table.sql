{#
  Materialización `iceberg_table`: reemplazo de `table` para catálogos Iceberg adjuntos.

  La materialización `table` de dbt-duckdb crea una relación intermedia y la renombra
  dentro de una misma transacción. El catálogo Iceberg REST no puede commitear eso
  ("mixes table updates with rename/drop requests") y DuckDB-Iceberg no soporta
  CREATE OR REPLACE. En su lugar:

  1. El resultado se construye en una tabla temporal local de DuckDB.
  2. Si la tabla Iceberg no existe: CREATE TABLE AS.
  3. Si existe con las mismas columnas: DELETE + INSERT en una sola transacción
     (un snapshot nuevo, atómico; el historial queda para time travel).
  4. Si las columnas cambiaron: DROP y CREATE en commits separados (no atómico).

  Con `contract.enforced`, antes de construir nada se verifica que el SQL devuelva las
  columnas y los tipos declarados en el YAML.
#}
{% materialization iceberg_table, adapter='duckdb' %}

  {%- set target_relation = this.incorporate(type='table') -%}
  {%- set existing_relation = load_cached_relation(this) -%}
  {%- set tmp_identifier = this.identifier ~ '__dbt_build' -%}
  {%- set tmp_relation = api.Relation.create(identifier=tmp_identifier, type='table') -%}

  {{ run_hooks(pre_hooks, inside_transaction=False) }}
  {{ run_hooks(pre_hooks, inside_transaction=True) }}

  {#- Contrato: mismas columnas y tipos que declara el YAML (antes de tocar la tabla). -#}
  {% if config.get('contract').enforced %}
    {{ get_assert_columns_equivalent(sql) }}
  {% endif %}

  {% call statement('build_tmp') -%}
    create or replace temp table {{ tmp_identifier }} as (
      {{ sql }}
    )
  {%- endcall %}

  {%- set strategy = 'create' -%}
  {% if existing_relation is not none %}
    {%- set new_cols = adapter.get_columns_in_relation(tmp_relation) | map(attribute='name') | map('lower') | list -%}
    {%- set old_cols = adapter.get_columns_in_relation(existing_relation) | map(attribute='name') | map('lower') | list -%}
    {%- set strategy = 'replace_rows' if new_cols == old_cols else 'recreate' -%}
  {% endif %}

  {% if strategy == 'replace_rows' %}
    {% call statement('main') -%}
      delete from {{ target_relation }};
      insert into {{ target_relation }} select * from {{ tmp_identifier }}
    {%- endcall %}
  {% else %}
    {% if strategy == 'recreate' %}
      {{ log("iceberg_table: cambiaron las columnas de " ~ target_relation ~ "; se recrea la tabla (no atómico)", info=True) }}
      {% call statement('drop_existing') -%}
        drop table {{ existing_relation }}
      {%- endcall %}
      {% do adapter.commit() %}
    {% endif %}
    {% call statement('main') -%}
      create table {{ target_relation }} as select * from {{ tmp_identifier }}
    {%- endcall %}
  {% endif %}

  {{ run_hooks(post_hooks, inside_transaction=True) }}
  {% do adapter.commit() %}

  {% call statement('drop_tmp') -%}
    drop table if exists {{ tmp_identifier }}
  {%- endcall %}
  {{ run_hooks(post_hooks, inside_transaction=False) }}

  {{ return({'relations': [target_relation]}) }}

{% endmaterialization %}
