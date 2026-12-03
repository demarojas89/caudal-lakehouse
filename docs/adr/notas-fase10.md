# Notas de la Fase 10 — nube (AWS)

Registro de la Fase 10 ([plan](../superpowers/plans/2026-12-03-fase10-nube.md)). La parte **10a** se ejecutó de forma autónoma el 2026-12-03, sin cuenta de AWS: las decisiones las tomó Claude y quedan para revisar. La parte **10b** (Terraform, primera corrida real, `astro deploy`) crea recursos con costo y **no se ejecutó**: la decide el usuario.

## 10a: qué quedó

| Pieza | Dónde | Cómo se probó |
|---|---|---|
| Resolver de Secrets Manager (`${secret:X}` → `<DUCTO_SECRETS_PREFIX>X`, `SecretString`, caché por proceso) | `ducto/secrets/resolver.py` | Tests unitarios con `botocore.stub.Stubber` (lectura, caché, inexistente, binario, sin región) |
| SigV4 en PyIceberg (`rest.sigv4-enabled`, firma `glue` o `s3tables`, S3 con la credential chain) | `ducto/io/catalog.py` (`catalog_properties`) | Unitarios, y contra Glue real con claves falsas: **403 "security token invalid"**, o sea que el pedido firmado llega |
| DuckDB de los sinks (`endpoint_type glue/s3_tables`, secreto S3 `credential_chain`) | `ducto/io/gold.py` (`lake_attach_sql`) | Unitarios, y con claves falsas: **403 de Glue** |
| Target `aws` de dbt | `transform/profiles.yml` | Test del YAML y `dbt debug --target aws` con claves falsas: **403 de Glue** |
| Perfil `aws` cargable | `profiles/aws.yaml` (+ `signing_name`) | `load_profile(REPO, "aws", ...)` resuelve sin llamar a AWS |
| Variables de AWS documentadas | `.env.example` (comentadas) | — |

El perfil `local` no cambió: 289 tests unitarios en verde y consulta real al lakehouse local.

## Decisiones tomadas (para revisar)

1. **Glue Data Catalog por su endpoint Iceberg REST** como camino principal (warehouse = id de la cuenta, bucket S3 común). S3 Tables queda soportado con `signing_name: s3tables` y `ICEBERG_ENDPOINT_TYPE=s3_tables`. Glue es más barato para un demo (no cobra por tabla) y deja la compactación a cargo nuestro. Cuando se pruebe en serio, conviene un ADR-009.
2. **Nombre del secreto = prefijo + placeholder**, en texto plano. Es simple y cada secreto se puede rotar solo. Un JSON con varios valores en un secreto ahorraría llamadas, pero mezcla rotaciones.
3. **boto3 1.43.117 como dependencia directa:** PyIceberg firma con `boto3.Session`. El resolver usa botocore (misma versión). La imagen de Airflow lo toma de `uv.lock` en el próximo `preparar.sh` y build.
4. **DuckDB firma solo** (`endpoint_type`); no se arma SigV4 a mano. El secreto se nombra en el `attach` (`secret ducto_s3`, en dbt `caudal_s3`) para no depender del secreto implícito.
5. **Sin credenciales en perfiles ni `.env`** para AWS: la credential chain (rol IAM del worker, `AWS_PROFILE` o SSO).

## No verificado (pide cuenta)

- Lectura y escritura reales de Iceberg en Glue: creación de tablas desde PyIceberg (bronze) y desde dbt (`iceberg_table`, merge incremental). En Lakekeeper el catálogo REST no soportaba renombres en transacción; **en Glue hay que volver a probar la materialización `iceberg_table` y el `merge`**.
- Permisos IAM mínimos (Glue, S3, Secrets Manager, Lake Formation si está activo en la cuenta).
- **Delegación de credenciales en DuckDB:** el `attach` de AWS no fija `access_delegation_mode`. Si DuckDB pide credenciales vendidas y Glue (sin Lake Formation) no las da, hay que agregar `access_delegation_mode none` en `ducto/io/gold.py` y en el target `aws`. Lo marcó el revisor; no se puede confirmar sin cuenta.
- `ICEBERG_ENDPOINT_TYPE` (dbt) y `catalog.signing_name` (perfil) dicen lo mismo con dos grafías y tienen que coincidir (anotado en `.env.example`). Si molesta, unificarlos en 10b.
- Que la extensión `aws` de DuckDB se instale en la imagen de Airflow (hoy baja de Internet en el primer uso).

## Revisión independiente

Un subagente revisó 10a: sin hallazgos importantes. Se aplicaron dos menores: un `SecretString` vacío da un error propio, y un perfil con `sigv4` y `storage.endpoint` se rechaza al validar, porque el endpoint se ignoraría en silencio. Los otros dos quedan en "No verificado".

## 10b (pendiente del usuario)

1. Elegir cuenta y región, y si se usa Lake Formation.
2. Terraform en `infra/aws/`: buckets (landing, lake, partner-exports; bloqueo público y cifrado), bases de Glue `bronze`/`silver`/`gold`/`ducto_meta`, secretos vacíos `caudal/EIA_API_KEY` y `caudal/MOCK_API_TOKEN` (el sink de la API simulada no tiene sentido en la nube sin un receptor) y un rol IAM de mínimo privilegio. No lo escribí sin cuenta: no hay forma de validar el `plan`, y un Terraform no probado en un portfolio resta.
3. Primera corrida: `DUCTO_PROFILE=aws uv run ducto run source bcra_tipo_cambio_a3500`, luego `dbt build --target aws`.
4. `astro deploy` (Astro es pago) o la alternativa MWAA/ECS del diseño.
