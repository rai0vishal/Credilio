"""
API views for the Customer app.

Endpoints
---------
POST /api/register/  — Register a new customer.
"""

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.customers.serializers import (
    CustomerRegistrationSerializer,
    CustomerResponseSerializer,
)
from apps.customers.services import register_customer


class RegisterCustomerView(APIView):
    """
    Register a new customer.

    Accepts customer details, auto-calculates the approved credit limit
    (``36 × monthly_salary`` rounded to the nearest lakh), and returns
    the created customer record.
    """

    @extend_schema(
        summary="Register a new customer",
        description=(
            "Accepts a customer's basic details and registers them in the system. "
            "The system automatically calculates and assigns an approved credit limit "
            "based on the formula `round(monthly_salary * 36)`. "
            "Returns a `400` error if the phone number already exists."
        ),
        request=CustomerRegistrationSerializer,
        responses={
            201: CustomerResponseSerializer,
            400: OpenApiResponse(description="Validation error (e.g., phone number already exists)."),
        },
        tags=["Customers"],
    )
    def post(self, request):
        serializer = CustomerRegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        customer = register_customer(**serializer.validated_data)

        response = CustomerResponseSerializer(customer)
        return Response(response.data, status=status.HTTP_201_CREATED)
