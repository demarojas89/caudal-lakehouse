# API simulada de caudal-lakehouse (ver mock_api/app.py).
FROM python:3.12.16-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY __init__.py app.py mock_api/
EXPOSE 8000
CMD ["uvicorn", "mock_api.app:create_app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8000"]
