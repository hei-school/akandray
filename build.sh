#!/usr/bin/env bash
# Script de construction (Render ou tout hébergeur) : dépendances, fichiers statiques, migrations.
set -o errexit
pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input
