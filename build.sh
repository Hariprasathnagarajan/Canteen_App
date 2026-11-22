#!/usr/bin/env bash
# Exit immediately if a command exits with a non-zero status
set -o errexit

echo ">>> Installing Python dependencies..."
pip install -r requirements.txt

echo ">>> Running database migrations..."
python canteen_backend/manage.py migrate --noinput

echo ">>> Ensuring bootstrap super admin (skipped when DJANGO_SUPERUSER_* is unset)..."
python canteen_backend/manage.py bootstrap_superadmin

echo ">>> Verifying database connection and schema..."
python canteen_backend/manage.py verify_database

echo ">>> Collecting static files..."
python canteen_backend/manage.py collectstatic --no-input

echo ">>> Build completed successfully!"
