# Test de charge d'Akandray

## Demande et durée

**Prompt, tel qu'il a été tapé :**

> fait un test de charge pour estimer le traffic

**Durée : environ 14 minutes**, entre la demande et la réponse avec les résultats. Cette durée est estimée à partir des horodatages des fichiers et des journaux Docker :

| Heure | Étape |
|---|---|
| ~21:53 | demande envoyée |
| 21:54 | démarrage de PostgreSQL dans Docker |
| 21:57 | script de données de test écrit |
| 22:01 | premier passage de Locust |
| 22:05 | dernier passage de Locust |
| ~22:07 | réponse finale |

Ces 14 minutes comprennent :

- un incident : le disque Docker était plein, j'ai placé les données de PostgreSQL en mémoire ;
- la découverte et la correction d'un bug de migration ;
- la correction du script de test lui-même.

**Contexte :** ce test répondait à une question précédente, « Quel traffic supporté pour 14$ ? ». J'avais d'abord donné une estimation théorique, sans mesure. Le test l'a remplacée par des chiffres mesurés.

## Résumé

La configuration Render à 14 $ par mois tient **environ 10 à 12 pages par seconde** avec des temps de réponse corrects. Cela suffit probablement pour **quelques milliers à 10 000 membres actifs**. La page « Activité » posera problème avant ce plafond.

## Bug découvert et corrigé

**La mise en ligne sur Render aurait échoué.** La migration `0002_ledger_triggers`, qui protège l'historique dans PostgreSQL, plantait.

- **Cause :** le caractère `%` dans le code SQL (`RAISE EXCEPTION '... %'`) était pris pour un paramètre par le pilote PostgreSQL.
- **Correction :** `schema_editor.execute(FUNC, params=None)`.
- **Pourquoi on ne l'avait pas vu :** les tests habituels tournent sur SQLite, qui ignore cette migration.

J'ai ensuite vérifié que la protection fonctionne : PostgreSQL refuse toute modification ou suppression dans le registre.

```
UPDATE tontines_payment ... → ERROR: Akandray : le registre tontines_payment est définitif (UPDATE interdit)
DELETE FROM tontines_payout ... → ERROR: Akandray : le registre tontines_payout est définitif (DELETE interdit)
```

## Conditions du test

**Machine :** Apple M1 Pro, avec Docker.

**Conteneurs, limités comme les plans Render :**

- application : 0,5 CPU, 512 Mo de mémoire, gunicorn avec 3 processus, `DEBUG=0` (comme le plan Starter) ;
- PostgreSQL 16 : 0,1 CPU, 256 Mo de mémoire (comme le plan basic-256mb). Ses données étaient en mémoire, car le disque Docker était plein.

**Données :**

| Élément | Quantité |
|---|---|
| Utilisateurs | 3 000 |
| Tontines (5 à 10 membres, démarrées sur 4 mois) | 500 |
| Cotisations confirmées | 9 000 |
| Tirages | 1 226 |
| Versements | 1 226 |

**Outil :** Locust 2.32. Chaque utilisateur simulé est un membre connecté qui enchaîne les pages sans aucune pause, pour mesurer le débit maximal.

| Action | Part du trafic |
|---|---|
| Page de sa tontine | 40 % |
| Tableau de bord | 35 % |
| Activité (journal anonymisé) | 10 % |
| Page de connexion | 10 % |
| Déclaration d'un paiement (écriture en base) | 5 % |

## Résultats

| Visiteurs simultanés sans pause | Débit | Temps médian | 95 % des requêtes sous | Échecs |
|---|---|---|---|---|
| 3 | 12,5 req/s | 0,2 s | 0,6 s | 0 |
| 6 | 12,3 req/s | 0,46 s | 0,95 s | 0 |
| 15 | 11,1 req/s | 1,3 s | 2,1 s | 0 |

Détail par page avec 6 visiteurs simultanés :

| Page | Temps médian | 95 % des requêtes sous |
|---|---|---|
| Activité | 780 ms | 1 400 ms |
| Page d'une tontine | 590 ms | 960 ms |
| Tableau de bord | 310 ms | 600 ms |
| Page de connexion | 210 ms | 510 ms |
| Déclarer un paiement | 240 ms | 480 ms |

Le plafond est d'environ **12 requêtes par seconde**, soit environ 43 000 pages par heure. Au-delà, rien ne casse, mais les pages deviennent plus lentes. Avec 15 visiteurs simultanés, l'application et la base atteignent leur limite CPU en même temps : l'application est à 50 % sur 50 % autorisés, la base à 9 % sur 10 %.

## Mesures par page (une requête, sans charge)

| Page | Requêtes SQL | Temps | Taille HTML |
|---|---|---|---|
| Tableau de bord | 12 | 133 ms | 2 Ko |
| Page d'une tontine | **66** | 90 ms | 10 Ko |
| Activité | 6 | 165 ms | **424 Ko** (21 Ko compressés) |

La tâche planifiée (`akandray_tick`) prend **2,7 s** pour 500 tontines. Lors du test, elle a envoyé 348 rappels.

## Ce que ça représente en utilisateurs

C'est une estimation, pas une mesure. Les dates limites sont réparties sur le mois, puisque chaque tontine choisit la sienne. Supposons qu'à l'heure la plus chargée, 20 % des membres viennent et regardent 5 pages chacun. 12 requêtes par seconde correspondent alors à environ 30 000 membres.

Je divise ce chiffre par trois par prudence, pour trois raisons :

- un Mac M1 est plus rapide qu'un CPU partagé chez Render ;
- le trafic réel arrive par pics ;
- les limites CPU de Docker ne reproduisent qu'approximativement celles de Render.

**Ordre de grandeur retenu : jusqu'à environ 10 000 membres actifs.**

## Ce qui coince en premier

1. **La page « Activité ».**
   - **Problème :** elle affiche tous les événements des 14 derniers jours : 424 Ko de HTML, environ 0,5 s de calcul. Elle grossit avec le nombre de tontines. Avec 10 fois plus d'activité, elle serait trop lourde pour un téléphone sur une connexion lente.
   - **Solution :** la paginer par nombre d'événements, par exemple 50 par page.
2. **La page d'une tontine.**
   - **Problème :** elle fait 66 requêtes à la base, parce que la situation de chaque membre est recalculée séparément (problème de requêtes N+1).
   - **Solution :** descendre à environ 10 requêtes, ce qui doublerait à peu près le débit et soulagerait la base, limitée à 0,1 CPU.
3. **La tâche planifiée.** 2,7 s pour 500 tontines, ce qui ne pose aucun problème avant plusieurs milliers de tontines.

Ces deux optimisations devraient environ doubler la capacité sans changer de plan Render. Si elles ne suffisent pas, l'étape suivante est de passer la base au plan supérieur.

## Le vrai coût sera ailleurs

Les SMS d'Orange sont facturés à part. Comptez au moins 3 SMS par membre et par mois : rappel, confirmation, et parfois retard ou tirage. Pour 1 000 membres actifs, cela fait au moins 3 000 SMS par mois, ce qui coûtera sans doute plus cher que l'hébergement.

## Refaire le test

Les scripts utilisés ont servi une seule fois et ne sont pas dans le dépôt :

- un remplissage de la base avec `bulk_create` ;
- un fichier `locustfile.py` avec les proportions ci-dessus.

Pour reproduire le test :

1. Lancer PostgreSQL et l'image `Dockerfile` avec les limites suivantes :
   ```bash
   docker run --cpus=0.5 --memory=512m ...   # application
   docker run --cpus=0.1 --memory=256m ...   # PostgreSQL
   ```
2. Remplir la base.
3. Lancer Locust sans interface, à plusieurs niveaux de visiteurs simultanés :
   ```bash
   locust -f locustfile.py --headless -u 6 -r 6 -t 40s --host http://localhost:8090
   ```
