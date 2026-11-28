"""Tâche planifiée : à lancer toutes les 10 à 15 minutes (cron).

    python manage.py akandray_tick

Annule les tontines incomplètes à leur première date limite, interroge Vola,
tire au sort les bénéficiaires dont la date limite est passée et envoie les SMS
(rappels, retards, bénéficiaires). Chaque étape est idempotente : la relancer
ne fait rien de plus.
"""
from django.core.management.base import BaseCommand

from tontines.services import tick


class Command(BaseCommand):
    help = "Tirages, rappels SMS et vérifications Vola"

    def handle(self, *args, **opts):
        self.stdout.write(str(tick()))
