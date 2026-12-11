from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils.html import format_html

from .models import CustomUser, Order, OrderItem, Product, Profile


class CustomUserAdmin(UserAdmin):
    model = CustomUser
    list_display = ("email", "full_name", "user_type", "is_staff", "is_active")
    list_filter = ("user_type", "is_staff", "is_active")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("full_name", "user_type")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("email", "full_name", "user_type", "password1", "password2", "is_staff", "is_active"),
        }),
    )
    search_fields = ("email", "full_name")
    ordering = ("email",)


admin.site.register(CustomUser, CustomUserAdmin)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name", "price", "discount_percentage", "discounted_price", "quantity",
        "image_preview", "is_available", "is_upcycled",
    )
    list_filter = ("discount_percentage", "is_upcycled", "is_available", "category")
    search_fields = ("name", "description")
    readonly_fields = ("image_preview",)
    list_editable = ("is_upcycled", "is_available")

    @admin.display(description="Preview")
    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" width="100" height="100" alt="" />', obj.image.url)
        return "(No Image)"


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    readonly_fields = ("product", "odoo_product_id", "name", "unit_price", "quantity", "line_total")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("id", "buyer", "status", "payment_method", "total", "delivery_phone", "created_at")
    list_editable = ("status",)
    list_filter = ("status", "payment_method", "created_at")
    search_fields = ("id", "buyer__email", "delivery_name", "delivery_phone", "stripe_session_id")
    readonly_fields = ("buyer", "total", "stripe_session_id", "created_at", "updated_at")
    inlines = [OrderItemInline]
    date_hierarchy = "created_at"


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user",)
    search_fields = ("user__email", "user__username")
