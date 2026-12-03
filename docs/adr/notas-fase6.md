# Notas de la Fase 6 — sinks

Registro de decisiones y resultados de la Fase 6 ([plan](../superpowers/plans/2026-12-03-fase6-sinks.md)). Se ejecutó de forma autónoma el 2026-12-03: las decisiones de abajo las tomó Claude y quedan para revisar.

## Cómo quedó

```bash
uv run ducto run sink reporte_mensual_operadoras [--force] [--json]
uv run ducto dead-letter show [<sink>] [--limit 20]
uv run ducto state show|reset <sink>          # la huella de la última publicación
```

- **Tercer tipo de recurso, `kind: sink`**, en `pipelines/sinks/*.yaml`, registrado en `SINK_TYPES` y con `@register` en `ducto/sinks/` (mismo patrón que los sources). Campos comunes: `connection`, `model` (tabla gold), `filter` (`all` | `latest` por un campo), `depends_on` (Assets que lo disparan; por defecto, el modelo). No tienen `schedule`: se disparan siempre por Assets (spec 7.3).
- **Sink `rest_api`**: POST/PUT en lotes (`batch_size`), `records_key` opcional (`{"registros": [...]}`) y `fields` (`{destino: origen}`). Reintentos de la conexión (429/5xx/red con backoff). Un lote que agota los reintentos o recibe un 4xx va a `ducto_meta.dead_letter` con su payload y el motor sigue con los siguientes. Cada pedido lleva `X-Ducto-Run-Id` y `X-Ducto-Batch`.
- **Sink `file`**: Parquet o CSV en `s3://<bucket>/<prefijo><AAAA-MM-DD>/<sink>.<ext>`, escrito en streaming. Re-correr el mismo día reemplaza el archivo; si la lectura falla a mitad, la subida se descarta (no queda un archivo truncado).
- **Lectura de gold con DuckDB** (`ducto/io/gold.py`), con el catálogo adjunto como `lake` igual que en dbt: filtro y proyección en SQL, lotes por streaming.
- **No republicar lo mismo**: el motor calcula una huella (`count(*)` + `sum(hash(fila))` de lo que publicaría, con los `FLOAT`/`DOUBLE` a 12 cifras significativas, más un hash de la configuración del sink y de su conexión) y la guarda en `ducto_meta.state` como `sink:<nombre>` solo si todo se publicó. Si en la próxima corrida es igual, la corrida queda `skipped` (estado nuevo en `ducto_meta.runs`) y la tarea de Airflow `skipped`. `--force` publica igual; `ducto state reset <sink>` borra la huella.
- **Airflow**: un DAG por sink (`ducto__sink__<nombre>`), `schedule` = sus Assets gold (todos), `max_active_runs=1`, tarea `publish` con timeout (`CAUDAL_SINK_TIMEOUT_MIN`, 30 min).
- **API simulada como partner**: `POST|PUT /v1/reportes/{nombre}` (bearer) guarda los lotes; `GET` los devuelve; `falla=N` (503 las primeras N veces, `-1` siempre) y `rechazo=1` (422) fuerzan fallas.

## Decisiones tomadas durante la fase

1. **Lectura de gold con DuckDB, no PyIceberg.** `max(mes)` y la proyección corren en SQL y los lotes salen sin cargar el modelo entero (`fct_valorizacion_mensual` tiene millones de filas). *Costo si es incorrecto:* bajo, queda detrás de `GoldReader`.
2. **Filtros `all` y `latest`, sin SQL libre en el YAML.** "Último mes" = `max(mes)`, el último mes con datos publicados (spec 13); hoy es 2023-12, incompleto. *Costo:* otro filtro es un modelo Pydantic más.
3. **"Filtro incremental" = no republicar lo mismo (huella).** dbt reconstruye gold con cualquier bronze nuevo (el BCRA, todos los días hábiles), así que los Assets `gold.*` se emiten aunque los datos no cambien. Sin la huella, el partner recibiría el mismo reporte todos los días. *Costo si es incorrecto:* un partner que espere el envío diario dejaría de recibirlo; se ve en `runs` como `skipped`.
4. **Envío "al menos una vez".** Con lotes en dead letter la corrida queda `failed` y la huella no se guarda: el próximo disparo reenvía todo, incluidos los lotes que sí llegaron. El partner tiene que tolerar repetidos: `X-Ducto-Run-Id`/`X-Ducto-Batch` solo distinguen reintentos dentro de una corrida (el reenvío llega con otro `run_id` y los lotes pueden armarse distinto), así que entre corridas se deduplica por clave natural (período + operadora). Upsert con lectura previa queda fuera de alcance (spec 6.3). *Costo:* duplicados en el receptor tras una falla parcial.
5. **Estado `skipped` en `ducto_meta.runs`** para "sin cambios", en lugar de `success` con 0 filas: la página de salud (Fase 7) distingue "no había nada nuevo" de "publicó 0 filas". *Costo:* quien lea `runs` tiene que contemplar un tercer valor.
6. **El prefijo `valorizacion/` va en la conexión `partner_exports`**, porque el sink `file` no tiene ruta propia (spec 6.3: bucket/prefijo). *Costo:* otro export al mismo bucket necesita otra conexión (o sumar `prefix` al sink).
7. **`export_valorizacion_partner` existe pero no se dispara en local** mientras `CAUDAL_DBT_EXCLUDE=tag:eia+`: no hay Asset `gold.fct_valorizacion_mensual`. Correrlo a mano falla con "no existe el modelo gold.fct_valorizacion_mensual en el catálogo". El sink `file` se probó con un modelo de prueba (integración) y con `mart_produccion_cuenca` (CSV, 1073 filas) en un YAML temporal.
8. **`HttpClient.send`** generaliza el cliente de los sources (mismos reintentos, misma redacción de secretos). De paso, la redacción ahora cubre el secreto codificado para URL (pendiente de la Fase 5).
9. **El sink `rest_api` arma su `HttpClient` igual que el conector de source** (`get_resolver(profile)`), sin pasar los secretos por el contexto del sink.
10. **`caudal_transform` corre una tarea dbt a la vez** (`max_active_tasks`, `CAUDAL_DBT_MAX_TASKS`, por defecto 1). En la primera prueba de punta a punta, Airflow corrió hasta 6 tareas dbt en paralelo, cada una con un DuckDB de hasta 3 GB (`DBT_DUCKDB_MEMORY_LIMIT`): la memoria disponible de WSL cayó a ~230 MiB, el swap se llenó, la carga llegó a 137, las tareas murieron por "Invalid auth token" (api-server) y "Could not resolve hostname" (S3), y se cerró VS Code. Con el límite: carga máxima 6,9, mínimo 2,6 GiB disponibles, `caudal_transform` en ~90 s. En la Fase 5 salió bien de casualidad. *Costo si es incorrecto:* la transformación es más lenta que en paralelo; en una máquina con más memoria se sube la variable.
11. **La huella ignora el ruido de coma flotante.** Con gold reconstruido entre dos corridas, el sink republicaba las 13 filas: dbt suma dobles en un orden que cambia y los valores difieren en el último bit (98.32 → 98.32000000000001). La huella hashea `FLOAT`/`DOUBLE` como `printf('%.12g', x)`. *Costo:* un cambio real menor a 12 cifras significativas no se publica (sin uso práctico en volúmenes de producción); listas o structs de dobles siguen sin normalizar.
12. **La huella incluye la configuración del sink y de su conexión** (hallazgo de la revisión): renombrar un campo, cambiar el destino o el formato publica aunque gold no cambie. La primera corrida después de este cambio republica una vez (las huellas guardadas tienen el formato anterior).
13. **Un lote que no se puede serializar va al dead letter y se sigue** (hallazgo de la revisión): `inf`/`-inf` se mandan como `null` (como `NaN`), la conversión es recursiva en listas y structs, y un `ValueError`/`TypeError` al armar o enviar un lote ya no corta la corrida ni pierde los lotes que iban al dead letter.

## Verificación de punta a punta (2026-12-03)

| Prueba | Resultado |
|---|---|
| `ducto run sink reporte_mensual_operadoras` (CLI) | `success`, 13 filas (2023-12) en `GET /v1/reportes/operadoras`; segunda corrida `skipped` |
| `export_valorizacion_partner` sin EIA | `failed`: "no existe el modelo gold.fct_valorizacion_mensual en el catálogo" |
| Sink `file` con `mart_produccion_cuenca` (YAML temporal) | `success`, CSV de 1073 filas en `partner-exports` |
| Primer disparo de BCRA en Airflow (sin límite de tareas) | `caudal_transform` `failed`: memoria agotada (decisión 10) |
| Disparar BCRA con `max_active_tasks=1` | BCRA `success` → `caudal_transform` `success` en ~90 s → `ducto__sink__reporte_mensual_operadoras` `asset_triggered` `success`, 13 registros en la API |
| Segundo disparo de BCRA (gold reconstruido, sin datos nuevos), antes de la decisión 11 | el sink republicó las 13 filas por ruido de coma flotante |
| Dos disparos seguidos de BCRA con la huella corregida | 1º: sink `success`, 13 filas; 2º: tarea `publish` `skipped`, `runs` `skipped` con 0 filas; la API queda con 13 registros |

## Revisión independiente

Subagente revisor sobre `9b1df4b..602e7ab`: sin críticos; dos importantes corregidos (decisiones 12 y 13). Los menores quedan en Pendiente, salvo la redacción de la decisión 4, corregida.

## Pendiente

- **Sink `file` con selección vacía:** si ya se escribió el archivo del día y una corrida posterior (`--force` o gold vacío tras un rebuild) devuelve 0 filas, el archivo anterior queda y la corrida guarda la huella `0:0`. Escribir un archivo vacío con el esquema o borrar el anterior.
- **Ruido de `S3File.__del__` tras `discard()`** en el sink `file`: no sube nada, pero deja "Exception ignored" en el log. Marcar `out.closed = True` después de `discard()`.
- **El dead letter se escribe al final de la corrida:** si el `execution_timeout` mata el proceso a mitad del envío, se pierden los payloads de los lotes fallidos (no se pierden datos: no se guarda la huella y la próxima corrida reenvía).
- **Un 401/403 va lote por lote al dead letter** en lugar de cortar al primero.
- **`Decimal → float`** pierde precisión en `DECIMAL(38,x)` grandes (documentado en la decisión de serialización).
- **Gold con ruido de coma flotante:** el partner recibe valores como `98.32000000000001`. Redondear en los marts de gold (p. ej. `round(sum(...), 6)`) haría los datos deterministas en origen.
- `export_valorizacion_partner` queda sin probar de punta a punta hasta tener `EIA_API_KEY`.
