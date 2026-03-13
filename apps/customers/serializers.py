"""
DRF serializers for the Customer app.
"""

from rest_framework import serializers

from apps.customers.models import Customer


class CustomerRegistrationSerializer(serializers.Serializer):
    """
    Input serializer for ``POST /api/register/``.

    Accepts the customer's basic information.  ``approved_limit`` is
    computed server-side and must NOT be supplied by the client.
    """

    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    age = serializers.IntegerField(min_value=18)
    phone_number = serializers.CharField(max_length=15)
    monthly_salary = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=0,
    )

    def validate_phone_number(self, value):
        """Ensure phone number is unique."""
        if Customer.objects.filter(phone_number=value).exists():
            raise serializers.ValidationError(
                "A customer with this phone number already exists."
            )
        return value.strip()


class CustomerResponseSerializer(serializers.ModelSerializer):
    """
    Output serializer — returns the full customer record after
    registration, including the auto-calculated ``approved_limit``.
    """

    name = serializers.SerializerMethodField()

    class Meta:
        model = Customer
        fields = [
            "customer_id",
            "name",
            "age",
            "phone_number",
            "monthly_salary",
            "approved_limit",
        ]

    @staticmethod
    def get_name(obj) -> str:
        return f"{obj.first_name} {obj.last_name}".strip()
