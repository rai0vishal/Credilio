"""
Loan eligibility service for the Credilio Credit Approval System.

Orchestrates the full eligibility check flow:

1. Fetch customer financial data and loan history from the database
2. Build framework-agnostic ``LoanRecord`` DTOs for the scoring engine
3. Calculate the credit score via :class:`CreditScoringService`
4. Apply tiered approval rules to determine eligibility and correct
   the interest rate if necessary
5. Verify EMI affordability (total EMIs ≤ 50 % of monthly salary)
6. Compute the monthly instalment via :func:`calculate_emi`

Approval Rules
--------------
+-----------------------+--------------------------------------------+
| Credit Score          | Decision                                   |
+-----------------------+--------------------------------------------+
| > 50                  | Approve at requested interest rate         |
| 30 < score ≤ 50       | Approve if interest rate ≥ 12 %            |
| 10 < score ≤ 30       | Approve if interest rate ≥ 16 %            |
| ≤ 10                  | Reject                                     |
+-----------------------+--------------------------------------------+

Hard rejection: total existing EMIs + proposed EMI > 50 % of salary.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Sequence

from apps.customers.models import Customer
from apps.loans.models import Loan
from apps.loans.services import CreditScoringService, LoanRecord
from core.finance import calculate_emi

logger = logging.getLogger(__name__)

# -----------------------------------------------------------------------
# Interest-rate floors per score tier
# -----------------------------------------------------------------------

TIER_HIGH_SCORE = 50        # score > 50  → any rate
TIER_MID_SCORE = 30         # 30 < score ≤ 50 → rate ≥ 12 %
TIER_LOW_SCORE = 10         # 10 < score ≤ 30 → rate ≥ 16 %

RATE_FLOOR_MID = Decimal("12.00")
RATE_FLOOR_LOW = Decimal("16.00")

MAX_EMI_SALARY_RATIO = Decimal("0.50")   # 50 % hard cap


# -----------------------------------------------------------------------
# Result container
# -----------------------------------------------------------------------

@dataclass(frozen=True)
class EligibilityResult:
    """
    Immutable result of a loan eligibility check.

    Attributes
    ----------
    customer_id : int
        ID of the evaluated customer.
    approved : bool
        Whether the loan is approved.
    credit_score : int
        Computed credit score (0–100).
    requested_interest_rate : Decimal
        Rate originally requested by the customer.
    corrected_interest_rate : Decimal | None
        Adjusted rate (may differ from requested if the score tier
        demands a higher floor).  ``None`` if rejected.
    monthly_installment : Decimal | None
        EMI computed at the corrected rate.  ``None`` if rejected.
    loan_amount : Decimal
        Requested loan amount.
    tenure : int
        Requested tenure in months.
    rejection_reasons : list[str]
        Human-readable explanations if rejected (empty when approved).
    score_breakdown : dict
        Per-factor credit score breakdown for transparency.
    """

    customer_id: int
    approved: bool
    credit_score: int
    requested_interest_rate: Decimal
    corrected_interest_rate: Decimal | None
    monthly_installment: Decimal | None
    loan_amount: Decimal
    tenure: int
    rejection_reasons: list[str]
    score_breakdown: dict


# -----------------------------------------------------------------------
# Service class
# -----------------------------------------------------------------------

class LoanEligibilityService:
    """
    Stateless service that evaluates whether a customer qualifies for
    a loan at a given amount, tenure, and interest rate.

    Clean-architecture notes
    ------------------------
    * This service is the **orchestrator** — it calls the
      :class:`CreditScoringService` and :func:`calculate_emi` but
      contains no scoring or EMI maths itself.
    * Database access is confined to the two ``_fetch_*`` helpers at
      the bottom, making the core ``check_eligibility`` method easy
      to unit-test with mocked data.

    Usage
    -----
    >>> service = LoanEligibilityService()
    >>> result = service.check_eligibility(
    ...     customer_id=42,
    ...     loan_amount=Decimal("500000"),
    ...     interest_rate=Decimal("14.0"),
    ...     tenure=24,
    ... )
    >>> result.approved        # True / False
    >>> result.credit_score    # 0–100
    >>> result.monthly_installment
    """

    def __init__(self) -> None:
        self._scorer = CreditScoringService()

    # ---------------------------------------------------------------
    # Public API
    # ---------------------------------------------------------------

    def check_eligibility(
        self,
        customer_id: int,
        loan_amount: Decimal,
        interest_rate: Decimal,
        tenure: int,
    ) -> EligibilityResult:
        """
        Run the full eligibility pipeline for a customer.

        Parameters
        ----------
        customer_id : int
            PK of the customer applying for the loan.
        loan_amount : Decimal
            Requested loan principal (₹).
        interest_rate : Decimal
            Requested annual interest rate (%).
        tenure : int
            Requested loan duration (months).

        Returns
        -------
        EligibilityResult
            Complete decision with approval status, corrected rate,
            monthly EMI, credit score, and any rejection reasons.

        Raises
        ------
        Customer.DoesNotExist
            If no customer is found with the given ID.
        """
        # --- 1. Fetch data ------------------------------------------------
        customer = self._fetch_customer(customer_id)
        loan_history = self._fetch_loan_records(customer_id)

        logger.info(
            "Eligibility check: customer=%d  amount=₹%s  rate=%s%%  tenure=%dm  "
            "history=%d loans",
            customer_id,
            loan_amount,
            interest_rate,
            tenure,
            len(loan_history),
        )

        # --- 2. Credit score ---------------------------------------------
        score_result = self._scorer.calculate_score(
            approved_limit=customer.approved_limit,
            loans=loan_history,
        )
        credit_score = score_result.score
        rejection_reasons: list[str] = []

        # --- 3. Tiered approval rules ------------------------------------
        corrected_rate = interest_rate

        if credit_score > TIER_HIGH_SCORE:
            # Any rate accepted
            pass

        elif credit_score > TIER_MID_SCORE:
            # Rate must be ≥ 12 %
            if corrected_rate < RATE_FLOOR_MID:
                corrected_rate = RATE_FLOOR_MID
                logger.info(
                    "Rate corrected to %.2f%% (score %d in 30–50 tier)",
                    corrected_rate,
                    credit_score,
                )

        elif credit_score > TIER_LOW_SCORE:
            # Rate must be ≥ 16 %
            if corrected_rate < RATE_FLOOR_LOW:
                corrected_rate = RATE_FLOOR_LOW
                logger.info(
                    "Rate corrected to %.2f%% (score %d in 10–30 tier)",
                    corrected_rate,
                    credit_score,
                )

        else:
            # Score ≤ 10 → outright rejection
            rejection_reasons.append(
                f"Credit score too low ({credit_score} ≤ {TIER_LOW_SCORE})"
            )

        # --- 4. EMI affordability check -----------------------------------
        proposed_emi = calculate_emi(loan_amount, corrected_rate, tenure)

        existing_emi_total = self._sum_active_emis(loan_history)
        total_emis = existing_emi_total + proposed_emi
        salary_threshold = customer.monthly_salary * MAX_EMI_SALARY_RATIO

        if total_emis > salary_threshold:
            rejection_reasons.append(
                f"Total EMIs (₹{total_emis:,.2f}) exceed 50% of salary "
                f"(₹{salary_threshold:,.2f})"
            )

        # --- 5. Final decision --------------------------------------------
        approved = len(rejection_reasons) == 0

        result = EligibilityResult(
            customer_id=customer_id,
            approved=approved,
            credit_score=credit_score,
            requested_interest_rate=interest_rate,
            corrected_interest_rate=corrected_rate if approved else None,
            monthly_installment=proposed_emi if approved else None,
            loan_amount=loan_amount,
            tenure=tenure,
            rejection_reasons=rejection_reasons,
            score_breakdown=score_result.breakdown,
        )

        logger.info(
            "Eligibility result: customer=%d  approved=%s  score=%d  "
            "rate=%s%%  emi=%s",
            customer_id,
            approved,
            credit_score,
            corrected_rate if approved else "N/A",
            proposed_emi if approved else "N/A",
        )
        return result

    # ---------------------------------------------------------------
    # Data access helpers (isolate ORM usage)
    # ---------------------------------------------------------------

    @staticmethod
    def _fetch_customer(customer_id: int) -> Customer:
        """
        Load the customer from the database.

        Raises ``Customer.DoesNotExist`` if not found.
        """
        return Customer.objects.get(customer_id=customer_id)

    @staticmethod
    def _fetch_loan_records(customer_id: int) -> list[LoanRecord]:
        """
        Load all loans for a customer and convert to DTOs.

        The ORM-to-DTO mapping keeps the scoring engine completely
        decoupled from Django.
        """
        loans_qs = Loan.objects.filter(
            customer_id=customer_id,
        ).values(
            "loan_id",
            "loan_amount",
            "tenure",
            "emis_paid_on_time",
            "start_date",
            "end_date",
            "monthly_installment",
            "is_approved",
        )

        return [
            LoanRecord(
                loan_id=row["loan_id"],
                loan_amount=row["loan_amount"],
                tenure=row["tenure"],
                emis_paid_on_time=row["emis_paid_on_time"],
                start_date=row["start_date"],
                end_date=row["end_date"],
                monthly_installment=row["monthly_installment"],
                is_approved=row["is_approved"],
            )
            for row in loans_qs
        ]

    @staticmethod
    def _sum_active_emis(
        loans: Sequence[LoanRecord],
    ) -> Decimal:
        """
        Sum of monthly instalments from all currently active loans.

        A loan is considered active if its ``end_date`` is today or later.
        """
        from datetime import date as _date

        today = _date.today()
        return sum(
            (l.monthly_installment for l in loans if l.end_date >= today),
            Decimal("0"),
        )
