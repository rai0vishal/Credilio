"""
Custom exceptions and DRF exception handler for the Credilio API.

Provides a consistent JSON error envelope across all endpoints::

    {
        "error": "Human-readable message",
        "code": "MACHINE_READABLE_CODE",
        "details": { ... }   // optional
    }
"""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.views import exception_handler


# -----------------------------------------------------------------------
# Custom exception classes
# -----------------------------------------------------------------------

class CustomerNotFound(APIException):
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Customer not found."
    default_code = "CUSTOMER_NOT_FOUND"


class LoanNotFound(APIException):
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Loan not found."
    default_code = "LOAN_NOT_FOUND"


class LoanRejected(APIException):
    """Raised when a loan creation is attempted but eligibility fails."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Loan application rejected."
    default_code = "LOAN_REJECTED"


# -----------------------------------------------------------------------
# Global exception handler
# -----------------------------------------------------------------------

def credilio_exception_handler(exc, context):
    """
    Wrap DRF's default handler to return a uniform error envelope.

    This is registered via ``REST_FRAMEWORK["EXCEPTION_HANDLER"]``
    in settings.
    """
    response = exception_handler(exc, context)

    if response is not None:
        code = getattr(exc, "default_code", "error")
        detail = response.data

        # DRF sometimes returns a dict, sometimes a list.
        if isinstance(detail, dict):
            message = detail.get("detail", str(detail))
            details = {
                k: v for k, v in detail.items() if k != "detail"
            } or None
        elif isinstance(detail, list):
            message = detail[0] if detail else str(exc)
            details = None
        else:
            message = str(detail)
            details = None

        response.data = {
            "error": message,
            "code": code,
        }
        if details:
            response.data["details"] = details

    return response
