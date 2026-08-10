FROM python:3.12-slim@sha256:229a2c5bfa27522db7815ea81f9bed70af17ccb9de9fc7ad142b1877b5830d36

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Only the Postgres driver is installed; everything else is the standard library.
COPY requirements.txt ./
# Use an exact current installer for the build, then remove it from the runtime.
# The service never installs packages after the image is built.
RUN python -m pip install --no-cache-dir --upgrade pip==26.2.1 \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && python -m pip uninstall --yes pip

RUN groupadd --system --gid 10001 pipeline \
    && useradd --system --uid 10001 --gid pipeline --home-dir /app --shell /usr/sbin/nologin pipeline

COPY --chown=pipeline:pipeline . .

EXPOSE 8099

USER 10001:10001

# The entrypoint migrates the schema, runs one offline ingest and transform pass
# over the seed data, then serves the read API and dashboard.
ENTRYPOINT ["scripts/entrypoint.sh"]
