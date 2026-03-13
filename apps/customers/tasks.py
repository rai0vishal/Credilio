"""
Celery tasks for Customer data ingestion.

Reads customer records parsed from Excel and bulk-upserts them into
PostgreSQL, using ``phone_number`` as the natural key for idempotency.
"""

import logging

from celery import shared_task
from django.db import IntegrityError, transaction

from apps.customers.models import Customer
from apps.ingestion.parsers import parse_customer_data

logger = logging.getLogger(__name__)

BATCH_SIZE = 500


@shared_task(
    bind=True,
    name="customers.ingest_customer_data",
    max_retries=3,
    default_retry_delay=30,
    acks_late=True,
)
def ingest_customer_data(self, file_path: str) -> dict:
    """
    Ingest customers from an Excel file into the database.

    **Idempotency**: Uses ``update_or_create`` keyed on ``customer_id``
    from the Excel file. Re-running the same file will update existing
    records rather than creating duplicates.

    Parameters
    ----------
    file_path : str
        Absolute path to ``customer_data.xlsx``.

    Returns
    -------
    dict
        Summary with counts of created, updated, skipped, and errored rows.
    """
    logger.info(
        "[Task %s] Starting customer data ingestion from %s",
        self.request.id,
        file_path,
    )

    try:
        records = parse_customer_data(file_path)
    except (FileNotFoundError, ValueError) as exc:
        logger.error("[Task %s] Parsing failed: %s", self.request.id, exc)
        raise self.retry(exc=exc)

    created = 0
    updated = 0
    skipped = 0
    errors = []

    for idx, record in enumerate(records, start=1):
        try:
            customer_id = int(record.pop("customer_id"))
            with transaction.atomic():
                _, was_created = Customer.objects.update_or_create(
                    customer_id=customer_id,
                    defaults=record,
                )
            if was_created:
                created += 1
            else:
                updated += 1
        except (IntegrityError, ValueError, TypeError) as exc:
            skipped += 1
            errors.append({"row": idx, "error": str(exc)})
            logger.warning(
                "[Task %s] Row %d skipped: %s", self.request.id, idx, exc,
            )

    summary = {
        "task_id": self.request.id,
        "file": file_path,
        "total_parsed": len(records),
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors[:20],  # Cap error detail to avoid huge payloads
    }
    logger.info(
        "[Task %s] Customer ingestion complete — "
        "created=%d, updated=%d, skipped=%d",
        self.request.id,
        created,
        updated,
        skipped,
    )
    return summary
