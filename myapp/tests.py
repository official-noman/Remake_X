import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Order, OrderItem, Product

User = get_user_model()
PASSWORD = "Str0ng!Passw0rd#42"
DELIVERY = {
    "delivery_name": "Test Buyer",
    "delivery_phone": "01712345678",
    "delivery_address": "House 1, Road 2, Dhanmondi, Dhaka",
}


def make_user(email="buyer@example.com", **kwargs):
    return User.objects.create_user(
        username=email, email=email, password=PASSWORD,
        full_name="Test Buyer", **kwargs,
    )


class StorefrontTestCase(TestCase):
    def setUp(self):
        self.seller = make_user("seller@example.com", user_type="seller")
        self.buyer = make_user()
        self.product = Product.objects.create(
            seller=self.seller, name="Upcycled Chair", description="A chair",
            price=Decimal("100.00"), discount_percentage=10, quantity=5,
            is_available=True,
        )  # discounted price: 90.00

    def login_buyer(self):
        self.client.force_login(self.buyer)

    def set_cart(self, cart):
        session = self.client.session
        session["cart"] = cart
        session.save()


class AuthTests(StorefrontTestCase):
    def test_register_then_login(self):
        response = self.client.post(reverse("register"), {
            "full_name": "New User",
            "email": "new@example.com",
            "password1": PASSWORD,
            "password2": PASSWORD,
            "user_type": "buyer",
        })
        self.assertRedirects(response, reverse("home"))
        self.assertTrue(User.objects.filter(email="new@example.com").exists())

        # Logout is POST-only.
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.client.post(reverse("logout"))

        response = self.client.post(reverse("login"), {
            "username": "new@example.com", "password": PASSWORD,
        })
        self.assertRedirects(response, reverse("home"))

    def test_landing_is_public_and_login_page_exists(self):
        self.assertEqual(self.client.get(reverse("landing")).status_code, 200)
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_password_reset_pages_render(self):
        self.assertEqual(self.client.get(reverse("password_reset")).status_code, 200)
        response = self.client.post(
            reverse("password_reset"), {"email": self.buyer.email}
        )
        self.assertRedirects(response, reverse("password_reset_done"))


class CartTests(StorefrontTestCase):
    def test_cart_route_exists_and_add_to_cart(self):
        self.assertEqual(reverse("cart"), "/cart/")
        self.assertEqual(self.client.get(reverse("cart")).status_code, 200)

        response = self.client.post(reverse("add_to_cart", args=[self.product.id]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session["cart"], {str(self.product.id): 1})

        # Mutations are POST-only.
        self.assertEqual(
            self.client.get(reverse("add_to_cart", args=[self.product.id])).status_code,
            405,
        )
        self.assertEqual(
            self.client.get(reverse("remove_from_cart", args=[self.product.id])).status_code,
            405,
        )
        self.assertEqual(
            self.client.get(reverse("delete_from_cart", args=[self.product.id])).status_code,
            405,
        )

    def test_add_to_cart_rejects_open_redirect_and_caps_at_stock(self):
        self.set_cart({str(self.product.id): 5})  # already at stock cap
        response = self.client.post(
            reverse("add_to_cart", args=[self.product.id]),
            {"next": "https://evil.example.com/phish"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("evil.example.com", response["Location"])
        self.assertEqual(self.client.session["cart"][str(self.product.id)], 5)

    def test_add_to_cart_unavailable_product(self):
        self.product.is_available = False
        self.product.save()
        self.client.post(reverse("add_to_cart", args=[self.product.id]))
        self.assertEqual(self.client.session.get("cart", {}), {})

    def test_cart_prunes_deleted_items_instead_of_404(self):
        self.set_cart({"999999": 1, str(self.product.id): 1})
        response = self.client.get(reverse("cart"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.session["cart"], {str(self.product.id): 1})


class CheckoutTests(StorefrontTestCase):
    def test_checkout_requires_login_and_get_creates_no_order(self):
        response = self.client.get(reverse("checkout"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

        self.login_buyer()
        self.set_cart({str(self.product.id): 1})
        response = self.client.get(reverse("checkout"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Order.objects.count(), 0)

    def test_cod_checkout_creates_order_decrements_stock_clears_cart(self):
        self.login_buyer()
        self.set_cart({str(self.product.id): 2})
        response = self.client.post(
            reverse("checkout"), {**DELIVERY, "payment_method": "cod"}
        )
        self.assertRedirects(response, reverse("orders"))

        order = Order.objects.get()
        self.assertEqual(order.buyer, self.buyer)
        self.assertEqual(order.status, Order.Status.COD_PENDING)
        self.assertEqual(order.payment_method, Order.PaymentMethod.COD)
        self.assertEqual(order.total, Decimal("180.00"))
        item = order.items.get()
        self.assertEqual(item.name, "Upcycled Chair")
        self.assertEqual(item.unit_price, Decimal("90.00"))
        self.assertEqual(item.quantity, 2)
        self.assertEqual(item.line_total, Decimal("180.00"))

        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 3)
        self.assertEqual(self.client.session["cart"], {})

    def test_cod_checkout_over_stock_is_rejected(self):
        self.login_buyer()
        # Bypass the cart cap by writing the session directly.
        self.set_cart({str(self.product.id): 99})
        response = self.client.post(
            reverse("checkout"), {**DELIVERY, "payment_method": "cod"}
        )
        self.assertRedirects(response, reverse("cart"))  # bounced back, no order
        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 5)

    @override_settings(STRIPE_SECRET_KEY="")
    def test_stripe_checkout_without_key_leaves_order_pending(self):
        self.login_buyer()
        self.set_cart({str(self.product.id): 1})
        response = self.client.post(
            reverse("checkout"), {**DELIVERY, "payment_method": "stripe"}
        )
        self.assertRedirects(response, reverse("orders"))
        order = Order.objects.get()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertIsNone(order.stripe_session_id)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 5)  # not decremented yet


class PaymentConfirmationTests(StorefrontTestCase):
    def make_pending_stripe_order(self):
        order = Order.objects.create(
            buyer=self.buyer, status=Order.Status.PENDING,
            payment_method=Order.PaymentMethod.STRIPE,
            total=Decimal("180.00"), stripe_session_id="cs_test_123",
            **DELIVERY,
        )
        OrderItem.objects.create(
            order=order, product=self.product, name=self.product.name,
            unit_price=Decimal("90.00"), quantity=2,
            line_total=Decimal("180.00"),
        )
        return order

    def test_payment_success_does_not_confirm_or_clear_cart(self):
        order = self.make_pending_stripe_order()
        self.login_buyer()
        self.set_cart({str(self.product.id): 2})
        response = self.client.get(
            reverse("payment_success"), {"session_id": "cs_test_123"}
        )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(self.client.session["cart"], {str(self.product.id): 2})
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 5)

    @override_settings(STRIPE_WEBHOOK_SECRET="whsec_test_secret")
    def test_stripe_webhook_marks_paid_once_and_decrements_once(self):
        order = self.make_pending_stripe_order()
        event = {
            "type": "checkout.session.completed",
            "data": {"object": {
                "id": "cs_test_123",
                "client_reference_id": str(order.id),
                "metadata": {"order_id": str(order.id)},
            }},
        }
        with patch(
            "stripe.Webhook.construct_event", return_value=event
        ) as construct:
            for _ in range(2):  # Stripe may deliver the same event twice
                response = self.client.post(
                    reverse("stripe_webhook"),
                    data=b"{}",
                    content_type="application/json",
                    HTTP_STRIPE_SIGNATURE="t=1,v1=fake",
                )
                self.assertEqual(response.status_code, 200)
        construct.assert_called()
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 3)  # decremented exactly once

    @override_settings(STRIPE_WEBHOOK_SECRET="whsec_test_secret")
    def test_stripe_webhook_rejects_bad_signature(self):
        order = self.make_pending_stripe_order()
        with patch(
            "stripe.Webhook.construct_event", side_effect=ValueError("bad payload")
        ):
            response = self.client.post(
                reverse("stripe_webhook"),
                data=b"{}",
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="t=1,v1=bad",
            )
        self.assertEqual(response.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)


class MiscTests(StorefrontTestCase):
    def test_explore_pagination_12_per_page(self):
        Product.objects.bulk_create([
            Product(
                seller=self.seller, name=f"Item {i}", description="x",
                price=Decimal("10.00"), quantity=1, is_available=True,
            )
            for i in range(12)
        ])  # 13 available in total
        response = self.client.get(reverse("landing"))
        self.assertEqual(len(response.context["products"]), 12)
        response = self.client.get(reverse("landing"), {"page": 2})
        self.assertEqual(len(response.context["products"]), 1)

    def test_orders_page_lists_only_own_orders(self):
        Order.objects.create(
            buyer=self.buyer, status=Order.Status.COD_PENDING,
            payment_method=Order.PaymentMethod.COD,
            total=Decimal("90.00"), **DELIVERY,
        )
        other = make_user("other@example.com")
        Order.objects.create(
            buyer=other, status=Order.Status.COD_PENDING,
            payment_method=Order.PaymentMethod.COD,
            total=Decimal("90.00"), **DELIVERY,
        )
        self.login_buyer()
        response = self.client.get(reverse("orders"))
        self.assertEqual(len(response.context["orders"]), 1)

    def test_hire_designer_uses_server_price_and_rejects_unknown(self):
        self.assertEqual(
            self.client.post(
                reverse("hire_designer_request"),
                data=json.dumps({"name": "John Doe"}),
                content_type="application/json",
            ).status_code,
            302,  # login required
        )
        self.login_buyer()
        response = self.client.post(
            reverse("hire_designer_request"),
            data=json.dumps({"name": "John Doe", "charge": "1"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["charge"], "49")  # not the client's 1

        response = self.client.post(
            reverse("hire_designer_request"),
            data=json.dumps({"name": "Nobody Real", "charge": "1"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_chat_requires_login_and_caps_message_length(self):
        self.assertEqual(self.client.get(reverse("chat")).status_code, 302)
        self.login_buyer()
        response = self.client.post(
            reverse("chat_send"),
            data=json.dumps({"message": "x" * 2001}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_legal_pages_render(self):
        for name in ("terms", "privacy", "refund", "shipping", "contact"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
