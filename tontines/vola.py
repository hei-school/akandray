"""Vérification des cotisations reçues avec Vola (service de HEI).

Vola relève les paiements Orange Money reçus sur le numéro d'Akandray. Il ne
sert qu'à recevoir, pas à envoyer.

Deux modes (variable VOLA_BACKEND) :
- "manual" : aucun appel automatique ; un administrateur vérifie chaque
  paiement dans l'espace de gestion (/gestion/) et le confirme ou le rejette.
- "http"   : appel de l'API Vola. Le format ci-dessous est une hypothèse à
  ajuster selon la documentation fournie par HEI :
      GET {VOLA_API_URL}/transactions/{reference}
      Authorization: Bearer {VOLA_API_KEY}
      200 → {"reference": "...", "amount": 20000, "sender": "0321234567",
             "received_at": "2026-12-01T10:22:00+03:00"}
      404 → transaction pas (encore) reçue
"""
import datetime
from dataclasses import dataclass

import requests
from django.conf import settings

from .models import normalize_phone


@dataclass
class Transaction:
    reference: str
    amount: int
    sender: str | None  # +261…
    received_at: datetime.datetime | None


class HttpBackend:
    def lookup(self, reference):
        r = requests.get(
            f"{settings.VOLA_API_URL.rstrip('/')}/transactions/{reference}",
            headers={"Authorization": f"Bearer {settings.VOLA_API_KEY}", "Accept": "application/json"},
            timeout=15,
        )
        if r.status_code == 404:
            return None
        r.raise_for_status()
        d = r.json()
        received = d.get("received_at")
        return Transaction(
            reference=d.get("reference", reference),
            amount=int(d["amount"]),
            sender=normalize_phone(d.get("sender") or ""),
            received_at=datetime.datetime.fromisoformat(received) if received else None,
        )


def get_backend():
    if settings.VOLA_BACKEND == "http" and settings.VOLA_API_URL:
        return HttpBackend()
    return None
