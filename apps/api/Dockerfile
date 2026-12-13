# Locked, hash-checked dependencies; runs as a non-root user. Built and run locally on 2026-12-11 (docs/release-readiness.md).
FROM python:3.14-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
COPY requirements.txt .
RUN /opt/venv/bin/pip install --require-hashes -r requirements.txt

FROM python:3.14-slim
ENV PATH=/opt/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --system --uid 10001 --no-create-home app
WORKDIR /srv
COPY --from=build /opt/venv /opt/venv
COPY src ./src
COPY alembic.ini ./
COPY migrations ./migrations
USER app
EXPOSE 8000
# The app never migrates at start: replicas would race. Railway runs `alembic upgrade head` once per deploy, in
# its own container from this image, before the new version starts (`preDeployCommand` in railway.json); if it
# fails, the deploy does not proceed.
CMD ["sh", "-c", "exec fastapi run src/main.py --host 0.0.0.0 --port ${PORT:-8000}"]
