#!/bin/sh
# Sauvegarde immédiate (en plus de la sauvegarde quotidienne automatique).
set -e
. ./.env
F="backups/comptabilite_$(date +%Y%m%d_%H%M%S)_manuel.dump"
docker compose exec -T db pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "$F"
echo "Sauvegarde créée : $F"
