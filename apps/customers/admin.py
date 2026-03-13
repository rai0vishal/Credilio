from django.contrib import admin

from .models import Customer


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    """Admin configuration for the Customer model."""

    list_display = (
        "customer_id",
        "first_name",
        "last_name",
        "phone_number",
        "monthly_salary",
        "approved_limit",
        "current_debt",
        "created_at",
    )
    list_filter = ("created_at",)
    search_fields = ("first_name", "last_name", "phone_number")
    readonly_fields = ("customer_id", "created_at", "updated_at")
    ordering = ("-created_at",)
