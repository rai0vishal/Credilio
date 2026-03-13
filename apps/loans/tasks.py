"""
Celery tasks for Loan data ingestion.

Reads loan records parsed from Excel and bulk-upserts them into
PostgreSQL, using ``loan_id`` as the natural key for idempotency.
"""

import logging

from celery import shared_task
from django.db import IntegrityError, transaction

from apps.customers.models import Customer
from apps.ingestion.parsers import parse_loan_data
from apps.loans.models import Loan

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    name="loans.ingest_loan_data",
    max_retries=3,
    default_retry_delay=30,
    acks_late=True,
)
def ingest_loan_data(self, file_path: str, previous_result: dict | None = None) -> dict:
    """
    Ingest loans from an Excel file into the database.

    **Idempotency**: Uses ``update_or_create`` keyed on ``loan_id``
    from the Excel file. Re-running the same file will update existing
    records rather than creating duplicates.

    **Dependency**: Customer records must exist before loan ingestion.
    Rows referencing a non-existent ``customer_id`` are skipped and
    logged.

    Parameters
    ----------
    file_path : str
        Absolute path to ``loan_data.xlsx``.
    previous_result : dict, optional
        Result from a preceding chained task (e.g., customer ingestion).
        Accepted but not used — allows this task to be chained safely.

    Returns
    -------
    dict
        Summary with counts of created, updated, skipped, and errored rows.
    """
    if previous_result:
        logger.info(
            "[Task %s] Received upstream result: %s",
            self.request.id,
            previous_result,
        )
    logger.info(
        "[Task %s] Starting loan data ingestion from %s",
        self.request.id,
        file_path,
    )

    try:
        records = parse_loan_data(file_path)
    except (FileNotFoundError, ValueError) as exc:
        logger.error("[Task %s] Parsing failed: %s", self.request.id, exc)
        raise self.retry(exc=exc)

    # Pre-fetch existing customer IDs for FK validation
    existing_customer_ids = set(
        Customer.objects.values_list("customer_id", flat=True)
    )

    created = 0
    updated = 0
    skipped = 0
    errors = []

    for idx, record in enumerate(records, start=1):
        try:
            loan_id = int(record.pop("loan_id"))
            customer_id = int(record.pop("customer_id"))

            # Verify the FK exists
            if customer_id not in existing_customer_ids:
                skipped += 1
                errors.append({
                    "row": idx,
                    "error": f"Customer {customer_id} does not exist",
                })
                logger.warning(
                    "[Task %s] Row %d skipped: Customer %d not found",
                    self.request.id,
                    idx,
                    customer_id,
                )
                continue

            # Mark all ingested loans as approved (they are historical)
            record["is_approved"] = True
            record["customer_id"] = customer_id

            with transaction.atomic():
                _, was_created = Loan.objects.update_or_create(
                    loan_id=loan_id,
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
        "errors": errors[:20],
    }
    logger.info(
        "[Task %s] Loan ingestion complete — "
        "created=%d, updated=%d, skipped=%d",
        self.request.id,
        created,
        updated,
        skipped,
    )
    return summary
