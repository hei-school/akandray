"""Règles métier d'Akandray.

Toutes les opérations qui touchent à l'argent se font dans une transaction, en
verrouillant la ligne de la tontine (select_for_update) pour qu'aucune opération
concurrente ne puisse compter deux fois un même montant.
"""
import datetime
import logging
import secrets

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from . import sms, vola
from .models import (
    MAX_MEMBERS, MIN_MEMBERS, TZ, Draw, Invitation, Membership, Notification, Payment,
    PaymentCheck, Payout, PayoutConfirmation, PayoutItem, PayoutReferenceCorrection,
    Tontine, User, end_of_day,
)

log = logging.getLogger("akandray")

MIN_DAYS_BEFORE_FIRST_DEADLINE = 7
MAX_INVITATIONS = 30


class BusinessError(Exception):
    """Erreur affichable à l'utilisateur (message en français, traduit à l'affichage)."""


def local_today(now=None):
    return (now or timezone.now()).astimezone(TZ).date()


# ================================================================ création et invitations

@transaction.atomic
def create_tontine(treasurer, name, min_contribution, first_deadline, size, contacts, now=None):
    """contacts : liste de tuples (kind, contact normalisé)."""
    now = now or timezone.now()
    if not (MIN_MEMBERS <= size <= MAX_MEMBERS):
        raise BusinessError("Le nombre de membres doit être compris entre 5 et 10.")
    if min_contribution <= 0:
        raise BusinessError("La cotisation minimale doit être positive.")
    if first_deadline < local_today(now) + datetime.timedelta(days=MIN_DAYS_BEFORE_FIRST_DEADLINE):
        raise BusinessError("La première date limite doit être au moins 7 jours après aujourd'hui.")
    own = {treasurer.email.lower(), treasurer.phone}
    contacts = [c for c in dict.fromkeys(contacts) if c[1] not in own]
    if len(contacts) < size - 1:
        raise BusinessError("Invitez au moins autant de personnes qu'il reste de places.")
    if len(contacts) > MAX_INVITATIONS:
        raise BusinessError("Trop d'invitations (30 au maximum).")

    t = Tontine.objects.create(
        name=name.strip(), min_contribution=min_contribution, first_deadline=first_deadline,
        size=size, treasurer=treasurer, created_at=now,
    )
    Membership.objects.create(tontine=t, user=treasurer, joined_at=now)
    for kind, contact in contacts:
        inv = Invitation.objects.create(tontine=t, kind=kind, contact=contact, created_at=now)
        transaction.on_commit(lambda inv=inv: notify_invitation(inv))
    return t


def notify_invitation(inv):
    t = inv.tontine
    url = settings.SITE_URL
    if inv.kind == "phone":
        sms.send(None, inv.contact, "invitation", f"invite:{inv.pk}",
                 sms.render("invitation", "mg", treasurer=t.treasurer.name, tontine=t.name,
                            amount=t.min_contribution, size=t.size, url=url)
                 + " / " +
                 sms.render("invitation", "fr", treasurer=t.treasurer.name, tontine=t.name,
                            amount=t.min_contribution, size=t.size, url=url))
    else:
        key = f"invite-mail:{inv.pk}"
        if Notification.objects.filter(dedupe_key=key).exists():
            return
        body = sms.render("invitation_email", "fr", treasurer=t.treasurer.name, tontine=t.name,
                          amount=t.min_contribution, size=t.size, url=url)
        n = Notification.objects.create(channel="email", to=inv.contact, kind="invitation",
                                        dedupe_key=key, text=body)
        try:
            send_mail("Invitation Akandray / Fanasana Akandray", body, None, [inv.contact])
            n.sent = True
        except Exception as e:  # noqa: BLE001
            n.error = str(e)[:500]
        n.save()


@transaction.atomic
def respond_invitation(user, invitation_id, accept, now=None):
    now = now or timezone.now()
    inv = Invitation.for_user(user).select_for_update().filter(pk=invitation_id).first()
    if not inv:
        raise BusinessError("Invitation introuvable.")
    if inv.response:
        raise BusinessError("Vous avez déjà répondu à cette invitation.")
    if inv.tontine.status != Tontine.FORMING:
        raise BusinessError("Cette tontine n'accepte plus de nouveaux membres.")
    inv.response = Invitation.ACCEPTED if accept else Invitation.REFUSED
    inv.responded_at = now
    inv.responded_by = user
    inv.save()
    return inv


@transaction.atomic
def admit_member(treasurer, invitation_id, now=None):
    """Le trésorier (et lui seul) fait entrer un invité qui a accepté."""
    now = now or timezone.now()
    inv = Invitation.objects.select_related("tontine").get(pk=invitation_id)
    t = Tontine.objects.select_for_update().get(pk=inv.tontine_id)
    if t.treasurer_id != treasurer.pk:
        raise BusinessError("Seul le trésorier peut accepter un membre.")
    if t.status != Tontine.FORMING:
        raise BusinessError("Cette tontine n'accepte plus de nouveaux membres.")
    if inv.response != Invitation.ACCEPTED or not inv.responded_by_id:
        raise BusinessError("Cet invité n'a pas accepté l'invitation.")
    if Membership.objects.filter(invitation=inv).exists() or t.memberships.filter(user_id=inv.responded_by_id).exists():
        raise BusinessError("Cette personne est déjà membre.")
    count = t.memberships.count()
    if count >= t.size:
        raise BusinessError("Il n'y a plus de place dans cette tontine.")
    Membership.objects.create(tontine=t, user_id=inv.responded_by_id, invitation=inv, joined_at=now)
    if count + 1 == t.size:
        t.started_at = now
        t.save()
    return t


# ================================================================ cotisations

def member_standing(tontine, user, up_to_round):
    """Retard cumulé d'un membre après le tour `up_to_round`.

    Chaque tour exige la cotisation minimale ; un manque est reporté sur le tour
    suivant (régularisation), mais un excédent n'est pas une avance.
    Les paiements en attente de vérification comptent (montant déclaré).
    """
    payments = [p for p in tontine.payments.filter(member=user).prefetch_related("checks")]
    debt = 0
    for k in range(1, up_to_round + 1):
        paid = sum(p.counted_amount for p in payments if p.round_no == k)
        debt = max(0, tontine.min_contribution + debt - paid)
    return debt


def amount_due_now(tontine, user, now=None):
    """Ce qu'il reste à payer avant la prochaine date limite."""
    k = tontine.current_round(now)
    if k is None:
        return 0, None
    return member_standing(tontine, user, k), k


@transaction.atomic
def declare_payment(user, tontine_id, amount, reference, now=None):
    now = now or timezone.now()
    t = Tontine.objects.select_for_update().get(pk=tontine_id)
    if not t.is_member(user):
        raise BusinessError("Vous n'êtes pas membre de cette tontine.")
    if t.status != Tontine.ACTIVE:
        raise BusinessError("Cette tontine n'accepte pas de cotisation en ce moment.")
    k = t.round_for(now)
    if k is None:
        raise BusinessError("La dernière date limite est passée.")
    ref = Payment.normalize_reference(reference)
    if len(ref) < 6:
        raise BusinessError("Référence de transaction invalide.")
    if amount <= 0:
        raise BusinessError("Le montant doit être positif.")
    try:
        with transaction.atomic():
            return Payment.objects.create(tontine=t, member=user, round_no=k, amount_declared=amount,
                                          om_reference=ref, declared_at=now)
    except IntegrityError:
        raise BusinessError("Cette référence de transaction a déjà été déclarée.")


def _lock_payment(payment_id):
    p = Payment.objects.select_for_update().get(pk=payment_id)
    Tontine.objects.select_for_update().get(pk=p.tontine_id)
    return p


@transaction.atomic
def confirm_payment(payment_id, amount, source, by=None, note=""):
    p = _lock_payment(payment_id)
    if p.status == PaymentCheck.CONFIRMED:
        raise BusinessError("Ce paiement est déjà confirmé.")
    if amount <= 0:
        raise BusinessError("Le montant doit être positif.")
    PaymentCheck.objects.create(payment=p, result=PaymentCheck.CONFIRMED, amount=amount,
                                source=source, checked_by=by, note=note)
    u, t = p.member, p.tontine
    transaction.on_commit(lambda: sms.send(
        u, u.phone, "confirmed", f"confirmed:{p.pk}",
        sms.render("confirmed", u.language, name=u.name, tontine=t.name, amount=amount)))
    return p


@transaction.atomic
def reject_payment(payment_id, source, by=None, note=""):
    p = _lock_payment(payment_id)
    if p.status != PaymentCheck.PENDING:
        raise BusinessError("Seul un paiement en attente peut être rejeté.")
    PaymentCheck.objects.create(payment=p, result=PaymentCheck.REJECTED, source=source, checked_by=by, note=note)
    return p


@transaction.atomic
def reverse_payment(payment_id, by, note):
    """Correction : annule une confirmation erronée (impossible si la somme a déjà été versée)."""
    p = _lock_payment(payment_id)
    if p.status != PaymentCheck.CONFIRMED:
        raise BusinessError("Seul un paiement confirmé peut être annulé.")
    if PayoutItem.objects.filter(payment=p).exists():
        raise BusinessError("Ce paiement a déjà été reversé dans une cagnotte : il ne peut plus être annulé.")
    if not note:
        raise BusinessError("Indiquez la raison de la correction.")
    PaymentCheck.objects.create(payment=p, result=PaymentCheck.REVERSED, source="admin", checked_by=by, note=note)
    return p


def pending_payments():
    return [p for p in Payment.objects.select_related("tontine", "member").prefetch_related("checks")
            .order_by("declared_at") if p.status == PaymentCheck.PENDING]


def verify_with_vola():
    """Interroge Vola pour chaque paiement en attente. Renvoie le nombre de paiements traités."""
    backend = vola.get_backend()
    if backend is None:
        return 0
    done = 0
    for p in pending_payments():
        try:
            tx = backend.lookup(p.om_reference)
        except Exception as e:  # noqa: BLE001
            log.warning("Vola indisponible : %s", e)
            break
        if tx is None:
            continue
        try:
            if tx.sender and tx.sender != p.member.phone:
                reject_payment(p.pk, "vola", note="Envoyé depuis un autre numéro que celui du membre")
            elif tx.received_at and tx.received_at < p.tontine.created_at:
                reject_payment(p.pk, "vola", note="Transaction antérieure à la tontine")
            else:
                confirm_payment(p.pk, tx.amount, "vola")
            done += 1
        except BusinessError:
            pass
    return done


# ================================================================ tirages

def cancel_unfilled(now=None):
    now = now or timezone.now()
    n = 0
    for t in Tontine.objects.filter(started_at__isnull=True, cancelled_at__isnull=True):
        if now >= end_of_day(t.first_deadline):
            with transaction.atomic():
                t = Tontine.objects.select_for_update().get(pk=t.pk)
                if not t.started_at and not t.cancelled_at:
                    t.cancelled_at = now
                    t.save()
                    n += 1
    return n


def run_due_draws(now=None):
    """Tire au sort le bénéficiaire de chaque tour dont la date limite est passée.

    Le tirage n'a lieu qu'après la date limite, jamais avant, avec le générateur
    aléatoire cryptographique du système : personne ne peut le prévoir.
    """
    now = now or timezone.now()
    drawn = []
    for t in Tontine.objects.filter(started_at__isnull=False, cancelled_at__isnull=True):
        for k in range(1, t.size + 1):
            if now < end_of_day(t.deadline(k)):
                break
            if t.draws.filter(round_no=k).exists():
                continue
            d = _draw(t.pk, k, now)
            if d:
                drawn.append(d)
    return drawn


@transaction.atomic
def _draw(tontine_id, k, now):
    t = Tontine.objects.select_for_update().get(pk=tontine_id)
    if t.draws.filter(round_no=k).exists():
        return None
    if t.draws.filter(round_no__lt=k).count() != k - 1:
        return None  # les tours se tirent dans l'ordre
    already = set(t.draws.values_list("beneficiary_id", flat=True))
    eligible = sorted(uid for uid in t.memberships.values_list("user_id", flat=True) if uid not in already)
    if not eligible:
        return None
    winner_id = secrets.SystemRandom().choice(eligible)
    d = Draw.objects.create(tontine=t, round_no=k, beneficiary_id=winner_id, eligible=eligible, created_at=now)

    winner = User.objects.get(pk=winner_id)
    late = []
    for m in t.member_users():
        debt = member_standing(t, m, k)
        if debt > 0:
            late.append((m, debt))

    def notify():
        sms.send(winner, winner.phone, "drawn", f"drawn:{t.pk}:{k}",
                 sms.render("drawn", winner.language, name=winner.name, tontine=t.name))
        for m, debt in late:
            if k < t.size:
                text = sms.render("late", m.language, name=m.name, tontine=t.name,
                                  amount=debt + t.min_contribution)
            else:
                text = sms.render("late_last", m.language, name=m.name, tontine=t.name, amount=debt)
            sms.send(m, m.phone, "late", f"late:{t.pk}:{k}:{m.pk}", text)

    transaction.on_commit(notify)
    return d


def send_reminders(now=None):
    """Rappel deux jours avant chaque date limite (une seule fois par membre et par tour)."""
    now = now or timezone.now()
    today = local_today(now)
    n = 0
    for t in Tontine.objects.filter(started_at__isnull=False, cancelled_at__isnull=True):
        k = t.round_for(now)
        if k is None:
            continue
        dl = t.deadline(k)
        if today < dl - datetime.timedelta(days=2):
            continue
        for m in t.member_users():
            debt = member_standing(t, m, k)
            key = f"reminder:{t.pk}:{k}:{m.pk}"
            if debt > 0:
                text = sms.render("reminder", m.language, name=m.name, tontine=t.name, amount=debt,
                                  date=dl.strftime("%d/%m"))
            else:
                text = sms.render("reminder_paid", m.language, name=m.name, tontine=t.name,
                                  date=dl.strftime("%d/%m"))
            if sms.send(m, m.phone, "reminder", key, text):
                n += 1
    return n


# ================================================================ versements

class PayoutPreview:
    def __init__(self, tontine, draw, items, pending, blocked_reason):
        self.tontine, self.draw, self.items, self.pending = tontine, draw, items, pending
        self.gross = sum(p.confirmed_amount for p in items)
        self.fee_percent = tontine.fee_percent
        self.fee = self.gross * self.fee_percent // 100
        self.net = self.gross - self.fee
        self.blocked_reason = blocked_reason


def payout_preview(tontine, round_no):
    """Cagnotte du tour : toutes les cotisations confirmées des tours ≤ k pas encore reversées."""
    draw = tontine.draws.filter(round_no=round_no).select_related("beneficiary").first()
    payments = list(tontine.payments.filter(round_no__lte=round_no, payout_item__isnull=True)
                    .select_related("member").prefetch_related("checks"))
    items = [p for p in payments if p.status == PaymentCheck.CONFIRMED]
    pending = [p for p in payments if p.status == PaymentCheck.PENDING]
    reason = None
    if not draw:
        reason = "Le tirage de ce tour n'a pas encore eu lieu."
    elif tontine.payouts.filter(round_no=round_no).exists():
        reason = "Ce tour a déjà été versé."
    elif tontine.payouts.count() != round_no - 1:
        reason = "Les tours précédents doivent être versés d'abord."
    elif pending:
        reason = "Des cotisations de ce tour sont encore en attente de vérification."
    return PayoutPreview(tontine, draw, items, pending, reason)


@transaction.atomic
def record_payout(admin, tontine_id, round_no, om_reference, now=None):
    now = now or timezone.now()
    t = Tontine.objects.select_for_update().get(pk=tontine_id)
    pv = payout_preview(t, round_no)
    if pv.blocked_reason:
        raise BusinessError(pv.blocked_reason)
    ref = Payment.normalize_reference(om_reference)
    if pv.net > 0 and len(ref) < 6:
        raise BusinessError("Référence de transaction invalide.")
    if pv.net == 0:
        ref = f"AUCUN-{t.pk.hex[:8]}-{round_no}".upper()
    try:
        with transaction.atomic():
            po = Payout.objects.create(
                tontine=t, draw=pv.draw, round_no=round_no, beneficiary=pv.draw.beneficiary,
                gross=pv.gross, fee_percent=pv.fee_percent, fee=pv.fee, net=pv.net,
                om_reference=ref, recorded_by=admin, created_at=now,
            )
            for p in pv.items:
                PayoutItem.objects.create(payout=po, payment=p, amount=p.confirmed_amount)
    except IntegrityError:
        raise BusinessError("Cette référence ou ce versement existe déjà.")
    return po


@transaction.atomic
def correct_payout_reference(admin, payout_id, new_reference, reason):
    po = Payout.objects.select_for_update().get(pk=payout_id)
    ref = Payment.normalize_reference(new_reference)
    if len(ref) < 6 or not reason:
        raise BusinessError("Indiquez la nouvelle référence et la raison de la correction.")
    return PayoutReferenceCorrection.objects.create(payout=po, new_reference=ref, reason=reason, recorded_by=admin)


@transaction.atomic
def confirm_receipt(user, payout_id):
    po = Payout.objects.select_for_update().get(pk=payout_id)
    if po.beneficiary_id != user.pk:
        raise BusinessError("Seul le bénéficiaire peut confirmer la réception.")
    if hasattr(po, "confirmation"):
        raise BusinessError("Réception déjà confirmée.")
    return PayoutConfirmation.objects.create(payout=po)


def payouts_to_make():
    out = []
    for d in Draw.objects.filter(payout__isnull=True).select_related("tontine", "beneficiary").order_by("created_at"):
        out.append(payout_preview(d.tontine, d.round_no))
    return out


# ================================================================ tâche planifiée

def tick(now=None):
    """À lancer régulièrement (toutes les 10 à 15 minutes)."""
    now = now or timezone.now()
    report = {
        "annulées": cancel_unfilled(now),
        "vérifiées": verify_with_vola(),
        "tirages": len(run_due_draws(now)),
        "rappels": send_reminders(now),
    }
    log.info("tick %s", report)
    return report


def user_tontines(user):
    return Tontine.objects.filter(Q(memberships__user=user)).distinct().order_by("-created_at")
