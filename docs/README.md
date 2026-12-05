# Documentación de caudal-lakehouse

Esta documentación es para quien quiere entender **cómo funciona** el proyecto y **por qué se armó así**. Está pensada para un data engineer junior o semi-senior que llega sin haber visto el código. El [README](../README.md) es la entrada rápida; acá está el detalle.

Al terminar el recorrido vas a saber:

- qué servicios hay, para qué sirve cada uno y dónde corre;
- por dónde pasa un dato, desde un CSV público hasta un dashboard, y cómo se ve en cada capa;
- cómo están organizadas las tablas (medallion sobre Iceberg, con dbt y DuckDB) y qué representa una fila de cada una;
- cómo Airflow encadena todo sin DAGs escritos a mano;
- qué decisiones se tomaron, qué alternativas se descartaron y qué cuestan.

## Recorrido

Las páginas van de lo general a lo particular. Leídas en orden llevan unos 45 minutos.

| # | Página | Qué responde | Minutos |
|---|---|---|---|
| 1 | [Panorama](01-panorama.md) | ¿Qué problema resuelve? ¿Qué servicios usa y dónde corre cada uno? | 6 |
| 2 | [Recorrido de un dato](02-recorrido-de-un-dato.md) | ¿Cómo se ve un mismo dato real en landing, bronze, silver y gold? | 8 |
| 3 | [Lakehouse y medallion](03-lakehouse-medallion.md) | ¿Qué es Iceberg? ¿Qué guarda cada capa y quién la escribe? ¿Cómo escribe dbt en Iceberg? | 7 |
| 4 | [Modelo de datos](04-modelo-de-datos.md) | ¿Qué tablas hay y qué es una fila de cada una? ¿Cómo es el esquema estrella de gold? | 7 |
| 5 | [Orquestación](05-orquestacion.md) | ¿Cómo se generan los DAGs y cómo se disparan unos a otros? | 6 |
| 6 | [Decisiones clave](06-decisiones-clave.md) | ¿Por qué así y no de otra forma? ¿Qué cuesta cada decisión? | 11 |

Cualquier término que no conozcas (Iceberg, Asset, huella, merge…) está en el [glosario](glosario.md), y las páginas lo enlazan la primera vez que aparece.

## Guías

Para poner las manos en el proyecto:

| Guía | Para qué |
|---|---|
| [Levantar y testear](guias/levantar-y-testear.md) | Ubuntu, macOS o WSL2: preparar la máquina, levantar todo, cargar los datos, mirarlos, correr los tests y resolver problemas comunes |
| [Agregar una fuente](guias/agregar-una-fuente.md) | Una fuente nueva con dos archivos YAML, sin Python |
| [Agregar un destino](guias/agregar-un-destino.md) | Un sink nuevo (archivo o API) con dos archivos YAML |

## Registro histórico

Estas páginas resumen y enlazan. El registro completo, con fechas, mediciones y el detalle de cada decisión, está en:

- **[Decisiones de arquitectura](adr/README.md):** los 8 ADR y las notas de cada fase, con lo que se decidió durante la construcción y lo que quedó pendiente.
- **[Roadmap](PLAN.md):** las fases del proyecto y su estado.
- **Diseño original:** `docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md`. En `docs/superpowers/` están también los diseños y planes de trabajo de cada fase: son material de trabajo, no hace falta leerlos para entender el proyecto.
