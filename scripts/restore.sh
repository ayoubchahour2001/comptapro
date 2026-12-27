#!/bin/sh
# Restauration d'une sauvegarde PostgreSQL (procédure §23).
# Usage : ./scripts/restore.sh backups/comptabilite_AAAAMMJJ_HHMMSS.dump
set -e
FILE="$1"
[ -f "$FILE" ] || { echo "Usage : $0 backups/fichier.dump"; exit 1; }
. ./.env
echo "ATTENTION : la base « $POSTGRES_DB » va être remplacée par $FILE."
printf "Taper RESTAURER pour confirmer : "
read -r ok
[ "$ok" = "RESTAURER" ] || { echo "Annulé."; exit 1; }
docker compose stop backend
docker compose exec -T db pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner < "$FILE"
docker compose start backend
echo "Restauration terminée."
