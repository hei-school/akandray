"""Tests intensifs de conformité au cahier des charges.

1. Simulation aléatoire de tontines complètes (des centaines de graines), comparée
   à un « oracle » : un calcul indépendant, écrit directement depuis la spec,
   sans réutiliser le code de services.py.
2. Cas limites ciblés : minuit à Madagascar, fins de mois, frais, tirage
   équitable, anonymisation, ordre des opérations.

Lancer : python manage.py test tontines.tests_spec
"""
import datetime
import random
from decimal import ROUND_FLOOR, Decimal
from unittest import mock

from django.db import transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import pseudonyms, services
from .models import (
    TZ, Draw, Invitation, Membership, Notification, Payment, PaymentCheck, Payout,
    Tontine, User, add_months, end_of_day,
)
from .services import BusinessError
from .sms import fmt_ar

FAST = override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
US = datetime.timedelta(microseconds=1)
N_SEEDS = 150


class _Rollback(Exception):
    pass


def immediate_on_commit(test):
    p = mock.patch("django.db.transaction.on_commit", lambda f, *a, **k: f())
    p.start()
    test.addCleanup(p.stop)


# ======================================================================= oracle

class Oracle:
    """Modèle indépendant de la spec : ce qui DEVRAIT se passer."""

    def __init__(self, size, minimum):
        self.size, self.min = size, minimum
        self.payments = {}  # pk → dict(member, round, declared, status, amount, paid)
        self.drawn = []

    def counted(self, p):
        # Pour savoir si un membre est à jour : confirmé → montant reçu ; en attente → déclaré.
        return {"confirmed": p["amount"], "pending": p["declared"]}.get(p["status"], 0)

    def debt(self, member, upto):
        """Spec : chaque mois au moins le minimum ; le manque se régularise le mois suivant."""
        debt = 0
        for j in range(1, upto + 1):
            paid = sum(self.counted(p) for p in self.payments.values() if p["member"] == member and p["round"] == j)
            debt = max(0, self.min + debt - paid)
        return debt

    def pot(self, k):
        return [pk for pk, p in self.payments.items()
                if p["status"] == "confirmed" and p["round"] <= k and not p["paid"]]

    def fee(self, gross):
        return int((Decimal(gross) * self.size / 100).to_integral_value(rounding=ROUND_FLOOR))


def first_deadline_for(rng, today):
    d = today + datetime.timedelta(days=rng.randint(7, 40))
    if rng.random() < 0.35:  # forcer les fins de mois (29, 30, 31)
        while d.day < 29:
            d += datetime.timedelta(days=1)
    return d


# ======================================================================= simulation

@FAST
class RandomizedSimulation(TestCase):
    def setUp(self):
        immediate_on_commit(self)
        self.admin = User.objects.create_user("admin@x.mg", "Admin", "+261379999999", "pw-solide-123", is_staff=True)

    def test_many_random_tontines(self):
        for seed in range(N_SEEDS):
            with self.subTest(seed=seed):
                try:
                    with transaction.atomic():
                        self.simulate(seed)
                        raise _Rollback
                except _Rollback:
                    pass

    def simulate(self, seed):
        rng = random.Random(seed)
        size = rng.randint(5, 10)
        minimum = rng.choice([1000, 5000, 20000, 33333, 47777])
        T0 = timezone.now()
        first = first_deadline_for(rng, services.local_today(T0))
        users = [User.objects.create_user(f"s{seed}_{i}@x.mg", f"S{seed} M{i}", f"+26137{seed:03d}{i:04d}",
                                          "pw-solide-123", language="fr") for i in range(size)]
        t = services.create_tontine(users[0], f"T{seed}", minimum, first, size,
                                    [("email", u.email) for u in users[1:]], now=T0)
        for u in users[1:]:
            inv = Invitation.for_user(u).get(tontine=t)
            services.respond_invitation(u, inv.pk, True, now=T0)
            services.admit_member(users[0], inv.pk, now=T0)
        t.refresh_from_db()
        self.assertEqual(t.status, Tontine.ACTIVE)

        o = Oracle(size, minimum)
        ids = {u.pk: u for u in users}
        n = 0

        # Calendrier : une date limite par mois, même jour (ou dernier jour du mois).
        for k in range(1, size + 1):
            expected = add_months(first, k - 1)
            self.assertEqual(t.deadline(k), expected)
            self.assertTrue(expected.day == first.day or expected.day < first.day)

        for k in range(1, size + 1):
            start = T0 if k == 1 else end_of_day(t.deadline(k - 1))
            end = end_of_day(t.deadline(k))

            # --- rappel deux jours avant (avant tout paiement du mois)
            rem = datetime.datetime.combine(t.deadline(k) - datetime.timedelta(days=2), datetime.time(8), tzinfo=TZ)
            if rem >= start:
                services.send_reminders(rem)
                services.send_reminders(rem + datetime.timedelta(hours=3))  # idempotent
                rems = Notification.objects.filter(dedupe_key__startswith=f"reminder:{t.pk}:{k}:")
                self.assertEqual(rems.count(), size, "un rappel par membre et par mois")
                for n_ in rems:
                    self.assertIn(fmt_ar(o.debt(n_.user_id, k)), n_.text, "montant du rappel")

            # --- paiements
            declared = []
            for u in users:
                arrears = o.debt(u.pk, k - 1)
                r = rng.random()
                if r < 0.55:
                    amounts = [minimum + arrears]
                elif r < 0.65:
                    amounts = [minimum]
                elif r < 0.75:
                    amounts = [minimum + arrears + rng.randint(1, minimum)]
                elif r < 0.82:
                    amounts = [rng.randint(1, minimum - 1)]
                elif r < 0.90:
                    amounts = []
                else:
                    total = minimum + arrears
                    a = rng.randint(1, total - 1)
                    amounts = [a, total - a]
                for a in amounts:
                    if rng.random() < 0.1:
                        when = end - US  # dernière microseconde avant minuit
                    else:
                        when = start + (end - start - US) * rng.random()
                    n += 1
                    p = services.declare_payment(u, t.pk, a, f"S{seed}K{k}N{n:05d}", now=when)
                    self.assertEqual(p.round_no, k, "un paiement avant la date limite compte pour ce mois")
                    o.payments[p.pk] = dict(member=u.pk, round=k, declared=a, status="pending", amount=0, paid=False)
                    declared.append(p)

            later = []
            for p in declared:
                op = o.payments[p.pk]
                r = rng.random()
                if r < 0.80:
                    services.confirm_payment(p.pk, op["declared"], "vola")
                    op.update(status="confirmed", amount=op["declared"])
                elif r < 0.85:
                    real = max(1, op["declared"] - rng.randint(0, op["declared"] // 2))
                    services.confirm_payment(p.pk, real, "vola")
                    op.update(status="confirmed", amount=real)
                elif r < 0.90:
                    services.reject_payment(p.pk, "admin", self.admin, "introuvable")
                    op.update(status="rejected")
                elif r < 0.95:
                    later.append(p)  # vérifié après la date limite (jusqu'à un jour)
                else:
                    services.confirm_payment(p.pk, op["declared"], "admin", self.admin)
                    services.reverse_payment(p.pk, self.admin, "erreur de saisie")
                    op.update(status="reversed")
                    if rng.random() < 0.5:
                        services.confirm_payment(p.pk, op["declared"], "admin", self.admin, "re-vérifié")
                        op.update(status="confirmed", amount=op["declared"])

            # --- pas de tirage avant la date limite, même une microseconde avant
            services.run_due_draws(end - US)
            self.assertEqual(Draw.objects.filter(tontine=t).count(), k - 1, "tirage avant la date limite")

            # --- tirage
            tick = end + datetime.timedelta(minutes=rng.choice([0, 1, 7, 29]))
            services.run_due_draws(tick)
            d = Draw.objects.get(tontine=t, round_no=k)
            undrawn = sorted(set(ids) - set(o.drawn))
            self.assertEqual(sorted(d.eligible), undrawn, "tirage parmi ceux qui n'ont pas encore reçu")
            self.assertIn(d.beneficiary_id, undrawn)
            self.assertGreaterEqual(d.created_at, end)
            o.drawn.append(d.beneficiary_id)
            if k == size:
                self.assertEqual(len(undrawn), 1, "au dernier tour il ne reste qu'un membre")

            # SMS du tirage
            self.assertEqual(Notification.objects.filter(dedupe_key=f"drawn:{t.pk}:{k}", user_id=d.beneficiary_id).count(), 1)

            # SMS de retard : exactement les membres en retard, avec le bon montant
            late_expected = {m: o.debt(m, k) for m in ids if o.debt(m, k) > 0}
            late_sms = {x.user_id: x for x in Notification.objects.filter(dedupe_key__startswith=f"late:{t.pk}:{k}:")}
            self.assertEqual(set(late_sms), set(late_expected), "destinataires des SMS de retard")
            for m, debt in late_expected.items():
                due = debt + minimum if k < size else debt
                self.assertIn(fmt_ar(due), late_sms[m].text, "montant à régulariser dans le SMS")

            # --- versement : bloqué tant qu'une cotisation est en attente
            if any(o.payments[p.pk]["status"] == "pending" for p in declared):
                with self.assertRaises(BusinessError):
                    services.record_payout(self.admin, t.pk, k, f"PAYOUT{seed:03d}K{k:02d}X")
            for p in later:
                services.confirm_payment(p.pk, o.payments[p.pk]["declared"], "vola")
                o.payments[p.pk].update(status="confirmed", amount=o.payments[p.pk]["declared"])

            pot = o.pot(k)
            gross = sum(o.payments[pk]["amount"] for pk in pot)
            po = services.record_payout(self.admin, t.pk, k, f"PAYOUT{seed:03d}K{k:02d}", now=tick + datetime.timedelta(hours=2))
            self.assertEqual(po.beneficiary_id, d.beneficiary_id)
            self.assertEqual(po.gross, gross, "cagnotte = tout ce qui a été versé")
            self.assertEqual(po.fee_percent, size, "frais = durée en mois")
            self.assertEqual(po.fee, o.fee(gross))
            self.assertEqual(po.net, gross - o.fee(gross))
            self.assertEqual(sorted(i.payment_id for i in po.items.all()), sorted(pot))
            self.assertEqual(sum(i.amount for i in po.items.all()), po.gross)
            for pk in pot:
                o.payments[pk]["paid"] = True
            with self.assertRaises(BusinessError):  # jamais deux versements pour un tour
                services.record_payout(self.admin, t.pk, k, f"PAYOUT{seed:03d}K{k:02d}BIS")

            # la situation affichée de chaque membre correspond à l'oracle
            for m in ids:
                self.assertEqual(services.member_standing(t, ids[m], k), o.debt(m, k))

        # --- fin de la tontine
        t.refresh_from_db()
        self.assertEqual(t.status, Tontine.FINISHED)
        self.assertEqual(sorted(o.drawn), sorted(ids), "chacun reçoit la cagnotte une fois et une seule")
        confirmed = sum(p["amount"] for p in o.payments.values() if p["status"] == "confirmed")
        self.assertEqual(confirmed, sum(Payout.objects.filter(tontine=t).values_list("gross", flat=True)),
                         "argent ni perdu ni compté deux fois")
        self.assertTrue(all(p["paid"] for p in o.payments.values() if p["status"] == "confirmed"))
        # La page de la tontine s'affiche pour un membre et montre chaque versement.
        c = Client()
        c.force_login(users[1])
        r = c.get(reverse("tontine", args=[t.pk]), secure=True)
        self.assertEqual(r.status_code, 200)


# ======================================================================= cas limites

@FAST
class EdgeCases(TestCase):
    def setUp(self):
        immediate_on_commit(self)
        self.admin = User.objects.create_user("admin@x.mg", "Admin", "+261379999999", "pw-solide-123", is_staff=True)
        self.users = [User.objects.create_user(f"e{i}@x.mg", f"E{i}", f"+2613300000{i:02d}", "pw-solide-123",
                                               language="fr") for i in range(10)]
        self.now = timezone.now()
        self.first = services.local_today(self.now) + datetime.timedelta(days=10)

    def make(self, size=5, minimum=10000, fill=True, first=None):
        first = first or self.first
        u = self.users[:size + 2]
        t = services.create_tontine(u[0], "Edge", minimum, first, size, [("email", x.email) for x in u[1:]], now=self.now)
        if fill:
            for x in u[1:size]:
                inv = Invitation.for_user(x).get(tontine=t)
                services.respond_invitation(x, inv.pk, True, now=self.now)
                services.admit_member(u[0], inv.pk, now=self.now)
            t.refresh_from_db()
        return t

    # --- dates
    def test_month_end_calendar(self):
        d = datetime.date(2027, 1, 31)
        self.assertEqual([add_months(d, i) for i in range(5)],
                         [datetime.date(2027, 1, 31), datetime.date(2027, 2, 28), datetime.date(2027, 3, 31),
                          datetime.date(2027, 4, 30), datetime.date(2027, 5, 31)])
        self.assertEqual(add_months(datetime.date(2027, 12, 31), 2), datetime.date(2028, 2, 29))  # bissextile

    def test_midnight_boundary_madagascar(self):
        t = self.make()
        end = end_of_day(self.first)
        self.assertEqual(end.astimezone(TZ).time(), datetime.time(0, 0))
        self.assertEqual(t.round_for(end - US), 1)
        self.assertEqual(t.round_for(end), 2)
        # 21:30 UTC le jour de la date limite = 00:30 à Madagascar le lendemain → mois suivant
        utc = datetime.datetime.combine(self.first, datetime.time(21, 30), tzinfo=datetime.timezone.utc)
        self.assertEqual(t.round_for(utc), 2)
        self.assertEqual(services.run_due_draws(end - US), [])
        self.assertEqual(len(services.run_due_draws(end)), 1)

    # --- frais
    def test_fee_table(self):
        for size in range(5, 11):
            for gross in (0, 1, 99, 100, 101, 12345, 999_999, 3_000_001):
                fee = gross * size // 100
                self.assertEqual(fee, int(Decimal(gross) * size / 100 // 1))
                self.assertLessEqual(fee, gross * size / 100)

    # --- tirage équitable
    def test_draw_is_uniform(self):
        """300 tontines de 5 membres : chaque position doit gagner ~60 fois (test du khi²)."""
        five = self.users[:5]
        past = self.now - datetime.timedelta(days=60)
        first = services.local_today(past) + datetime.timedelta(days=10)
        for i in range(300):
            t = Tontine.objects.create(name=f"U{i}", min_contribution=1000, first_deadline=first, size=5,
                                       treasurer=five[0], created_at=past, started_at=past)
            Membership.objects.bulk_create([Membership(tontine=t, user=u, joined_at=past) for u in five])
        services.run_due_draws(end_of_day(first) + datetime.timedelta(minutes=1))
        counts = [Draw.objects.filter(round_no=1, beneficiary=u).count() for u in five]
        self.assertEqual(sum(counts), 300)
        chi2 = sum((c - 60) ** 2 / 60 for c in counts)
        self.assertLess(chi2, 20.5, f"tirage biaisé ? {counts}")  # p < 0.0004 pour 4 ddl

    # --- formation de la tontine
    def test_no_admission_after_first_deadline(self):
        """Spec : la tontine doit être complète à la première date limite.
        Si la tâche planifiée n'est pas encore passée, l'entrée doit quand même être refusée."""
        t = self.make(fill=False)
        u = self.users[1:5]
        for x in u[:3]:
            inv = Invitation.for_user(x).get(tontine=t)
            services.respond_invitation(x, inv.pk, True, now=self.now)
            services.admit_member(self.users[0], inv.pk, now=self.now)
        inv = Invitation.for_user(u[3]).get(tontine=t)
        services.respond_invitation(u[3], inv.pk, True, now=self.now)
        late = end_of_day(self.first) + datetime.timedelta(minutes=5)
        with self.assertRaises(BusinessError):
            services.admit_member(self.users[0], inv.pk, now=late)

    def test_no_invitation_answer_after_first_deadline(self):
        t = self.make(fill=False)
        inv = Invitation.for_user(self.users[1]).get(tontine=t)
        with self.assertRaises(BusinessError):
            services.respond_invitation(self.users[1], inv.pk, True, now=end_of_day(self.first) + datetime.timedelta(minutes=5))

    # --- argent jamais perdu
    def test_confirmation_after_final_payout_is_not_lost(self):
        """Une cotisation rejetée puis confirmée après le dernier versement ne doit pas rester
        bloquée chez Akandray sans jamais être reversée."""
        t = self.make()
        members = list(t.member_users())
        stuck = None
        for k in range(1, 6):
            dl = t.deadline(k)
            for i, m in enumerate(members):
                p = services.declare_payment(m, t.pk, 10000, f"F{k}{i}XXXX", now=end_of_day(dl) - datetime.timedelta(hours=1))
                if k == 5 and i == 0:
                    services.reject_payment(p.pk, "admin", self.admin, "pas trouvé")
                    stuck = p
                else:
                    services.confirm_payment(p.pk, 10000, "vola")
            services.run_due_draws(end_of_day(dl))
            services.record_payout(self.admin, t.pk, k, f"POUT{k}XX")
        # Le paiement est finalement retrouvé par Vola :
        try:
            services.confirm_payment(stuck.pk, 10000, "admin", self.admin, "retrouvé")
        except BusinessError:
            return  # refuser est une réponse acceptable
        confirmed = sum(p.confirmed_amount for p in Payment.objects.filter(tontine=t).prefetch_related("checks"))
        paid = sum(Payout.objects.filter(tontine=t).values_list("gross", flat=True))
        self.assertEqual(confirmed, paid, "10 000 Ar confirmés mais jamais reversés à personne")

    # --- anonymisation
    def test_member_pseudonyms_distinct_within_tontine(self):
        """Deux membres d'une même tontine ne doivent pas avoir le même pseudonyme :
        sinon le journal devient trompeur (on croit qu'une personne a cotisé deux fois)."""
        collisions = 0
        for _ in range(200):
            salt = pseudonyms.new_salt()
            names = [pseudonyms.member_name(salt, "t1", uid) for uid in range(10)]
            collisions += len(names) != len(set(names))
        self.assertEqual(collisions, 0, f"{collisions}/200 connexions avec deux membres homonymes")

    def test_tontine_pseudonyms_distinct(self):
        salt = pseudonyms.new_salt()
        names = [pseudonyms.tontine_name(salt, i) for i in range(100)]
        self.assertEqual(len(names), len(set(names)), "deux tontines différentes avec le même pseudonyme")

    def test_feed_matches_ledger_after_correction(self):
        """Journal public : une cotisation confirmée, annulée puis reconfirmée ne doit
        compter qu'une fois (et l'annulation doit apparaître ou effacer l'événement)."""
        t = self.make()
        m = t.member_users().first()
        p = services.declare_payment(m, t.pk, 10000, "FEEDREF01", now=self.now)
        services.confirm_payment(p.pk, 10000, "admin", self.admin)
        services.reverse_payment(p.pk, self.admin, "erreur")
        services.confirm_payment(p.pk, 10000, "admin", self.admin)
        c = Client()
        c.force_login(self.users[9])
        self.users[9].language = "fr"
        self.users[9].save()
        html = c.get(reverse("feed"), secure=True).content.decode()
        self.assertEqual(html.count("a cotisé"), 1, "la même cotisation apparaît plusieurs fois dans le journal")

    def test_reversed_payment_not_counted_in_feed(self):
        t = self.make()
        m = t.member_users().first()
        p = services.declare_payment(m, t.pk, 10000, "FEEDREF02", now=self.now)
        services.confirm_payment(p.pk, 10000, "admin", self.admin)
        services.reverse_payment(p.pk, self.admin, "erreur")
        self.users[9].language = "fr"
        self.users[9].save()
        c = Client()
        c.force_login(self.users[9])
        html = c.get(reverse("feed"), secure=True).content.decode()
        self.assertNotIn("a cotisé", html, "une cotisation annulée reste affichée comme reçue")

    # --- ce que voient les membres
    def test_member_page_totals(self):
        t = self.make()
        members = list(t.member_users())
        for i, m in enumerate(members):
            p = services.declare_payment(m, t.pk, 10000 + i, f"PAGE{i}XXXX", now=self.now)
            services.confirm_payment(p.pk, 10000 + i, "vola")
        services.run_due_draws(end_of_day(self.first))
        po = services.record_payout(self.admin, t.pk, 1, "PAGEPAYOUT1")
        self.assertEqual(po.gross, 50010)
        self.assertEqual(po.fee, 2500)  # 5 % de 50 010 = 2 500,5 → 2 500
        c = Client()
        c.force_login(members[2])
        html = c.get(reverse("tontine", args=[t.pk]), secure=True).content.decode()
        for amount in ("50 010", "2 500", "47 510"):
            self.assertIn(amount, html)
        for m in members:  # chaque membre voit le nom de chacun
            self.assertIn(m.name, html)

    def test_treasurer_sees_nothing_more(self):
        """Spec : le trésorier ne voit rien de plus que les autres membres."""
        t = self.make()
        mem = list(t.member_users())
        a, b = Client(), Client()
        a.force_login(self.users[0])  # trésorier
        b.force_login(mem[1])
        ha = a.get(reverse("tontine", args=[t.pk]), secure=True).content.decode()
        hb = b.get(reverse("tontine", args=[t.pk]), secure=True).content.decode()
        strip = lambda h: [l for l in h.splitlines() if "csrfmiddlewaretoken" not in l and "Manao" not in l]
        self.assertEqual(len(strip(ha)), len(strip(hb)))

    def test_double_invitation_same_person(self):
        """Invitée par e-mail ET par téléphone, une personne ne peut entrer qu'une fois."""
        u = self.users
        t = services.create_tontine(u[0], "Double", 1000, self.first, 5,
                                    [("email", u[1].email), ("phone", u[1].phone), ("email", u[2].email),
                                     ("email", u[3].email), ("email", u[4].email)], now=self.now)
        invs = list(Invitation.for_user(u[1]).filter(tontine=t))
        self.assertEqual(len(invs), 2)
        for inv in invs:
            services.respond_invitation(u[1], inv.pk, True, now=self.now)
        services.admit_member(u[0], invs[0].pk, now=self.now)
        with self.assertRaises(BusinessError):
            services.admit_member(u[0], invs[1].pk, now=self.now)
        self.assertEqual(t.memberships.count(), 2)

    def test_late_payer_regularises(self):
        """Spec : le retardataire paie la cotisation manquée en plus de la suivante."""
        t = self.make(minimum=10000)
        members = list(t.member_users())
        late = members[3]
        for m in members:
            if m != late:
                p = services.declare_payment(m, t.pk, 10000, f"R1{m.pk}XXXX", now=self.now)
                services.confirm_payment(p.pk, 10000, "vola")
        services.run_due_draws(end_of_day(self.first))
        sms = Notification.objects.get(kind="late", user=late)
        self.assertIn("20 000", sms.text.replace(" ", " "))
        due, k = services.amount_due_now(t, late, end_of_day(self.first) + datetime.timedelta(days=1))
        self.assertEqual((due, k), (20000, 2))
        # Payer seulement 10 000 au mois 2 laisse 10 000 de retard.
        p = services.declare_payment(late, t.pk, 10000, "R2LATEXXX", now=end_of_day(self.first) + datetime.timedelta(days=2))
        services.confirm_payment(p.pk, 10000, "vola")
        self.assertEqual(services.member_standing(t, late, 2), 10000)
