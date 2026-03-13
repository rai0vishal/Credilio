"""
DRF serializers for the Loans app.

Separated into *input* serializers (validation) and *output* serializers
(response formatting) to keep responsibilities clear.
"""

from decimal import Decimal

from rest_framework import serializers

from apps.loans.models import Loan


# -----------------------------------------------------------------------
# Input serializers
# -----------------------------------------------------------------------

class CheckEligibilitySerializer(serializers.Serializer):
    """Input for ``POST /api/check-eligibility/``."""

    customer_id = serializers.IntegerField()
    loan_amount = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("1.00"),
    )
    interest_rate = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
    )
    tenure = serializers.IntegerField(min_value=1, max_value=360)


class CreateLoanSerializer(serializers.Serializer):
    """Input for ``POST /api/create-loan/``."""

    customer_id = serializers.IntegerField()
    loan_amount = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("1.00"),
    )
    interest_rate = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
    )
    tenure = serializers.IntegerField(min_value=1, max_value=360)


# -----------------------------------------------------------------------
# Output serializers
# -----------------------------------------------------------------------

class EligibilityResponseSerializer(serializers.Serializer):
    """Response for ``POST /api/check-eligibility/``."""

    customer_id = serializers.IntegerField()
    approved = serializers.BooleanField()
    credit_score = serializers.IntegerField()
    requested_interest_rate = serializers.DecimalField(max_digits=5, decimal_places=2)
    corrected_interest_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, allow_null=True,
    )
    monthly_installment = serializers.DecimalField(
        max_digits=12, decimal_places=2, allow_null=True,
    )
    loan_amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    tenure = serializers.IntegerField()
    rejection_reasons = serializers.ListField(
        child=serializers.CharField(), required=False,
    )
    score_breakdown = serializers.DictField(required=False)


class CreateLoanResponseSerializer(serializers.Serializer):
    """Response for ``POST /api/create-loan/``."""

    loan_id = serializers.IntegerField(allow_null=True)
    customer_id = serializers.IntegerField()
    approved = serializers.BooleanField()
    message = serializers.CharField()
    monthly_installment = serializers.DecimalField(
        max_digits=12, decimal_places=2, allow_null=True,
    )


class LoanDetailSerializer(serializers.ModelSerializer):
    """Response for ``GET /api/view-loan/{loan_id}/``."""

    customer_id = serializers.IntegerField(source="customer.customer_id")

    class Meta:
        model = Loan
        fields = [
            "loan_id",
            "customer_id",
            "loan_amount",
            "interest_rate",
            "tenure",
            "monthly_installment",
            "emis_paid_on_time",
            "start_date",
            "end_date",
            "is_approved",
        ]


class CustomerLoanListSerializer(serializers.ModelSerializer):
    """
    Response items for ``GET /api/view-loans/{customer_id}/``.

    Includes a computed ``repayment_amount_left`` field.
    """

    repayment_amount_left = serializers.SerializerMethodField()

    class Meta:
        model = Loan
        fields = [
            "loan_id",
            "loan_amount",
            "interest_rate",
            "tenure",
            "monthly_installment",
            "repayment_amount_left",
        ]

    @staticmethod
    def get_repayment_amount_left(obj) -> Decimal:
        """Remaining amount = total payable − (emis_paid × monthly_installment)."""
        paid = obj.emis_paid_on_time * obj.monthly_installment
        total = obj.monthly_installment * obj.tenure
        remaining = total - paid
        return max(remaining, Decimal("0"))
