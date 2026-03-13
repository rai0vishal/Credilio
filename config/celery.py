"""
Celery application configuration for the Credilio project.

This module initialises the Celery app, binds it to the Django settings,
and enables automatic task discovery across all installed Django apps.

Usage
-----
Start the worker with::

    celery -A config worker --loglevel=info
"""

import os

from celery import Celery

# Ensure Django settings are available before Celery touches anything.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.base")

app = Celery("credilio")

# Pull all CELERY_* settings from Django settings, using the "CELERY_" prefix.
app.config_from_object("django.conf:settings", namespace="CELERY")

# Auto-discover tasks.py in every installed app under apps/.
app.autodiscover_tasks()


@app.task(bind=True, ignore_result=True)
def debug_task(self):
    """Simple task for smoke-testing the Celery worker."""
    print(f"Request: {self.request!r}")
