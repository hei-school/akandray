import datetime
from unittest import mock

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import pseudonyms, services
from .models import (
    TZ, Draw, ImmutableError, Invitation, Notification, Payment, PaymentCheck, Payout,
    Tontine, User, add_months, end_of_day, normalize_phone,
)
from .services import BusinessError


def mk_user(i):
    return User.objects.create_user(f"u{i}@ex.mg", f"Membre {i}", f"+2613200000{i:02d}", "motdepasse-solide", language="fr")


def at(d, h=12):
    return datetime.datetime.combine(d, datetime.time(h), tzinfo=TZ)


class Helpers(TestCase):
    def test_phone(self):
        self.assertEqual(normalize_phone("032 12 345 67"), "+261321234567")
        self.assertEqual(normalize_phone("+261 37 12 345 67"), "+261371234567")
        self.assertIsNone(normalize_phone("12345"))

    def test_add_months(self):
        self.assertEqual(add_months(datetime.date(2027, 1, 31), 1), datetime.date(2027, 2, 28))
        self.assertEqual(add_months(datetime.date(2027, 11, 15), 3), datetime.date(2028, 2, 15))

    def test_pseudonyms_change_with_salt(self):
        a, b = pseudonyms.new_salt(), pseudonyms.new_salt()
        self.assertEqual(pseudonyms.tontine_name(a, 1), pseudonyms.tontine_name(a, 1))
        names_a = [pseudonyms.tontine_name(a, i) for i in range(20)]
        names_b = [pseudonyms.tontine_name(b, i) for i in range(20)]
        self.assertNotEqual(names_a, names_b)


FAST = override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])


@FAST
class Lifecycle(TestCase):
    def setUp(self):
        # Exécuter immédiatement les envois prévus « après validation de la transaction ».
        p = mock.patch("django.db.transaction.on_commit", lambda f, *a, **k: f())
        p.start()
        self.addCleanup(p.stop)
        self.users = [mk_user(i) for i in range(1, 7)]
        self.treasurer = self.users[0]
        self.now = timezone.now()
        self.first = services.local_today(self.now) + datetime.timedelta(days=10)
        contacts = [("email", u.email) for u in self.users[1:5]] + [("phone", self.users[5].phone)]
        self.t = services.create_tontine(self.treasurer, "Namana", 20000, self.first, 5, contacts, now=self.now)

    def fill(self):
        for u in self.users[1:5]:
            inv = Invitation.for_user(u).get(tontine=self.t)
            services.respond_invitation(u, inv.pk, True)
            services.admit_member(self.treasurer, inv.pk)
        self.t.refresh_from_db()

    def test_creation_rules(self):
        with self.assertRaises(BusinessError):
            services.create_tontine(self.treasurer, "X", 1000, self.first, 11, [], now=self.now)
        with self.assertRaises(BusinessError):  # pas assez d'invités
            services.create_tontine(self.treasurer, "X", 1000, self.first, 5, [("email", "a@b.mg")], now=self.now)
        with self.assertRaises(BusinessError):  # date trop proche
            services.create_tontine(self.treasurer, "X", 1000, services.local_today(self.now), 5,
                                    [("email", f"x{i}@b.mg") for i in range(4)], now=self.now)
        self.assertEqual(self.t.status, Tontine.FORMING)
        self.assertEqual(self.t.invitations.count(), 5)
        self.assertTrue(Notification.objects.filter(kind="invitation", channel="sms").exists())

    def test_frozen_fields(self):
        self.t.name = "Autre"
        with self.assertRaises(ImmutableError):
            self.t.save()

    def test_only_treasurer_admits_and_no_overflow(self):
        u = self.users[1]
        inv = Invitation.for_user(u).get(tontine=self.t)
        with self.assertRaises(BusinessError):  # pas encore accepté
            services.admit_member(self.treasurer, inv.pk)
        services.respond_invitation(u, inv.pk, True)
        with self.assertRaises(BusinessError):
            services.admit_member(self.users[2], inv.pk)
        services.admit_member(self.treasurer, inv.pk)
        with self.assertRaises(BusinessError):
            services.admit_member(self.treasurer, inv.pk)
        # 5e invité refuse
        inv6 = Invitation.for_user(self.users[5]).get(tontine=self.t)
        services.respond_invitation(self.users[5], inv6.pk, False)
        with self.assertRaises(BusinessError):
            services.respond_invitation(self.users[5], inv6.pk, True)

    def test_full_cycle(self):
        self.fill()
        self.assertEqual(self.t.status, Tontine.ACTIVE)
        members = list(self.t.member_users())
        self.assertEqual(len(members), 5)

        # Mois 1 : tous paient sauf le dernier ; une référence ne peut servir deux fois.
        for i, u in enumerate(members[:4]):
            p = services.declare_payment(u, self.t.pk, 20000 + (5000 if i == 0 else 0), f"REF1-{i}XYZ", now=at(self.first, 9))
            services.confirm_payment(p.pk, p.amount_declared, "admin")
        with self.assertRaises(BusinessError):
            services.declare_payment(members[1], self.t.pk, 20000, "ref1-1xyz", now=at(self.first, 9))
        self.assertEqual(Notification.objects.filter(kind="confirmed").count(), 4)

        # Pas de tirage avant la date limite.
        self.assertEqual(services.run_due_draws(at(self.first, 23)), [])
        draws = services.run_due_draws(end_of_day(self.first) + datetime.timedelta(minutes=1))
        self.assertEqual(len(draws), 1)
        # Relancer ne refait pas le tirage.
        self.assertEqual(services.run_due_draws(end_of_day(self.first) + datetime.timedelta(minutes=5)), [])
        self.assertEqual(Notification.objects.filter(kind="drawn").count(), 1)
        late = Notification.objects.filter(kind="late")
        self.assertEqual(late.count(), 1)
        self.assertEqual(late.get().user, members[4])
        self.assertIn("40", late.get().text)  # 20 000 manqués + 20 000 suivants

        # Versement : cagnotte = 85 000, frais 5 % = 4 250.
        po = services.record_payout(self.treasurer, self.t.pk, 1, "OMPAY-0001")
        self.assertEqual((po.gross, po.fee, po.net), (85000, 4250, 80750))
        with self.assertRaises(BusinessError):
            services.record_payout(self.treasurer, self.t.pk, 1, "OMPAY-0002")
        with self.assertRaises(BusinessError):  # une cotisation versée ne peut être annulée
            services.reverse_payment(Payment.objects.first().pk, self.treasurer, "erreur")
        with self.assertRaises(BusinessError):
            services.confirm_receipt(members[0] if po.beneficiary != members[0] else members[1], po.pk)
        services.confirm_receipt(po.beneficiary, po.pk)

        # Les mois suivants : tout le monde paie, le retardataire régularise.
        for k in range(2, 6):
            dl = self.t.deadline(k)
            for u in members:
                debt = services.member_standing(self.t, u, k - 1) + 20000
                p = services.declare_payment(u, self.t.pk, debt, f"REF{k}-{u.pk}ABC", now=at(dl, 8))
                services.confirm_payment(p.pk, debt, "vola")
            services.run_due_draws(end_of_day(dl) + datetime.timedelta(minutes=1))
            services.record_payout(self.treasurer, self.t.pk, k, f"OMPAY-000{k}")

        self.t.refresh_from_db()
        self.assertEqual(self.t.status, Tontine.FINISHED)
        winners = set(Draw.objects.filter(tontine=self.t).values_list("beneficiary_id", flat=True))
        self.assertEqual(winners, {m.pk for m in members})  # chacun une fois et une seule
        # Rien n'est perdu ni compté deux fois.
        total_in = sum(p.confirmed_amount for p in Payment.objects.filter(tontine=self.t))
        total_out = sum(p.gross for p in Payout.objects.filter(tontine=self.t))
        self.assertEqual(total_in, total_out)
        with self.assertRaises(BusinessError):
            services.declare_payment(members[0], self.t.pk, 20000, "TROPTARD1", now=end_of_day(self.t.deadline(5)) + datetime.timedelta(days=1))

    def test_payout_blocked_while_pending(self):
        self.fill()
        u = self.t.member_users().first()
        services.declare_payment(u, self.t.pk, 20000, "PENDING01", now=at(self.first, 9))
        services.run_due_draws(end_of_day(self.first) + datetime.timedelta(minutes=1))
        with self.assertRaises(BusinessError):
            services.record_payout(self.treasurer, self.t.pk, 1, "OMPAY-0001")

    def test_ledger_is_append_only(self):
        self.fill()
        u = self.t.member_users().first()
        p = services.declare_payment(u, self.t.pk, 20000, "IMMUT0001", now=at(self.first, 9))
        p.amount_declared = 1
        with self.assertRaises(ImmutableError):
            p.save()
        with self.assertRaises(ImmutableError):
            p.delete()
        c = services.confirm_payment(p.pk, 20000, "admin").checks.first()
        with self.assertRaises(ImmutableError):
            c.delete()

    def test_unfilled_is_cancelled(self):
        services.cancel_unfilled(end_of_day(self.first) + datetime.timedelta(minutes=1))
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, Tontine.CANCELLED)

    def test_vola_rejects_other_sender(self):
        from .vola import Transaction
        self.fill()
        u = self.t.member_users().last()
        p = services.declare_payment(u, self.t.pk, 20000, "STOLEN001", now=at(self.first, 9))
        fake = mock.Mock()
        fake.lookup.return_value = Transaction("STOLEN001", 20000, "+261329999999", None)
        with mock.patch("tontines.vola.get_backend", return_value=fake):
            services.verify_with_vola()
        self.assertEqual(Payment.objects.get(pk=p.pk).status, PaymentCheck.REJECTED)

    def test_reminders_once(self):
        self.fill()
        now = at(self.first - datetime.timedelta(days=2), 8)
        self.assertEqual(services.send_reminders(now), 5)
        self.assertEqual(services.send_reminders(now + datetime.timedelta(hours=1)), 0)


@FAST
@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                             "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class Views(TestCase):
    def setUp(self):
        self.users = [mk_user(i) for i in range(1, 8)]
        first = services.local_today() + datetime.timedelta(days=10)
        self.t = services.create_tontine(self.users[0], "Secrète", 10000, first, 5,
                                         [("email", u.email) for u in self.users[1:5]])

    def test_signup_login_and_pages(self):
        c = Client()
        r = c.post(reverse("signup"), {"name": "Rasoa", "email": "rasoa@ex.mg", "phone": "034 11 222 33",
                                       "language": "mg", "password": "x-tres-solide", "password2": "x-tres-solide"})
        self.assertContains(r, "Laharana Orange")  # numéro non Orange refusé, message en malgache
        r = c.post(reverse("signup"), {"name": "Rasoa", "email": "rasoa@ex.mg", "phone": "032 11 222 33",
                                       "language": "mg", "password": "x-tres-solide", "password2": "x-tres-solide"})
        self.assertRedirects(r, reverse("dashboard"))
        self.assertContains(c.get(reverse("dashboard")), "Manao ahoana Rasoa")
        c.post(reverse("logout"))
        r = c.post(reverse("login"), {"identifier": "0321122233", "password": "x-tres-solide"})
        self.assertRedirects(r, reverse("dashboard"))

    def test_privacy(self):
        outsider, member, invitee = Client(), Client(), Client()
        outsider.force_login(self.users[6])
        member.force_login(self.users[0])
        invitee.force_login(self.users[1])
        url = reverse("tontine", args=[self.t.pk])
        self.assertEqual(outsider.get(url).status_code, 404)
        self.assertContains(member.get(url), "Secrète")
        self.assertContains(invitee.get(url), "Secrète")
        # Pas de page publique
        self.assertEqual(Client().get(reverse("feed")).status_code, 302)
        # Le journal n'affiche ni le vrai nom de la tontine ni celui des membres
        r = outsider.get(reverse("feed"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Secrète")
        self.assertNotContains(r, "Membre 1")

    def test_cron_requires_token(self):
        self.assertEqual(Client().post(reverse("cron_tick")).status_code, 403)
        with self.settings(CRON_TOKEN="abc"):
            self.assertEqual(Client().post(reverse("cron_tick"), HTTP_X_CRON_TOKEN="abc").status_code, 200)

    def test_staff_only(self):
        c = Client()
        c.force_login(self.users[0])
        self.assertEqual(c.get(reverse("staff")).status_code, 302)
        self.users[0].is_staff = True
        self.users[0].save()
        self.assertEqual(c.get(reverse("staff")).status_code, 200)
