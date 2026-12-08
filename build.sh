#!/usr/bin/env bash
set -o errexit

python -m pip install --upgrade pip
pip install -r requirements.txt

# Gera a migração inicial do app caso o repositório ainda não a contenha.
# Depois, as migrações são aplicadas ao PostgreSQL do Render.
python manage.py makemigrations gestao --noinput
python manage.py collectstatic --no-input
python manage.py migrate --noinput
