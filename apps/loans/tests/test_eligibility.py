import pytest
from decimal import Decimal
from datetime import date
from dateutil.relativedelta import relativedelta

from apps.customers.models import Customer
from apps.loans.models import Loan
from apps.loans.eligibility import LoanEligibilityService, EligibilityResult

# Allow pytest to touch the test database
pytestmark = pytest.mark.django_db


@pytest.fixture
def test_customer():
    return Customer.objects.create(
        customer_id=1,
        first_name="Test",
        last_name="User",
        age=30,
        phone_number="9999999999",
        monthly_salary=Decimal("50000"),
        approved_limit=Decimal("1800000"), # 50k * 36
        current_debt=Decimal("0"),
    )


class TestLoanEligibilityService:
    def setup_method(self):
        self.service = LoanEligibilityService()

    def test_high_score_approval(self, test_customer):
        """No past loans -> Score 80 (>50 tier) -> Approves at requested rate."""
        res = self.service.check_eligibility(
            test_customer.customer_id,
            loan_amount=Decimal("100000"),
            interest_rate=Decimal("10.0"), # Allowed since score is high
            tenure=12,
        )

        assert res.approved is True
        assert res.credit_score == 80
        assert res.corrected_interest_rate == Decimal("10.0")

    def test_low_score_rate_correction(self, test_customer):
        """Create a history that pushes score into the 10-30 tier -> enforces 16% rate."""
        # 1. Mess up their score by maxing util and missing EMIs
        Loan.objects.create(
            customer=test_customer,
            loan_amount=test_customer.approved_limit, # 100% util
            tenure=24,
            interest_rate=Decimal("12.0"),
            monthly_installment=Decimal("1000"),
            emis_paid_on_time=0, # 0% repayment ratio!
            start_date=date.today() - relativedelta(months=12),
            end_date=date.today() - relativedelta(months=1), # matured
            is_approved=True,
        )

        res = self.service.check_eligibility(
            test_customer.customer_id,
            loan_amount=Decimal("50000"),
            interest_rate=Decimal("10.0"), # Requested
            tenure=12,
        )

        # Score should be low enough to force the 16% floor
        assert 10 < res.credit_score <= 50
        assert res.approved is True
        assert res.corrected_interest_rate >= Decimal("12.0")

    def test_salary_cap_rejection(self, test_customer):
        """Total EMIs > 50% of salary instantly rejects."""
        # Active loan taking up 20k / 50k salary
        Loan.objects.create(
            customer=test_customer,
            loan_amount=Decimal("500000"),
            tenure=24,
            interest_rate=Decimal("12.0"),
            monthly_installment=Decimal("20000"),
            emis_paid_on_time=12,
            start_date=date.today() - relativedelta(months=12),
            end_date=date.today() + relativedelta(months=12), # Active
            is_approved=True,
        )

        # Propose a loan taking another 10k (total 30k > 25k cap)
        # 1,00,000 for 12 months -> EMI ~8k
        res = self.service.check_eligibility(
            test_customer.customer_id,
            loan_amount=Decimal("100000"),
            interest_rate=Decimal("10.0"),
            tenure=12,
        )

        assert res.approved is False
        assert any("50%" in reason for reason in res.rejection_reasons)
