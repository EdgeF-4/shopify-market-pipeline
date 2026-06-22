FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Only the Postgres driver is installed; everything else is the standard library.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN chmod +x scripts/entrypoint.sh

EXPOSE 8099

# The entrypoint migrates the schema, runs one offline ingest and transform pass
# over the seed data, then serves the read API and dashboard.
ENTRYPOINT ["scripts/entrypoint.sh"]
