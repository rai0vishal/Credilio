"""
Financial calculation service for the Credilio Credit Approval System.

Provides reusable, production-grade functions for EMI computation,
total payment breakdown, and related financial maths.  All functions
use :class:`~decimal.Decimal` internally to avoid floating-point
rounding errors that are unacceptable in financial software.

Usage
-----
>>> from core.finance import calculate_emi
>>> calculate_emi(loan_amount=500_000, annual_interest_rate=12, tenure_months=24)
Decimal('23536.74')
"""

from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation, getcontext

# 28 significant digits — more than enough for INR amounts.
getcontext().prec = 28

logger = logging.getLogger(__name__)


# -----------------------------------------------------------------------
# Input validation helpers
# -----------------------------------------------------------------------

def _to_decimal(value, name: str) -> Decimal:
    """
    Coerce *value* to :class:`Decimal`, raising ``ValueError`` on failure.

    Parameters
    ----------
    value : int | float | str | Decimal
        The raw input.
    name : str
        Human-readable field name used in error messages.

    Returns
    -------
    Decimal

    Raises
    ------
    ValueError
        If *value* cannot be converted or is negative.
    """
    try:
        d = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a valid number, got {value!r}") from exc
    return d


def _validate_positive(value: Decimal, name: str, *, allow_zero: bool = False) -> Decimal:
    """Ensure *value* is positive (or optionally zero)."""
    if allow_zero and value < 0:
        raise ValueError(f"{name} must be ≥ 0, got {value}")
    if not allow_zero and value <= 0:
        raise ValueError(f"{name} must be > 0, got {value}")
    return value


# -----------------------------------------------------------------------
# Core EMI calculation
# -----------------------------------------------------------------------

def calculate_emi(
    loan_amount: int | float | str | Decimal,
    annual_interest_rate: int | float | str | Decimal,
    tenure_months: int,
) -> Decimal:
    """
    Calculate the Equated Monthly Installment (EMI) using compound interest.

    Formula::

        EMI = P × r × (1 + r)^n / ((1 + r)^n − 1)

    Where:
        - **P** = principal loan amount
        - **r** = monthly interest rate  (annual_rate / 12 / 100)
        - **n** = tenure in months

    Special case: when the interest rate is 0 %, the EMI is simply
    ``P / n`` (simple division, no interest component).

    Parameters
    ----------
    loan_amount : numeric
        Principal amount of the loan (₹).  Must be > 0.
    annual_interest_rate : numeric
        Annual interest rate as a percentage (e.g. ``14.5`` for 14.5 %).
        Must be ≥ 0.
    tenure_months : int
        Loan duration in months.  Must be ≥ 1.

    Returns
    -------
    Decimal
        Monthly EMI rounded to 2 decimal places.

    Raises
    ------
    ValueError
        If any input is invalid, negative, or out of range.

    Examples
    --------
    >>> calculate_emi(500_000, 12, 24)
    Decimal('23536.74')

    >>> calculate_emi(100_000, 0, 12)
    Decimal('8333.33')
    """
    # --- Validate inputs ---
    P = _validate_positive(_to_decimal(loan_amount, "loan_amount"), "loan_amount")
    annual_rate = _validate_positive(
        _to_decimal(annual_interest_rate, "annual_interest_rate"),
        "annual_interest_rate",
        allow_zero=True,
    )
    if not isinstance(tenure_months, int) or tenure_months < 1:
        raise ValueError(f"tenure_months must be an integer ≥ 1, got {tenure_months!r}")

    n = Decimal(tenure_months)

    # --- Zero-interest edge case ---
    if annual_rate == 0:
        emi = P / n
        return emi.quantize(Decimal("0.01"))

    # --- Monthly rate ---
    r = annual_rate / Decimal("1200")  # annual % → monthly decimal

    # --- Compound interest EMI formula ---
    # (1 + r)^n  — computed with Decimal exponentiation for precision
    one_plus_r_n = _power(1 + r, tenure_months)

    numerator = P * r * one_plus_r_n
    denominator = one_plus_r_n - 1

    if denominator == 0:
        # Theoretically unreachable when r > 0, but guard anyway.
        raise ValueError("EMI calculation resulted in a zero denominator")

    emi = numerator / denominator
    return emi.quantize(Decimal("0.01"))


# -----------------------------------------------------------------------
# Total payment & interest breakdown
# -----------------------------------------------------------------------

def calculate_loan_breakdown(
    loan_amount: int | float | str | Decimal,
    annual_interest_rate: int | float | str | Decimal,
    tenure_months: int,
) -> dict[str, Decimal]:
    """
    Return a full payment breakdown for a loan.

    Parameters
    ----------
    loan_amount, annual_interest_rate, tenure_months
        Same as :func:`calculate_emi`.

    Returns
    -------
    dict
        - ``monthly_emi``    — per-month instalment
        - ``total_payable``  — total of all EMIs over the tenure
        - ``total_interest`` — interest portion (total − principal)
        - ``principal``      — original loan amount (echoed back)
    """
    emi = calculate_emi(loan_amount, annual_interest_rate, tenure_months)
    principal = _validate_positive(_to_decimal(loan_amount, "loan_amount"), "loan_amount")
    total = emi * Decimal(tenure_months)

    return {
        "monthly_emi": emi,
        "total_payable": total.quantize(Decimal("0.01")),
        "total_interest": (total - principal).quantize(Decimal("0.01")),
        "principal": principal.quantize(Decimal("0.01")),
    }


# -----------------------------------------------------------------------
# Monthly installment affordability check
# -----------------------------------------------------------------------

def is_emi_affordable(
    monthly_salary: int | float | str | Decimal,
    existing_emis: int | float | str | Decimal,
    proposed_emi: int | float | str | Decimal,
    max_emi_ratio: float = 0.50,
) -> bool:
    """
    Check whether a new EMI is affordable given the customer's salary.

    The total of **existing EMIs + proposed EMI** must not exceed
    ``max_emi_ratio`` (default 50 %) of the monthly salary.

    Parameters
    ----------
    monthly_salary : numeric
        Gross monthly salary (₹).
    existing_emis : numeric
        Sum of EMIs from all existing active loans (₹).
    proposed_emi : numeric
        EMI for the loan being applied for (₹).
    max_emi_ratio : float
        Maximum allowed ratio of total EMIs to salary (0.0 – 1.0).

    Returns
    -------
    bool
        ``True`` if the customer can afford the new EMI.
    """
    salary = _validate_positive(_to_decimal(monthly_salary, "monthly_salary"), "monthly_salary")
    existing = _validate_positive(_to_decimal(existing_emis, "existing_emis"), "existing_emis", allow_zero=True)
    proposed = _validate_positive(_to_decimal(proposed_emi, "proposed_emi"), "proposed_emi")

    total_emis = existing + proposed
    threshold = salary * Decimal(str(max_emi_ratio))

    return total_emis <= threshold


# -----------------------------------------------------------------------
# Internal helpers
# -----------------------------------------------------------------------

def _power(base: Decimal, exponent: int) -> Decimal:
    """
    Compute ``base ** exponent`` via iterative multiplication.

    :class:`Decimal` supports ``**`` natively, but iterative
    multiplication avoids the ``ln``/``exp`` path that can introduce
    rounding noise for integer exponents.  For typical loan tenures
    (≤ 360 months) this is both faster and more precise.
    """
    result = Decimal("1")
    for _ in range(exponent):
        result *= base
    return result
