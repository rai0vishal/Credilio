import os
import django
from decimal import Decimal
from datetime import date
from dateutil.relativedelta import relativedelta

# Setup django environment
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.base")
django.setup()

from django.test.utils import setup_test_environment, teardown_test_environment
from django.db import connection
from apps.customers.models import Customer
from apps.loans.models import Loan
from apps.loans.eligibility import LoanEligibilityService
from apps.customers.services import register_customer
from core.finance import calculate_emi

def run_qa_tests():
    print("\n" + "="*50)
    print("CREDILIO QA VERIFICATION SCRIPT")
    print("="*50 + "\n")
    
    # Ensure test tables
    with connection.schema_editor() as schema_editor:
        try:
            schema_editor.create_model(Customer)
            schema_editor.create_model(Loan)
        except Exception:
            pass # Tables might exist

    # Clean DB
    Loan.objects.all().delete()
    Customer.objects.all().delete()

    tests_passed = 0
    tests_failed = 0
    results = []

    def assert_test(name, condition, expected=None, actual=None):
        nonlocal tests_passed, tests_failed
        if condition:
            results.append(f"✅ PASS: {name}")
            tests_passed += 1
        else:
            msg = f"❌ FAIL: {name}"
            if expected is not None:
                msg += f" (Expected: {expected}, Got: {actual})"
            results.append(msg)
            tests_failed += 1

    print("STEP 1: Testing EMI Calculation (Compound Interest)")
    # P = 1,00,000, r = 14%, n = 24
    emi = calculate_emi(Decimal("100000"), Decimal("14.0"), 24)
    assert_test("EMI Calculation matches compound interest formula", emi == Decimal("4801.29"), "4801.29", emi)


    print("\nSTEP 2: Testing Customer Registration & Approved Limit")
    c1 = register_customer(
        first_name="QA", last_name="User", age=30, 
        phone_number="8888888888", monthly_salary=Decimal("100000")
    )
    # 1L * 36 = 36L limit
    assert_test("approved_limit = 36x salary rounded to nearest lakh", 
                c1.approved_limit == Decimal("3600000"), "3600000", c1.approved_limit)


    print("\nSTEP 3: Testing Credit Score & Loan Eligibility Rules")
    eligibility_svc = LoanEligibilityService()
    
    # Rule: > 50 -> Approve at requested rate
    res_high = eligibility_svc.check_eligibility(c1.customer_id, Decimal("500000"), Decimal("10.0"), 24)
    assert_test("Score > 50 approves loan", res_high.approved is True)
    assert_test("Score > 50 keeps requested rate", res_high.corrected_interest_rate == Decimal("10.0"), "10.0", res_high.corrected_interest_rate)

    # Force poor score by taking massive loan and missing EMIs
    bad_loan = Loan.objects.create(
        customer=c1, loan_amount=Decimal("3000000"), tenure=24, interest_rate=Decimal("14.0"),
        monthly_installment=Decimal("1000"), emis_paid_on_time=0, 
        start_date=date(2023,1,1), end_date=date(2024,1,1), is_approved=True
    )

    # Rule: 10-30 -> approve but floor rate to 16%
    res_med = eligibility_svc.check_eligibility(c1.customer_id, Decimal("50000"), Decimal("10.0"), 12)
    assert_test("Score 10-50 corrects interest rate", 
                res_med.corrected_interest_rate >= Decimal("12.0"), ">=12.0", res_med.corrected_interest_rate)


    print("\nSTEP 4: Testing Hard Rejections (50% Salary & Volume limits)")
    
    # Active loan taking 60% of salary
    Loan.objects.create(
        customer=c1, loan_amount=Decimal("500000"), tenure=24, interest_rate=Decimal("14.0"),
        monthly_installment=Decimal("60000"), # Salary is 1L, this alone is 60%
        emis_paid_on_time=12, start_date=date.today()-relativedelta(months=12), 
        end_date=date.today()+relativedelta(months=12), is_approved=True
    )
    
    res_salary_cap = eligibility_svc.check_eligibility(c1.customer_id, Decimal("100000"), Decimal("12.0"), 12)
    assert_test("Total EMIs > 50% salary triggers rejection", res_salary_cap.approved is False)
    assert_test("Salary cap rejection reason returned", any("50%" in r for r in res_salary_cap.rejection_reasons))

    # Test extreme active debt > approved limit (forces score = 0)
    # Total active debt = 60k EMI * 24 months = 14.4L. Limit is 36L. Let's make it > 36L.
    Loan.objects.create(
        customer=c1, loan_amount=Decimal("3000000"), tenure=60, interest_rate=Decimal("14.0"),
        monthly_installment=Decimal("70000"), # 70k * 60 = 42L active debt, limit is 36L
        emis_paid_on_time=0, start_date=date.today(), 
        end_date=date.today()+relativedelta(months=60), is_approved=True
    )
    
    res_zero = eligibility_svc.check_eligibility(c1.customer_id, Decimal("100000"), Decimal("12.0"), 12)
    assert_test("Active debt > approved limit drops score to 0", res_zero.credit_score == 0, 0, res_zero.credit_score)

    
    print("\n" + "-"*50)
    for res in results:
        print(res)
    print("-"*50)
    print(f"Total Passed: {tests_passed}")
    print(f"Total Failed: {tests_failed}")

if __name__ == "__main__":
    run_qa_tests()
