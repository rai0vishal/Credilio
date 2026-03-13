from datetime import date
from decimal import Decimal
import pytest

from apps.loans.services import CreditScoringService, LoanRecord, WEIGHT_REPAYMENT


@pytest.fixture
def base_loan():
    return LoanRecord(
        loan_id=1,
        loan_amount=Decimal("100000"),
        tenure=12,
        emis_paid_on_time=10,
        start_date=date(2023, 1, 1),
        end_date=date(2023, 12, 31),
        monthly_installment=Decimal("8500"),
        is_approved=True,
    )


class TestCreditScoringAlgorithm:
    def setup_method(self):
        self.service = CreditScoringService()
        self.ref_date = date(2024, 1, 1)  # Fixed reference date for testing

    def test_no_history_gets_default_score(self):
        """Customer with no history should get a moderate baseline score (not 0)."""
        result = self.service.calculate_score(
            approved_limit=Decimal("500000"),
            loans=[],
            reference_date=self.ref_date,
        )
        # Repayment 1.0 (benefit of doubt) * 0.35
        # Count 0.2 (no history penalty) * 0.25
        # Activity 1.0 (none this year) * 0.20
        # Volume 1.0 (0% util) * 0.20
        # Total ≈ 35 + 5 + 20 + 20 = 80
        assert result.score == 80
        assert result.breakdown["hard_override"] is False

    def test_hard_override_for_overleveraged(self, base_loan):
        """If active debt > approved_limit, score must instantly be 0."""
        # Active loan ending in Dec 2024 (after ref date of Jan 2024)
        active_loan = LoanRecord(
            loan_id=2,
            loan_amount=Decimal("200000"),
            tenure=24,
            emis_paid_on_time=5,
            start_date=date(2023, 1, 1),
            end_date=date(2024, 12, 31),  # Active!
            monthly_installment=Decimal("15000"), # 15k * 24 = 3,60,000 active debt
            is_approved=True,
        )

        result = self.service.calculate_score(
            approved_limit=Decimal("300000"), # Limit < Active Debt
            loans=[active_loan],
            reference_date=self.ref_date,
        )
        assert result.score == 0
        assert result.breakdown["hard_override"] is True
        assert result.breakdown["reason"] == "Current debt exceeds approved limit"

    def test_repayment_ratio_calc(self, base_loan):
        """Repayment factor heavily weights larger loans."""
        bad_large_loan = LoanRecord(
            loan_id=2,
            loan_amount=Decimal("500000"),
            tenure=12,
            emis_paid_on_time=0,  # 0% on time
            start_date=date(2023, 1, 1),
            end_date=date(2023, 12, 31),
            monthly_installment=Decimal("45000"),
            is_approved=True,
        )

        result = self.service.calculate_score(
            approved_limit=Decimal("1000000"),
            loans=[base_loan, bad_large_loan], # 100k @ ~83% + 500k @ 0%
            reference_date=self.ref_date,
        )

        # The massive bad loan should severely drag down the repayment factor
        repayment_score = result.breakdown["repayment_score"]
        assert repayment_score < 0.2  # Closer to 0 than 1

    def test_volume_utilisation_tiers(self, base_loan):
        """Utilisation > 100% drops factor to 0."""
        # Total loan amount = 100k
        res1 = self.service.calculate_score(Decimal("400000"), [base_loan], self.ref_date)
        assert res1.breakdown["approved_volume_score"] == 1.0  # 25% util

        res2 = self.service.calculate_score(Decimal("50000"), [base_loan], self.ref_date)
        assert res2.breakdown["approved_volume_score"] == 0.0  # 200% util
