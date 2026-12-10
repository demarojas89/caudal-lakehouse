# Migración a AWS (S3 + Glue + Athena) con Terraform, sin sinks: diseño

- **Fecha:** 2026-12-10
- **Estado:** aprobado por el autor (2026-12-10)
- **Reemplaza en parte a:** el diseño original (`2026-12-02-caudal-lakehouse-design.md`): objetivos 2, 3 y 6, secciones 3 (restricciones de cómputo y costo), 5 (arquitectura y componentes locales), 7.3 (egreso), 8 (orquestación en la nube) y 10 (testing y CI). También la parte 10b del plan de la Fase 10 (`2026-12-03-fase10-nube.md`), que queda absorbida por este diseño.
- **Toca ADRs:** 001, 002, 003, 004, 005, 006 y 008 (ver "Documentación y ADRs").

## 1. Intención y por qué

El proyecto sigue siendo de **aprendizaje y portfolio**. Tres cambios de rumbo pedidos por el autor:

1. **Sin egreso.** El proyecto termina en la capa gold y el dashboard. Enviar datos a APIs o buckets externos no le interesa por ahora: se quita toda la funcionalidad de sinks y su rastro en el código y la documentación.
2. **El lakehouse pasa a AWS.** S3 reemplaza a MinIO, Glue Data Catalog reemplaza a Lakekeeper y **Athena (engine v3, Trino) reemplaza a DuckDB** como motor de transformación. Era la migración prevista; el autor ya creó una cuenta de AWS para esto y quiere **cuidar los costos**.
3. **Terraform para toda la infraestructura**, porque le sirve para mostrarlo en el portfolio. Incluye Astro (Airflow administrado) con su proveedor oficial.

Además, Claude opera AWS a través del **MCP de AWS** instalado en WSL.

## 2. Objetivos, no-objetivos y anti-objetivos

### Objetivos

1. Quitar sinks, dead letter, huella de publicación, DAGs de sink y el receptor de la API simulada. `ducto` queda como **motor de ingesta** declarativo.
2. Toda la infraestructura de AWS **declarada en Terraform**, reproducible con `terraform apply` y removible con `terraform destroy`.
3. Bronze, silver, gold y `ducto_meta` como **tablas Iceberg en S3, registradas en Glue**. Bronze y `ducto_meta` los sigue escribiendo PyIceberg; silver y gold, **dbt-athena** sobre Athena engine v3.
4. **Costo fijo cero** fuera de la ventana de prueba de Astro, con barandas (presupuesto, límites de Athena, vencimiento en S3) también en Terraform.
5. **Airflow local** (Astro CLI) operando contra AWS para el día a día; **Astro en la nube** desplegado con Terraform durante la prueba gratuita de 14 días, para la corrida real y la evidencia del portfolio.
6. Los mismos datos de hoy en el lakehouse de AWS (producción 2018-2023, BCRA, EIA, Open-Meteo) y el dashboard alimentado desde ahí.

### No-objetivos

- Egreso de datos de cualquier tipo.
- El motor DuckDB de Athena (en preview desde re:Invent 2026): se anota en un ADR para revisarlo cuando salga de preview, no se usa.
- Un lakehouse local alternativo (MinIO, Lakekeeper, DuckDB, LocalStack, Trino en Docker).
- MWAA (clásico o Serverless), ECS o EC2 para Airflow.
- AWS Organizations, Control Tower, Lake Formation.
- Astro siempre prendido después de la prueba.

### Anti-objetivos (sería un fracaso aunque funcione)

- **Una factura que sorprenda:** cualquier recurso con costo por hora que quede prendido sin que el autor lo sepa.
- **Recursos creados a mano** (consola o MCP) que Terraform no conoce.
- **Claves de AWS guardadas** en el repo, en `.env`, en GitHub o en Astro: siempre credenciales temporales (sesión de `aws login`, OIDC, workload identity).
- El número de cuenta, nombres de buckets o ARNs **embebidos en el código**: salen de Terraform y de variables de entorno.
- Un repo que no se pueda levantar siguiendo el README (ahora: con una cuenta de AWS propia).

## 3. Restricciones

- **Cuenta de AWS:** dedicada a este proyecto, **suelta** (no se une a una organización: si lo hiciera, perdería los créditos del plan gratuito). Región **`us-east-2`**.
- **Identidad:** el autor entra con `aws login` y asume `AccountFullAccessRole` (no es root). Esa misma identidad usan Terraform y el MCP; no se crean usuarios nuevos.
- **Sin VPC propia ni NAT:** nada de lo que se crea necesita red privada.
- **Memoria de WSL:** sigue la regla actual (no correr Airflow + dbt sin el autor presente) hasta medir el consumo con dbt-athena, que debería ser mucho menor porque el cómputo pasa a Athena.
- **Versiones fijadas**, como en todo el proyecto: Terraform CLI, proveedores (`hashicorp/aws`, `astronomer/astro`), AWS CLI, `mcp-proxy-for-aws`, dbt-athena, PyAthena o la librería que se use.
- Python solo vía `uv`; scripts compatibles con bash 3.2 (Linux, macOS, WSL).

## 4. Enfoques considerados

### 4.1 Motor de transformación en AWS

| Enfoque | A favor | En contra | Decisión |
|---|---|---|---|
| **Athena engine v3 (Trino) + dbt-athena** | Estable, estándar de la industria; dbt-athena maneja Iceberg y `merge` de forma nativa, sin la materialización propia | Hay que reescribir los 17 modelos y los tests propios al SQL de Trino (sin `QUALIFY`, `::`, `try_cast` de DuckDB); el CI de dbt necesita AWS | **Elegido** |
| Athena con motor DuckDB (preview) | Mismo dialecto que hoy; el CI seguiría offline | En preview (AWS no lo recomienda para producción), sin vistas ni adaptador de dbt (habría que escribirlo), `MERGE` sin confirmar | Descartado; se revisa cuando salga de preview |
| dbt-duckdb en el worker contra Glue (lo armado en la Fase 10a) | Ya está escrito | El autor quiere sacar DuckDB y usar Athena | Descartado |

### 4.2 Airflow en la nube

| Enfoque | Costo | Decisión |
|---|---|---|
| **Airflow local contra AWS + Astro solo durante la prueba de 14 días** | US$0 fijo; la prueba trae créditos | **Elegido** |
| Astro siempre disponible, dormido por horario | Unos US$0,35/h despierto (a confirmar), unos US$10/mes con 1 h diaria | Descartado por costo; Terraform deja el horario para dormir configurado por si el autor lo quiere después |
| MWAA Serverless | Centavos (unos US$0,08 por hora de tarea) | Descartado: deja Astro, DAGs en YAML de DAG Factory y sin certeza sobre dbt/Cosmos |
| MWAA clásico, EC2 | US$190+/mes o mantenimiento propio | Descartado |

### 4.3 Tests y CI sin DuckDB

| Enfoque | Decisión |
|---|---|
| **PR sin AWS (unitarios, lint, `sqlfluff` Trino, `dbt parse`, `terraform validate`) + `main` contra Athena por OIDC** | **Elegido** |
| Solo sin AWS | Descartado: nunca se ejecutaría el SQL en el CI |
| Athena en todos los PR | Descartado: los PR de forks no pueden usar OIDC y es más lento |
| DuckDB solo para el CI | Descartado: otro dialecto, probaría otra cosa |
| Trino en Docker / LocalStack | Descartado: otro adaptador de dbt / plan pago |

### 4.4 Sinks

Se borran. El ADR-006 queda marcado como **retirado** (no se borra), con una línea que explica por qué y apunta a este diseño: en un portfolio suma mostrar por qué se descartó algo, y git guarda la historia igual.

## 5. Arquitectura resultante

```
 Fuentes                     ducto (YAML)                 AWS us-east-2                                    Consumo
 ───────                     ────────────                 ─────────────                                    ───────
 CSV producción (drop S3) ─┐                              S3 landing (crudo)
 API BCRA                 ─┼─► conectores ─► PyIceberg ─► bronze ──(dbt-athena / Athena v3)──► silver ──► gold ──► snapshot ──► Evidence (GitHub Pages)
 API EIA                  ─┤   + estado                   (Iceberg en S3, catálogo Glue)
 API Open-Meteo           ─┘   (ducto_meta en Glue)

 Orquestación: Airflow 3 local (Astro CLI) contra AWS; Astro en la nube solo en la prueba (workload identity → rol IAM)
 Infra: Terraform (S3, Glue, Athena, IAM, SSM Parameter Store, Budgets, OIDC de GitHub, Astro)
```

| Pieza | Antes (local) | Después |
|---|---|---|
| Object storage | MinIO (`caudal-minio`) | S3 |
| Catálogo Iceberg | Lakekeeper | Glue Data Catalog |
| Escritura bronze y `ducto_meta` | PyIceberg → Lakekeeper | PyIceberg → Glue |
| Transformación | dbt-duckdb + `iceberg_table` | dbt-athena (`table_type='iceberg'`, `merge` nativo) |
| Consultas ad hoc | DuckDB, Harlequin, UI de DuckDB | Athena (`scripts/dev/consultar.py` sobre Athena; la consola de Athena) |
| Snapshot del dashboard | DuckDB sobre el lakehouse | Athena |
| Secretos | `.env` | SSM Parameter Store, `SecureString` de nivel estándar (perfil `aws`); `.env` solo para variables no secretas y para correr local |
| Orquestación | Astro CLI local | Astro CLI local contra AWS; Astro en la nube durante la prueba |
| API simulada | En el compose, fuente y receptor | Solo para tests del conector REST, fuera de cualquier compose del lakehouse |

**Se retiran:** `infra/local/` (compose y bootstrap del lakehouse), el alias `caudal-minio`, `scripts/setup/configure-hosts.sh`, `scripts/dev/harlequin.sh`, `scripts/dev/duckdb_ui.*`, la materialización `iceberg_table`, el target `ci` sobre DuckDB y sus fixtures en DuckDB (los CSV de `seeds/ci/` se conservan para Athena), `poc/` y `tests/poc/`, `ducto/io/gold.py`, el perfil `local`, y las dependencias `duckdb` y `dbt-duckdb`. Los scripts `levantar.sh`, `bajar.sh` y `verificar-entorno.sh` se adaptan (ya no levantan el lakehouse; verifican AWS CLI, sesión, Terraform y Astro CLI). Evidence sigue usando DuckDB por dentro para leer el snapshot: eso no cambia.

**Sobre el perfil `local`:** desaparece como lakehouse local. Si al builder le conviene un perfil para "correr desde la PC contra AWS" distinto de "correr en Astro", lo puede definir (por ejemplo, con secretos desde `.env` en vez de Parameter Store); la regla de "nada de hosts ni rutas en el código" se mantiene.

## 6. Infraestructura con Terraform

**Ubicación:** `infra/aws/`. Organización interna (stacks, módulos) a criterio del builder, con dos condiciones: el **estado remoto en S3 con bloqueo nativo** (sin DynamoDB) y un arranque documentado para crear el bucket del estado (el huevo y la gallina).

**Recursos:**

- **S3:** buckets para landing, drop de archivos de origen (hoy `landing-drop`), lake (datos Iceberg) y resultados de Athena. Bloqueo de acceso público, cifrado, versionado donde tenga sentido. Como los nombres de bucket son globales, llevan un sufijo (por ejemplo, el número de cuenta o uno al azar) y **los YAML y perfiles los toman de variables de entorno**, no fijos (hoy `energia_drop.yaml` dice `bucket: landing-drop`).
- **Vencimiento en S3:** resultados de Athena a los pocos días; un prefijo o bucket de tests que se limpia solo, por si un test de integración se corta.
- **Glue:** bases `bronze`, `silver`, `gold`, `ducto_meta` (y las de CI, ver sección 8). Las tablas las crean PyIceberg y dbt, no Terraform.
- **Athena:** workgroup del proyecto con configuración forzada, ubicación de resultados y **límite de bytes leídos por consulta**; workgroup o configuración propia para el CI.
- **SSM Parameter Store** (decisión del autor, en lugar de Secrets Manager, que cobra US$0,40 por secreto y por mes): parámetro `SecureString` de nivel estándar para `EIA_API_KEY` (gratis, cifrado con la clave administrada por AWS). Terraform crea el parámetro con un valor de relleno e ignora cambios de valor; el valor real lo carga el autor. `MOCK_API_TOKEN` ya no hace falta en AWS. El resolver de la Fase 10a (`ducto/secrets/resolver.py`, hoy sobre Secrets Manager) se cambia a Parameter Store (`ssm:GetParameter` con descifrado), con sus tests, el permiso de IAM y el proveedor de secretos del perfil `aws`.
- **IAM:**
  - Rol de **OIDC de GitHub** para el CI de `main`, acotado a este repo y a la rama `main`, con permisos mínimos sobre las bases y buckets de CI.
  - Rol para el **deployment de Astro** (workload identity), con permisos de ejecución del pipeline: S3, Glue, Athena y lectura del secreto.
  - La política de ejecución del pipeline se reutiliza entre el rol de Astro y lo que use Airflow local.
- **Presupuesto:** AWS Budgets mensual con alertas por email (monto y email por variable, fuera del repo). Monto sugerido por Claude: US$10/mes, con avisos al 50 %, 80 % y 100 %.
- **Etiquetas por defecto** en el proveedor (`project = caudal-lakehouse`, etc.).
- **Astro** (proveedor `astronomer/astro`): workspace y deployment de desarrollo, con el rol IAM asociado y **horario para dormir**. El token de la API de Astro va en `.env`, nunca en el repo. Este stack se aplica **solo en la última parte** y se destruye al terminar la prueba.

**Reglas operativas:**

- Todo cambio en AWS pasa por Terraform. El MCP de AWS se usa para **leer y verificar** (estado de recursos, costos, consultas a Athena, logs), no para crear ni modificar.
- Cada `terraform apply` que cree o cambie recursos se le muestra al autor (el `plan`) antes de correrlo.
- **Qué hace Claude solo y qué no** (decisión del autor):
  - **Con el autor presente:** todo `terraform apply` y `destroy`, Airflow local contra AWS (por la memoria de WSL) y todo lo de Astro.
  - **Solo, sin el autor:** lo que cuesta centavos y no deja nada prendido: recargar datos, `ducto run`, `dbt build` en Athena, tests de integración (bases temporales que se borran) y el CI de `main`. Con esto, las partes C y D pueden avanzar solas después del `apply` de la parte B, salvo cuando necesiten un `apply` nuevo.
- `terraform fmt -check` y `terraform validate` en el CI de cada PR; `tflint` u otros a criterio del builder.

## 7. Ingesta y transformación en AWS

- **PyIceberg contra Glue.** Ya existe soporte SigV4 para el endpoint Iceberg REST de Glue (Fase 10a, probado solo hasta el 403 con claves falsas). El builder decide en una **prueba corta al inicio de la parte C** si sigue con el endpoint REST o pasa al catálogo `glue` nativo de PyIceberg; el criterio es que Athena vea las tablas como Iceberg y que dbt-athena pueda leerlas.
- **Credenciales:** la cadena estándar de AWS (sesión de `aws login` en la PC; OIDC en GitHub; workload identity en Astro). Hay que verificar que la versión fijada de boto3/botocore entienda las credenciales de `aws login`, y cómo llegan al contenedor de Airflow local (por ejemplo, montando `~/.aws` en solo lectura con `AWS_PROFILE`).
- **dbt-athena:** silver incremental con `merge` sobre Iceberg y gold como tablas Iceberg; contratos de gold, tests genéricos propios (`no_negativo`, `positivo`, unicidad compuesta) y los 3 tests puntuales traducidos a Trino. El `generate_schema_name` propio se revisa contra las bases de Glue.
- **Datos:** se vuelven a cargar desde las fuentes: BCRA, EIA y Open-Meteo con `ducto run source`. Producción 2018-2023: el portal de energía estaba caído y los CSV salieron de Internet Archive, así que **antes de retirar el stack local se copian los CSV de `landing-drop` (MinIO) al bucket de drop en S3**; `scripts.energia.descargar_produccion` pasa a subir a S3.
- **Encadenamiento en Airflow:** los Assets de bronze y gold siguen igual; Cosmos renderiza dbt-athena. Al quitar los sinks, los Assets `gold.*` quedan publicados sin consumidores (sirven de documentación del linaje; el builder puede quitarlos si molestan).

## 8. Tests y CI

| Capa | Hoy | Después |
|---|---|---|
| Unitarios | ~390, sin infraestructura | Igual, menos los de sinks (`test_sink_*`, `test_spec_sinks`, `test_gold`) y `test_iceberg_table_contract`; más los del perfil `aws`, el snapshot vía Athena (AWS simulado) y lo nuevo |
| dbt | `seed` + `build` en DuckDB, target `ci` | Mismos CSV y tests, en Athena, en bases `ci_*` de Glue (target de CI de dbt-athena) |
| Integración | Contra el compose | Contra la cuenta de AWS, en bases de Glue temporales con sufijo al azar y borradas al terminar; API simulada levantada aparte (Docker o dentro de pytest, a criterio del builder) |
| DAGs | En el contenedor de Astro | Igual |
| PoC | Contra el compose | Se borran |

**CI en GitHub Actions:**

- **Cada PR (sin AWS):** `ruff`, tests unitarios, `ducto validate` y `ducto schema --check`, `sqlfluff` con dialecto Trino (o Athena) y templater de dbt, `dbt parse`, `terraform fmt -check` y `terraform validate`.
- **Push a `main` y a mano (`workflow_dispatch`):** lo anterior más `dbt seed` + `dbt build` en Athena por OIDC. Costo estimado: menos de un centavo por corrida (unas 90 consultas con el mínimo de 10 MB); 3 a 6 minutos.
- **Integración:** a mano, en local. Sumarla al CI de `main` queda a criterio del builder, si es barato y estable.

## 9. MCP de AWS en WSL

- Instalar en WSL, con versiones fijadas: AWS CLI v2 (con soporte de `aws login`), Terraform CLI y el proxy `mcp-proxy-for-aws`.
- `aws login` en WSL con el mismo perfil y región que en Windows (`default`, `us-east-2`). No se copian credenciales desde Windows.
- Registrar el MCP en Claude Code de WSL apuntando al mismo endpoint que usa Windows (`https://aws-mcp.us-east-1.api.aws/mcp`), en la configuración del usuario, no en el repo.
- Primera verificación por el MCP: confirmar la identidad (`sts get-caller-identity`) y quién puede asumir `AccountFullAccessRole`.
- El procedimiento queda documentado en la guía de entorno.

## 10. Partes y orden

Cada parte tiene su propio plan detallado (TDD, commits chicos), escrito al empezarla.

| Parte | Contenido | AWS | Depende de |
|---|---|---|---|
| **A. Sin sinks** | Borrar sinks, dead letter, huella, `run sink`, `dead-letter`, DAGs de sink, `kind: sink` del JSON Schema, conexiones `partner_*`, receptor de la API simulada, tests y docs; la página *Salud* del dashboard pierde sinks y dead letter (y el snapshot, esas consultas); ADR-006 retirado; ADR-002 y ADR-004 ajustados | No | — |
| **B. Base en AWS** | Herramientas y MCP en WSL; Terraform: estado remoto, S3, Glue, Athena, IAM (sin Astro), Parameter Store, presupuesto, OIDC de GitHub | Sí | — |
| **C. Lakehouse en AWS** | Prueba de PyIceberg + Glue + Athena; perfiles y YAML con buckets por variable; dbt-athena y reescritura de modelos y tests; recarga de datos; integración contra AWS; retiro del stack local, de DuckDB y de la PoC; Airflow local contra AWS | Sí | A, B |
| **D. CI, dashboard y documentación** | CI nuevo (PR sin AWS, `main` con Athena); snapshot y `consultar.py` sobre Athena; actualización de `docs/`, README, `CLAUDE.md` y ADRs | Sí | C |
| **E. Astro en la nube** | Verificar primero que la prueba gratuita permita asociar un rol IAM propio (workload identity); stack de Terraform de Astro (workspace, deployment, rol IAM con workload identity, horario para dormir), `astro deploy`, corrida real, evidencia para el portfolio, `terraform destroy` del stack de Astro | Sí, con costo | C, D |

La prueba gratuita de Astro (14 días) se activa **recién al empezar la parte E**.

## 11. Documentación y ADRs

- **Nuevos ADRs:**
  - Athena v3 + dbt-athena sobre Glue; reemplaza al 001 y al 003. Deja anotado el motor DuckDB de Athena para revisar cuando salga de preview.
  - Terraform, cuenta aislada y barandas de costo.
  - Airflow local + Astro temporal; ajusta al 005.
  - CI sin AWS en PR y con Athena en `main`; reemplaza al 008 (puede ir junto con el primero).
- **Ajustados:** 002 (ducto solo de ingesta), 004 (`ducto_meta` sin dead letter), 006 (retirado).
- `docs/` (recorrido, glosario, decisiones clave, guías), README y `CLAUDE.md` se actualizan **en el mismo commit** que el cambio que los contradice, como pide `CLAUDE.md`. La guía `agregar-un-destino.md` se borra y `levantar-y-testear.md` se reescribe para AWS.
- `docs/PLAN.md` suma las partes A a E como fases nuevas (o como Fase 10b reescrita, a criterio del builder) y marca el objetivo de sinks como retirado.

## 12. Riesgos

| Riesgo | Mitigación |
|---|---|
| Costo de Astro si queda despierto | Se crea solo en la parte E, con horario para dormir, y se destruye al terminar la prueba |
| Costo de AWS por error (consulta enorme, recurso olvidado) | Presupuesto con alertas, límite por consulta en el workgroup, vencimiento en S3, todo en Terraform; el MCP no crea recursos |
| PyIceberg + Glue + Athena no se entienden (tipo de tabla, delegación de credenciales, Lake Formation) | Prueba corta al inicio de la parte C, antes de reescribir nada; alternativa: catálogo `glue` nativo de PyIceberg |
| Diferencias de SQL al reescribir a Trino | Mismos tests de datos y contratos; `sqlfluff` en PR; build en Athena en `main` |
| Credenciales de `aws login` en Airflow local o en botocore | Verificarlo al principio de la parte C; alternativa: credenciales temporales exportadas por `aws configure export-credentials` |
| Recursos creados a mano (drift) | Regla: cambios solo por Terraform; `terraform plan` sin cambios como verificación de cierre de cada parte |

## 13. Qué decidió el autor y qué queda al builder

**Decidió el autor:**

- Quitar los sinks y su rastro.
- Lakehouse en AWS con S3, Glue y **Athena engine v3**; sin DuckDB, MinIO ni Lakekeeper.
- Mismo repo, cuenta de AWS aparte (sin Organizations).
- Terraform para toda la infraestructura, incluido Astro.
- **Airflow local contra AWS + Astro solo durante la prueba.**
- Usar su identidad actual (`AccountFullAccessRole` vía `aws login`) para Terraform y el MCP.
- SSM Parameter Store en lugar de Secrets Manager.
- Qué hace Claude solo en AWS y qué no (sección 6, reglas operativas).
- Postergar la documentación de `ducto` por dentro (diseño y plan del 2026-12-07, rama `docs-ducto`): se rehace al final, sin sinks y con corridas en AWS. La parte A arranca en una rama nueva.

**Propuso Claude (el autor puede corregir):**

- ADR-006 retirado en vez de borrado.
- Región `us-east-2` (la que ya usa el autor).
- CI: PR sin AWS + `main` con Athena por OIDC; `sqlfluff` con dialecto Trino.
- Presupuesto de US$10/mes con alertas al 50/80/100 %.
- MCP solo para leer y verificar; cambios únicamente por Terraform, mostrando el `plan` antes de cada `apply`.
- Borrar `poc/` y sus tests.
- El orden de las partes A a E.

**Queda al builder:**

- Organización interna de `infra/aws/` (stacks, módulos, nombres) y el arranque del estado remoto.
- Versiones exactas (fijadas) de Terraform, proveedores, AWS CLI, proxy del MCP, dbt-athena y librerías.
- Catálogo de PyIceberg: endpoint REST de Glue o catálogo `glue` nativo (según la prueba de la parte C).
- Cómo llegan las credenciales a Airflow local; perfiles de `ducto` para PC y para Astro.
- Cómo se levanta la API simulada en los tests.
- Detalle del límite de bytes por consulta y de las reglas de vencimiento.
- Si los Assets `gold.*` se conservan sin consumidores.
