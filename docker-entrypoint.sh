#!/bin/bash
set -e

echo "Waiting for PostgreSQL database at ${POSTGRES_HOST}:${POSTGRES_PORT}..."

# Wait for PostgreSQL to be ready before continuing
while ! nc -z $POSTGRES_HOST $POSTGRES_PORT; do
  sleep 0.5
done

echo "PostgreSQL started successfully."

# In a multi-container setup (web + worker), only the web container should run migrations
if [ "$1" = 'gunicorn' ]; then
    echo "Running database migrations..."
    python manage.py migrate --noinput

    echo "Collecting static files..."
    python manage.py collectstatic --noinput
fi

echo "Starting original command: $@"
exec "$@"
