"""
Credit scoring service for the Credilio Credit Approval System.

Evaluates a customer's creditworthiness on a 0–100 scale using
weighted factors derived from their historical loan data.

Scoring Methodology
-------------------
The credit score is a weighted sum of four normalised components,
each scored on a 0–1 scale and then multiplied by its weight:

+------+--------+--------------------------------------------------+
| Wt   | Factor | Description                                      |
+------+--------+--------------------------------------------------+
| 35 % | F1     | On-time EMI repayment ratio across all loans      |
| 25 % | F2     | Number of loans taken (moderate count preferred)  |
| 20 % | F3     | Loan activity in the current calendar year        |
| 20 % | F4     | Total approved loan volume vs approved limit      |
+------+--------+--------------------------------------------------+

Hard override
~~~~~~~~~~~~~
If the **sum of current active loan EMIs** exceeds the customer's
``approved_limit``, the score is forced to **0** regardless of the
weighted components.  This guards against over-leveraged borrowers.

All scoring logic is encapsulated in :class:`CreditScoringService`
for testability and reuse.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Sequence

logger = logging.getLogger(__name__)

# -----------------------------------------------------------------------
# Weight configuration — easily tunable without touching logic
# -----------------------------------------------------------------------

WEIGHT_REPAYMENT: float = 0.35
WEIGHT_LOAN_COUNT: float = 0.25
WEIGHT_CURRENT_YEAR_ACTIVITY: float = 0.20
WEIGHT_APPROVED_VOLUME: float = 0.20

# Ideal number of loans for maximum score on the count factor.
# Too few → no history; too many → risky.  A bell-curve is applied.
IDEAL_LOAN_COUNT: int = 4

# Maximum number of loans active in the current year before the
# activity factor starts penalising.
MAX_CURRENT_YEAR_LOANS: int = 3


# -----------------------------------------------------------------------
# Data transfer object — decouples scoring from Django ORM
# -----------------------------------------------------------------------

@dataclass(frozen=True)
class LoanRecord:
    """
    Lightweight representation of a loan used for scoring.

    This DTO allows the scoring engine to remain framework-agnostic —
    it can be fed from Django querysets, test fixtures, or raw dicts.
    """

    loan_id: int
    loan_amount: Decimal
    tenure: int
    emis_paid_on_time: int
    start_date: date
    end_date: date
    monthly_installment: Decimal
    is_approved: bool


# -----------------------------------------------------------------------
# Scoring service
# -----------------------------------------------------------------------

class CreditScoringService:
    """
    Stateless service that computes a credit score for a customer.

    Usage
    -----
    >>> service = CreditScoringService()
    >>> result = service.calculate_score(
    ...     approved_limit=Decimal("900000"),
    ...     loans=loan_records,
    ... )
    >>> result.score          # 0–100
    >>> result.breakdown      # per-factor breakdown dict
    """

    # ---------------------------------------------------------------
    # Public API
    # ---------------------------------------------------------------

    def calculate_score(
        self,
        approved_limit: Decimal,
        loans: Sequence[LoanRecord],
        reference_date: date | None = None,
    ) -> CreditScoreResult:
        """
        Compute the credit score for a customer.

        Parameters
        ----------
        approved_limit : Decimal
            The customer's approved credit ceiling (₹).
        loans : Sequence[LoanRecord]
            All historical & active loans for the customer.
        reference_date : date, optional
            "Today" for scoring purposes.  Defaults to the real
            current date.  Allows deterministic testing.

        Returns
        -------
        CreditScoreResult
            Contains the final score (0–100) and a per-factor breakdown.
        """
        today = reference_date or date.today()

        # --- Hard override: debt exceeds approved limit → score = 0 ---
        active_loans = [l for l in loans if l.end_date >= today and l.is_approved]
        total_active_debt = sum(
            (l.monthly_installment * l.tenure) for l in active_loans
        )

        if approved_limit > 0 and total_active_debt > approved_limit:
            logger.info(
                "Hard override: active debt ₹%s exceeds limit ₹%s → score 0",
                total_active_debt,
                approved_limit,
            )
            return CreditScoreResult(
                score=0,
                breakdown={
                    "repayment_score": 0.0,
                    "loan_count_score": 0.0,
                    "current_year_score": 0.0,
                    "approved_volume_score": 0.0,
                    "hard_override": True,
                    "reason": "Current debt exceeds approved limit",
                },
            )

        approved_loans = [l for l in loans if l.is_approved]

        # --- Factor 1: On-time repayment ratio (35 %) ---
        f1 = self._score_repayment(approved_loans, today)

        # --- Factor 2: Number of loans (25 %) ---
        f2 = self._score_loan_count(len(approved_loans))

        # --- Factor 3: Current-year activity (20 %) ---
        f3 = self._score_current_year_activity(approved_loans, today)

        # --- Factor 4: Approved volume utilisation (20 %) ---
        f4 = self._score_approved_volume(approved_loans, approved_limit)

        # --- Weighted total (0–100) ---
        raw = (
            f1 * WEIGHT_REPAYMENT
            + f2 * WEIGHT_LOAN_COUNT
            + f3 * WEIGHT_CURRENT_YEAR_ACTIVITY
            + f4 * WEIGHT_APPROVED_VOLUME
        )
        score = int(round(min(max(raw * 100, 0), 100)))

        breakdown = {
            "repayment_score": round(f1, 4),
            "loan_count_score": round(f2, 4),
            "current_year_score": round(f3, 4),
            "approved_volume_score": round(f4, 4),
            "hard_override": False,
            "reason": None,
        }
        logger.debug(
            "Credit score=%d  breakdown=%s", score, breakdown,
        )
        return CreditScoreResult(score=score, breakdown=breakdown)

    # ---------------------------------------------------------------
    # Private scoring components (each returns 0.0 – 1.0)
    # ---------------------------------------------------------------

    @staticmethod
    def _score_repayment(loans: Sequence[LoanRecord], today: date) -> float:
        """
        Factor 1 — On-time repayment ratio.

        For each loan, compute::

            ratio = emis_paid_on_time / elapsed_months

        The final score is the *weighted average* across all loans,
        weighted by ``loan_amount`` so larger loans have more impact
        on the score.

        Returns 1.0 if the customer has no loan history (benefit of doubt).
        """
        if not loans:
            return 1.0

        total_weight = Decimal("0")
        weighted_sum = 0.0

        for loan in loans:
            elapsed = max(
                (today.year - loan.start_date.year) * 12
                + (today.month - loan.start_date.month),
                1,
            )
            ratio = min(loan.emis_paid_on_time / elapsed, 1.0)
            weight = loan.loan_amount
            weighted_sum += ratio * float(weight)
            total_weight += weight

        if total_weight == 0:
            return 1.0

        return weighted_sum / float(total_weight)

    @staticmethod
    def _score_loan_count(count: int) -> float:
        """
        Factor 2 — Number of loans taken.

        A bell-curve centred on ``IDEAL_LOAN_COUNT``:

        - 0 loans → 0.2  (no history, but not a hard 0)
        - ``IDEAL_LOAN_COUNT`` loans → 1.0  (optimal)
        - ``> 2 × IDEAL_LOAN_COUNT`` → trends toward 0.3

        This rewards moderate borrowing while penalising both
        extremes (no history, or excessive borrowing).
        """
        if count == 0:
            return 0.2

        # Gaussian-style curve: exp(-0.5 * ((x - μ) / σ)^2)
        # σ chosen so the score drops to ~0.3 at 2×IDEAL.
        import math

        sigma = IDEAL_LOAN_COUNT * 0.8
        deviation = (count - IDEAL_LOAN_COUNT) / sigma
        score = math.exp(-0.5 * deviation * deviation)

        # Floor at 0.2 — even many loans shouldn't zero this factor.
        return max(score, 0.2)

    @staticmethod
    def _score_current_year_activity(loans: Sequence[LoanRecord], today: date) -> float:
        """
        Factor 3 — Loan activity in the current calendar year.

        Counts loans whose ``start_date`` falls in the current year.

        - 0 new loans this year → 1.0  (not over-leveraging)
        - 1–2 → linearly decreasing
        - ≥ ``MAX_CURRENT_YEAR_LOANS`` → 0.3 floor

        Lower activity in the current year is *better* — it means
        the customer isn't frantically taking out new debt.
        """
        current_year = today.year
        year_loans = sum(1 for l in loans if l.start_date.year == current_year)

        if year_loans == 0:
            return 1.0

        # Linear decay from 1.0 down to 0.3
        decay = max(1.0 - (year_loans / MAX_CURRENT_YEAR_LOANS) * 0.7, 0.3)
        return decay

    @staticmethod
    def _score_approved_volume(loans: Sequence[LoanRecord], approved_limit: Decimal) -> float:
        """
        Factor 4 — Total approved loan volume vs approved limit.

        Ratio::

            utilisation = total_loan_amount / approved_limit

        - ≤ 30 % utilisation → 1.0  (healthy headroom)
        - 30–80 % → linear decline to 0.5
        - 80–100 % → steep decline to 0.2
        - > 100 % → 0.0

        Mirrors credit-card utilisation scoring used by bureaus.
        """
        if approved_limit <= 0:
            return 0.0

        total_volume = sum(l.loan_amount for l in loans)
        utilisation = float(total_volume) / float(approved_limit)

        if utilisation <= 0.30:
            return 1.0
        elif utilisation <= 0.80:
            # Linear 1.0 → 0.5 over [0.30, 0.80]
            return 1.0 - (utilisation - 0.30) * (0.5 / 0.50)
        elif utilisation <= 1.0:
            # Steep 0.5 → 0.2 over [0.80, 1.0]
            return 0.5 - (utilisation - 0.80) * (0.3 / 0.20)
        else:
            return 0.0


# -----------------------------------------------------------------------
# Result container
# -----------------------------------------------------------------------

@dataclass(frozen=True)
class CreditScoreResult:
    """
    Immutable result returned by :meth:`CreditScoringService.calculate_score`.

    Attributes
    ----------
    score : int
        Final credit score, clamped to 0–100.
    breakdown : dict
        Per-factor scores (0.0–1.0 each) and any override information.
    """

    score: int
    breakdown: dict
