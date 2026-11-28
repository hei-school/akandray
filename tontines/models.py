"""Modèle de données d'Akandray.

Principe : l'historique est définitif. Les tables « registre » (adhésions,
cotisations, vérifications, tirages, versements…) sont en ajout seul : une ligne
enregistrée ne peut être ni modifiée ni supprimée (garde applicative ici, et
déclencheurs PostgreSQL dans la migration 0002). Une erreur se corrige par une
nouvelle ligne qui l'annule.
"""
import datetime
import re
import uuid
from calendar import monthrange
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

TZ = ZoneInfo("Indian/Antananarivo")
MIN_MEMBERS, MAX_MEMBERS = 5, 10


# ---------------------------------------------------------------- utilitaires

class ImmutableError(Exception):
    pass


class AppendOnlyModel(models.Model):
    """Une ligne créée ne peut plus être modifiée ni supprimée."""

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableError(f"{type(self).__name__} est définitif : modification interdite.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableError(f"{type(self).__name__} est définitif : suppression interdite.")


def normalize_phone(value):
    """Renvoie un numéro malgache au format +2613XXXXXXXX, ou None s'il est invalide."""
    digits = re.sub(r"[^\d+]", "", value or "")
    if digits.startswith("+261"):
        digits = "0" + digits[4:]
    elif digits.startswith("261") and len(digits) == 12:
        digits = "0" + digits[3:]
    if re.fullmatch(r"03\d{8}", digits):
        return "+261" + digits[1:]
    return None


def is_orange_number(e164):
    # Préfixes Orange Madagascar : 032 et 037.
    return bool(e164) and e164[4:6] in ("32", "37")


def format_phone(e164):
    if not e164:
        return ""
    local = "0" + e164[4:]
    return f"{local[:3]} {local[3:5]} {local[5:8]} {local[8:]}"


def add_months(d, n):
    """Ajoute n mois à une date, en restant au dernier jour si besoin (31 janv. + 1 = 28/29 févr.)."""
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return datetime.date(y, m, min(d.day, monthrange(y, m)[1]))


def end_of_day(d):
    """Instant de clôture d'une date limite : minuit à la fin du jour, heure de Madagascar."""
    return datetime.datetime.combine(d + datetime.timedelta(days=1), datetime.time.min, tzinfo=TZ)


# ---------------------------------------------------------------- utilisateurs

class UserManager(BaseUserManager):
    def create_user(self, email, name, phone, password=None, **extra):
        user = self.model(email=self.normalize_email(email).lower(), name=name, phone=phone, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, name, phone, password=None, **extra):
        extra.update(is_staff=True, is_superuser=True)
        return self.create_user(email, name, phone, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    LANGS = [("mg", "Malagasy"), ("fr", "Français")]

    name = models.CharField("nom", max_length=120)
    email = models.EmailField("e-mail", unique=True)
    phone = models.CharField("numéro Orange Money", max_length=13, unique=True)
    language = models.CharField("langue", max_length=2, choices=LANGS, default="mg")
    is_active = models.BooleanField("actif", default=True)
    is_staff = models.BooleanField("administrateur Akandray", default=False)
    date_joined = models.DateTimeField("inscrit le", default=timezone.now)

    objects = UserManager()
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name", "phone"]

    class Meta:
        verbose_name = "utilisateur"

    def __str__(self):
        return self.name

    def delete(self, *args, **kwargs):
        raise ImmutableError("Une inscription est définitive : désactivez le compte au lieu de le supprimer.")

    @property
    def phone_display(self):
        return format_phone(self.phone)


# ---------------------------------------------------------------- tontines

class Tontine(models.Model):
    FORMING, ACTIVE, FINISHED, CANCELLED = "forming", "active", "finished", "cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField("nom", max_length=80)
    min_contribution = models.PositiveIntegerField("cotisation minimale (Ar)")
    first_deadline = models.DateField("première date limite")
    size = models.PositiveSmallIntegerField("nombre de membres")
    treasurer = models.ForeignKey(User, on_delete=models.PROTECT, related_name="treasured", verbose_name="trésorier")
    created_at = models.DateTimeField(default=timezone.now)
    # Ces deux dates ne sont renseignées qu'une seule fois.
    started_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    FROZEN = ("name", "min_contribution", "first_deadline", "size", "treasurer_id", "created_at")
    SET_ONCE = ("started_at", "cancelled_at")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(size__gte=MIN_MEMBERS, size__lte=MAX_MEMBERS), name="tontine_size_5_10"),
            models.CheckConstraint(condition=models.Q(min_contribution__gt=0), name="tontine_min_positive"),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self._state.adding:
            old = Tontine.objects.get(pk=self.pk)
            for f in self.FROZEN:
                if getattr(old, f) != getattr(self, f):
                    raise ImmutableError(f"Le champ {f} d'une tontine est définitif.")
            for f in self.SET_ONCE:
                if getattr(old, f) is not None and getattr(old, f) != getattr(self, f):
                    raise ImmutableError(f"Le champ {f} d'une tontine est définitif.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableError("Une tontine ne peut pas être supprimée.")

    # --- calendrier
    @property
    def fee_percent(self):
        return self.size  # 5 % pour 5 mois … 10 % pour 10 mois

    def deadline(self, round_no):
        return add_months(self.first_deadline, round_no - 1)

    def deadlines(self):
        return [(k, self.deadline(k)) for k in range(1, self.size + 1)]

    def round_for(self, moment):
        """Tour auquel appartient un paiement déclaré à cet instant (None si après la fin)."""
        for k in range(1, self.size + 1):
            if moment < end_of_day(self.deadline(k)):
                return k
        return None

    def current_round(self, now=None):
        return self.round_for(now or timezone.now())

    # --- état
    @property
    def status(self):
        if self.cancelled_at:
            return self.CANCELLED
        if not self.started_at:
            return self.FORMING
        if self.payouts.count() >= self.size:
            return self.FINISHED
        return self.ACTIVE

    def member_users(self):
        return User.objects.filter(memberships__tontine=self).order_by("memberships__joined_at")

    def is_member(self, user):
        return self.memberships.filter(user=user).exists()


class Invitation(models.Model):
    """Invitation envoyée à la création. Seule la réponse (une fois) peut être renseignée."""

    ACCEPTED, REFUSED = "accepted", "refused"

    tontine = models.ForeignKey(Tontine, on_delete=models.PROTECT, related_name="invitations")
    contact = models.CharField(max_length=254)  # +261… ou e-mail en minuscules
    kind = models.CharField(max_length=5, choices=[("phone", "téléphone"), ("email", "e-mail")])
    created_at = models.DateTimeField(default=timezone.now)
    response = models.CharField(max_length=8, blank=True, choices=[(ACCEPTED, "acceptée"), (REFUSED, "refusée")])
    responded_at = models.DateTimeField(null=True, blank=True)
    responded_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tontine", "contact"], name="invitation_unique_contact")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            old = Invitation.objects.get(pk=self.pk)
            if old.response:
                raise ImmutableError("La réponse à une invitation est définitive.")
            if (old.tontine_id, old.contact, old.kind, old.created_at) != (self.tontine_id, self.contact, self.kind, self.created_at):
                raise ImmutableError("Une invitation ne peut pas être modifiée.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableError("Une invitation ne peut pas être supprimée.")

    @classmethod
    def for_user(cls, user):
        return cls.objects.filter(models.Q(contact=user.email.lower()) | models.Q(contact=user.phone))

    @property
    def masked_contact(self):
        if self.kind == "phone":
            p = format_phone(self.contact)
            return p[:3] + " •• ••• " + p[-2:]
        local, _, domain = self.contact.partition("@")
        return local[:2] + "•••@" + domain


class Membership(AppendOnlyModel):
    tontine = models.ForeignKey(Tontine, on_delete=models.PROTECT, related_name="memberships")
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="memberships")
    invitation = models.OneToOneField(Invitation, null=True, blank=True, on_delete=models.PROTECT)
    joined_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tontine", "user"], name="membership_unique")]


# ---------------------------------------------------------------- cotisations

class Payment(AppendOnlyModel):
    """Cotisation déclarée par un membre avec la référence Orange Money reçue par SMS."""

    tontine = models.ForeignKey(Tontine, on_delete=models.PROTECT, related_name="payments")
    member = models.ForeignKey(User, on_delete=models.PROTECT, related_name="payments")
    round_no = models.PositiveSmallIntegerField("tour")
    amount_declared = models.PositiveIntegerField("montant déclaré (Ar)")
    # Unique : une même transaction ne peut jamais être comptée deux fois.
    om_reference = models.CharField("référence Orange Money", max_length=40, unique=True)
    declared_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["declared_at"]

    @staticmethod
    def normalize_reference(ref):
        return re.sub(r"\s+", "", ref or "").upper()

    @property
    def last_check(self):
        checks = list(self.checks.all())
        return checks[-1] if checks else None

    @property
    def status(self):
        c = self.last_check
        return c.result if c else PaymentCheck.PENDING

    @property
    def confirmed_amount(self):
        c = self.last_check
        return c.amount if c and c.result == PaymentCheck.CONFIRMED else 0

    @property
    def counted_amount(self):
        """Montant pris en compte pour savoir si le membre est à jour (en attente : montant déclaré)."""
        s = self.status
        if s == PaymentCheck.CONFIRMED:
            return self.confirmed_amount
        if s == PaymentCheck.PENDING:
            return self.amount_declared
        return 0


class PaymentCheck(AppendOnlyModel):
    """Résultat d'une vérification (Vola ou administrateur). Le dernier fait foi."""

    PENDING, CONFIRMED, REJECTED, REVERSED = "pending", "confirmed", "rejected", "reversed"
    RESULTS = [(CONFIRMED, "confirmée"), (REJECTED, "rejetée"), (REVERSED, "annulée (correction)")]

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="checks")
    result = models.CharField(max_length=9, choices=RESULTS)
    amount = models.PositiveIntegerField("montant reçu (Ar)", default=0)
    source = models.CharField(max_length=6, choices=[("vola", "Vola"), ("admin", "administrateur")])
    note = models.CharField(max_length=255, blank=True)
    checked_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "id"]


# ---------------------------------------------------------------- tirages et versements

class Draw(AppendOnlyModel):
    tontine = models.ForeignKey(Tontine, on_delete=models.PROTECT, related_name="draws")
    round_no = models.PositiveSmallIntegerField()
    beneficiary = models.ForeignKey(User, on_delete=models.PROTECT, related_name="draws_won")
    eligible = models.JSONField(help_text="Identifiants des membres parmi lesquels le tirage a été fait")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["round_no"]
        constraints = [
            models.UniqueConstraint(fields=["tontine", "round_no"], name="draw_one_per_round"),
            models.UniqueConstraint(fields=["tontine", "beneficiary"], name="draw_once_per_member"),
        ]


class Payout(AppendOnlyModel):
    """Versement de la cagnotte au bénéficiaire, avec les montants figés au moment du versement."""

    tontine = models.ForeignKey(Tontine, on_delete=models.PROTECT, related_name="payouts")
    draw = models.OneToOneField(Draw, on_delete=models.PROTECT, related_name="payout")
    round_no = models.PositiveSmallIntegerField()
    beneficiary = models.ForeignKey(User, on_delete=models.PROTECT, related_name="payouts_received")
    gross = models.PositiveIntegerField("cagnotte (Ar)")
    fee_percent = models.PositiveSmallIntegerField("frais (%)")
    fee = models.PositiveIntegerField("frais (Ar)")
    net = models.PositiveIntegerField("versé (Ar)")
    om_reference = models.CharField("référence Orange Money", max_length=40, unique=True)
    recorded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["round_no"]
        constraints = [
            models.UniqueConstraint(fields=["tontine", "round_no"], name="payout_one_per_round"),
            models.CheckConstraint(condition=models.Q(net=models.F("gross") - models.F("fee")), name="payout_net_eq"),
        ]

    @property
    def current_reference(self):
        corr = self.corrections.order_by("-created_at").first()
        return corr.new_reference if corr else self.om_reference


class PayoutItem(AppendOnlyModel):
    """Lien entre une cotisation confirmée et le versement qui l'a redistribuée.

    La contrainte d'unicité garantit qu'une cotisation n'est versée qu'une seule fois.
    """

    payout = models.ForeignKey(Payout, on_delete=models.PROTECT, related_name="items")
    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, related_name="payout_item")
    amount = models.PositiveIntegerField()


class PayoutConfirmation(AppendOnlyModel):
    payout = models.OneToOneField(Payout, on_delete=models.PROTECT, related_name="confirmation")
    created_at = models.DateTimeField(default=timezone.now)


class PayoutReferenceCorrection(AppendOnlyModel):
    """Correction d'une référence de versement mal saisie (l'originale reste visible)."""

    payout = models.ForeignKey(Payout, on_delete=models.PROTECT, related_name="corrections")
    new_reference = models.CharField(max_length=40)
    reason = models.CharField(max_length=255)
    recorded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)


# ---------------------------------------------------------------- notifications

class Notification(models.Model):
    """Journal des SMS et e-mails. La clé `dedupe_key` empêche tout envoi en double."""

    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT)
    channel = models.CharField(max_length=5, choices=[("sms", "SMS"), ("email", "e-mail")])
    to = models.CharField(max_length=254)
    kind = models.CharField(max_length=20)
    dedupe_key = models.CharField(max_length=200, unique=True)
    text = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)
    sent = models.BooleanField(default=False)
    error = models.TextField(blank=True)

    def delete(self, *args, **kwargs):
        raise ImmutableError("Le journal des notifications est définitif.")

    def clean(self):
        if self.channel not in ("sms", "email"):
            raise ValidationError("canal inconnu")
