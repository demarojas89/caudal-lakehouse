# Notas de la Fase 8 — CI y documentación

Registro de decisiones y resultados de la Fase 8 ([plan](../superpowers/plans/2026-12-03-fase8-ci-y-documentacion.md)). Se ejecutó de forma autónoma el 2026-12-03: las decisiones de abajo las tomó Claude y quedan para revisar.

## Cómo quedó

- **`.github/workflows/ci.yml`**: en cada PR y push a `main`, `uv sync --locked`, `ruff check`, `ruff format --check`, `pytest` (unitarios), `ducto validate`, `ducto schema --check`, `dbt seed` y `dbt build --target ci`. Sin secretos ni servicios.
- **`pytest` excluye los tests de integración por defecto** (`addopts = "-m 'not integration'"` en `pyproject.toml`); se piden con `-m integration`, que pisa al anterior.
- **README** reescrito: qué es, diagrama de capas, requisitos, arranque con `levantar.sh`, recorrido de punta a punta a mano, estructura, desarrollo, estado y limitaciones.
- **Guía** [Agregar una fuente en 5 minutos](../guia-agregar-una-fuente.md), con el ejemplo de la API simulada.
- **ADRs 002–008** e índice en [`docs/adr/README.md`](README.md).
- **`tests/unit/test_docs.py`**: las rutas y módulos citados en el README existen; los YAML de la guía validan con la spec de `ducto` sin pisar archivos del repo.

## Decisiones tomadas durante la fase

1. **Un solo job de CI** con pasos en secuencia (proyecto chico, mismo entorno de `uv`).
2. **Los tests de DAGs (`astro dev pytest`) no corren en la CI**: necesitan la imagen de Astro. La lógica de generación (`caudal_orq`) está cubierta por `tests/unit/test_orquestacion.py`.
3. **`ruff format --check` en la CI**, excluyendo `docs/` (los planes tienen bloques ilustrativos de Python). Se formateó `poc/smoke.py`, el único archivo de código sin formato.
4. **`astral-sh/setup-uv` fijado en v10.4.1**, no en la v10.4.2 publicada el mismo día; `uv` 0.13.12, igual que en local.
5. **La guía usa la API simulada** (`/v1/precios`): se puede seguir sin claves ni Internet. Se siguió de verdad: la primera corrida cargó 25 filas y la segunda 3 (el `lookback` de 2 días); después se borraron los YAML, el estado y la tabla. Al seguirla apareció un error de orden (el `state reset` necesita el YAML todavía), corregido en el texto.
6. **ADRs como resumen**, sin reabrir decisiones: registran lo que dicen el diseño y las notas de fase. Solo el ADR-002 tiene una sección de alternativas descartadas; en los demás las opciones están en el contexto o en la spec (sección 4), a propósito, para que sean cortos.

## Revisión independiente

Subagente revisor del README, la guía, la CI y los ADRs, leyéndolos como alguien nuevo y verificando contra el código. Dos importantes, corregidos:

1. **La CI habría fallado:** `uv run pytest` corría también los 78 tests de integración (no había `addopts`), y en GitHub no hay `.env` ni compose. La primera verificación local no lo vio porque `tests/conftest.py` lee `.env` del disco aunque el entorno esté vacío. Ahora `pytest` los excluye por defecto.
2. **El recorrido a mano del README fallaba sin la clave de la EIA:** ahora dice qué saltear y que hay que agregar `--exclude tag:eia+`.

Menores corregidos: instalación de Docker (`sudo` y reabrir la terminal; `wsl --shutdown` para `.wslconfig`), compose separado del de Astro explicado en el README, `primary_key` es documental, `validate` no verifica que los secretos existan, limpieza del paso 6 de la guía, `file` admite CSV/JSON/JSONL (ADR-002) y `setup-uv` no tiene el input `python-version-file` (ahora `python-version: "3.12"`).

Además, al sumar el fixture de Open-Meteo (Fase 9) apareció que `dbt build --target ci` sobre una base nueva puede correr modelos antes que los seeds (los seeds no son ancestros de las fuentes; ya estaba anotado en la Fase 4). La CI, el README, la guía y `CLAUDE.md` corren `dbt seed` antes del build. Los tests que fijaban la cantidad de sources del repo ahora cuentan los YAML.

## Verificación

- Todos los pasos de la CI corridos en local sin `.env` (movido fuera del repo durante la prueba, porque `tests/conftest.py` lo lee del disco): 271 tests unitarios con 78 de integración excluidos, `ducto validate`, `schema --check` y dbt `ci`.
- **No verificado:** la corrida real en GitHub Actions (el repo no tiene remote) y que las versiones de las acciones resuelvan allá (se consultaron en la API de releases de GitHub).

## Pendiente

- Crear el repo en GitHub y hacer push: corre la CI y se publica el dashboard (activar Pages con "GitHub Actions").
- Revisión del README por alguien que no conoce el proyecto (criterio de aceptación de la fase: "alguien levanta el proyecto siguiendo solo el README").
