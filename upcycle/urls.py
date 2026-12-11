from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path, reverse_lazy

from myapp import views
from odoo_sync.health import healthz_view, readyz_view

urlpatterns = [
    # Probes: liveness (no deps) + readiness (DB/cache), never depend on Odoo
    path("healthz/", healthz_view, name="healthz"),
    path("readyz/", readyz_view, name="readyz"),

    path("admin/", admin.site.urls),

    # Public landing page (collection) + authentication
    path("", views.explore_collection_view, name="landing"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("register/", views.register_view, name="register"),
    path("home/", views.home_view, name="home"),
    path("profile/", views.profile_view, name="profile"),
    path("orders/", views.orders_view, name="orders"),

    # Password reset (Django auth views + templates/registration/*)
    path(
        "password-reset/",
        auth_views.PasswordResetView.as_view(
            template_name="registration/password_reset_form.html",
            email_template_name="registration/password_reset_email.html",
            subject_template_name="registration/password_reset_subject.txt",
            success_url=reverse_lazy("password_reset_done"),
        ),
        name="password_reset",
    ),
    path(
        "password-reset/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="registration/password_reset_done.html"
        ),
        name="password_reset_done",
    ),
    path(
        "password-reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="registration/password_reset_confirm.html",
            success_url=reverse_lazy("password_reset_complete"),
        ),
        name="password_reset_confirm",
    ),
    path(
        "password-reset/complete/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="registration/password_reset_complete.html"
        ),
        name="password_reset_complete",
    ),

    # Product management
    path("buyproduct/", views.buy_product_view, name="buy_product"),
    path("sellproduct/", views.sell_product_view, name="sell_product"),
    path("explore_collection/", views.explore_collection_view, name="explore_collection"),
    path("explore/", views.explore_collection_view, name="explore"),

    # Shopping cart (mutations are POST-only in the views)
    path("cart/", views.cart_view, name="cart"),
    path("add_to_cart/<str:product_id>/", views.add_to_cart, name="add_to_cart"),
    path("remove_from_cart/<str:product_id>/", views.remove_from_cart, name="remove_from_cart"),
    path("delete_from_cart/<str:product_id>/", views.delete_from_cart, name="delete_from_cart"),

    # Checkout & Stripe payments (webhook is the source of truth for PAID)
    path("checkout/", views.checkout_view, name="checkout"),
    path("checkout/webhook/", views.stripe_webhook, name="stripe_webhook"),
    path("checkout/success/", views.payment_success, name="payment_success"),
    path("checkout/cancel/", views.payment_cancel, name="payment_cancel"),

    # Designer hiring
    path("hire-designer/", views.hire_designer_view, name="hire_designer"),
    path("hire-designer/request/", views.hire_designer_request, name="hire_designer_request"),

    # AI chatbot (Groq)
    path("chat/", views.chat_page, name="chat"),
    path("chat/send/", views.chat_send, name="chat_send"),
    path("chat/clear/", views.chat_clear, name="chat_clear"),

    # Legal / info pages
    path("terms/", views.terms_view, name="terms"),
    path("privacy/", views.privacy_view, name="privacy"),
    path("refund/", views.refund_view, name="refund"),
    path("shipping/", views.shipping_view, name="shipping"),
    path("contact/", views.contact_view, name="contact"),

    # Odoo Sync API
    path("api/v1/odoo-sync/", include("odoo_sync.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
