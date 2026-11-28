from django import template
from django.utils.html import format_html

from ..i18n import translate
from ..models import format_phone

register = template.Library()


@register.simple_tag(takes_context=True)
def t(context, text, **kwargs):
    """{% t "Texte en français" nom=valeur %} — traduit selon la langue de la requête."""
    lang = context.get("lang") or getattr(context.get("request"), "lang", "fr")
    return translate(text, lang, **kwargs)


@register.filter
def tr(text, lang):
    return translate(str(text), lang)


@register.filter
def ar(n):
    """Montant en ariary : 125000 → « 125 000 Ar »."""
    try:
        return format_html("{}&nbsp;Ar", f"{int(n):,}".replace(",", " "))
    except (TypeError, ValueError):
        return ""


@register.filter
def phone(e164):
    return format_phone(e164)


MONTHS = {
    "fr": ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."],
    "mg": ["Jan.", "Feb.", "Mar.", "Apr.", "Mey", "Jona", "Jol.", "Aog.", "Sep.", "Okt.", "Nov.", "Des."],
}


@register.simple_tag(takes_context=True)
def day(context, d):
    """Date courte dans la langue courante : « 5 déc. 2026 »."""
    if not d:
        return ""
    if hasattr(d, "astimezone"):
        from ..models import TZ
        d = d.astimezone(TZ).date()
    lang = context.get("lang", "fr")
    return f"{d.day} {MONTHS.get(lang, MONTHS['fr'])[d.month - 1]} {d.year}"
