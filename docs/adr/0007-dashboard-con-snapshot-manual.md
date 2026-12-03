# ADR-007 — Dashboard Evidence en GitHub Pages desde un snapshot versionado

- **Estado:** aceptado
- **Fecha:** 2026-12-02 (diseño), implementado en la Fase 7
- **Referencias:** [diseño, secciones 4.3 y 7.4](../superpowers/specs/2026-12-02-caudal-lakehouse-design.md), [notas de la Fase 7](notas-fase7.md)

## Contexto

El dashboard tiene que ser público y sin servidor. GitHub Pages no llega al lakehouse local.

## Decisión

- Evidence (clásico, 40.1.8) genera un sitio estático. Sus datos salen de un **snapshot agregado** de gold y de `ducto_meta.runs` (Parquet, ~170 KiB) en `dashboard/sources/caudal/data/`, escrito por `scripts/dashboard/snapshot.py`.
- El snapshot se actualiza **a mano** y se commitea: el pipeline nunca escribe en git ni guarda tokens de GitHub.
- GitHub Actions construye y publica el sitio con cada push que toque `dashboard/`.

## Consecuencias

- El sitio muestra el estado al momento del último snapshot, no en vivo.
- Nada a nivel pozo×mes ni payloads del dead letter se publica (tope de 50 000 filas por tabla).
- La plantilla oficial de Evidence migró a otro CLI en 2026; si el paquete clásico se abandona, las páginas (Markdown + SQL) se migran.
