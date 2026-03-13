"""
Master ingestion tasks for the Credilio data pipeline.

Provides a single entry-point task that orchestrates the ingestion of
both ``customer_data.xlsx`` and ``loan_data.xlsx`` in the correct order
(customers first, then loans — because loans have a FK dependency).

This module also exposes individual dispatch helpers for triggering
each ingestion independently.
"""

import logging

from celery import chain, shared_task
from django.conf import settings

from apps.customers.tasks import ingest_customer_data
from apps.loans.tasks import ingest_loan_data

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    name="ingestion.ingest_all_data",
    ignore_result=False,
)
def ingest_all_data(
    self,
    customer_file: str | None = None,
    loan_file: str | None = None,
) -> dict:
    """
    Orchestrate full data ingestion: customers first, then loans.

    Uses a Celery **chain** to guarantee ordering — the loan task only
    starts after the customer task succeeds. This ensures FK integrity.

    Parameters
    ----------
    customer_file : str, optional
        Path to the customer Excel file.
        Defaults to ``<DATA_DIR>/customer_data.xlsx``.
    loan_file : str, optional
        Path to the loan Excel file.
        Defaults to ``<DATA_DIR>/loan_data.xlsx``.

    Returns
    -------
    dict
        Metadata about the dispatched chain.
    """
    data_dir = getattr(settings, "DATA_DIR", settings.BASE_DIR / "data")
    customer_file = customer_file or str(data_dir / "customer_data.xlsx")
    loan_file = loan_file or str(data_dir / "loan_data.xlsx")

    logger.info(
        "[Task %s] Dispatching ingestion chain — customers: %s, loans: %s",
        self.request.id,
        customer_file,
        loan_file,
    )

    # Chain guarantees: customers complete → then loans start.
    # Use .si() (immutable signature) for the loan task so the
    # customer result is NOT injected as a positional arg.
    workflow = chain(
        ingest_customer_data.s(customer_file),
        ingest_loan_data.si(loan_file),
    )
    result = workflow.apply_async()

    return {
        "master_task_id": self.request.id,
        "chain_id": str(result.id),
        "customer_file": customer_file,
        "loan_file": loan_file,
        "status": "dispatched",
    }
