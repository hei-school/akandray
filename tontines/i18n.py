"""Traduction français → malagasy.

Le texte français sert de clé. Pour ajouter ou corriger une traduction, il suffit
de modifier le dictionnaire MG ci-dessous (une relecture par un locuteur natif
est recommandée avant la mise en service).
"""

LANGS = ("mg", "fr")


def _fmt_amount(v):
    try:
        return f"{int(v):,}".replace(",", " ") + " Ar"
    except (TypeError, ValueError):
        return v


def translate(text, lang, **kw):
    out = text
    if lang == "mg":
        if text in MG:
            out = MG[text]
        elif " : " in text:
            # Messages composés « Préfixe : détail »
            head, _, tail = text.partition(" : ")
            if head + " : " in MG:
                out = MG[head + " : "] + tail
    if kw:
        for k in ("amount", "gross", "fee"):
            if k in kw:
                kw[k] = _fmt_amount(kw[k])
        try:
            out = out.format(**kw)
        except (KeyError, IndexError, ValueError):
            pass
    return out


MG = {
    # --- navigation et pages générales
    "Mes tontines": "Ny tontine-ko",
    "Activité": "Hetsika",
    "Gestion": "Fitantanana",
    "Quitter": "Hivoaka",
    "Akandray — la tontine sans espèces, par Orange Money. Tout est enregistré et vérifiable par les membres.":
        "Akandray — tontine tsy mila vola an-tanana, amin'ny Orange Money. Voasoratra avokoa ny zava-drehetra ary azon'ny mpikambana hamarinina.",
    "Connexion": "Fidirana",
    "Bienvenue sur Akandray": "Tongasoa eto amin'ny Akandray",
    "Bienvenue sur Akandray !": "Tongasoa eto amin'ny Akandray!",
    "La tontine entre amis, sans se réunir et sans espèces : chacun cotise par Orange Money, et chaque mois un membre tiré au sort reçoit la cagnotte.":
        "Tontine eo amin'ny namana, tsy mila mivory ary tsy mila vola an-tanana: samy mandoa ny anjarany amin'ny Orange Money ny tsirairay, ary isam-bolana dia mpikambana iray voatendrin'ny filokana no mahazo ny vola iombonana.",
    "E-mail ou numéro de téléphone": "Mailaka na laharan-telefaona",
    "Mot de passe": "Teny miafina",
    "Se connecter": "Hiditra",
    "Pas encore de compte ?": "Mbola tsy manana kaonty?",
    "Créer un compte": "Hamorona kaonty",
    "Mot de passe oublié ? Contactez Akandray : un administrateur vous aidera.":
        "Adino ny teny miafina? Antsoy ny Akandray: hanampy anao ny mpitantana.",
    "Votre nom": "Ny anaranao",
    "Adresse e-mail": "Adiresy mailaka",
    "Numéro Orange Money": "Laharana Orange Money",
    "C'est sur ce numéro que vous recevrez la cagnotte. Exemple : 032 12 345 67":
        "Amin'ity laharana ity no handraisanao ny vola iombonana. Ohatra: 032 12 345 67",
    "Langue": "Fiteny",
    "Au moins 8 caractères.": "Litera 8 farafahakeliny.",
    "Mot de passe (encore une fois)": "Teny miafina (indray mandeha indray)",
    "Créer mon compte": "Hamorona ny kaontiko",
    "Déjà inscrit ?": "Efa manana kaonty?",

    # --- tableau de bord
    "Bonjour {name}": "Manao ahoana {name}",
    "Invitations reçues": "Fanasana voaray",
    "{name} vous invite.": "Manasa anao i {name}.",
    "Cotisation minimale": "Anjara vola farafahakeliny",
    "par mois": "isam-bolana",
    "membres": "mpikambana",
    "mois": "volana",
    "Voir les détails": "Hijery ny antsipiriany",
    "{n} membres sur {size}": "Mpikambana {n} amin'ny {size}",
    "en attente des membres": "miandry ny mpikambana",
    "À payer avant le": "Aloa alohan'ny",
    "Vous êtes à jour pour ce mois. Merci !": "Vita ny anjaranao amin'ity volana ity. Misaotra!",
    "Prochaine date limite": "Daty farany manaraka",
    "Vous ne faites encore partie d'aucune tontine.": "Mbola tsy mpikambana amin'ny tontine ianao.",
    "Créer une tontine": "Hamorona tontine",
    "Pour rejoindre une tontine, demandez au trésorier de vous inviter avec votre numéro ou votre e-mail : l'invitation apparaîtra ici.":
        "Raha hiditra amin'ny tontine, angataho amin'ny mpitahiry vola mba hanasa anao amin'ny laharanao na ny mailakao: eto no hiseho ny fanasana.",
    "En formation": "Am-pananganana",
    "En cours": "Mandeha",
    "Terminée": "Vita",
    "Annulée": "Nofoanana",

    # --- création
    "Vous en serez le trésorier : vous invitez vos amis et vous acceptez leur entrée. Vous cotisez comme les autres et pouvez être tiré au sort. Vous ne touchez pas à l'argent : c'est Akandray qui reçoit les cotisations et verse la cagnotte.":
        "Ianao no ho mpitahiry vola (trésorier): manasa ny namanao ianao ary manaiky ny fidirany. Mandoa anjara tahaka ny hafa ianao ary mety ho voatendry. Tsy mikasika ny vola ianao: ny Akandray no mandray ny anjara vola sy mandefa ny vola iombonana.",
    "Nom de la tontine": "Anaran'ny tontine",
    "Cotisation minimale par mois (Ar)": "Anjara vola farafahakeliny isam-bolana (Ar)",
    "Chaque membre verse au moins ce montant chaque mois. Il peut verser plus.":
        "Samy mandoa io vola io farafahakeliny isam-bolana ny mpikambana tsirairay. Azo atao ny mandoa mihoatra.",
    "Première date limite de cotisation": "Daty farany voalohany handoavana",
    "Ensuite, une date limite le même jour chaque mois. La tontine doit être complète avant cette date, sinon elle est annulée.":
        "Avy eo, misy daty farany amin'io andro io ihany isam-bolana. Tsy maintsy feno ny tontine alohan'io daty io, raha tsy izany dia foanana.",
    "Nombre de membres (vous compris)": "Isan'ny mpikambana (tafiditra ianao)",
    "La tontine dure autant de mois qu'il y a de membres. Frais d'Akandray : 5 % de chaque cagnotte pour 5 membres, 6 % pour 6 membres… jusqu'à 10 % pour 10 membres.":
        "Maharitra volana mitovy amin'ny isan'ny mpikambana ny tontine. Saran'ny Akandray: 5 % amin'ny vola iombonana tsirairay raha olona 5, 6 % raha olona 6… hatramin'ny 10 % raha olona 10.",
    "Personnes à inviter": "Olona hasaina",
    "Un numéro de téléphone ou une adresse e-mail par ligne. Invitez au moins autant de personnes qu'il reste de places : vous ne pourrez plus inviter personne ensuite.":
        "Laharan-telefaona na adiresy mailaka iray isaky ny andalana. Asao olona mitovy isa amin'ny toerana sisa farafahakeliny: tsy afaka manasa olona intsony ianao aorian'izay.",
    "J'ai compris que le nom, la cotisation minimale, le nombre de membres et les invitations ne pourront plus être modifiés.":
        "Azoko fa tsy azo ovaina intsony ny anarana, ny anjara vola farafahakeliny, ny isan'ny mpikambana ary ny fanasana.",
    "Cochez cette case pour continuer.": "Mariho ity efajoro ity raha hanohy.",
    "Créer la tontine et envoyer les invitations": "Hamorona ny tontine ary handefa ny fanasana",

    # --- invitation
    "Trésorier": "Mpitahiry vola",
    "trésorier": "mpitahiry vola",
    "Membres": "Mpikambana",
    "Membre": "Mpikambana",
    "Durée": "Faharetana",
    "Première date limite": "Daty farany voalohany",
    "Frais d'Akandray": "Saran'ny Akandray",
    "Comment ça marche ?": "Ahoana no fiasany?",
    "Chaque mois, avant la date limite, vous envoyez au moins la cotisation minimale par Orange Money au numéro d'Akandray, puis vous saisissez la référence du SMS dans l'application.":
        "Isam-bolana, alohan'ny daty farany, alefanao amin'ny Orange Money any amin'ny laharan'ny Akandray ny anjara vola farafahakeliny, avy eo soratanao ao amin'ny rindranasa ny laharana (référence) ao amin'ny SMS.",
    "À chaque date limite, Akandray tire au sort un membre qui n'a pas encore reçu la cagnotte. Personne ne peut connaître ni choisir le bénéficiaire à l'avance.":
        "Isaky ny daty farany, misafidy amin'ny filokana mpikambana iray mbola tsy nahazo ny vola iombonana ny Akandray. Tsy misy afaka mahafantatra na misafidy mialoha ny handray.",
    "Le bénéficiaire reçoit tout ce qui a été cotisé ce mois-là, moins les frais, sur son Orange Money.":
        "Raisin'ny voatendry amin'ny Orange Money-ny ny vola rehetra naloa tamin'io volana io, afa-tsy ny sarany.",
    "Chaque membre reçoit la cagnotte une fois et une seule. Tous les membres voient toutes les cotisations et tous les versements.":
        "Indray mandeha monja no ahazoan'ny mpikambana tsirairay ny vola iombonana. Hitan'ny mpikambana rehetra ny anjara vola sy ny vola nalefa rehetra.",
    "J'accepte": "Manaiky aho",
    "Je refuse": "Mandà aho",
    "Vous avez accepté. Le trésorier doit maintenant valider votre entrée.":
        "Nanaiky ianao. Ny mpitahiry vola no tokony hanamafy ny fidiranao izao.",
    "Vous avez refusé cette invitation.": "Nolavinao ity fanasana ity.",
    "Cette tontine n'accepte plus de nouveaux membres.": "Tsy mandray mpikambana vaovao intsony ity tontine ity.",

    # --- page tontine
    "de chaque cagnotte": "amin'ny vola iombonana tsirairay",
    "Cette tontine a été annulée : elle n'était pas complète à la première date limite. Aucune cotisation n'a été demandée.":
        "Nofoanana ity tontine ity: tsy feno izy tamin'ny daty farany voalohany. Tsy nisy anjara vola nangatahina.",
    "la tontine démarre dès qu'elle est complète.": "manomboka ny tontine raha vao feno.",
    "Elle doit être complète avant le {date}, sinon elle sera annulée.":
        "Tsy maintsy feno izy alohan'ny {date}, raha tsy izany dia hofoanana.",
    "Invitations": "Fanasana",
    "Vous seul pouvez faire entrer un invité qui a accepté, tant qu'il reste des places.":
        "Ianao irery no afaka mampiditra olona nasaina izay nanaiky, raha mbola misy toerana.",
    "A accepté": "Nanaiky",
    "Faire entrer": "Ampidirina",
    "A refusé": "Nandà",
    "Pas encore répondu": "Mbola tsy namaly",
    "Ma cotisation": "Ny anjara volako",
    "Vous pouvez quand même verser plus : tout ce qui est versé ce mois-ci va dans la cagnotte du mois.":
        "Afaka mandoa mihoatra ihany ianao: miditra ao amin'ny vola iombonan'ity volana ity izay rehetra aloa amin'ity volana ity.",
    "Envoyez l'argent par Orange Money à Akandray :": "Alefaso amin'ny Orange Money any amin'ny Akandray ny vola:",
    "Orange vous envoie un SMS avec la référence de la transaction.": "Handefa SMS misy ny laharan'ny fandefasana (référence) aminao ny Orange.",
    "Saisissez ici le montant envoyé et cette référence :": "Soraty eto ny vola nalefanao sy io laharana io:",
    "Montant envoyé (Ar)": "Vola nalefa (Ar)",
    "Référence de la transaction": "Laharan'ny fandefasana (référence)",
    "Enregistrer mon paiement": "Hanoratra ny fandoavako",
    "Akandray vérifie que l'argent est bien arrivé (jusqu'à un jour). Vous recevrez un SMS de confirmation.":
        "Hamarinin'ny Akandray fa tonga tokoa ny vola (mety haharitra iray andro). Hahazo SMS fanamafisana ianao.",
    "Calendrier et cagnottes": "Tetiandro sy vola iombonana",
    "Tout est visible par tous les membres : vous pouvez vérifier que chaque cagnotte versée correspond aux cotisations, moins les frais.":
        "Hitan'ny mpikambana rehetra ny zava-drehetra: azonao hamarinina fa mifanaraka amin'ny anjara vola naloa, afa-tsy ny sarany, ny vola iombonana nalefa tsirairay.",
    "Mois {n}": "Volana {n}",
    "Versée": "Nalefa",
    "Tirée au sort": "Voatendry",
    "À venir": "Ho avy",
    "Bénéficiaire": "Mpandray",
    "tiré au sort parmi {n} membres": "voatendry tamin'ny filokana teo amin'ny mpikambana {n}",
    "Le bénéficiaire sera tiré au sort à la date limite, parmi ceux qui n'ont pas encore reçu la cagnotte.":
        "Hotendrena amin'ny filokana amin'ny daty farany ny mpandray, eo amin'ireo mbola tsy nahazo ny vola iombonana.",
    "Cotisations reversées": "Anjara vola natolotra",
    "Versé au bénéficiaire": "Nalefa tamin'ny mpandray",
    "Référence Orange Money": "Laharana Orange Money (référence)",
    "Réception": "Fandraisana",
    "confirmée": "voamarina",
    "pas encore confirmée": "mbola tsy voamarina",
    "Référence corrigée par Akandray": "Laharana nahitsin'ny Akandray",
    "ancienne": "taloha",
    "Attention : le total ne correspond pas. Contactez Akandray.": "Tandremo: tsy mifanaraka ny totaliny. Antsoy ny Akandray.",
    "J'ai bien reçu {amount}": "Voaraiko tsara ny {amount}",
    "Cotisations du mois": "Anjara vola tamin'ity volana ity",
    "reversée au mois {n}": "natolotra tamin'ny volana {n}",
    "reçue": "voaray",
    "en vérification": "hamarinina",
    "non trouvée": "tsy hita",
    "annulée": "nofoanana",
    "Nous n'avons pas trouvé ce paiement. Vérifiez la référence et contactez Akandray si besoin.":
        "Tsy hitanay io fandoavana io. Hamarino ny laharana ary antsoy ny Akandray raha ilaina.",
    "Total reçu ce mois": "Totalin'ny voaray tamin'ity volana ity",
    "Total versé aux membres": "Totalin'ny nalefa tamin'ny mpikambana",
    "Total des frais d'Akandray": "Totalin'ny saran'ny Akandray",
    "a reçu la cagnotte": "nahazo ny vola iombonana",
    "à régulariser": "mbola aloa",

    # --- journal anonymisé
    "Activité de toutes les tontines": "Hetsiky ny tontine rehetra",
    "Tout ce qui se passe sur Akandray est visible ici, pour que chacun puisse constater que l'argent circule comme prévu. Les noms des tontines et des membres sont remplacés par des pseudonymes qui changent à chaque connexion.":
        "Hita eto izay rehetra mitranga ao amin'ny Akandray, mba hahitan'ny tsirairay fa mandeha araka ny tokony ho izy ny vola. Soloina anarana hafa miova isaky ny fidirana ny anaran'ny tontine sy ny mpikambana.",
    "Nouvelle tontine « {tontine} » : {size} membres, {amount} minimum par mois.":
        "Tontine vaovao « {tontine} »: mpikambana {size}, {amount} farafahakeliny isam-bolana.",
    "{member} a cotisé {amount} dans « {tontine} ».": "Nandoa {amount} tao amin'ny « {tontine} » i {member}.",
    "Tirage du mois {n} de « {tontine} » : {member} reçoit la cagnotte.":
        "Filokana volana {n} an'ny « {tontine} »: i {member} no mahazo ny vola iombonana.",
    "Versement à {member} (« {tontine} », mois {n}) : cagnotte {gross}, frais {fee} ({pct} %), versé {amount}.":
        "Vola nalefa tamin'i {member} (« {tontine} », volana {n}): vola iombonana {gross}, sarany {fee} ({pct} %), nalefa {amount}.",
    "Rien sur cette période.": "Tsy nisy na inona na inona tamin'io fotoana io.",
    "Plus récent": "Vao haingana kokoa",
    "Plus ancien": "Taloha kokoa",

    # --- messages de confirmation
    "Tontine créée. Les invitations sont envoyées.": "Voaforona ny tontine. Lasa ny fanasana.",
    "Merci ! Le trésorier doit maintenant valider votre entrée.": "Misaotra! Ny mpitahiry vola no tokony hanamafy ny fidiranao izao.",
    "Invitation refusée.": "Nolavina ny fanasana.",
    "La tontine démarre : tous les membres sont là !": "Manomboka ny tontine: tonga daholo ny mpikambana!",
    "Membre accepté.": "Voaray ny mpikambana.",
    "Paiement enregistré. Akandray le vérifie (jusqu'à un jour).": "Voasoratra ny fandoavana. Hamarinin'ny Akandray (mety haharitra iray andro).",
    "Merci d'avoir confirmé la réception.": "Misaotra nanamafy ny fandraisana.",
    "Vérifiez le montant et la référence de transaction.": "Hamarino ny vola sy ny laharan'ny fandefasana.",

    # --- erreurs
    "Identifiant ou mot de passe incorrect.": "Diso ny mailaka/laharana na ny teny miafina.",
    "Trop de tentatives. Réessayez dans 15 minutes.": "Be loatra ny andrana. Andramo indray afaka 15 minitra.",
    "Cette adresse e-mail est déjà utilisée.": "Efa ampiasaina io adiresy mailaka io.",
    "Numéro invalide. Exemple : 032 12 345 67": "Laharana tsy mety. Ohatra: 032 12 345 67",
    "Il faut un numéro Orange (032 ou 037).": "Laharana Orange (032 na 037) no ilaina.",
    "Ce numéro est déjà utilisé.": "Efa ampiasaina io laharana io.",
    "Les deux mots de passe sont différents.": "Tsy mitovy ireo teny miafina roa.",
    "Mot de passe trop simple : au moins 8 caractères, pas uniquement des chiffres.":
        "Tsotra loatra ny teny miafina: litera 8 farafahakeliny, tsy isa ihany.",
    "La première date limite doit être au moins 7 jours après aujourd'hui.":
        "Tokony ho 7 andro farafahakeliny aorian'ny anio ny daty farany voalohany.",
    "La première date limite doit être dans les 4 prochains mois.":
        "Tokony ho ao anatin'ny 4 volana manaraka ny daty farany voalohany.",
    "Contacts non reconnus : ": "Fifandraisana tsy fantatra: ",
    "Le nombre de membres doit être compris entre 5 et 10.": "Tokony ho eo anelanelan'ny 5 sy 10 ny isan'ny mpikambana.",
    "La cotisation minimale doit être positive.": "Tokony ho mihoatra ny aotra ny anjara vola farafahakeliny.",
    "Invitez au moins autant de personnes qu'il reste de places.": "Asao olona mitovy isa amin'ny toerana sisa farafahakeliny.",
    "Trop d'invitations (30 au maximum).": "Be loatra ny fanasana (30 farafahabetsany).",
    "Invitation introuvable.": "Tsy hita ny fanasana.",
    "Vous avez déjà répondu à cette invitation.": "Efa namaly ity fanasana ity ianao.",
    "Seul le trésorier peut accepter un membre.": "Ny mpitahiry vola ihany no afaka mandray mpikambana.",
    "Cet invité n'a pas accepté l'invitation.": "Tsy nanaiky ny fanasana io olona io.",
    "Cette personne est déjà membre.": "Efa mpikambana io olona io.",
    "Il n'y a plus de place dans cette tontine.": "Tsy misy toerana intsony ato amin'ity tontine ity.",
    "Vous n'êtes pas membre de cette tontine.": "Tsy mpikambana amin'ity tontine ity ianao.",
    "Cette tontine n'accepte pas de cotisation en ce moment.": "Tsy mandray anjara vola ity tontine ity amin'izao fotoana izao.",
    "La dernière date limite est passée.": "Lasa ny daty farany farany.",
    "Référence de transaction invalide.": "Laharan'ny fandefasana tsy mety.",
    "Le montant doit être positif.": "Tokony ho mihoatra ny aotra ny vola.",
    "Cette référence de transaction a déjà été déclarée.": "Efa nambara io laharan'ny fandefasana io.",
    "Seul le bénéficiaire peut confirmer la réception.": "Ny mpandray ihany no afaka manamafy ny fandraisana.",
    "Réception déjà confirmée.": "Efa voamarina ny fandraisana.",
    "Envoyé depuis un autre numéro que celui du membre": "Nalefa avy amin'ny laharana hafa ankoatra ny an'ny mpikambana",
    "Transaction antérieure à la tontine": "Fandefasana talohan'ny tontine",
}
