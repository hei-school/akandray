# Akandray

Une tontine entre amis, sans réunion et sans espèces, payée par Orange Money.
Cette application suit le fichier « Akandray - Cahier des charges.pdf ».
Le diagramme d'architecture de la solution est dans « Akandray - Architecture.pdf ».

## Comment ce projet a été réalisé

Ce projet a été entièrement développé par Claude Code (modèle Claude Opus 5.5) à partir du cahier des charges. Le dossier ne contenait au départ que le PDF.

**Demande initiale, telle qu'elle a été tapée :**

> Fais le développement logiciel du cahier de charges dans le dossier. Et montre moi le moyen de le mettre sur internet.

**Durée : environ 17 minutes**, entre la demande et la livraison. Cette durée est estimée à partir des horodatages des fichiers, sur la même soirée :

| Heure | Étape |
|---|---|
| ~19:38 | demande envoyée, lecture du PDF |
| 19:39 | création de l'environnement Python |
| 19:53 | derniers fichiers écrits |
| ~19:55 | réponse finale |

Ces 17 minutes couvrent :

- la lecture du cahier des charges ;
- le choix de l'architecture ;
- l'écriture du code, des 16 tests automatiques et des traductions malgaches ;
- la vérification visuelle dans le navigateur ;
- les fichiers de déploiement et les explications pour la mise en ligne.

Les demandes suivantes sont venues après : regrouper les instructions dans ce README, faire le commit, estimer le trafic supporté. Ce sont de petites retouches.

Les traductions malgaches doivent encore être relues, et les intégrations Vola et SMS doivent être branchées : voir plus bas.

**Technique :** Django 5 et PostgreSQL. Les pages sont fabriquées par le serveur : il n'y a pas de framework JavaScript à télécharger. Chaque page pèse 2 à 8 Ko compressés, ce qui convient à un téléphone avec une connexion lente. L'interface est en malgache (par défaut) et en français.

## Lancer en local

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export DEBUG=1
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo        # données de démonstration
.venv/bin/python manage.py runserver
```

Ouvrir http://localhost:8000 :

- `rakoto@demo.mg` / `demo-akandray` : membre et trésorier d'une tontine en cours
- `admin@akandray.mg` / `demo-akandray` : administrateur Akandray (lien « Gestion »)

Les SMS et les e-mails s'affichent dans le terminal. Pour lancer les tests : `.venv/bin/python manage.py test tontines`.

## Ce que fait l'application

| Fonction du cahier des charges | Où la trouver |
|---|---|
| Inscription avec nom, e-mail, numéro Orange (032 ou 037) et mot de passe ; connexion par e-mail ou par numéro | `/inscription/`, `/connexion/` |
| Création d'une tontine : nom, cotisation minimale, première date limite, 5 à 10 membres. Ces réglages ne peuvent plus être modifiés ensuite | `/tontine/nouvelle/` |
| Invitations par téléphone ou par e-mail, envoyées toutes à la création. L'invité accepte ou refuse, puis le trésorier seul le fait entrer tant qu'il reste des places. La tontine démarre quand elle est complète | page de la tontine |
| Déclaration d'une cotisation avec la référence du SMS d'Orange, puis vérification par Vola ou par un administrateur. Le membre voit l'état de chacun de ses paiements | page de la tontine, `/gestion/` |
| Tirage au sort à la date limite, jamais avant, parmi les membres qui n'ont pas encore reçu la cagnotte | `akandray_tick` |
| Frais égaux à la durée en mois (5 % à 10 %). Versement enregistré avec sa référence Orange Money. Le bénéficiaire confirme la réception | `/gestion/`, page de la tontine |
| Retards : le versement a lieu quand même, avec ce qui a été collecté. Le retard est reporté sur le mois suivant | `services.member_standing` |
| Transparence : chaque membre voit toutes les cotisations, chaque tirage et chaque versement, avec le détail des montants | page de la tontine |
| Journal de toutes les tontines, anonymisé. Les pseudonymes changent à chaque connexion. Il faut être connecté pour le voir | `/activite/` |
| SMS : rappel 2 jours avant la date limite, paiement confirmé, retard, tirage au sort. Le ton est bienveillant | `tontines/sms.py` |
| Historique définitif : correction par une nouvelle opération, jamais par modification | modèles et déclencheurs PostgreSQL |
| Administration des comptes | `/admin/` |

### Garanties sur l'argent

- **Pas de double comptage.**
  - Une référence Orange Money ne peut être déclarée qu'une fois : la base l'impose avec une contrainte d'unicité.
  - Chaque cotisation confirmée est rattachée à un seul versement (contrainte `PayoutItem.payment` unique).
  - Il y a un seul tirage et un seul versement par tour, et chaque membre ne peut gagner qu'une fois. La base l'impose aussi.
- **Rien n'est perdu.**
  - La cagnotte d'un tour comprend toutes les cotisations confirmées et pas encore reversées.
  - Un versement est refusé tant qu'une cotisation de ce tour attend encore sa vérification.
- **Le montant retenu est celui que Vola a vraiment reçu**, pas celui que le membre a déclaré. Si l'argent vient d'un autre numéro que celui du membre, le paiement est rejeté. Cela empêche quelqu'un de déclarer la référence d'une autre personne.
- **Les opérations sensibles sont sérialisées.** Elles se font dans une transaction qui verrouille la ligne de la tontine.
- **Le registre ne peut être ni modifié ni effacé**, sur ces tables : adhésions, cotisations, vérifications, tirages, versements, confirmations et corrections. Deux protections s'appliquent :
  - dans le code, les modèles refusent toute modification et toute suppression ;
  - en production, des déclencheurs PostgreSQL bloquent UPDATE et DELETE (migration `0002`).
- **Le tirage utilise `secrets.SystemRandom`**, le générateur aléatoire cryptographique du système. Il a lieu uniquement après la date limite, et la liste des membres éligibles est enregistrée avec le résultat.

### Confidentialité

- Une personne qui n'est ni membre ni invitée reçoit une erreur 404 sur une tontine. Les adresses des tontines sont des UUID aléatoires.
- Le journal public montre la date des événements, sans l'heure. L'ordre des événements d'une même journée est mélangé. Les pseudonymes des membres dépendent aussi de la tontine, ce qui empêche de suivre une personne d'une tontine à l'autre.
- Dans la liste des invitations, les contacts sont masqués (par exemple `032 •• ••• 67`).

## Choix faits là où le cahier des charges ne tranche pas

Ces points sont à valider avec le client :

1. **Tour d'un paiement.** Un paiement compte pour le tour en cours au moment où le membre le déclare. La date limite se termine à minuit, heure de Madagascar.
2. **Paiement en plus.** Verser plus que le minimum enrichit la cagnotte du mois. Ce n'est pas une avance sur le mois suivant. En revanche, un manque est reporté sur le mois suivant.
3. **Tontine incomplète.** Une tontine qui n'est pas complète à sa première date limite est annulée. Aucun argent n'a été demandé à ce stade. La première date limite doit être entre 7 jours et 4 mois après la création.
4. **Nombre d'invitations.** Il faut au moins autant d'invitations que de places restantes, et 30 au maximum.
5. **Arrondi des frais.** Les frais sont arrondis à l'ariary inférieur, à l'avantage du membre.
6. **Rappel à deux jours.** Le rappel est envoyé à tous les membres. Ceux qui sont à jour reçoivent un message de remerciement plutôt qu'une demande.
7. **Retard au dernier tour.** Un membre encore en retard après la dernière date limite reçoit un SMS, mais rien n'est prévu pour reverser cet argent. C'est une question ouverte à poser au client.
8. **Correction d'un versement.** Un versement mal saisi se corrige en enregistrant la bonne référence. L'ancienne référence reste visible.

## Intégrations à brancher

- **Vola.** Je n'ai trouvé aucune documentation publique de son API. Le mode `VOLA_BACKEND=manual` fonctionne dès maintenant : un administrateur vérifie chaque paiement dans `/gestion/`. Le mode `http` (`tontines/vola.py`) suppose un format d'API à ajuster avec HEI.
- **SMS.** Passer `SMS_BACKEND=orange` et renseigner les identifiants de l'API « SMS Madagascar » d'Orange Developer (developer.orange.com).
- **E-mails d'invitation.** Renseigner les variables `EMAIL_*`, par exemple avec Brevo ou Mailjet.
- **Traductions malgaches** (`tontines/i18n.py`). Elles sont à faire relire par un locuteur natif avant le lancement.

## Mise en ligne (Render)

Le fichier `render.yaml` crée en une fois :

- le site web ;
- la base PostgreSQL ;
- une tâche planifiée toutes les 10 minutes (tirages, rappels, Vola).

### 1. Mettre le code sur GitHub

Créez un dépôt **privé** sur github.com (par exemple `akandray`), puis :

```bash
cd ~/Desktop/akandray
git remote add origin https://github.com/VOTRE-COMPTE/akandray.git
git push -u origin main
```

### 2. Créer le service sur Render

1. Sur **render.com**, connectez-vous avec votre compte GitHub.
2. Cliquez sur **New → Blueprint** et choisissez le dépôt `akandray`.
3. Render demande deux valeurs :
   - `AKANDRAY_OM_NUMBER` : le numéro Orange Money d'Akandray, sur lequel les membres envoient leurs cotisations ;
   - `SITE_URL` : vous pouvez la laisser vide, l'adresse Render est alors utilisée.
4. Cliquez sur **Apply**. Après quelques minutes, le site est en ligne à une adresse comme `https://akandray.onrender.com`.

### 3. Créer le premier administrateur

Dans le service `akandray`, ouvrez l'onglet **Shell** et lancez :

```bash
python manage.py createsuperuser
```

Ce compte a accès à `/gestion/`, où l'on vérifie les paiements et enregistre les versements, et à `/admin/`, où l'on gère les comptes.

### 4. Nom de domaine (facultatif)

Pour utiliser un vrai nom de domaine, par exemple `akandray.mg` :

1. Sur Render, allez dans **Settings → Custom Domains** et ajoutez le domaine.
2. Chez votre fournisseur de domaine, créez l'enregistrement DNS que Render indique.
3. Mettez à jour `SITE_URL` avec la nouvelle adresse.

### 5. Activer les vraies intégrations

Dans **Environment → Environment Groups → akandray-settings** :

| Intégration | Variables à renseigner |
|---|---|
| SMS | `SMS_BACKEND=orange`, `ORANGE_SMS_CLIENT_ID`, `ORANGE_SMS_CLIENT_SECRET`, `ORANGE_SMS_SENDER` (par exemple `tel:+26132XXXXXXX`) |
| Vola | `VOLA_BACKEND=http`, `VOLA_API_URL`, `VOLA_API_KEY`, après avoir ajusté `tontines/vola.py` à la vraie API |
| E-mails | `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`, `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` |

### Coût

Environ 14 $ par mois :

- site web (plan Starter) : 7 $ ;
- base de données (basic-256mb) : 6 $ ;
- tâche planifiée : à partir de 1 $.

Le plan gratuit ne convient pas. Le site s'endort après 15 minutes sans visite et met près d'une minute à se réveiller. La base gratuite expire au bout de 30 jours. Les serveurs sont à Francfort, la région Render la plus proche de Madagascar.

### Autres hébergeurs

Le `Dockerfile` permet un déploiement sur un VPS, Fly.io ou Railway. Il faut alors :

1. Définir les variables d'environnement de `.env.example`, avec `DEBUG=0`, un `SECRET_KEY` long et aléatoire, `DATABASE_URL` et `ALLOWED_HOSTS`.
2. Planifier `python manage.py akandray_tick` toutes les 10 minutes avec un cron. Sinon, appeler `POST /cron/tick/` avec l'en-tête `X-Cron-Token: <CRON_TOKEN>` depuis un service externe comme cron-job.org.
