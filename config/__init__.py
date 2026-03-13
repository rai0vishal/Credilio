"""
Credilio project configuration package.

This module ensures the Celery app is loaded when Django starts,
so that the ``@shared_task`` decorator uses this app instance.
"""

from .celery import app as celery_app

__all__ = ("celery_app",)
