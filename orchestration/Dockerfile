# Imagen de Airflow 3 (Astro Runtime) + un venv propio con ducto y dbt.
# El runtime trae Python 3.14; el proyecto está probado en 3.12, así que ducto y dbt se
# instalan aparte, desde el lock exportado por scripts/orquestacion/preparar.sh.
FROM astrocrpublic.azurecr.io/runtime:3.4-1

COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /bin/uv

ENV CAUDAL_VENV=/opt/caudal_venv \
    CAUDAL_PROJECT_DIR=/usr/local/airflow/include/caudal \
    UV_PYTHON_INSTALL_DIR=/opt/uv-python

USER root
RUN uv venv "$CAUDAL_VENV" --python 3.12 \
    && uv pip install --python "$CAUDAL_VENV" \
        -r include/caudal/requirements.lock include/caudal/dist/*.whl \
    && chmod -R a+rX /opt/uv-python "$CAUDAL_VENV"
USER astro
