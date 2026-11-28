"""Formulaires. Les messages d'erreur sont en français et traduits à l'affichage."""
import datetime

from django import forms
from django.contrib.auth import authenticate, password_validation
from django.core.validators import validate_email

from .models import MAX_MEMBERS, MIN_MEMBERS, User, is_orange_number, normalize_phone


class SignupForm(forms.Form):
    name = forms.CharField(max_length=120)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20)
    language = forms.ChoiceField(choices=User.LANGS)
    password = forms.CharField(widget=forms.PasswordInput, min_length=8)
    password2 = forms.CharField(widget=forms.PasswordInput)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("Cette adresse e-mail est déjà utilisée.")
        return email

    def clean_phone(self):
        p = normalize_phone(self.cleaned_data["phone"])
        if not p:
            raise forms.ValidationError("Numéro invalide. Exemple : 032 12 345 67")
        if not is_orange_number(p):
            raise forms.ValidationError("Il faut un numéro Orange (032 ou 037).")
        if User.objects.filter(phone=p).exists():
            raise forms.ValidationError("Ce numéro est déjà utilisé.")
        return p

    def clean(self):
        d = super().clean()
        if d.get("password") and d.get("password") != d.get("password2"):
            self.add_error("password2", "Les deux mots de passe sont différents.")
        elif d.get("password"):
            try:
                password_validation.validate_password(d["password"])
            except forms.ValidationError:
                self.add_error("password", "Mot de passe trop simple : au moins 8 caractères, pas uniquement des chiffres.")
        return d


class LoginForm(forms.Form):
    identifier = forms.CharField(max_length=254)
    password = forms.CharField(widget=forms.PasswordInput)

    def __init__(self, request=None, *a, **kw):
        self.request = request
        self.user = None
        super().__init__(*a, **kw)

    def clean(self):
        d = super().clean()
        ident = (d.get("identifier") or "").strip()
        email = ident.lower()
        if "@" not in ident:
            phone = normalize_phone(ident)
            u = User.objects.filter(phone=phone).first() if phone else None
            email = u.email if u else None
        if email and d.get("password"):
            self.user = authenticate(self.request, username=email, password=d["password"])
        if not self.user:
            raise forms.ValidationError("Identifiant ou mot de passe incorrect.")
        return d


def parse_contacts(text):
    """Une invitation par ligne : numéro de téléphone ou adresse e-mail."""
    contacts, bad = [], []
    for raw in (text or "").replace(",", "\n").replace(";", "\n").splitlines():
        line = raw.strip()
        if not line:
            continue
        if "@" in line:
            try:
                validate_email(line)
                contacts.append(("email", line.lower()))
            except forms.ValidationError:
                bad.append(line)
        else:
            p = normalize_phone(line)
            if p:
                contacts.append(("phone", p))
            else:
                bad.append(line)
    return contacts, bad


class TontineForm(forms.Form):
    name = forms.CharField(max_length=80)
    min_contribution = forms.IntegerField(min_value=1000, max_value=10_000_000)
    first_deadline = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    size = forms.TypedChoiceField(coerce=int, choices=[(n, n) for n in range(MIN_MEMBERS, MAX_MEMBERS + 1)])
    invitations = forms.CharField(widget=forms.Textarea(attrs={"rows": 6}))
    confirm = forms.BooleanField()

    def clean_first_deadline(self):
        d = self.cleaned_data["first_deadline"]
        if d < datetime.date.today() + datetime.timedelta(days=7):
            raise forms.ValidationError("La première date limite doit être au moins 7 jours après aujourd'hui.")
        if d > datetime.date.today() + datetime.timedelta(days=120):
            raise forms.ValidationError("La première date limite doit être dans les 4 prochains mois.")
        return d

    def clean_invitations(self):
        contacts, bad = parse_contacts(self.cleaned_data["invitations"])
        if bad:
            raise forms.ValidationError("Contacts non reconnus : " + ", ".join(bad[:5]))
        return contacts


class PaymentForm(forms.Form):
    amount = forms.IntegerField(min_value=1, max_value=100_000_000)
    reference = forms.CharField(max_length=40, min_length=6)


class ConfirmPaymentForm(forms.Form):
    amount = forms.IntegerField(min_value=1)
    note = forms.CharField(max_length=255, required=False)


class PayoutForm(forms.Form):
    reference = forms.CharField(max_length=40, required=False)
