"""
Loan creation service.

Handles the business logic for creating a loan after eligibility
has been confirmed.  Keeps the view layer thin.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from django.db import transaction

from apps.customers.models import Customer
from apps.loans.eligibility import LoanEligibilityService
from apps.loans.models import Loan

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LoanCreationResult:
    """Outcome of a loan creation attempt."""

    loan_id: int | None
    customer_id: int
    approved: bool
    message: str
    monthly_installment: Decimal | None


class LoanCreationService:
    """
    Orchestrates loan creation: eligibility check → persist loan →
    update customer debt.
    """

    def __init__(self) -> None:
        self._eligibility = LoanEligibilityService()

    def create_loan(
        self,
        customer_id: int,
        loan_amount: Decimal,
        interest_rate: Decimal,
        tenure: int,
    ) -> LoanCreationResult:
        """
        Attempt to create a loan for the given customer.

        Runs eligibility first.  If approved, creates the ``Loan``
        record and updates the customer's ``current_debt`` within
        an atomic transaction.
        """
        # --- 1. Eligibility -----------------------------------------------
        result = self._eligibility.check_eligibility(
            customer_id=customer_id,
            loan_amount=loan_amount,
            interest_rate=interest_rate,
            tenure=tenure,
        )

        if not result.approved:
            return LoanCreationResult(
                loan_id=None,
                customer_id=customer_id,
                approved=False,
                message="; ".join(result.rejection_reasons),
                monthly_installment=None,
            )

        # --- 2. Persist loan + update debt atomically ---------------------
        today = date.today()
        end_date = today + relativedelta(months=tenure)

        with transaction.atomic():
            loan = Loan.objects.create(
                customer_id=customer_id,
                loan_amount=loan_amount,
                tenure=tenure,
                interest_rate=result.corrected_interest_rate,
                monthly_installment=result.monthly_installment,
                start_date=today,
                end_date=end_date,
                is_approved=True,
            )

            # Update denormalised current_debt on Customer
            Customer.objects.filter(customer_id=customer_id).update(
                current_debt=Customer.objects.get(
                    customer_id=customer_id,
                ).current_debt + result.monthly_installment,
            )

        logger.info(
            "Loan %d created for customer %d — ₹%s @ %s%% for %dm",
            loan.loan_id,
            customer_id,
            loan_amount,
            result.corrected_interest_rate,
            tenure,
        )

        return LoanCreationResult(
            loan_id=loan.loan_id,
            customer_id=customer_id,
            approved=True,
            message="Loan approved and created successfully.",
            monthly_installment=result.monthly_installment,
        )
