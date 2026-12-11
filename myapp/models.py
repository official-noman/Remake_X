from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q


class CustomUser(AbstractUser):
    full_name = models.CharField(max_length=100, default="")
    email = models.EmailField(unique=True)
    USER_TYPE_CHOICES = [("buyer", "Buyer"), ("seller", "Seller")]
    user_type = models.CharField(max_length=10, choices=USER_TYPE_CHOICES, default="buyer")
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    def __str__(self):
        return self.email


class Product(models.Model):
    CATEGORY_CHOICES = [
        ("furniture", "Furniture"),
        ("decor", "Home Decor"),
        ("fashion", "Fashion & Accessories"),
        ("garden", "Garden & Outdoor"),
        ("art", "Art & Collectibles"),
        ("other", "Other"),
    ]
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default="other")
    description = models.TextField()
    price = models.DecimalField(max_digits=10, decimal_places=2)
    discount_percentage = models.PositiveIntegerField(default=0)
    quantity = models.PositiveIntegerField(default=1)
    materials = models.CharField(max_length=255, default="Not specified")
    shipping_info = models.TextField(blank=True, default="Standard shipping")
    image = models.ImageField(upload_to="products/")
    is_available = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    is_upcycled = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0), name="product_price_non_negative"),
            models.CheckConstraint(
                condition=Q(discount_percentage__gte=0, discount_percentage__lte=100),
                name="product_discount_between_0_and_100",
            ),
            models.CheckConstraint(condition=Q(quantity__gte=0), name="product_quantity_non_negative"),
        ]

    def discounted_price(self):
        discount = Decimal(self.discount_percentage) / Decimal(100)
        return (self.price * (Decimal(1) - discount)).quantize(Decimal("0.01"))

    def __str__(self):
        return f"{self.name} - ${self.discounted_price():.2f}"


class Profile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    image = models.ImageField(upload_to="profile_pics/", default="default_user.png")

    def __str__(self):
        return f"{self.user.username} Profile"


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending payment"
        PAID = "PAID", "Paid"
        COD_PENDING = "COD_PENDING", "Cash on delivery pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        SHIPPED = "SHIPPED", "Shipped"
        DELIVERED = "DELIVERED", "Delivered"
        CANCELLED = "CANCELLED", "Cancelled"

    class PaymentMethod(models.TextChoices):
        STRIPE = "stripe", "Card (Stripe)"
        COD = "cod", "Cash on delivery"

    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="orders"
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    payment_method = models.CharField(
        max_length=10, choices=PaymentMethod.choices, default=PaymentMethod.COD
    )
    total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    delivery_name = models.CharField(max_length=150)
    delivery_phone = models.CharField(max_length=32)
    delivery_address = models.TextField()
    # Unique so one Stripe Checkout Session maps to at most one order;
    # nullable because COD orders never get one.
    stripe_session_id = models.CharField(max_length=255, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(total__gte=0), name="order_total_non_negative"),
        ]

    def __str__(self):
        return f"Order #{self.pk} ({self.get_status_display()})"


class OrderItem(models.Model):
    """One order line. Name/price are checkout-time snapshots so later
    product edits or deletions never rewrite order history."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="order_items"
    )
    # OdooProduct.odoo_id (integer id in Odoo) for Odoo-sourced lines. Plain
    # integer, not an FK, so history survives the sync table being rebuilt.
    odoo_product_id = models.IntegerField(null=True, blank=True)
    name = models.CharField(max_length=512)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(unit_price__gte=0), name="order_item_unit_price_non_negative"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="order_item_quantity_positive"
            ),
            models.CheckConstraint(
                condition=Q(line_total__gte=0), name="order_item_line_total_non_negative"
            ),
        ]

    def __str__(self):
        return f"{self.name} x{self.quantity} (order #{self.order_id})"
