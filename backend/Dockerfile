FROM python:3.12-slim
COPY backend /app/backend
COPY edge /app/edge
WORKDIR /app/backend
RUN --mount=type=secret,id=registry_ca \
    if [ -f /run/secrets/registry_ca ]; then export PIP_CERT=/run/secrets/registry_ca; fi; \
    pip install --no-cache-dir -r requirements.txt -r ../edge/requirements.txt && useradd --create-home dinepilot && chmod -R a+rX /app
ENV PYTHONPATH=/app
USER dinepilot
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
