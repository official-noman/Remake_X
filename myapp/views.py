import json
import logging
import os
import uuid
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import quote

import stripe
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.core.cache import cache
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Q
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST
from groq import APIConnectionError, APIStatusError, Groq, RateLimitError

from odoo_sync.models import OdooProduct

from .forms import CheckoutForm, CustomUserCreationForm, ProductForm
from .models import Order, OrderItem, Product, Profile

logger = logging.getLogger(__name__)

# login_url is pinned to our named route so redirects work even if
# settings.LOGIN_URL is not configured.
login_required = login_required(login_url="login")

CENT = Decimal("0.01")

# Server-side designer price list. The hire page displays these same
# designers; the client-sent charge is never trusted. Owner: replace with
# real designers/prices (or a Designer model) before launch.
DESIGNERS = {
    "John Doe": Decimal("49"),
    "Jane Smith": Decimal("99"),
    "Alex Green": Decimal("29"),
    "Emily Brown": Decimal("59"),
    "Michael Lee": Decimal("39"),
    "Sarah Johnson": Decimal("79"),
}

# ── Groq client (singleton) ──────────────────────────────────────────────────

_groq_client = None


def get_groq_client():
    global _groq_client
    if _groq_client is None:
        api_key = os.environ.get("GROQ_API_KEY") or getattr(settings, "GROQ_API_KEY", "")
        if not api_key:
            raise EnvironmentError("GROQ_API_KEY is not set.")
        _groq_client = Groq(api_key=api_key)
    return _groq_client


MODEL = "llama-3.3-70b-versatile"
MAX_TURNS = 20
MAX_CHAT_MESSAGE_CHARS = 2000
SYSTEM_PROMPT = "You are a helpful, concise, and friendly AI assistant."


def _safe_next(request, candidate, fallback="explore_collection"):
    if candidate and url_has_allowed_host_and_scheme(
        candidate, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return candidate
    return reverse(fallback)


# ── Auth views ───────────────────────────────────────────────────────────────

@login_required
def home_view(request):
    products = OdooProduct.objects.filter(sync_status="SYNCED", odoo_active=True)[:12]
    return render(request, "home.html", {"odoo_products": products})


def register_view(request):
    if request.method == "POST":
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Registration successful! Welcome to Remake_X.")
            return redirect("home")
    else:
        form = CustomUserCreationForm()
    return render(request, "register.html", {"form": form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect("home")
    if request.method == "POST":
        form = AuthenticationForm(data=request.POST)
        if form.is_valid():
            login(request, form.get_user())
            return redirect(_safe_next(request, request.POST.get("next"), fallback="home"))
    else:
        form = AuthenticationForm()
    return render(request, "login.html", {"form": form, "next": request.GET.get("next", "")})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("login")


# ── Product views ────────────────────────────────────────────────────────────

@login_required
def sell_product_view(request):
    if request.method == "POST":
        form = ProductForm(request.POST, request.FILES)
        if form.is_valid():
            product = form.save(commit=False)
            product.seller = request.user
            # New listings start unavailable pending review.
            product.is_available = False
            product.save()
            messages.success(
                request,
                "Product listed successfully! It will be reviewed and made available soon.",
            )
            form = ProductForm(initial={"is_available": True})
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = ProductForm(initial={"is_available": True})
    return render(request, "sellproduct.html", {"form": form})


def explore_collection_view(request):
    """Public landing / collection page with search and pagination (12/page
    for each of the local and Odoo catalogues)."""
    query = (request.GET.get("q") or "").strip()
    products = Product.objects.filter(is_available=True).order_by("-created_at")
    odoo_products = OdooProduct.objects.filter(sync_status="SYNCED", odoo_active=True)
    if query:
        products = products.filter(Q(name__icontains=query) | Q(description__icontains=query))
        odoo_products = odoo_products.filter(
            Q(odoo_name__icontains=query) | Q(odoo_categ_name__icontains=query)
        )
    page_number = request.GET.get("page")
    products_page = Paginator(products, 12).get_page(page_number)
    odoo_page = Paginator(odoo_products, 12).get_page(page_number)
    total_pages = max(products_page.paginator.num_pages, odoo_page.paginator.num_pages)
    current_page = max(products_page.number, odoo_page.number)
    return render(request, "explore_collection.html", {
        "products": products_page,
        "odoo_products": odoo_page,
        "page_obj": products_page,
        "query": query,
        "current_page": current_page,
        "total_pages": total_pages,
        "has_previous_page": current_page > 1,
        "has_next_page": current_page < total_pages,
        "previous_page_number": current_page - 1,
        "next_page_number": current_page + 1,
    })


def buy_product_view(request):
    products = Product.objects.filter(is_available=True)
    return render(request, "buyproduct.html", {"products": products})


# ── Cart ─────────────────────────────────────────────────────────────────────
# Session cart: {"<local product id>": qty, "odoo_<OdooProduct uuid>": qty}

def _lookup_cart_product(item_id):
    """Return (product, is_odoo, name, desc, unit_price, stock, image_url)
    or None if the product is gone / unavailable / out of stock."""
    if item_id.startswith("odoo_"):
        try:
            pk = uuid.UUID(item_id[len("odoo_"):])
        except (ValueError, AttributeError):
            return None
        product = OdooProduct.objects.filter(
            pk=pk, sync_status="SYNCED", odoo_active=True
        ).first()
        if product is None:
            return None
        stock = int(product.odoo_qty_available or 0)
        if stock < 1:
            return None
        return (
            product, True, product.odoo_name,
            product.odoo_categ_name or "Upcycled Product",
            Decimal(product.odoo_price).quantize(CENT), stock, None,
        )
    if not str(item_id).isdigit():
        return None
    product = Product.objects.filter(pk=item_id, is_available=True).first()
    if product is None or product.quantity < 1:
        return None
    image_url = product.image.url if product.image else None
    return (
        product, False, product.name, product.description,
        product.discounted_price(), product.quantity, image_url,
    )


def _resolve_cart(request):
    """Resolve the session cart to displayable items.

    Deleted/unavailable/out-of-stock entries are pruned from the session
    (never a 404) and quantities are capped at current stock.
    Returns (items, total, removed_count).
    """
    cart = request.session.get("cart", {}) or {}
    items, total, removed = [], Decimal("0.00"), 0
    cleaned = {}
    for item_id, raw_qty in list(cart.items()):
        try:
            quantity = int(raw_qty)
        except (TypeError, ValueError):
            removed += 1
            continue
        found = _lookup_cart_product(str(item_id))
        if found is None or quantity < 1:
            removed += 1
            continue
        product, is_odoo, name, desc, price, stock, image_url = found
        quantity = min(quantity, stock)
        cleaned[str(item_id)] = quantity
        line_total = (price * quantity).quantize(CENT)
        items.append({
            "product": product,
            "quantity": quantity,
            "total": line_total,
            "display_name": name,
            "display_desc": desc,
            "display_price": price,
            "display_image": image_url,
            "is_odoo": is_odoo,
            "item_id": str(item_id),
            "stock": stock,
        })
        total += line_total
    if cleaned != cart:
        request.session["cart"] = cleaned
        request.session.modified = True
    return items, total.quantize(CENT), removed


def cart_view(request):
    cart_items, total, removed = _resolve_cart(request)
    if removed:
        messages.warning(
            request,
            "Some items were removed from your cart because they are no longer available.",
        )
    return render(request, "cart.html", {"cart_items": cart_items, "total": total})


@require_POST
def add_to_cart(request, product_id):
    found = _lookup_cart_product(str(product_id))
    if found is None:
        messages.error(request, "That product is no longer available.")
        return redirect(_safe_next(request, request.POST.get("next")))
    stock = found[5]
    cart = request.session.get("cart", {}) or {}
    current = int(cart.get(str(product_id), 0) or 0)
    if current >= stock:
        messages.warning(request, f"Only {stock} in stock — your cart already has the maximum.")
    else:
        cart[str(product_id)] = current + 1
        request.session["cart"] = cart
        request.session.modified = True
        messages.success(request, "Product added to cart!")
    candidate = request.POST.get("next") or request.META.get("HTTP_REFERER")
    return redirect(_safe_next(request, candidate))


@require_POST
def remove_from_cart(request, product_id):
    cart = request.session.get("cart", {}) or {}
    if str(product_id) in cart:
        if int(cart[str(product_id)]) > 1:
            cart[str(product_id)] = int(cart[str(product_id)]) - 1
        else:
            del cart[str(product_id)]
        request.session["cart"] = cart
        request.session.modified = True
    return redirect("cart")


@require_POST
def delete_from_cart(request, product_id):
    cart = request.session.get("cart", {}) or {}
    if str(product_id) in cart:
        del cart[str(product_id)]
        request.session["cart"] = cart
        request.session.modified = True
    return redirect("cart")


# ── Orders / checkout ────────────────────────────────────────────────────────

@login_required
def orders_view(request):
    orders = (
        Order.objects.filter(buyer=request.user)
        .prefetch_related("items")
        .order_by("-created_at")
    )
    return render(request, "orders.html", {"orders": orders})


def _decrement_stock_for_order(order):
    """Decrement stock for every line. Caller must hold the order row lock
    and have verified this runs exactly once (status transition guard)."""
    for item in order.items.all():
        if item.product_id:
            Product.objects.filter(pk=item.product_id, quantity__gte=item.quantity).update(
                quantity=F("quantity") - item.quantity
            )
        elif item.odoo_product_id is not None:
            OdooProduct.objects.filter(
                odoo_id=item.odoo_product_id,
                odoo_qty_available__gte=item.quantity,
            ).update(odoo_qty_available=F("odoo_qty_available") - item.quantity)


class _OutOfStock(Exception):
    pass


def _create_order_from_cart(request, form):
    """Create Order + items in one transaction, re-checking stock under
    select_for_update. COD decrements stock immediately; Stripe orders stay
    PENDING (stock decremented by the webhook once payment is verified).
    Raises _OutOfStock with a user-facing message."""
    cart = request.session.get("cart", {}) or {}
    with transaction.atomic():
        lines, total = [], Decimal("0.00")
        for item_id, raw_qty in cart.items():
            quantity = int(raw_qty)
            if str(item_id).startswith("odoo_"):
                try:
                    pk = uuid.UUID(str(item_id)[len("odoo_"):])
                except ValueError:
                    raise _OutOfStock("An item in your cart is no longer available.")
                product = (
                    OdooProduct.objects.select_for_update()
                    .filter(pk=pk, sync_status="SYNCED", odoo_active=True)
                    .first()
                )
                if product is None or int(product.odoo_qty_available or 0) < quantity:
                    raise _OutOfStock(
                        "An item in your cart is out of stock or no longer available."
                    )
                unit_price = Decimal(product.odoo_price).quantize(CENT)
                lines.append({
                    "product": None,
                    "odoo_product_id": product.odoo_id,
                    "name": product.odoo_name[:512],
                    "unit_price": unit_price,
                    "quantity": quantity,
                })
            else:
                if not str(item_id).isdigit():
                    raise _OutOfStock("An item in your cart is no longer available.")
                product = (
                    Product.objects.select_for_update()
                    .filter(pk=item_id, is_available=True)
                    .first()
                )
                if product is None or product.quantity < quantity:
                    raise _OutOfStock(
                        "An item in your cart is out of stock or no longer available."
                    )
                lines.append({
                    "product": product,
                    "odoo_product_id": None,
                    "name": product.name[:512],
                    "unit_price": product.discounted_price(),
                    "quantity": quantity,
                })
            total += (lines[-1]["unit_price"] * quantity).quantize(CENT)
        if not lines:
            raise _OutOfStock("Your cart is empty.")
        payment_method = form.cleaned_data["payment_method"]
        order = Order.objects.create(
            buyer=request.user,
            status=(
                Order.Status.COD_PENDING
                if payment_method == Order.PaymentMethod.COD
                else Order.Status.PENDING
            ),
            payment_method=payment_method,
            total=total.quantize(CENT),
            delivery_name=form.cleaned_data["delivery_name"],
            delivery_phone=form.cleaned_data["delivery_phone"],
            delivery_address=form.cleaned_data["delivery_address"],
        )
        OrderItem.objects.bulk_create([
            OrderItem(
                order=order,
                line_total=(line["unit_price"] * line["quantity"]).quantize(CENT),
                **line,
            )
            for line in lines
        ])
        if payment_method == Order.PaymentMethod.COD:
            _decrement_stock_for_order(order)
        return order


@login_required
def checkout_view(request):
    if request.method == "POST":
        # Never silently shrink an order: if the cart asks for more than
        # current stock, send the buyer back to the cart to review.
        for item_id, raw_qty in (request.session.get("cart", {}) or {}).items():
            found = _lookup_cart_product(str(item_id))
            try:
                quantity = int(raw_qty)
            except (TypeError, ValueError):
                continue
            if found is not None and quantity > found[5]:
                messages.error(
                    request,
                    f"Only {found[5]} of \"{found[2]}\" in stock. "
                    "Please review your cart.",
                )
                return redirect("cart")
    cart_items, total, removed = _resolve_cart(request)
    if removed:
        messages.warning(
            request,
            "Some items were removed from your cart because they are no longer available.",
        )
    if not cart_items:
        messages.warning(request, "Your cart is empty.")
        return redirect("explore_collection")

    if request.method == "POST":
        form = CheckoutForm(request.POST)
        if form.is_valid():
            try:
                order = _create_order_from_cart(request, form)
            except _OutOfStock as exc:
                messages.error(request, str(exc))
                return redirect("cart")

            if order.payment_method == Order.PaymentMethod.COD:
                request.session["cart"] = {}
                request.session.modified = True
                messages.success(
                    request,
                    f"Order #{order.pk} placed. Please keep ${order.total} ready "
                    "for cash on delivery.",
                )
                return redirect("orders")

            # Stripe: order exists (PENDING) before we talk to Stripe.
            secret_key = getattr(settings, "STRIPE_SECRET_KEY", "") or ""
            if not secret_key:
                logger.error("Stripe checkout attempted without STRIPE_SECRET_KEY")
                messages.error(
                    request,
                    "Card payment is not configured yet. Your order is saved as "
                    f"pending (#{order.pk}); please choose cash on delivery or "
                    "contact us.",
                )
                return redirect("orders")
            stripe.api_key = secret_key
            line_items = [
                {
                    "price_data": {
                        "currency": "usd",
                        "unit_amount": int(
                            (item.unit_price * 100).quantize(
                                Decimal("1"), rounding=ROUND_HALF_UP
                            )
                        ),
                        "product_data": {"name": item.name[:250]},
                    },
                    "quantity": item.quantity,
                }
                for item in order.items.all()
            ]
            try:
                session = stripe.checkout.Session.create(
                    payment_method_types=["card"],
                    line_items=line_items,
                    mode="payment",
                    client_reference_id=str(order.pk),
                    metadata={"order_id": str(order.pk)},
                    success_url=(
                        request.build_absolute_uri(reverse("payment_success"))
                        + "?session_id={CHECKOUT_SESSION_ID}"
                    ),
                    cancel_url=request.build_absolute_uri(reverse("payment_cancel")),
                )
            except stripe.error.StripeError as exc:
                logger.exception("Stripe session creation failed for order %s", order.pk)
                messages.error(
                    request,
                    "Payment setup failed: "
                    + (getattr(exc, "user_message", None) or "please try again."),
                )
                return redirect("orders")
            order.stripe_session_id = session.id
            order.save(update_fields=["stripe_session_id", "updated_at"])
            # 303 so the browser issues a GET to Stripe Checkout.
            response = HttpResponseRedirect(session.url)
            response.status_code = 303
            return response
    else:
        form = CheckoutForm(initial={
            "delivery_name": request.user.get_full_name() or request.user.full_name or "",
        })
    return render(request, "checkout.html", {
        "display_items": cart_items,
        "cart_items": cart_items,
        "total": total,
        "form": form,
    })


def _event_get(obj, key, default=None):
    """Read a key from a Stripe event/object whether it is a dict (tests,
    raw JSON) or a StripeObject (attribute + mapping access)."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    value = getattr(obj, key, None)
    if value is not None:
        return value
    try:
        return obj[key]
    except Exception:
        return default


@csrf_exempt
@require_POST
def stripe_webhook(request):
    """Verify and handle Stripe webhooks. This — not the success page — is
    what marks an order PAID and decrements stock, exactly once."""
    webhook_secret = getattr(settings, "STRIPE_WEBHOOK_SECRET", "") or ""
    if not webhook_secret:
        logger.error("Stripe webhook received but STRIPE_WEBHOOK_SECRET is not set")
        return HttpResponse(status=503)
    signature = request.META.get("HTTP_STRIPE_SIGNATURE", "")
    try:
        event = stripe.Webhook.construct_event(request.body, signature, webhook_secret)
    except (ValueError, stripe.error.SignatureVerificationError):
        return HttpResponse(status=400)

    if _event_get(event, "type") != "checkout.session.completed":
        return HttpResponse(status=200)
    session = _event_get(_event_get(event, "data", {}), "object", {})
    session_id = _event_get(session, "id")
    metadata = _event_get(session, "metadata", {}) or {}
    order_id = _event_get(metadata, "order_id") or _event_get(session, "client_reference_id")

    with transaction.atomic():
        order = None
        if order_id and str(order_id).isdigit():
            order = Order.objects.select_for_update().filter(pk=order_id).first()
        if order is None and session_id:
            order = (
                Order.objects.select_for_update()
                .filter(stripe_session_id=session_id)
                .first()
            )
        if order is None:
            logger.warning("Stripe webhook for unknown order/session %s", session_id)
            return HttpResponse(status=200)  # ack; nothing to do
        if order.status == Order.Status.PAID:
            return HttpResponse(status=200)  # idempotent replay
        if order.status != Order.Status.PENDING:
            logger.warning(
                "Stripe webhook for order %s in status %s; ignoring", order.pk, order.status
            )
            return HttpResponse(status=200)
        if session_id and not order.stripe_session_id:
            order.stripe_session_id = session_id
        order.status = Order.Status.PAID
        order.save(update_fields=["status", "stripe_session_id", "updated_at"])
        _decrement_stock_for_order(order)
    return HttpResponse(status=200)


@login_required
def payment_success(request):
    """Display only. Never confirms payment or clears the cart — the
    verified webhook does that. Shows the order's real current status."""
    order = None
    session_id = request.GET.get("session_id")
    order_id = request.GET.get("order_id")
    if session_id:
        order = (
            Order.objects.filter(buyer=request.user, stripe_session_id=session_id)
            .prefetch_related("items")
            .first()
        )
    if order is None and order_id and str(order_id).isdigit():
        order = (
            Order.objects.filter(buyer=request.user, pk=order_id)
            .prefetch_related("items")
            .first()
        )
    return render(request, "payment_success.html", {"order": order})


@login_required
def payment_cancel(request):
    return render(request, "payment_cancel.html")


# ── Designer hiring ──────────────────────────────────────────────────────────

@login_required
def hire_designer_view(request):
    return render(request, "hire_designer.html", {"designers": DESIGNERS})


@login_required
@require_POST
def hire_designer_request(request):
    try:
        body = json.loads(request.body)
        name = str(body.get("name", "")).strip()
    except (json.JSONDecodeError, ValueError, AttributeError):
        return JsonResponse({"error": "Invalid request."}, status=400)
    # Price comes from the server-side map only; any client-sent charge is ignored.
    charge = DESIGNERS.get(name)
    if charge is None:
        return JsonResponse({"error": "Unknown designer."}, status=400)

    user_email = request.user.email
    if user_email:
        message = (
            f"Hello {request.user.get_full_name() or request.user.full_name or 'there'},\n\n"
            f"We've received your request to hire designer {name}.\n\n"
            f"Designer   : {name}\n"
            f"Session Fee: ${charge} USD\n"
            f"Platform   : Remake_X\n\n"
            f"Our team will connect you with {name} within 24 hours.\n\n"
            "Thank you for choosing sustainable fashion!\n— The Remake_X Team"
        )
        send_mail(
            f"Remake_X — Your Request to Hire {name}",
            message,
            getattr(settings, "DEFAULT_FROM_EMAIL", None),
            [user_email],
            fail_silently=True,
        )

    wa_number = "".join(
        ch for ch in str(getattr(settings, "DESIGNER_WHATSAPP_NUMBER", "") or "") if ch.isdigit()
    )
    whatsapp_url = None
    if wa_number:
        wa_text = f"Hi! I'm interested in hiring designer {name} (Session charge: ${charge}) via Remake_X."
        whatsapp_url = f"https://wa.me/{wa_number}?text={quote(wa_text)}"
    return JsonResponse({
        "status": "success",
        "designer": name,
        "charge": str(charge),
        "whatsapp_url": whatsapp_url,
    })


# ── Chat ─────────────────────────────────────────────────────────────────────

@login_required
def chat_page(request):
    request.session.setdefault("chat_history", [])
    return render(request, "chat/chat.html", {
        "chat_history": request.session["chat_history"],
    })


@login_required
@require_POST
def chat_send(request):
    ip = request.META.get("REMOTE_ADDR", "unknown")
    key = f"chat_rate_limit_{request.user.pk}_{ip}"
    request_count = cache.get(key, 0)
    if request_count >= 10:
        return JsonResponse(
            {"error": "Too many requests. Please wait a minute.", "code": "rate_limit"},
            status=429,
        )
    cache.set(key, request_count + 1, 60)
    try:
        body = json.loads(request.body)
        user_message = str(body.get("message", "")).strip()
    except (json.JSONDecodeError, ValueError, AttributeError):
        return JsonResponse(
            {"error": "Invalid request format.", "code": "bad_request"}, status=400
        )
    if not user_message:
        return JsonResponse(
            {"error": "Message cannot be empty.", "code": "bad_request"}, status=400
        )
    if len(user_message) > MAX_CHAT_MESSAGE_CHARS:
        return JsonResponse(
            {
                "error": f"Message is too long (max {MAX_CHAT_MESSAGE_CHARS} characters).",
                "code": "message_too_long",
            },
            status=400,
        )
    history = request.session.get("chat_history", [])
    history.append({"role": "user", "content": user_message})
    trimmed = history[-(MAX_TURNS * 2):]
    try:
        client = get_groq_client()
        completion = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "system", "content": SYSTEM_PROMPT}] + trimmed,
            temperature=0.7,
            max_tokens=1024,
        )
        reply = completion.choices[0].message.content.strip()
    except RateLimitError:
        history.pop()
        return JsonResponse(
            {"error": "Groq rate limit reached. Please wait and try again.", "code": "rate_limit"},
            status=429,
        )
    except APIConnectionError:
        history.pop()
        return JsonResponse(
            {"error": "Could not reach the AI service. Check your connection.", "code": "connection_error"},
            status=503,
        )
    except APIStatusError as exc:
        history.pop()
        return JsonResponse(
            {"error": f"API error ({exc.status_code}): {exc.message}", "code": "api_error"},
            status=502,
        )
    except EnvironmentError as exc:
        history.pop()
        return JsonResponse({"error": str(exc), "code": "config_error"}, status=500)
    history.append({"role": "assistant", "content": reply})
    request.session["chat_history"] = history
    request.session.modified = True
    return JsonResponse({"reply": reply, "status": "success"})


@login_required
@require_POST
def chat_clear(request):
    request.session["chat_history"] = []
    request.session.modified = True
    return JsonResponse({"status": "cleared"})


# ── Profile ──────────────────────────────────────────────────────────────────

@login_required
def profile_view(request):
    profile, _created = Profile.objects.get_or_create(user=request.user)
    if request.method == "POST":
        user = request.user
        email = (request.POST.get("email") or "").strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, "Please enter a valid email address.")
            return redirect("profile")
        if (
            get_user_model().objects.filter(email__iexact=email)
            .exclude(pk=user.pk)
            .exists()
        ):
            messages.error(request, "That email is already used by another account.")
            return redirect("profile")
        user.first_name = (request.POST.get("first_name") or "").strip()[:150]
        user.last_name = (request.POST.get("last_name") or "").strip()[:150]
        user.email = email
        # Username mirrors email (registration sets it that way and
        # USERNAME_FIELD is email), so keep them in sync.
        user.username = email
        user.save(update_fields=["first_name", "last_name", "email", "username"])
        if request.FILES.get("profile_pic"):
            profile.image = request.FILES["profile_pic"]
            profile.save(update_fields=["image"])
        messages.success(request, "Profile updated successfully!")
        return redirect("profile")
    selling_products = Product.objects.filter(seller=request.user)
    orders = (
        Order.objects.filter(buyer=request.user)
        .prefetch_related("items")
        .order_by("-created_at")[:10]
    )
    return render(request, "profile.html", {
        "selling_products": selling_products,
        "profile": profile,
        "orders": orders,
    })


# ── Static / legal pages ─────────────────────────────────────────────────────
# NOTE(owner): generic policy text below — review and adapt to the actual
# business (delivery areas, timelines, return window) before launch.

LEGAL_PAGES = {
    "terms": (
        "Terms and Conditions",
        [
            "By using Remake_X you agree to these terms. Remake_X is a marketplace "
            "for upcycled and pre-loved products; product condition, materials and "
            "measurements are described on each product page, and minor signs of "
            "prior use are normal for upcycled goods.",
            "Prices are shown in USD and include any discount stated on the product "
            "page. An order is confirmed once we accept it: for cash-on-delivery "
            "orders when we contact you to confirm, and for card orders once payment "
            "is verified by our payment provider.",
            "You are responsible for providing a correct delivery name, phone number "
            "and address. We may cancel an order if the item is out of stock, the "
            "price was listed in error, or delivery details cannot be verified; any "
            "amount already paid for a cancelled order will be refunded.",
            "You must not misuse the site, attempt to access other users' accounts, "
            "or list products you do not have the right to sell. We may suspend "
            "accounts that break these terms.",
        ],
    ),
    "privacy": (
        "Privacy Policy",
        [
            "We collect the information needed to run your account and fulfil orders: "
            "your name, email address, delivery name, phone number and address, and "
            "your order history.",
            "Card payments are processed by Stripe; we never see or store your full "
            "card number. We use cookies/session storage to keep you logged in and "
            "to remember your cart.",
            "We do not sell your personal information. We share delivery details "
            "only with the people who need them to deliver your order, and use "
            "service providers (such as our payment and email providers) only to "
            "operate the shop.",
            "You can ask us to correct or delete your account information by "
            "contacting us through the contact page; order records may be kept "
            "where required for accounting.",
        ],
    ),
    "refund": (
        "Refund Policy",
        [
            "If an item arrives damaged, materially different from its description, "
            "or does not arrive at all, contact us within 7 days of delivery (or of "
            "the expected delivery date) with your order number and, for damage, a "
            "photo. We will offer a replacement where possible or a refund.",
            "Because many items are one-of-a-kind upcycled goods, change-of-mind "
            "returns may not always be possible; where accepted, the item must be "
            "returned unused and in the condition received.",
            "Approved refunds for card payments go back to the original payment "
            "method via Stripe. Cash-on-delivery refunds are arranged with you "
            "directly. Refunds are processed after we receive and check any "
            "returned item.",
        ],
    ),
    "shipping": (
        "Shipping Policy",
        [
            "We deliver to the address you provide at checkout. Please make sure "
            "your phone number is reachable — the delivery rider may call to "
            "confirm before arrival, especially for cash-on-delivery orders.",
            "Delivery times depend on your location and item availability; we will "
            "confirm the expected delivery window when your order is confirmed. "
            "Any shipping charge is shown at checkout before you place the order.",
            "For cash on delivery, please keep the order total ready and check the "
            "item in front of the rider where possible. If an item is damaged on "
            "arrival, tell the rider and contact us the same day.",
        ],
    ),
    "contact": (
        "Contact Us",
        [
            "Questions about an order, a product, or selling on Remake_X? "
            "Please include your order number if your question is about an order.",
            "You can reach the Remake_X team through the email address on your "
            "order confirmation, or by replying to any email we sent you about "
            "your order. We aim to reply within two business days.",
        ],
    ),
}


def legal_page_view(request, slug):
    title, paragraphs = LEGAL_PAGES[slug]
    return render(request, "legal.html", {"title": title, "paragraphs": paragraphs})


def terms_view(request):
    return legal_page_view(request, "terms")


def privacy_view(request):
    return legal_page_view(request, "privacy")


def refund_view(request):
    return legal_page_view(request, "refund")


def shipping_view(request):
    return legal_page_view(request, "shipping")


def contact_view(request):
    return legal_page_view(request, "contact")
