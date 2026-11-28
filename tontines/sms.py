"""Envoi des SMS (et textes des messages, en malgache et en français).

Ton des messages : poli et bienveillant, surtout pour les retards — beaucoup de
membres se connaissent, personne ne doit se sentir humilié.
"""
import logging
import time
import urllib.parse

import requests
from django.conf import settings
from django.db import IntegrityError, transaction

from .models import Notification

log = logging.getLogger("akandray.sms")

MESSAGES = {
    "reminder": {
        "fr": "Akandray : bonjour {name}, petit rappel amical : la cotisation de « {tontine} » ({amount} Ar) est attendue d'ici le {date}. Merci et bonne journée !",
        "mg": "Akandray: Manao ahoana {name}, fampahatsiahivana kely: andrasana alohan'ny {date} ny anjara vola ho an'ny « {tontine} » ({amount} Ar). Misaotra ary tontolo andro mahafinaritra!",
    },
    "reminder_paid": {
        "fr": "Akandray : bonjour {name}, votre cotisation de « {tontine} » est déjà enregistrée pour le {date}. Merci beaucoup !",
        "mg": "Akandray: Manao ahoana {name}, efa voaray ny anjara vola nalefanao ho an'ny « {tontine} » amin'ny {date}. Misaotra betsaka!",
    },
    "confirmed": {
        "fr": "Akandray : merci {name} ! Votre cotisation de {amount} Ar pour « {tontine} » est bien reçue.",
        "mg": "Akandray: Misaotra {name}! Voaray soa aman-tsara ny anjara vola {amount} Ar ho an'ny « {tontine} ».",
    },
    "late": {
        "fr": "Akandray : bonjour {name}, nous n'avons pas encore reçu votre cotisation pour « {tontine} ». Ce n'est pas grave : vous pourrez la régulariser avec la prochaine ({amount} Ar en tout). Merci de votre confiance.",
        "mg": "Akandray: Manao ahoana {name}, mbola tsy tonga taminay ny anjara vola ho an'ny « {tontine} ». Tsy maninona: azonao aloa miaraka amin'ny manaraka izany ({amount} Ar raha atambatra). Misaotra amin'ny fitokisanao.",
    },
    "late_last": {
        "fr": "Akandray : bonjour {name}, il reste {amount} Ar de cotisation pour « {tontine} ». Quand vous le pourrez, merci de nous les envoyer. Merci de votre confiance.",
        "mg": "Akandray: Manao ahoana {name}, mbola misy {amount} Ar sisa tavela amin'ny anjara vola ho an'ny « {tontine} ». Rehefa afaka ianao dia alefaso azafady. Misaotra amin'ny fitokisanao.",
    },
    "drawn": {
        "fr": "Akandray : félicitations {name} ! Vous avez été tiré(e) au sort pour recevoir la cagnotte de « {tontine} ». L'argent arrive bientôt sur votre Orange Money.",
        "mg": "Akandray: Arahabaina {name}! Ianao no voatendry hahazo ny vola iombonan'ny « {tontine} ». Ho tonga tsy ho ela amin'ny Orange Money-nao ny vola.",
    },
    "invitation": {
        "fr": "{treasurer} vous invite dans la tontine « {tontine} » ({amount} Ar/mois, {size} membres) sur {url}",
        "mg": "Akandray: Manasa anao hiditra ao amin'ny « {tontine} » ({amount} Ar/volana, olona {size}) i {treasurer}.",
    },
    "invitation_email": {
        "fr": (
            "Bonjour,\n\n{treasurer} vous invite à rejoindre la tontine « {tontine} » sur Akandray : "
            "{amount} Ar par mois, {size} membres.\n\n"
            "Inscrivez-vous (ou connectez-vous) avec cette adresse e-mail sur {url} pour accepter ou refuser l'invitation.\n\n"
            "---\n\nManao ahoana,\n\nManasa anao hiditra ao amin'ny « {tontine} » ao amin'ny Akandray i {treasurer}: "
            "{amount} Ar isam-bolana, olona {size}.\n\n"
            "Misoratra anarana (na midira) amin'ity adiresy mailaka ity ao amin'ny {url} raha hanaiky na handà.\n\n"
            "Akandray"
        ),
    },
}


def fmt_ar(n):
    return f"{int(n):,}".replace(",", " ")


def render(kind, lang, **kw):
    if "amount" in kw:
        kw["amount"] = fmt_ar(kw["amount"])
    texts = MESSAGES[kind]
    return texts.get(lang, texts["fr"]).format(**kw)


def send(user, to, kind, dedupe_key, text):
    """Envoie un SMS une seule fois pour une clé donnée. Renvoie True si un nouvel envoi a eu lieu."""
    try:
        with transaction.atomic():
            n = Notification.objects.create(user=user, channel="sms", to=to, kind=kind,
                                            dedupe_key=dedupe_key, text=text)
    except IntegrityError:
        return False
    try:
        get_backend().send(to, text)
        n.sent = True
    except Exception as e:  # noqa: BLE001
        log.error("Échec d'envoi SMS à %s : %s", to, e)
        n.error = str(e)[:500]
    n.save()
    return True


class ConsoleBackend:
    def send(self, to, text):
        log.info("SMS → %s : %s", to, text)


class OrangeBackend:
    """API « SMS Madagascar » d'Orange Developer (https://developer.orange.com)."""

    TOKEN_URL = "https://api.orange.com/oauth/v3/token"
    _token, _exp = None, 0

    def _get_token(self):
        if self._token and time.time() < self._exp - 60:
            return self._token
        r = requests.post(self.TOKEN_URL, auth=(settings.ORANGE_SMS_CLIENT_ID, settings.ORANGE_SMS_CLIENT_SECRET),
                          data={"grant_type": "client_credentials"}, headers={"Accept": "application/json"}, timeout=15)
        r.raise_for_status()
        data = r.json()
        OrangeBackend._token = data["access_token"]
        OrangeBackend._exp = time.time() + int(data.get("expires_in", 3600))
        return self._token

    def send(self, to, text):
        sender = settings.ORANGE_SMS_SENDER
        url = ("https://api.orange.com/smsmessaging/v1/outbound/"
               + urllib.parse.quote(sender, safe="") + "/requests")
        body = {"outboundSMSMessageRequest": {
            "address": "tel:" + to,
            "senderAddress": sender,
            "senderName": settings.ORANGE_SMS_SENDER_NAME,
            "outboundSMSTextMessage": {"message": text},
        }}
        r = requests.post(url, json=body, headers={"Authorization": "Bearer " + self._get_token()}, timeout=15)
        r.raise_for_status()


def get_backend():
    return OrangeBackend() if settings.SMS_BACKEND == "orange" else ConsoleBackend()
