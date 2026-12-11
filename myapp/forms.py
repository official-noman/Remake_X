import re
from decimal import Decimal

from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import CustomUser, Order, Product


class CustomUserCreationForm(UserCreationForm):
    full_name = forms.CharField(max_length=100, required=True, label="Full Name")
    email = forms.EmailField(required=True, label="Email Address")
    USER_TYPE_CHOICES = [("buyer", "Buyer"), ("seller", "Seller")]
    user_type = forms.ChoiceField(choices=USER_TYPE_CHOICES, required=True, label="User Type")

    class Meta:
        model = CustomUser
        fields = ("full_name", "email", "password1", "password2", "user_type")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if CustomUser.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.username = self.cleaned_data["email"]
        user.full_name = self.cleaned_data["full_name"]
        user.user_type = self.cleaned_data["user_type"]
        if commit:
            user.save()
        return user


class ProductForm(forms.ModelForm):
    is_upcycled = forms.TypedChoiceField(
        choices=[(True, "Yes"), (False, "No")],
        coerce=lambda value: value in (True, "True", "true", "1"),
        widget=forms.RadioSelect,
        required=True,
        label="Is this product upcycled?",
    )

    class Meta:
        model = Product
        fields = [
            "name", "category", "description", "price", "discount_percentage",
            "quantity", "materials", "shipping_info", "image", "is_available",
            "is_upcycled",
        ]
        widgets = {
            "is_available": forms.HiddenInput(),
            "price": forms.NumberInput(attrs={"min": "0", "step": "0.01"}),
            "discount_percentage": forms.NumberInput(attrs={"min": 0, "max": 100}),
            "quantity": forms.NumberInput(attrs={"min": 0}),
        }

    def clean_price(self):
        price = self.cleaned_data["price"]
        if price is None or price < Decimal("0"):
            raise forms.ValidationError("Price cannot be negative.")
        return price

    def clean_discount_percentage(self):
        discount = self.cleaned_data["discount_percentage"]
        if discount is None or not 0 <= discount <= 100:
            raise forms.ValidationError("Discount must be between 0 and 100 percent.")
        return discount

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        if quantity is None or quantity < 0:
            raise forms.ValidationError("Quantity cannot be negative.")
        return quantity


class CheckoutForm(forms.Form):
    """Delivery details + payment method collected at checkout."""

    delivery_name = forms.CharField(max_length=150, label="Full name")
    delivery_phone = forms.CharField(max_length=32, label="Phone number")
    delivery_address = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}), label="Delivery address"
    )
    payment_method = forms.ChoiceField(
        choices=Order.PaymentMethod.choices,
        widget=forms.RadioSelect,
        initial=Order.PaymentMethod.COD,
        label="Payment method",
    )

    def clean_delivery_name(self):
        name = self.cleaned_data["delivery_name"].strip()
        if len(name) < 2:
            raise forms.ValidationError("Please enter the recipient's name.")
        return name

    def clean_delivery_phone(self):
        phone = self.cleaned_data["delivery_phone"].strip()
        digits = re.sub(r"\D", "", phone)
        if not re.fullmatch(r"\+?[\d\s\-()]+", phone) or not 7 <= len(digits) <= 15:
            raise forms.ValidationError("Please enter a valid phone number.")
        return phone

    def clean_delivery_address(self):
        address = self.cleaned_data["delivery_address"].strip()
        if len(address) < 10:
            raise forms.ValidationError(
                "Please enter a fuller delivery address (house/road/area/city)."
            )
        return address
