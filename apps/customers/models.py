"""
Customer model for the Credilio Credit Approval System.

This module defines the Customer entity, which represents an individual
who can register with the system and apply for loans. The approved credit
limit is auto-calculated during registration based on monthly salary.
"""

from django.core.validators import MinValueValidator
from django.db import models


class Customer(models.Model):
    """
    Represents a registered customer in the credit approval system.

    Each customer has a unique phone number used as a business identifier.
    The ``approved_limit`` is computed as ``36 × monthly_salary``, rounded
    to the nearest lakh (₹1,00,000), ensuring a standardised credit ceiling.
    ``current_debt`` is a denormalised aggregate of all active loan EMIs,
    updated transactionally whenever a loan is created or closed.

    Indexes
    -------
    - ``phone_number`` — unique look-ups during registration and eligibility.
    - ``created_at``   — chronological listing and audit queries.
    """

    customer_id = models.BigAutoField(
        primary_key=True,
        verbose_name="Customer ID",
    )

    first_name = models.CharField(
        max_length=100,
        verbose_name="First Name",
        help_text="Customer's first / given name.",
    )

    last_name = models.CharField(
        max_length=100,
        verbose_name="Last Name",
        help_text="Customer's last / family name.",
    )

    age = models.PositiveSmallIntegerField(
        verbose_name="Age",
        validators=[MinValueValidator(18)],
        help_text="Must be 18 or older to register.",
    )

    phone_number = models.CharField(
        max_length=15,
        unique=True,
        verbose_name="Phone Number",
        help_text="Unique mobile number used as the business identifier.",
    )

    monthly_salary = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        verbose_name="Monthly Salary (₹)",
    )

    approved_limit = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        verbose_name="Approved Credit Limit (₹)",
        help_text="Auto-calculated as 36 × monthly_salary, rounded to nearest lakh.",
    )

    current_debt = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
        verbose_name="Current Debt (₹)",
        help_text="Denormalised sum of EMIs from all active loans.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "customers"
        ordering = ["-created_at"]
        verbose_name = "Customer"
        verbose_name_plural = "Customers"
        indexes = [
            models.Index(fields=["phone_number"], name="idx_customer_phone"),
            models.Index(fields=["-created_at"], name="idx_customer_created"),
        ]

    # ------------------------------------------------------------------
    # Model helpers
    # ------------------------------------------------------------------

    @staticmethod
    def calculate_approved_limit(monthly_salary) -> int:
        """
        Return the approved credit limit for a given salary.

        Formula: ``36 × monthly_salary`` rounded to the nearest lakh.
        """
        raw_limit = 36 * float(monthly_salary)
        return int(round(raw_limit / 100_000) * 100_000) if raw_limit else 0

    @property
    def full_name(self) -> str:
        """Return the customer's full name."""
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def debt_to_limit_ratio(self) -> float:
        """
        Ratio of current debt to approved limit (0.0 – 1.0+).

        Used in eligibility checks — a ratio above 1.0 means the
        customer has exceeded their approved credit ceiling.
        """
        if self.approved_limit == 0:
            return 0.0
        return float(self.current_debt) / float(self.approved_limit)

    def __str__(self) -> str:
        return f"Customer {self.customer_id}: {self.full_name} ({self.phone_number})"

    def __repr__(self) -> str:
        return (
            f"<Customer(id={self.customer_id}, name='{self.full_name}', "
            f"phone='{self.phone_number}')>"
        )
