# Documentación para quien llega desde el portfolio: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Escribir en `docs/` la documentación del diseño: un recorrido guiado de seis páginas, un glosario y tres guías. Además, reemplazar el diagrama de texto del README por uno Mermaid.

**Architecture:** Markdown versionado con el código y diagramas Mermaid que GitHub dibuja solo. `tests/unit/test_docs.py` comprueba que las rutas citadas, los enlaces relativos y sus anclas existan y que los YAML de las guías validen. Cada diagrama se dibuja con mermaid-cli antes de commitearlo. Los números salen del lakehouse local o del código, nunca de memoria.

**Tech Stack:** Markdown y Mermaid; `pytest`; `@mermaid-js/mermaid-cli` 11.12.0 vía `npx` (solo para verificar, no entra al repo); `scripts.dev.consultar` sobre el lakehouse local.

**Spec:** `docs/superpowers/specs/2026-12-04-documentacion-design.md` (aprobado el 2026-12-05)

## Global Constraints

- Todo en español, con el registro del resto del repo. Términos técnicos explicados o enlazados al glosario la primera vez que aparecen en cada página.
- Páginas de concepto de 5 a 10 minutos de lectura (≈ 600 a 1.400 palabras).
- Cada página de concepto termina con una sección **"¿Por qué así?"** que enlaza a `06-decisiones-clave.md`.
- No se copian el README ni los ADR: se resumen y se enlazan.
- Cada afirmación se verifica contra el código, la configuración o las notas. Las mediciones van con su fecha y su fuente.
- No se toca el código del proyecto: solo `docs/`, el README, `CLAUDE.md` y `tests/unit/test_docs.py`.
- **Memoria:** no levantar Airflow para esta documentación. Las consultas al lakehouse se hacen con el compose solo (ya está arriba).
- Diagramas Mermaid sin sintaxis experimental (nada de `architecture-beta` ni `block-beta`): `flowchart`, `sequenceDiagram` y `erDiagram`.

## Review Focus

1. **Números que no coinciden** con el lakehouse o el código: cantidad de modelos, puertos, factores de conversión, filas, granularidades. Quien lo lea los va a comparar.
2. **Comandos de las guías que fallan al copiarlos**, porque falta cargar `.env`, falta un paso previo o se usa un nombre viejo.
3. **Diagramas que GitHub no dibuja.** mermaid-cli 11.12.0 puede aceptar algo que la versión de GitHub no acepta. Se usan solo tipos estables y etiquetas entre comillas cuando tienen paréntesis, barras o acentos.
4. **Anclas rotas**, porque GitHub arma el slug conservando acentos y ñ (`#por-qué-así`). El test de enlaces también chequea anclas.
5. **Jerga sin explicar para un junior** (Asset, watermark, huella, merge, contrato). Lo revisa la lectura en frío de la Task 7.

---

### Task 1: Tests de la documentación, guía movida y diagrama del README

**Files:**
- Modify: `tests/unit/test_docs.py`
- Move: `docs/guia-agregar-una-fuente.md` → `docs/guias/agregar-una-fuente.md` (`git mv`)
- Modify: `README.md` (diagrama y rutas de la guía), `CLAUDE.md` (ruta de la guía en la línea de la Fase 8)

**Interfaces:**
- Produces: `PAGINAS: list[Path]` (todos los `docs/*.md` y `docs/guias/*.md`), `enlaces_rotos(archivo: Path) -> list[str]`, `slug_github(titulo: str) -> str` y `GUIAS = {"agregar-una-fuente.md": 2, "agregar-un-destino.md": 2}`: cantidad mínima de bloques YAML. Si una guía todavía no existe, su test se saltea.

- [ ] **Step 1: Escribir los tests nuevos y adaptar los existentes**

```python
def test_slug_github():
    assert slug_github("¿Por qué así?") == "por-qué-así"
    assert slug_github("0. Antes de empezar") == "0-antes-de-empezar"
    assert slug_github("dbt + DuckDB") == "dbt--duckdb"

@pytest.mark.parametrize("pagina", PAGINAS, ids=lambda p: str(p.relative_to(RAIZ)))
def test_paginas_citan_rutas_existentes(pagina): ...   # rutas_citadas() sobre la página, todas existen

@pytest.mark.parametrize("pagina", [RAIZ / "README.md", *PAGINAS], ids=...)
def test_enlaces_relativos_existen(pagina):
    assert enlaces_rotos(pagina) == []                  # archivo y, si hay #ancla, el encabezado

@pytest.mark.parametrize("guia,minimo", GUIAS.items())
def test_yaml_de_las_guias_valida(guia, minimo, tmp_path): ...   # el test actual, generalizado

def test_readme_cita_la_guia_y_los_adrs():
    assert "docs/guias/agregar-una-fuente.md" in texto and "docs/adr/README.md" in texto

def test_readme_dibuja_la_arquitectura_con_mermaid():
    assert "```mermaid" in texto and "┌" not in texto and "─►" not in texto
```

`enlaces_rotos` busca `\[[^\]]*\]\(([^)\s]+)\)`, ignora `http(s)://` y `mailto:` y resuelve cada enlace relativo al directorio del archivo. Si el enlace tiene `#ancla`, la compara con `slug_github` de los encabezados `^#{1,6} ` del destino, o del mismo archivo si el enlace es solo `#…`. Los encabezados dentro de bloques de código no cuentan. `slug_github` pasa a minúsculas, borra lo que no sea letra (incluidas las acentuadas), dígito, espacio, `-` o `_` y cambia cada espacio por `-`.

- [ ] **Step 2: Correrlos y ver que fallan**

Run: `uv run pytest tests/unit/test_docs.py -q`
Expected: FAIL. Fallan `test_readme_cita_la_guia_y_los_adrs`, `test_readme_dibuja_la_arquitectura_con_mermaid` y `agregar-una-fuente.md` (no existe en `docs/guias/`); los demás pasan o se saltean.

- [ ] **Step 3: Mover la guía, arreglar sus enlaces, cambiar el README y `CLAUDE.md`**

`git mv docs/guia-agregar-una-fuente.md docs/guias/agregar-una-fuente.md`. Los enlaces de la guía que empiezan con `../` pasan a `../../`. En el README y en `CLAUDE.md`, la ruta nueva.

Diagrama del README: un `flowchart LR` con subgrafos. Fuentes (4) → `ducto` → `landing` → lakehouse Iceberg (`bronze` → `silver` → `gold`, con `dbt` entre bronze y gold) → `ducto` sinks → API partner y Parquet, y gold → snapshot → Evidence. Debajo, un segundo `flowchart LR` corto con la cadena de Airflow: DAG de source → Asset `bronze.*` → `caudal_transform` → Assets `gold.*` → DAGs de sinks. Se dibujan los dos con mermaid-cli (ver la Task 2, Step 1) antes de commitear.

- [ ] **Step 4: Correr la suite**

Run: `uv run pytest -q && uv run ruff check . && uv run ruff format --check .`
Expected: PASS (los tests de `agregar-un-destino.md` se saltean).

- [ ] **Step 5: Commit** `docs: tests de enlaces, guía de fuentes en docs/guias y diagrama Mermaid en el README`

---

### Task 2: `01-panorama.md` y `glosario.md`

**Files:** Create `docs/01-panorama.md`, `docs/glosario.md`

- [ ] **Step 1: Herramienta de verificación de Mermaid (fuera del repo).** Crear un script en el scratchpad que extraiga cada bloque ` ```mermaid ` de los archivos que recibe y lo dibuje con `npx -y @mermaid-js/mermaid-cli@11.12.0 -i <bloque>.mmd -o <bloque>.svg`. Falla si algún bloque no se dibuja. Correrlo sobre `README.md`.
  Expected: todos los bloques dibujados, salida 0.
- [ ] **Step 2: Escribir `glosario.md`**: entre 15 y 25 términos (la lista de 5.8 del diseño), una o dos líneas cada uno, con el uso concreto en el proyecto. Un `##` por término, para que se pueda enlazar con ancla.
- [ ] **Step 3: Escribir `01-panorama.md`** según 5.2 del diseño. La tabla de servicios sale de `infra/local/docker-compose.yml`, `orchestration/` (Dockerfile, `requirements.txt`, override), `profiles/aws.yaml` y las notas de la fase 10 (equivalentes en AWS). Las versiones y los puertos se copian de los archivos.
- [ ] **Step 4: Verificar.** Correr `uv run pytest tests/unit/test_docs.py -q` y el script de Mermaid sobre las dos páginas.
  Expected: PASS y diagramas dibujados.
- [ ] **Step 5: Commit** `docs: panorama y glosario`

---

### Task 3: `02-recorrido-de-un-dato.md`

**Files:** Create `docs/02-recorrido-de-un-dato.md`

- [ ] **Step 1: Elegir el pozo y juntar los datos reales.** Con `set -a && . ./.env && set +a` y `uv run python -m scripts.dev.consultar "…"`, elegir un pozo de la cuenca Neuquina, de una formación Vaca Muerta, con producción continua desde 2020 y con valorización en `fct_valorizacion_mensual`. El mes es uno de 2023 que tenga Brent, Henry Hub y A 3500. Consultar la misma fila en bronze (columnas de texto y metadatos), silver, `fct_produccion_mensual`, `fct_valorizacion_mensual` y el mart que la use. Guardar las consultas y los resultados en el ledger.
  Expected: una fila por capa, con valores coherentes entre capas: m³ → bbl con 6,2898 y miles de m³ → MMBtu con 36,6214.
- [ ] **Step 2: Escribir la página** según 5.3 del diseño: un `sequenceDiagram`, una sección por parada con la fila real y la consulta para repetirla, y la sección sobre rectificaciones. Ver cómo funcionan en `ducto` (ETag) y en `transform/models/silver/produccion_pozo_mensual.sql`.
- [ ] **Step 3: Verificar.** Recalcular los valores derivados de la página (bbl, MMBtu, USD y ARS) a partir de los valores base, y correr test de docs y Mermaid.
  Expected: coinciden con lo que da la consulta; PASS.
- [ ] **Step 4: Commit** `docs: recorrido de un dato`

---

### Task 4: `03-lakehouse-medallion.md` y `04-modelo-de-datos.md`

**Files:** Create `docs/03-lakehouse-medallion.md`, `docs/04-modelo-de-datos.md`

- [ ] **Step 1: Escribir `03`** según 5.4 del diseño. La materialización sale de `transform/macros/` y el ADR-001. Las capas y sus escritores salen de `ducto/` (landing, bronze, `ducto_meta`) y de `transform/dbt_project.yml`.
- [ ] **Step 2: Escribir `04`** según 5.5 del diseño: 5 tablas bronze, 6 modelos silver (`clima_renovables_diario`, `cotizaciones_diarias`, `pozos`, `precios_commodities_diarios`, `produccion_pozo_mensual`, `sitios_renovables`) y 10 gold (4 `dim_*`, 2 `fct_*`, 4 `mart_*`). La granularidad y la clave de cada modelo salen de su SQL, del `unique_key` y de los tests `unique` de los `.yml`. El `erDiagram` lleva solo claves y columnas principales, con los nombres reales de `gold.yml`. Los factores de conversión se copian del SQL. Contar los modelos con `ls`: si la cantidad difiere de la del diseño, gana la del repo y se registra como ruling.
- [ ] **Step 3: Verificar.** Correr test de docs y Mermaid, y chequear cada nombre de columna del `erDiagram` contra `gold.yml`.
  Expected: PASS y todos los nombres existen.
- [ ] **Step 4: Commit** `docs: lakehouse medallion y modelo de datos`

---

### Task 5: `05-orquestacion.md` y `06-decisiones-clave.md`

**Files:** Create `docs/05-orquestacion.md`, `docs/06-decisiones-clave.md`

- [ ] **Step 1: Escribir `05`** según 5.6 del diseño, a partir de `orchestration/dags/*.py`, `scripts/orquestacion/preparar.sh`, `orchestration/Dockerfile` y las notas de las fases 5 y 6.
- [ ] **Step 2: Escribir `06`** según 5.7 del diseño: una tabla resumen y las 12 decisiones con el formato problema → alternativas → elección → costo. Cada una enlaza a su ADR o nota, con ancla cuando aplica. El cierre "qué haría distinto con más escala" sale de los riesgos del diseño y de las notas de la fase 10.
- [ ] **Step 3: Verificar.** Correr test de docs (incluidas las anclas de los "¿Por qué así?" de 01 a 05) y Mermaid.
  Expected: PASS.
- [ ] **Step 4: Commit** `docs: orquestación y decisiones clave`

---

### Task 6: Guías `levantar-y-testear.md` y `agregar-un-destino.md`

**Files:** Create `docs/guias/levantar-y-testear.md`, `docs/guias/agregar-un-destino.md`

- [ ] **Step 1: Escribir `levantar-y-testear.md`** según 5.9 del diseño, para Ubuntu, macOS y WSL2. Explica `verificar-entorno.sh`, `configure-hosts.sh` y cada paso de `levantar.sh`, en vez de copiar la lista de comandos del README. Los problemas comunes salen de las notas de fase y de portabilidad.
- [ ] **Step 2: Escribir `agregar-un-destino.md`** con el estilo de la guía de fuentes: un sink `file` de ejemplo (`demo_export_cuenca`, sobre `gold.mart_produccion_cuenca`, en formato CSV) que reusa la conexión `partner_exports`. Incluye `ducto validate`, `ducto run sink`, el archivo en MinIO, `ducto_meta.runs` (una segunda corrida queda `skipped` por la huella), `--force`, cómo lo dispara Airflow (Asset → DAG `ducto__sink__demo_export_cuenca`) y la limpieza.
- [ ] **Step 3: Seguir la guía de verdad.** Copiar sus YAML a `pipelines/`, correr cada comando tal como está en la guía y comparar la salida. Verificar la parte de Airflow **sin arrancar el scheduler**: `bash scripts/orquestacion/preparar.sh` y `cd orchestration && astro dev pytest --env ../.env`, que tiene que encontrar el DAG nuevo. Después, la limpieza tal como la escribe la guía, y comprobar que `git status` queda sin los YAML de ejemplo.
  Expected: cada comando da lo que dice la guía; los tests de DAGs pasan con el sink nuevo; después de la limpieza, `ducto list` sin el ejemplo.
- [ ] **Step 4: Verificar.** `uv run pytest -q` (ahora corre `test_yaml_de_las_guias_valida[agregar-un-destino.md-2]`) y Mermaid si la guía tiene diagramas.
  Expected: PASS.
- [ ] **Step 5: Commit** `docs: guías para levantar y testear y para agregar un destino`

---

### Task 7: Mapa, enlaces de entrada y lectura en frío

**Files:** Create `docs/README.md`. Modify `README.md` (sección "Documentación" y "Agregar una fuente"), `CLAUDE.md` (Leer primero y Estado), `docs/adr/README.md` (enlace al mapa).

- [ ] **Step 1: Test primero.** En `test_docs.py`: `test_readme_empieza_la_documentacion_por_el_mapa` exige que el README cite `docs/README.md`, y `test_mapa_enlaza_todas_las_paginas` exige que `docs/README.md` enlace cada página de `PAGINAS` salvo `PLAN.md`. Correrlo.
  Expected: FAIL (no existe `docs/README.md`).
- [ ] **Step 2: Escribir `docs/README.md`** según 5.1 del diseño (los minutos se calculan con 200 palabras por minuto) y actualizar las entradas.
- [ ] **Step 3: Suite completa.** `uv run pytest -q && uv run ruff check . && uv run ruff format --check .` y Mermaid sobre todos los archivos.
  Expected: PASS.
- [ ] **Step 4: Commit** `docs: mapa de la documentación`
- [ ] **Step 5: Lectura en frío y revisión final** (un solo revisor, el modelo más capaz). Lee `docs/README.md` y sigue el recorrido como un data engineer junior que no vio el código. Reporta términos sin explicar, saltos de lógica y afirmaciones que no coinciden con el código o la configuración, y verifica una muestra de números contra los archivos. Los hallazgos críticos o importantes se corrigen en una sola pasada; los menores se anotan.
- [ ] **Step 6: Cierre.** Agregar una línea de estado en `CLAUDE.md`, commitear y hacer `git push` de la rama. Para integrar a `main`, ver superpowers:finishing-a-development-branch.
