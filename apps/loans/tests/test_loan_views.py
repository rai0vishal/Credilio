import pytest
from rest_framework.test import APIClient
from decimal import Decimal
from datetime import date

from apps.customers.models import Customer
from apps.loans.models import Loan

pytestmark = pytest.mark.django_db


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def test_customer():
    return Customer.objects.create(
        customer_id=100,
        first_name="Alice",
        last_name="Smith",
        age=35,
        phone_number="5555555555",
        monthly_salary=Decimal("100000"),
        approved_limit=Decimal("3600000"),
        current_debt=Decimal("0"),
    )


class TestLoanAPI:

    def test_create_loan_success(self, api_client, test_customer):
        payload = {
            "customer_id": test_customer.customer_id,
            "loan_amount": "500000",
            "interest_rate": "14.5",
            "tenure": 24
        }
        res = api_client.post("/api/create-loan/", payload, format="json")

        assert res.status_code == 201
        data = res.json()
        assert data["approved"] is True
        assert data["loan_id"] is not None
        assert "monthly_installment" in data

        # Check DB persistence
        loan = Loan.objects.get(loan_id=data["loan_id"])
        assert loan.loan_amount == Decimal("500000")
        
        # Check customer debt updated
        test_customer.refresh_from_db()
        assert test_customer.current_debt == loan.monthly_installment

    def test_create_loan_rejected_business_rules(self, api_client, test_customer):
        """Request valid, but rules reject it -> 200 OK with approved=False."""
        # Force a massive loan that exceeds 50% salary EMI
        payload = {
            "customer_id": test_customer.customer_id,
            "loan_amount": "5000000", # 50 lakhs
            "interest_rate": "15.0",
            "tenure": 12            # Over 1 year -> EMI ~4.5L (salary is 1L)
        }
        res = api_client.post("/api/create-loan/", payload, format="json")

        assert res.status_code == 200 # NOT 4xx!
        data = res.json()
        assert data["approved"] is False
        assert data["loan_id"] is None
        assert "50% of salary" in data["message"]

    def test_view_loan_not_found(self, api_client):
        res = api_client.get("/api/view-loan/9999/")
        
        assert res.status_code == 404
        assert res.json()["code"] == "LOAN_NOT_FOUND"

    def test_view_customer_loans_calculates_remaining(self, api_client, test_customer):
        Loan.objects.create(
            customer=test_customer,
            loan_amount=Decimal("120000"),
            tenure=12,
            interest_rate=Decimal("0.0"), # 10k EMI
            monthly_installment=Decimal("10000"),
            emis_paid_on_time=5, # 50k paid
            start_date=date(2023, 1, 1),
            end_date=date(2023, 12, 31),
            is_approved=True,
        )

        res = api_client.get(f"/api/view-loans/{test_customer.customer_id}/")
        
        assert res.status_code == 200
        data = res.json()
        assert len(data) == 1
        
        # Total payable = 10k * 12 = 1.2L.  Paid = 5 * 10k = 50k.  Left = 70k.
        assert Decimal(data[0]["repayment_amount_left"]) == Decimal("70000.00")
