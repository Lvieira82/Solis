#!/usr/bin/env bash
set -o errexit

python -m pip install --upgrade pip
pip install -r requirements.txt

# Confere se os arquivos de migração versionados correspondem aos models.
# Não cria migrações automaticamente no servidor de produção.
python manage.py makemigrations --check --dry-run

python manage.py collectstatic --no-input

# Aplica as migrações no PostgreSQL configurado no Render.
python manage.py migrate --noinput
