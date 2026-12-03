# Notas de la Fase 2 — núcleo `ducto` + conector `file`

Registro de decisiones y resultados de la Fase 2 ([plan](../superpowers/plans/2026-12-02-fase2-nucleo-ducto-conector-file.md)). Se ejecutó de forma autónoma el 2026-12-02, con el usuario ausente: las decisiones de abajo las tomó Claude y quedan para revisar.

## Versiones nuevas

| Librería | Versión | Para qué |
|---|---|---|
| pydantic | 2.14.4 | Modelos de los YAML y JSON Schema |
| pyyaml | 6.0.4 | Lectura de perfiles y `pipelines/` |
| typer | 0.29.3 | CLI `ducto` |
| s3fs | 2026.9.0 | Acceso a S3/MinIO (ya venía con PyIceberg; ahora es dependencia directa) |
| hatchling | 1.33.0 | Build backend: `ducto` es un paquete instalable con el script `ducto` |

## Cómo quedó `ducto`

```
ducto validate | list | schema [--check]
ducto run source <name>
ducto state show|reset <name>
```

Todas aceptan `--project-dir` (por defecto el directorio actual) y las que tocan el lakehouse, `--profile` (por defecto `DUCTO_PROFILE` o `local`). Los errores esperables salen en una línea con código 1; `DUCTO_DEBUG=1` muestra el traceback.

- **Perfiles** (`profiles/local.yaml`, `profiles/aws.yaml`): todo lo que cambia entre local y nube. Los valores usan `${env:NOMBRE}` y los secretos `${secret:NOMBRE}`. El perfil `aws` se valida pero no se ejecuta: el proveedor `aws_secrets_manager` y la auth `sigv4` del catálogo fallan con un mensaje que dice "fase de nube".
- **`pipelines/`**: `connections/energia_drop.yaml` (bucket `landing-drop`, prefijo `energia/`) y `sources/energia_produccion_pozos.yaml`. El JSON Schema (`schemas/ducto.schema.json`) se regenera con `ducto schema`, y un test verifica que esté al día.
- **Corrida de un source:** lista los archivos por glob → saltea los que tienen el mismo ETag que en el estado → copia el crudo a `s3://landing/<source>/<fecha>/<run_id>/<archivo>` → lee la copia en lotes → escribe bronze en una transacción por archivo → guarda el estado → registra la corrida en `ducto_meta.runs`.

## Decisiones tomadas durante la fase

1. **Bronze guarda las columnas de CSV como texto.** El tipado se hace en silver (dbt). Así un año con un valor raro en una columna numérica no rompe la ingesta, la inferencia por bloques de pyarrow no puede dar tipos distintos entre años, y bronze es de verdad "el crudo como tabla". Los vacíos llegan como NULL. JSON y JSONL sí conservan los tipos inferidos (y ahí aplica la regla "cambio de tipo incompatible siempre falla").
2. **`ducto_meta.state` es append-only.** Una fila por guardado (`source`, `state` JSON, `run_id`, `updated_at`); el estado vigente es la fila más nueva. `state reset` agrega una fila con `{}`. Queda el historial y no hace falta upsert.
3. **Estado del conector `file`:** `{"files": {clave: etag}}`. Un año republicado tiene otro ETag y se vuelve a cargar entero; silver se queda con la última versión por (pozo, año, mes).
4. **Una transacción de Iceberg por archivo.** Si un archivo falla a mitad, no queda nada de ese archivo en bronze ni en el estado; los archivos anteriores de la misma corrida sí quedan. La corrida se registra como `failed` con el nombre del archivo en el error.
5. **Sin catálogo no hay registro.** Si el catálogo no responde al empezar, `ducto run` sale con código 1 y "no se pudo conectar al catálogo Iceberg en …", pero la corrida no queda en `ducto_meta.runs` (no hay dónde escribirla). Airflow la va a mostrar igual como tarea fallida.
6. **La tabla bronze se crea fuera de la transacción de escritura.** Si la primera escritura falla, puede quedar una tabla vacía; la próxima corrida la usa normalmente.
7. **Registro de tipos por diccionario.** `CONNECTION_TYPES` y `SOURCE_TYPES` en `ducto/spec/models.py` mapean `type` → modelo, y el registro de conectores (`@register("file")`) mapea `type` → clase. La Fase 3 suma `rest_api` en esos dos lugares.
8. **`transform/` mínimo en esta fase.** El criterio de aceptación pide que re-ejecutar no duplique en silver, así que `silver.produccion_pozo_mensual` (incremental `merge`) entró ahora en lugar de la Fase 4. Las macros `iceberg_table` y `generate_schema_name` se copiaron de la PoC. Los namespaces se pueden cambiar con `--vars` (`bronze_schema`, `silver_schema`, `bronze_produccion`), que es lo que usan los tests para no tocar las tablas reales.
9. **Tests de integración aislados.** Cada test usa su propio namespace `test_<hex8>` (también como `meta_namespace`) y su propio prefijo en `landing-drop`, y los borra al terminar.

## Datos reales: de dónde salieron

`datos.energia.gob.ar` seguía caído el 2026-12-02. `scripts/energia/descargar_produccion.py` prueba primero el portal (API CKAN) y después las capturas de Internet Archive, de la más nueva a la más vieja, hasta encontrar una con el encabezado esperado y el tamaño completo. Las URL viven en `scripts/energia/fuentes.yaml`.

| Año | Captura de Internet Archive | Tamaño | Estado |
|---|---|---|---|
| 2018-2020 | (carga del 2026-12-02) | ~300 MB c/u | completos |
| 2021 | 2024-01-10 | 304 MB | completo |
| 2022 | 2024-01-10 | 306 MB | completo |
| 2023 | 2024-01-12 | 281 MB | **diciembre incompleto**: 5.894 pozos contra ~81.000 de los otros meses (la captura es de días después del cierre del año y faltan las declaraciones tardías) |
| 2024 | 2024-01-10 | — | descartado: solo el encabezado (el año recién empezaba). Las capturas de 2025 dan 404 |
| 2025, 2026 | — | — | sin copia válida (404 o sin capturas) |

A partir de esto el script también descarta un CSV que trae solo el encabezado. Cuando el portal vuelva, `descargar_produccion --desde 2023` completa diciembre de 2023 y suma 2024 en adelante; el ETag distinto hace que `ducto` vuelva a cargar el año y silver se queda con la última versión.

Internet Archive entrega a velocidad muy variable (de ~600 KB/s a ~80 KB/s) y a veces deja de mandar datos sin cortar la conexión: la primera descarga de 2021 quedó colgada más de 2 horas. El script ahora corta una descarga **estancada** (menos de 1 MB en 5 minutos) o que supera las 2 horas, prueba cada URL dos veces y pasa a la captura siguiente.

## Carga real (2026-12-03)

WSL2 con 8 GB y 16 vCPU; MinIO y Lakekeeper locales. Cada comando medido con `/usr/bin/time -v`.

| Paso | Resultado | Tiempo total | Memoria pico (RSS) |
|---|---|---|---|
| `ducto run source energia_produccion_pozos` (2018-2020, primera vez) | 3 archivos, 2.830.845 filas | 14,8 s | 1,0 GB |
| `dbt run` (silver, primera vez: `CREATE TABLE AS`) | 2.830.845 filas | 5,6 s | 3,5 GB |
| `ducto run source` otra vez, sin archivos nuevos | 0 archivos, 0 filas | ~2 s | — |
| `dbt run` incremental sin novedades | silver igual | 3,2 s | 0,25 GB |
| `ducto run source energia_produccion_pozos` (2021-2023, archivos nuevos) | 3 archivos, 2.832.240 filas | 12,4 s | 0,9 GB |

Control: filas por año iguales en bronze y silver (2018: 932.835; 2019: 944.492; 2020: 953.518; 2021: 961.451; 2022: 972.170; 2023: 898.619; total 5.663.085) y `count(*) = count(distinct idpozo, anio, mes)` en silver. Los seis años tienen las mismas 38 columnas (bronze: 42 con las de metadata) y ninguna columna queda vacía en un año entero. El silver de los seis años se midió en la Fase 4 (`notas-fase4.md`).

**Para la Fase 4:** silver usa 3,5 GB de RSS en la primera carga de tres años (DuckDB castea 19 columnas sobre 2,8 M filas y ordena para el `qualify`). Con Airflow arriba en la misma WSL de 8 GB puede quedar justo: conviene fijar `memory_limit` de DuckDB en el perfil de dbt o cargar silver por año.

