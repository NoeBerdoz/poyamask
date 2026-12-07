# The backend for Cloud Run (#64). Build and deploy steps: docs/gcp-setup.md.
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md params.yaml ./
COPY src ./src
# Include registry access and signing while leaving out local inference and development tools.
RUN uv sync --locked --no-default-groups --group model-delivery --no-cache

# Cloud Run sends requests to every interface of the container, on the port it gives in PORT.
ENV PII_BACKEND_HOST=0.0.0.0
CMD ["/app/.venv/bin/python", "-m", "pii_pseudonymizer.backend"]
