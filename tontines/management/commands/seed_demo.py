"""Données de démonstration (ne pas lancer en production).

    python manage.py seed_demo

Crée 7 comptes (mot de passe : demo-akandray), une tontine en cours avec deux
mois d'historique et une tontine en formation, plus un administrateur
admin@akandray.mg.
"""
import datetime
from unittest import mock

from django.core.management.base import BaseCommand
from django.utils import timezone

from tontines import services
from tontines.models import Invitation, User, end_of_day

PWD = "demo-akandray"
NAMES = ["Rakoto Jean", "Rasoa Lalao", "Randria Hery", "Rabe Fara", "Razafy Nirina", "Rajao Tiana", "Ranaivo Mamy"]


class Command(BaseCommand):
    help = "Crée des données de démonstration"

    def handle(self, *args, **opts):
        if User.objects.filter(email="rakoto@demo.mg").exists():
            self.stdout.write("Données de démonstration déjà présentes.")
            return
        users = []
        for i, n in enumerate(NAMES):
            users.append(User.objects.create_user(f"{n.split()[0].lower()}@demo.mg", n, f"+26132111{i:04d}", PWD,
                                                  language="mg" if i % 2 else "fr"))
        User.objects.create_superuser("admin@akandray.mg", "Admin Akandray", "+261320000999", PWD)

        with mock.patch("django.db.transaction.on_commit", lambda f, *a, **k: f()):
            # Tontine démarrée il y a ~2 mois.
            now = timezone.now()
            past = now - datetime.timedelta(days=70)
            first = services.local_today(past) + datetime.timedelta(days=10)
            t = services.create_tontine(users[0], "Namana Analakely", 50000, first, 5,
                                        [("email", u.email) for u in users[1:6]], now=past)
            for u in users[1:5]:
                inv = Invitation.for_user(u).get(tontine=t)
                services.respond_invitation(u, inv.pk, True, now=past)
                services.admit_member(users[0], inv.pk, now=past)
            members = list(t.member_users())
            admin = User.objects.get(email="admin@akandray.mg")
            for k in (1, 2):
                dl = t.deadline(k)
                for j, u in enumerate(members):
                    if k == 1 and j == 3:
                        continue  # un retard au mois 1, régularisé au mois 2
                    amount = 100000 if (k == 2 and j == 3) else 50000
                    when = end_of_day(dl) - datetime.timedelta(days=3)
                    p = services.declare_payment(u, t.pk, amount, f"MP{k}{j}{dl:%m%d}.DEMO", now=when)
                    services.confirm_payment(p.pk, amount, "admin", admin)
                services.run_due_draws(end_of_day(dl) + datetime.timedelta(minutes=1))
                if t.deadline(k) < services.local_today(now) - datetime.timedelta(days=1) and k == 1:
                    po = services.record_payout(admin, t.pk, k, f"PP{dl:%y%m%d}.0001.DEMO")
                    services.confirm_receipt(po.beneficiary, po.pk)

            # Tontine en formation.
            services.create_tontine(users[5], "Fianakaviana", 20000,
                                    services.local_today(now) + datetime.timedelta(days=20), 5,
                                    [("email", u.email) for u in (users[0], users[1], users[2], users[6])]
                                    + [("phone", "+261320001111")], now=now)
        self.stdout.write(self.style.SUCCESS(
            f"OK. Connexion : rakoto@demo.mg / {PWD} (trésorier), admin@akandray.mg / {PWD} (administrateur)."))
