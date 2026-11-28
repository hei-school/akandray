"""Administration Django : gestion des comptes, consultation en lecture seule du registre."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (
    Draw, Invitation, Membership, Notification, Payment, PaymentCheck, Payout,
    PayoutConfirmation, PayoutItem, PayoutReferenceCorrection, Tontine, User,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ("-date_joined",)
    list_display = ("name", "email", "phone", "language", "is_active", "is_staff", "date_joined")
    search_fields = ("name", "email", "phone")
    list_filter = ("is_active", "is_staff", "language")
    fieldsets = (
        (None, {"fields": ("name", "email", "phone", "language", "password")}),
        ("Droits", {"fields": ("is_active", "is_staff", "is_superuser", "groups")}),
        ("Dates", {"fields": ("date_joined", "last_login")}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("name", "email", "phone", "password1", "password2")}),)
    readonly_fields = ("date_joined", "last_login")

    def has_delete_permission(self, request, obj=None):
        return False  # une inscription est définitive : on désactive le compte


class ReadOnlyAdmin(admin.ModelAdmin):
    """Le registre ne se modifie jamais depuis l'administration."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Tontine)
class TontineAdmin(ReadOnlyAdmin):
    list_display = ("name", "treasurer", "size", "min_contribution", "first_deadline", "status", "created_at")
    search_fields = ("name", "treasurer__name")


for model, cols in [
    (Invitation, ("tontine", "contact", "response", "responded_by", "created_at")),
    (Membership, ("tontine", "user", "joined_at")),
    (Payment, ("om_reference", "tontine", "member", "round_no", "amount_declared", "declared_at")),
    (PaymentCheck, ("payment", "result", "amount", "source", "checked_by", "created_at")),
    (Draw, ("tontine", "round_no", "beneficiary", "created_at")),
    (Payout, ("tontine", "round_no", "beneficiary", "gross", "fee", "net", "om_reference", "created_at")),
    (PayoutItem, ("payout", "payment", "amount")),
    (PayoutConfirmation, ("payout", "created_at")),
    (PayoutReferenceCorrection, ("payout", "new_reference", "reason", "recorded_by", "created_at")),
    (Notification, ("created_at", "channel", "kind", "to", "sent")),
]:
    admin.site.register(model, type(f"{model.__name__}Admin", (ReadOnlyAdmin,), {"list_display": cols}))
