from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("inscription/", views.signup, name="signup"),
    path("connexion/", views.login_view, name="login"),
    path("deconnexion/", views.logout_view, name="logout"),
    path("langue/<str:code>/", views.set_language, name="set_language"),
    path("tableau/", views.dashboard, name="dashboard"),
    path("tontine/nouvelle/", views.tontine_create, name="tontine_create"),
    path("tontine/<uuid:pk>/", views.tontine_detail, name="tontine"),
    path("tontine/<uuid:pk>/payer/", views.declare_payment, name="declare_payment"),
    path("tontine/<uuid:pk>/admettre/<int:inv_id>/", views.admit, name="admit"),
    path("tontine/<uuid:pk>/recu/<int:payout_id>/", views.confirm_receipt, name="confirm_receipt"),
    path("invitation/<int:inv_id>/<str:answer>/", views.invitation_respond, name="invitation_respond"),
    path("activite/", views.feed, name="feed"),
    path("cron/tick/", views.cron_tick, name="cron_tick"),
    path("healthz", views.healthz, name="healthz"),
    path("gestion/", views.staff_home, name="staff"),
    path("gestion/paiement/<int:payment_id>/<str:action>/", views.staff_payment, name="staff_payment"),
    path("gestion/versement/<uuid:tontine_id>/<int:round_no>/", views.staff_payout, name="staff_payout"),
    path("gestion/correction/<int:payout_id>/", views.staff_payout_correct, name="staff_payout_correct"),
    path("gestion/tick/", views.staff_tick, name="staff_tick"),
]
