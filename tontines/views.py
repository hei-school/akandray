import datetime
import hmac

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db.models import Q
from django.http import Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import pseudonyms, services
from .forms import ConfirmPaymentForm, LoginForm, PaymentForm, PayoutForm, SignupForm, TontineForm
from .i18n import LANGS, translate
from .models import (
    TZ, Draw, Invitation, Payment, PaymentCheck, Payout, Tontine, User, end_of_day,
)
from .services import BusinessError


def _err(request, e):
    messages.error(request, translate(str(e), request.lang))


def _ok(request, text):
    messages.success(request, translate(text, request.lang))


# ================================================================ comptes

def home(request):
    return redirect("dashboard" if request.user.is_authenticated else "login")


def signup(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = SignupForm(request.POST or None, initial={"language": request.lang})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        user = User.objects.create_user(d["email"], d["name"].strip(), d["phone"], d["password"], language=d["language"])
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        request.session[pseudonyms.SESSION_KEY] = pseudonyms.new_salt()
        _ok(request, "Bienvenue sur Akandray !")
        return redirect("dashboard")
    return render(request, "ak/signup.html", {"form": form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    ip = request.META.get("HTTP_X_FORWARDED_FOR", request.META.get("REMOTE_ADDR", "")).split(",")[0]
    key = f"login-fail:{ip}"
    form = LoginForm(request, request.POST or None)
    if request.method == "POST":
        if cache.get(key, 0) >= 10:
            _err(request, "Trop de tentatives. Réessayez dans 15 minutes.")
        elif form.is_valid():
            cache.delete(key)
            login(request, form.user)
            # Nouveau sel à chaque connexion : les pseudonymes du journal changent.
            request.session[pseudonyms.SESSION_KEY] = pseudonyms.new_salt()
            nxt = request.GET.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "dashboard")
        else:
            cache.set(key, cache.get(key, 0) + 1, 15 * 60)
    return render(request, "ak/login.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("login")


def set_language(request, code):
    if code not in LANGS:
        raise Http404
    if request.user.is_authenticated:
        request.user.language = code
        request.user.save(update_fields=["language"])
    nxt = request.GET.get("next", "/")
    resp = redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/")
    resp.set_cookie("lang", code, max_age=365 * 24 * 3600, samesite="Lax")
    return resp


# ================================================================ tableau de bord

@login_required
def dashboard(request):
    now = timezone.now()
    rows = []
    for t in services.user_tontines(request.user):
        due, k = (0, None)
        if t.status == Tontine.ACTIVE:
            due, k = services.amount_due_now(t, request.user, now)
        rows.append({"t": t, "due": due, "round": k, "deadline": t.deadline(k) if k else None,
                     "members": t.memberships.count()})
    invitations = (Invitation.for_user(request.user).filter(response="")
                   .select_related("tontine", "tontine__treasurer"))
    invitations = [i for i in invitations if i.tontine.status == Tontine.FORMING
                   and not i.tontine.is_member(request.user)]
    return render(request, "ak/dashboard.html", {"rows": rows, "invitations": invitations})


@login_required
def tontine_create(request):
    form = TontineForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            t = services.create_tontine(request.user, d["name"], d["min_contribution"], d["first_deadline"],
                                        d["size"], d["invitations"])
        except BusinessError as e:
            _err(request, e)
        else:
            _ok(request, "Tontine créée. Les invitations sont envoyées.")
            return redirect("tontine", pk=t.pk)
    return render(request, "ak/create.html", {"form": form, "min_date": (datetime.date.today() + datetime.timedelta(days=7)).isoformat()})


# ================================================================ une tontine

def _get_tontine_for(user, pk):
    """404 (et non 403) pour un non-membre : on ne révèle même pas que la tontine existe."""
    t = get_object_or_404(Tontine, pk=pk)
    if t.is_member(user):
        return t, None
    inv = Invitation.for_user(user).filter(tontine=t).first()
    if inv:
        return t, inv
    raise Http404


@login_required
def tontine_detail(request, pk):
    t, invitation = _get_tontine_for(request.user, pk)
    if invitation:
        return render(request, "ak/invited.html", {"t": t, "inv": invitation})

    now = timezone.now()
    members = list(t.member_users())
    draws = {d.round_no: d for d in t.draws.select_related("beneficiary")}
    payouts = {p.round_no: p for p in t.payouts.select_related("beneficiary").prefetch_related("items", "corrections")}
    payments = list(t.payments.select_related("member").prefetch_related("checks").order_by("declared_at"))
    me = request.user
    current = t.current_round(now) if t.status == Tontine.ACTIVE else None

    rounds = []
    for k, dl in t.deadlines():
        rp = [p for p in payments if p.round_no == k and (p.member_id == me.pk or p.status in (PaymentCheck.CONFIRMED, PaymentCheck.PENDING, PaymentCheck.REVERSED))]
        po = payouts.get(k)
        rounds.append({
            "no": k, "deadline": dl, "draw": draws.get(k), "payout": po, "payments": rp,
            "confirmed_total": sum(p.confirmed_amount for p in rp if p.round_no == k),
            "is_current": k == current, "past": now >= end_of_day(dl),
            "items_total": sum(i.amount for i in po.items.all()) if po else 0,
        })

    due, k = services.amount_due_now(t, me, now) if t.status == Tontine.ACTIVE else (0, None)
    standing = []
    if t.status in (Tontine.ACTIVE, Tontine.FINISHED):
        upto = current or t.size
        for m in members:
            # Retard à la dernière date limite passée (pas le tour en cours).
            last_past = upto - 1 if current else t.size
            standing.append({"m": m, "late": services.member_standing(t, m, last_past) if last_past >= 1 else 0,
                             "won": any(d.beneficiary_id == m.pk for d in draws.values())})
    invitations = list(t.invitations.select_related("responded_by", "membership").order_by("created_at"))
    return render(request, "ak/tontine.html", {
        "t": t, "members": members, "rounds": rounds, "due": due, "current": current,
        "current_deadline": t.deadline(current) if current else None,
        "invitations": invitations, "is_treasurer": t.treasurer_id == me.pk,
        "standing": standing, "om_number": settings.AKANDRAY_OM_NUMBER,
        "payment_form": PaymentForm(initial={"amount": due or t.min_contribution}),
        "places_left": t.size - len(members),
        "total_fees": sum(p.fee for p in payouts.values()),
        "total_paid_out": sum(p.net for p in payouts.values()),
    })


@login_required
@require_POST
def invitation_respond(request, inv_id, answer):
    try:
        inv = services.respond_invitation(request.user, inv_id, answer == "oui")
    except BusinessError as e:
        _err(request, e)
        return redirect("dashboard")
    if inv.response == Invitation.ACCEPTED:
        _ok(request, "Merci ! Le trésorier doit maintenant valider votre entrée.")
        return redirect("tontine", pk=inv.tontine_id)
    _ok(request, "Invitation refusée.")
    return redirect("dashboard")


@login_required
@require_POST
def admit(request, pk, inv_id):
    t, _ = _get_tontine_for(request.user, pk)
    try:
        t = services.admit_member(request.user, inv_id)
        _ok(request, "La tontine démarre : tous les membres sont là !" if t.started_at else "Membre accepté.")
    except (BusinessError, Invitation.DoesNotExist) as e:
        _err(request, e)
    return redirect("tontine", pk=pk)


@login_required
@require_POST
def declare_payment(request, pk):
    t, inv = _get_tontine_for(request.user, pk)
    if inv:
        raise Http404
    form = PaymentForm(request.POST)
    if form.is_valid():
        try:
            services.declare_payment(request.user, t.pk, form.cleaned_data["amount"], form.cleaned_data["reference"])
            _ok(request, "Paiement enregistré. Akandray le vérifie (jusqu'à un jour).")
        except BusinessError as e:
            _err(request, e)
    else:
        _err(request, "Vérifiez le montant et la référence de transaction.")
    return redirect(reverse("tontine", kwargs={"pk": pk}) + "#payer")


@login_required
@require_POST
def confirm_receipt(request, pk, payout_id):
    try:
        services.confirm_receipt(request.user, payout_id)
        _ok(request, "Merci d'avoir confirmé la réception.")
    except (BusinessError, Payout.DoesNotExist) as e:
        _err(request, e)
    return redirect("tontine", pk=pk)


# ================================================================ journal anonymisé

@login_required
def feed(request):
    salt = pseudonyms.ensure_salt(request.session)
    try:
        page = max(0, int(request.GET.get("p", 0)))
    except ValueError:
        page = 0
    today = timezone.now().astimezone(TZ).date()
    end = today - datetime.timedelta(days=14 * page)
    start = end - datetime.timedelta(days=13)
    lo = datetime.datetime.combine(start, datetime.time.min, tzinfo=TZ)
    hi = end_of_day(end)

    ev = []
    for t in Tontine.objects.filter(created_at__gte=lo, created_at__lt=hi):
        ev.append(("creation", t.pk, t.created_at, t.pk, None, {"size": t.size, "amount": t.min_contribution}))
    for c in PaymentCheck.objects.filter(result=PaymentCheck.CONFIRMED, created_at__gte=lo, created_at__lt=hi).select_related("payment"):
        p = c.payment
        ev.append(("cotisation", c.pk, c.created_at, p.tontine_id, p.member_id, {"amount": c.amount}))
    for d in Draw.objects.filter(created_at__gte=lo, created_at__lt=hi):
        ev.append(("tirage", d.pk, d.created_at, d.tontine_id, d.beneficiary_id, {"round": d.round_no}))
    for po in Payout.objects.filter(created_at__gte=lo, created_at__lt=hi):
        ev.append(("versement", po.pk, po.created_at, po.tontine_id, po.beneficiary_id,
                   {"gross": po.gross, "net": po.net, "fee": po.fee, "pct": po.fee_percent, "round": po.round_no}))

    events = []
    for kind, pk, at, tid, uid, data in ev:
        d = at.astimezone(TZ).date()
        events.append({
            "kind": kind, "day": d, "data": data,
            "tontine": pseudonyms.tontine_name(salt, tid),
            "member": pseudonyms.member_name(salt, tid, uid) if uid else None,
            # Seule la date est montrée et l'ordre dans une journée est mélangé :
            # l'heure exacte ne permet pas de recouper.
            "_k": (-d.toordinal(), pseudonyms.order_key(salt, kind, pk)),
        })
    events.sort(key=lambda e: e["_k"])
    return render(request, "ak/feed.html", {"events": events, "page": page, "start": start, "end": end,
                                            "has_older": page < 52})


# ================================================================ tâche planifiée

@csrf_exempt
def cron_tick(request):
    token = request.headers.get("X-Cron-Token") or request.GET.get("token", "")
    if not settings.CRON_TOKEN or not hmac.compare_digest(token, settings.CRON_TOKEN):
        return HttpResponseForbidden("forbidden")
    return JsonResponse(services.tick())


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")


# ================================================================ espace de gestion (administrateurs Akandray)

@staff_member_required
def staff_home(request):
    q = (request.GET.get("q") or "").strip()
    found = []
    if q:
        ref = Payment.normalize_reference(q)
        found = list(Payment.objects.filter(Q(om_reference__icontains=ref)).select_related("member", "tontine")
                     .prefetch_related("checks")[:20])
    recent_payouts = Payout.objects.select_related("tontine", "beneficiary").order_by("-created_at")[:20]
    return render(request, "ak/staff/home.html", {
        "pending": services.pending_payments(),
        "to_pay": services.payouts_to_make(),
        "recent_payouts": recent_payouts,
        "found": found, "q": q,
        "vola_auto": settings.VOLA_BACKEND == "http",
        "now": timezone.now(),
    })


@staff_member_required
@require_POST
def staff_payment(request, payment_id, action):
    try:
        if action == "confirmer":
            form = ConfirmPaymentForm(request.POST)
            if not form.is_valid():
                raise BusinessError("Indiquez le montant reçu.")
            services.confirm_payment(payment_id, form.cleaned_data["amount"], "admin", request.user, form.cleaned_data["note"])
            _ok(request, "Paiement confirmé.")
        elif action == "rejeter":
            services.reject_payment(payment_id, "admin", request.user, request.POST.get("note", "")[:255])
            _ok(request, "Paiement rejeté.")
        elif action == "annuler":
            services.reverse_payment(payment_id, request.user, request.POST.get("note", "").strip()[:255])
            _ok(request, "Confirmation annulée.")
        else:
            raise Http404
    except BusinessError as e:
        _err(request, e)
    return redirect("staff")


@staff_member_required
@require_POST
def staff_payout(request, tontine_id, round_no):
    form = PayoutForm(request.POST)
    form.is_valid()
    try:
        services.record_payout(request.user, tontine_id, round_no, form.cleaned_data.get("reference", ""))
        _ok(request, "Versement enregistré.")
    except BusinessError as e:
        _err(request, e)
    return redirect("staff")


@staff_member_required
@require_POST
def staff_payout_correct(request, payout_id):
    try:
        services.correct_payout_reference(request.user, payout_id, request.POST.get("reference", ""),
                                          request.POST.get("reason", "").strip()[:255])
        _ok(request, "Référence corrigée.")
    except BusinessError as e:
        _err(request, e)
    return redirect("staff")


@staff_member_required
@require_POST
def staff_tick(request):
    r = services.tick()
    messages.success(request, ", ".join(f"{k} : {v}" for k, v in r.items()))
    return redirect("staff")
