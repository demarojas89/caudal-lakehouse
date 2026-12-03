# ADR-003 — Catálogo Iceberg REST con Lakekeeper

- **Estado:** aceptado
- **Fecha:** 2026-12-02 (diseño y PoC)
- **Referencias:** [diseño, secciones 5.2 y 13](../superpowers/specs/2026-12-02-caudal-lakehouse-design.md), [ADR-001](0001-escritura-iceberg.md), [notas de la PoC](notas-poc-fase0-1.md)

## Contexto

Iceberg necesita un catálogo. En local, las opciones eran un catálogo SQL/SQLite de PyIceberg, Hive Metastore, Nessie o un catálogo REST. En AWS el destino es Glue o S3 Tables, ambos con API REST de Iceberg.

## Decisión

Lakekeeper 0.15.1 (catálogo REST) con su Postgres, en el compose local. PyIceberg, DuckDB (dbt y lectura de gold) y Airflow hablan con el mismo endpoint. El warehouse `lake` no usa remote signing ni credenciales temporales (STS): PyIceberg 0.12 tiene un bug con remote signing.

## Consecuencias

- La misma interfaz (REST) en local y en la nube: cambia el perfil, no el código.
- Los clientes resuelven `caudal-minio` como endpoint S3 único, desde WSL y desde los contenedores.
- Un servicio más en el compose (Lakekeeper + Postgres, ~250 MB).
