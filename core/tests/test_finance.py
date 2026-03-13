import pytest
from decimal import Decimal

from core.finance import (
    calculate_emi,
    calculate_loan_breakdown,
    is_emi_affordable,
)


class TestFinanceCalculations:
    def test_calculate_emi_standard(self):
        """Standard EMI calculation with typical values."""
        # 1 Lakh at 14% for 24 months
        emi = calculate_emi(
            loan_amount=Decimal("100000"),
            annual_interest_rate=Decimal("14.0"),
            tenure_months=24,
        )
        # 1,00,000 * (0.14/12) * (1+0.14/12)^24 / ((1+0.14/12)^24 - 1) ≈ 4801.29
        assert emi == Decimal("4801.29")

    def test_calculate_emi_zero_interest(self):
        """Zero interest should gracefully fall back to principal / tenure."""
        emi = calculate_emi(
            loan_amount=Decimal("120000"),
            annual_interest_rate=Decimal("0.0"),
            tenure_months=12,
        )
        assert emi == Decimal("10000.00")

    def test_calculate_emi_edge_cases(self):
        """Test with very small and very large numbers for numerical stability."""
        emi_small = calculate_emi(Decimal("10.00"), Decimal("14.0"), 1)
        # (10 + 0.1167 interest)
        assert emi_small == Decimal("10.12")

        emi_large = calculate_emi(Decimal("10000000.00"), Decimal("18.0"), 360)
        # 1 Cr at 18% for 30 years ≈ 1,50,708.54
        assert emi_large == Decimal("150708.54")

    def test_calculate_loan_breakdown(self):
        breakdown = calculate_loan_breakdown(
            loan_amount=Decimal("50000"),
            annual_interest_rate=Decimal("12.0"),
            tenure_months=12,
        )
        assert breakdown["principal"] == Decimal("50000.00")
        assert breakdown["monthly_emi"] == Decimal("4442.44")
        assert breakdown["total_payable"] == Decimal("53309.28")
        assert breakdown["total_interest"] == Decimal("3309.28")

    def test_is_emi_affordable(self):
        salary = Decimal("100000")  # Max allowed EMI = 50,000
        existing = Decimal("20000")

        # 20k + 25k = 45k (<= 50k) -> Affordable
        assert is_emi_affordable(salary, existing, Decimal("25000")) is True

        # 20k + 35k = 55k (> 50k) -> Not affordable
        assert is_emi_affordable(salary, existing, Decimal("35000")) is False
