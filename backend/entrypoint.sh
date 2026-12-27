#!/bin/sh
set -e

# Attendre PostgreSQL
python - <<'PY'
import os, time, psycopg
for i in range(60):
    try:
        psycopg.connect(
            host=os.environ.get("POSTGRES_HOST", "db"), port=os.environ.get("POSTGRES_PORT", "5432"),
            dbname=os.environ["POSTGRES_DB"], user=os.environ["POSTGRES_USER"],
            password=os.environ["POSTGRES_PASSWORD"], connect_timeout=2,
        ).close()
        break
    except Exception:
        print("En attente de PostgreSQL…", flush=True)
        time.sleep(2)
else:
    raise SystemExit("PostgreSQL injoignable.")
PY

python manage.py migrate --noinput
python manage.py collectstatic --noinput >/dev/null
python manage.py load_cgnc
python manage.py bootstrap_admin

exec "$@"
