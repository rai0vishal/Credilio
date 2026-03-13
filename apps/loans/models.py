"""
Loan model for the Credilio Credit Approval System.

This module defines the Loan entity, representing an individual loan
issued to a customer. It tracks the full lifecycle from approval through
repayment, and stores data needed by the eligibility engine to compute
credit scores.
"""

from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Loan(models.Model):
    """
    Represents a single loan issued to a :class:`~apps.customers.models.Customer`.

    Key design notes:

    * ``emis_paid_on_time`` is a count (not a boolean) so the eligibility
      engine can compute a repayment-reliability ratio against the elapsed
      tenure.
    * ``monthly_installment`` is stored (not derived) because the EMI is
      fixed at loan creation based on the approved interest rate, which
      may differ from the customer's requested rate.
    * ``interest_rate`` is stored as an annual percentage (e.g. 14.00 for 14 %).

    Indexes
    -------
    - ``customer``    — fast look-up for "all loans by customer" queries.
    - ``start_date``  — range queries for "loans active in current year".
    - ``end_date``    — identifying matured / active loans.
    - ``is_approved`` — filtering only approved loans in credit-score calc.
    """

    loan_id = models.BigAutoField(
        primary_key=True,
        verbose_name="Loan ID",
    )

    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.CASCADE,
        related_name="loans",
        verbose_name="Customer",
        help_text="The customer who owns this loan.",
    )

    loan_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("1.00"))],
        verbose_name="Loan Amount (₹)",
    )

    tenure = models.PositiveSmallIntegerField(
        verbose_name="Tenure (months)",
        validators=[MinValueValidator(1), MaxValueValidator(360)],
        help_text="Loan duration in months (max 30 years).",
    )

    interest_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
        verbose_name="Annual Interest Rate (%)",
    )

    monthly_installment = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
        verbose_name="Monthly Installment / EMI (₹)",
        help_text="Fixed EMI calculated at loan approval time.",
    )

    emis_paid_on_time = models.PositiveIntegerField(
        default=0,
        verbose_name="EMIs Paid On Time",
        help_text="Count of EMIs paid by the due date. Used for credit scoring.",
    )

    start_date = models.DateField(
        verbose_name="Start Date",
        help_text="Date the loan was disbursed.",
    )

    end_date = models.DateField(
        verbose_name="End Date",
        help_text="Scheduled maturity date of the loan.",
    )

    is_approved = models.BooleanField(
        default=False,
        verbose_name="Is Approved",
        help_text="Records the eligibility decision at creation time.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "loans"
        ordering = ["-created_at"]
        verbose_name = "Loan"
        verbose_name_plural = "Loans"
        indexes = [
            models.Index(fields=["customer"], name="idx_loan_customer"),
            models.Index(fields=["start_date"], name="idx_loan_start_date"),
            models.Index(fields=["end_date"], name="idx_loan_end_date"),
            models.Index(fields=["is_approved"], name="idx_loan_approved"),
        ]

    # ------------------------------------------------------------------
    # Model helpers
    # ------------------------------------------------------------------

    @property
    def is_active(self) -> bool:
        """Return ``True`` if the loan has not yet reached its end date."""
        from django.utils import timezone

        return self.end_date >= timezone.now().date()

    @property
    def repayment_ratio(self) -> float:
        """
        Fraction of EMIs paid on time vs. total elapsed EMIs.

        Returns a value between 0.0 and 1.0. Used by the eligibility
        engine to weight the customer's repayment reliability.
        """
        from django.utils import timezone

        today = timezone.now().date()
        if today <= self.start_date:
            return 1.0  # No EMIs due yet; assume perfect.

        elapsed_months = (
            (today.year - self.start_date.year) * 12
            + (today.month - self.start_date.month)
        )
        elapsed_months = max(elapsed_months, 1)  # Guard against zero.
        return min(self.emis_paid_on_time / elapsed_months, 1.0)

    @property
    def total_payable(self) -> Decimal:
        """Total amount payable over the full tenure."""
        return self.monthly_installment * self.tenure

    def __str__(self) -> str:
        return (
            f"Loan {self.loan_id}: ₹{self.loan_amount:,.2f} "
            f"@ {self.interest_rate}% for {self.tenure}m "
            f"(Customer {self.customer_id})"
        )

    def __repr__(self) -> str:
        return (
            f"<Loan(id={self.loan_id}, customer={self.customer_id}, "
            f"amount={self.loan_amount}, tenure={self.tenure})>"
        )
