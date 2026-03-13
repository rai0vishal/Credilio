import pytest
from rest_framework.test import APIClient
from decimal import Decimal
from apps.customers.models import Customer


pytestmark = pytest.mark.django_db


@pytest.fixture
def api_client():
    return APIClient()


class TestCustomerAPI:
    def test_register_customer_success(self, api_client):
        payload = {
            "first_name": "John",
            "last_name": "Doe",
            "age": 28,
            "monthly_salary": "60000",
            "phone_number": "1234567890"
        }
        res = api_client.post("/api/register/", payload, format="json")

        assert res.status_code == 201
        data = res.json()
        assert data["name"] == "John Doe"
        # 60k * 36 = 21,60,000 -> rounds to 22,00,000
        assert Decimal(data["approved_limit"]) == Decimal("2200000")

    def test_register_duplicate_phone(self, api_client):
        Customer.objects.create(
            first_name="Jane", last_name="Doe", age=30,
            monthly_salary=50000, phone_number="9876543210",
            approved_limit=1800000
        )

        payload = {
            "first_name": "Jack",
            "last_name": "Smith",
            "age": 25,
            "monthly_salary": "40000",
            "phone_number": "9876543210" # DUPLICATE
        }
        res = api_client.post("/api/register/", payload, format="json")

        assert res.status_code == 400
        assert "A customer with this phone number already exists" in res.json()["error"]
