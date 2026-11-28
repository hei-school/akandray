"""Pseudonymes aléatoires pour le journal public (anonymisé).

Un sel aléatoire est tiré à chaque connexion de l'utilisateur ; les pseudonymes
en dépendent. Ils sont donc stables pendant une visite (on peut suivre une
tontine dans la page) mais changent à la connexion suivante, ce qui rend
difficile de reconnaître une même tontine d'une visite à l'autre.
Le pseudonyme d'un membre dépend aussi de la tontine : on ne peut pas suivre
une même personne d'une tontine à l'autre.
"""
import hashlib
import hmac
import secrets

SESSION_KEY = "pseudo_salt"

TONTINE_WORDS = [
    "Ravinala", "Baobab", "Voara", "Rofia", "Hazomanga", "Tapia", "Fanamo", "Kininina",
    "Varotra", "Tsaramaso", "Voatavo", "Mangahazo", "Akondro", "Voasary", "Vanila", "Dite",
    "Rano", "Rivotra", "Kintana", "Volana", "Masoandro", "Tendrombohitra", "Riaka", "Ala",
]
ANIMALS = [
    "Sifaka", "Varika", "Fosa", "Tandraka", "Sokatra", "Vorona", "Akanga", "Vano",
    "Voromahery", "Trandraka", "Kankafotra", "Tsikirity", "Sakaizan'ala", "Babakoto", "Ankomba", "Hitsikitsika",
]
COLORS = ["Mena", "Manga", "Maitso", "Fotsy", "Mavo", "Volomparasy", "Volontany", "Volomboasary"]


def new_salt():
    return secrets.token_hex(16)


def ensure_salt(session):
    if SESSION_KEY not in session:
        session[SESSION_KEY] = new_salt()
    return session[SESSION_KEY]


def _h(salt, msg):
    return int.from_bytes(hmac.new(salt.encode(), msg.encode(), hashlib.sha256).digest()[:8], "big")


def tontine_name(salt, tontine_id):
    h = _h(salt, f"t:{tontine_id}")
    return f"{TONTINE_WORDS[h % len(TONTINE_WORDS)]} {10 + (h // 97) % 90}"


def member_name(salt, tontine_id, user_id):
    h = _h(salt, f"m:{tontine_id}:{user_id}")
    return f"{ANIMALS[h % len(ANIMALS)]} {COLORS[(h // 31) % len(COLORS)]}"


def order_key(salt, kind, pk):
    return _h(salt, f"o:{kind}:{pk}")
