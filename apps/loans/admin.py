from django.contrib import admin

from .models import Loan


@admin.register(Loan)
class LoanAdmin(admin.ModelAdmin):
    """Admin configuration for the Loan model."""

    list_display = (
        "loan_id",
        "customer",
        "loan_amount",
        "interest_rate",
        "tenure",
        "monthly_installment",
        "is_approved",
        "start_date",
        "end_date",
        "created_at",
    )
    list_filter = ("is_approved", "start_date", "end_date")
    search_fields = (
        "customer__first_name",
        "customer__last_name",
        "customer__phone_number",
    )
    readonly_fields = ("loan_id", "created_at", "updated_at")
    raw_id_fields = ("customer",)
    ordering = ("-created_at",)
