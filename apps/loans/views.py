"""
API views for the Loans app.

Endpoints
---------
POST /api/check-eligibility/       — Check loan eligibility
POST /api/create-loan/             — Create a new loan
GET  /api/view-loan/{loan_id}/     — View a single loan
GET  /api/view-loans/{customer_id}/ — View all loans for a customer
"""

import logging

from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.customers.models import Customer
from apps.loans.eligibility import LoanEligibilityService
from apps.loans.loan_service import LoanCreationService
from apps.loans.models import Loan
from apps.loans.serializers import (
    CheckEligibilitySerializer,
    CreateLoanResponseSerializer,
    CreateLoanSerializer,
    CustomerLoanListSerializer,
    EligibilityResponseSerializer,
    LoanDetailSerializer,
)
from core.exceptions import CustomerNotFound, LoanNotFound

logger = logging.getLogger(__name__)


class CheckEligibilityView(APIView):
    """
    Evaluate loan eligibility for a customer.

    Returns approval status, corrected interest rate, monthly EMI,
    credit score, and a per-factor score breakdown.
    """

    @extend_schema(
        summary="Check Loan Eligibility",
        description=(
            "Evaluates a customer's credit score using historical loan data "
            "and determines if they are eligible for a new loan at the requested terms. "
            "Depending on the score, the interest rate may be legally floored to a "
            "higher tier (e.g., 12% or 16%). Does NOT create the loan."
        ),
        request=CheckEligibilitySerializer,
        responses={
            200: EligibilityResponseSerializer,
            400: OpenApiResponse(description="Validation error in payload."),
            404: OpenApiResponse(description="Customer not found."),
        },
        tags=["Eligibility"],
    )
    def post(self, request):
        serializer = CheckEligibilitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        service = LoanEligibilityService()

        try:
            result = service.check_eligibility(
                customer_id=data["customer_id"],
                loan_amount=data["loan_amount"],
                interest_rate=data["interest_rate"],
                tenure=data["tenure"],
            )
        except Customer.DoesNotExist:
            raise CustomerNotFound()

        response = EligibilityResponseSerializer(result)
        return Response(response.data, status=status.HTTP_200_OK)


class CreateLoanView(APIView):
    """
    Create a new loan for a customer.

    Runs eligibility internally.  If approved, creates the loan and
    updates the customer's current debt.  If rejected, returns the
    rejection reasons with a 200 (not 4xx — the request itself is
    valid; the business rule denied it).
    """

    @extend_schema(
        summary="Create a New Loan",
        description=(
            "Attempts to create a new loan. Runs the eligibility engine first. "
            "If the customer is approved, the loan is persisted and `201 Created` is returned. "
            "If the business rules deny the application (low score, high EMI ratio), "
            "the loan is NOT created and it returns `200 OK` with `approved=false`."
        ),
        request=CreateLoanSerializer,
        responses={
            201: CreateLoanResponseSerializer,
            200: CreateLoanResponseSerializer,
            400: OpenApiResponse(description="Validation error in payload."),
            404: OpenApiResponse(description="Customer not found."),
        },
        tags=["Loans"],
    )
    def post(self, request):
        serializer = CreateLoanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        service = LoanCreationService()

        try:
            result = service.create_loan(
                customer_id=data["customer_id"],
                loan_amount=data["loan_amount"],
                interest_rate=data["interest_rate"],
                tenure=data["tenure"],
            )
        except Customer.DoesNotExist:
            raise CustomerNotFound()

        response = CreateLoanResponseSerializer(result)
        http_status = (
            status.HTTP_201_CREATED if result.approved
            else status.HTTP_200_OK
        )
        return Response(response.data, status=http_status)


class ViewLoanView(APIView):
    """
    Retrieve details of a single loan by its ID.
    """

    @extend_schema(
        summary="View Loan Details",
        description="Retrieve the full details of a specific historical or active loan by its ID.",
        responses={
            200: LoanDetailSerializer,
            404: OpenApiResponse(description="Loan not found."),
        },
        tags=["Loans"],
    )
    def get(self, request, loan_id):
        try:
            loan = Loan.objects.select_related("customer").get(loan_id=loan_id)
        except Loan.DoesNotExist:
            raise LoanNotFound()

        serializer = LoanDetailSerializer(loan)
        return Response(serializer.data, status=status.HTTP_200_OK)


class ViewCustomerLoansView(APIView):
    """
    List all loans belonging to a customer.
    """

    @extend_schema(
        summary="View Customer Loans",
        description=(
            "Retrieve a list of all historical and active loans for a given customer. "
            "Includes the dynamically calculated `repayment_amount_left`."
        ),
        responses={
            200: CustomerLoanListSerializer(many=True),
            404: OpenApiResponse(description="Customer not found."),
        },
        tags=["Loans"],
    )
    def get(self, request, customer_id):
        if not Customer.objects.filter(customer_id=customer_id).exists():
            raise CustomerNotFound()

        loans = Loan.objects.filter(customer_id=customer_id).order_by("-created_at")
        serializer = CustomerLoanListSerializer(loans, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
