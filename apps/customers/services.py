"""
Business logic for customer registration.

Keeps the view layer thin — all creation logic lives here.
"""

from __future__ import annotations

import logging

from apps.customers.models import Customer

logger = logging.getLogger(__name__)


def register_customer(
    *,
    first_name: str,
    last_name: str,
    age: int,
    phone_number: str,
    monthly_salary,
) -> Customer:
    """
    Register a new customer with an auto-calculated approved limit.

    The ``approved_limit`` is ``36 × monthly_salary``, rounded to
    the nearest lakh (₹1,00,000).

    Parameters
    ----------
    first_name, last_name, age, phone_number, monthly_salary
        Customer details (already validated by the serializer).

    Returns
    -------
    Customer
        The persisted customer instance.
    """
    approved_limit = Customer.calculate_approved_limit(monthly_salary)

    customer = Customer.objects.create(
        first_name=first_name,
        last_name=last_name,
        age=age,
        phone_number=phone_number,
        monthly_salary=monthly_salary,
        approved_limit=approved_limit,
    )

    logger.info(
        "Registered customer %d (%s %s) — approved limit ₹%s",
        customer.customer_id,
        first_name,
        last_name,
        approved_limit,
    )
    return customer
