# Bugs détectés par les tests intensifs

## Demande et durée

**Prompt, tel qu'il a été tapé :**

> Fais des tests intensifs pour détecter des bugs de correction des calculs/implementation de la spec

**Durée : environ 15 minutes**, entre la demande et la réponse avec la liste des bugs.

Cette durée est estimée à partir des horodatages des fichiers. L'heure exacte de la demande n'est pas enregistrée.

| Heure | Étape |
|---|---|
| ~22:19 | demande envoyée |
| ~22:27 | premier passage des tests (environ 2 minutes) |
| 22:32 | correction de mon propre test : référence de versement trop courte |
| 22:34 | fin du second passage |
| ~22:35 | réponse finale |

## Ce qui a été testé

Fichier de tests : `tontines/tests_spec.py`. Pour le lancer :

```bash
python manage.py test tontines.tests_spec
```

Il prend environ 2 minutes.

### 1. Simulation aléatoire de 150 tontines complètes

Chaque tontine est tirée au hasard :

- taille de 5 à 10 membres ;
- cotisations à montants irréguliers (33 333 Ar, 47 777 Ar…) ;
- dates limites forcées en fin de mois (29, 30, 31).

Chaque mois, chaque membre fait au hasard l'une de ces choses :

- payer juste ;
- payer seulement le minimum en oubliant son retard ;
- payer plus que le minimum ;
- payer moins que le minimum ;
- ne pas payer ;
- payer en deux fois.

Certains paiements sont déclarés à la dernière microseconde avant minuit.

Côté Akandray, la vérification est aussi tirée au hasard :

- confirmation du montant déclaré ;
- confirmation d'un montant reçu différent ;
- rejet ;
- vérification seulement après la date limite ;
- confirmation puis annulation, et parfois nouvelle confirmation.

Chaque résultat est comparé à un **oracle** : un calcul indépendant écrit directement à partir du cahier des charges, sans réutiliser le code de l'application.

**Résultat : aucune erreur sur les 150 tontines.** Les points vérifiés :

- **Calendrier :** une date limite par mois, le même jour, ou le dernier jour du mois quand ce jour n'existe pas.
- **Rattachement :** un paiement déclaré avant minuit compte pour le mois en cours.
- **Rappels :** un seul par membre et par mois, avec le bon montant. Relancer la tâche n'en envoie pas un second.
- **Tirage :** aucun tirage avant minuit, même une microseconde avant. Le tirage se fait parmi les membres qui n'ont pas encore reçu la cagnotte ; au dernier tour, il n'en reste qu'un.
- **SMS de tirage :** un seul, envoyé au bénéficiaire.
- **SMS de retard :** exactement les membres en retard, avec le bon montant (le manque plus la cotisation suivante, ou le manque seul au dernier mois).
- **Blocage :** le versement est bloqué tant qu'une cotisation attend sa vérification. Un seul versement est possible par tour.
- **Cagnotte :** elle comprend toutes les cotisations confirmées et pas encore reversées.
- **Frais :** ils valent la durée en mois en pourcentage, arrondis à l'ariary inférieur. Le versé est égal à la cagnotte moins les frais.
- **Situation des membres :** celle calculée par l'application est identique à l'oracle après chaque mois.
- **Fin de la tontine :** chaque membre a reçu la cagnotte une fois et une seule, et tout l'argent confirmé a été reversé.

### 2. Seize cas limites ciblés

Exemples :

- minuit à Madagascar par rapport à l'heure UTC du serveur ;
- le 31 janvier suivi du 28 février, et les années bissextiles ;
- la table des frais ;
- l'équité du tirage : 300 tirages, test du khi² ;
- une personne invitée à la fois par e-mail et par téléphone ;
- ce que voit le trésorier ;
- la régularisation d'un retard ;
- les montants affichés sur la page d'une tontine.

## Bugs trouvés

**7 tests échouent**, chacun correspond à un bug réel :

- les calculs principaux (cagnottes, frais, retards, tirages) sont justes ;
- 2 bugs touchent l'argent ;
- les autres touchent la transparence et l'anonymat.

### 🔴 1. Une cotisation peut rester bloquée chez Akandray

Test : `test_confirmation_after_final_payout_is_not_lost`

**Scénario :**

1. Un paiement du dernier mois est rejeté.
2. Les versements de la tontine se terminent.
3. Vola retrouve ensuite le paiement, et l'administrateur clique sur « Confirmer finalement ».

**Conséquence :** la cotisation est confirmée, mais aucun versement ne la reprendra jamais. Dans le test, 10 000 Ar sont restés chez Akandray :

```
AssertionError: 250000 != 240000 : 10 000 Ar confirmés mais jamais reversés à personne
```

C'est contraire à la règle « l'argent des membres ne doit jamais être perdu ».

**Piste :**

- refuser la confirmation si tous les versements de la tontine sont déjà faits ;
- ou prévoir un versement complémentaire au dernier bénéficiaire ;
- ou prévoir un remboursement au membre.

C'est au client de choisir.

### 🔴 2. Une tontine peut démarrer après sa première date limite

Test : `test_no_admission_after_first_deadline`

**Cause :** la tâche qui annule les tontines incomplètes ne passe que toutes les 10 minutes. Le trésorier peut faire entrer le dernier membre entre minuit et ce passage, et l'entrée est acceptée.

**Conséquence :**

1. La tontine démarre.
2. Le tirage du mois 1 a lieu immédiatement, avec une cagnotte vide.
3. Un membre « reçoit » 0 Ar et ne pourra plus jamais être tiré au sort.

**Piste :** dans `admit_member`, refuser l'entrée dès que la première date limite est passée, sans attendre la tâche planifiée.

### 🟠 3. Un invité peut répondre après la première date limite

Test : `test_no_invitation_answer_after_first_deadline`

C'est la même cause que le bug 2, dans `respond_invitation`.

### 🟠 4. Le journal public affiche deux fois une même cotisation

Test : `test_feed_matches_ledger_after_correction`

**Scénario :** une cotisation est confirmée, puis la confirmation est annulée, puis la cotisation est confirmée à nouveau.

**Conséquence :** le journal la montre deux fois.

```
AssertionError: 2 != 1 : la même cotisation apparaît plusieurs fois dans le journal
```

### 🟠 5. Une cotisation annulée reste affichée comme reçue dans le journal

Test : `test_reversed_payment_not_counted_in_feed`

Le journal ne montre aucune annulation. Quelqu'un qui additionne les cotisations du journal obtient donc plus que ce qui a été reversé.

**Piste pour les bugs 4 et 5 :** afficher la dernière vérification de chaque paiement, et non chaque confirmation, ou ajouter un événement « annulation ».

### 🟡 6. Deux membres d'une même tontine peuvent avoir le même pseudonyme

Test : `test_member_pseudonyms_distinct_within_tontine`

Il n'y a que 128 pseudonymes de membre possibles (16 animaux × 8 couleurs). Dans une tontine de 10 membres :

```
AssertionError: 70 != 0 : 70/200 connexions avec deux membres homonymes
```

**Conséquence :** dans 35 % des connexions, le journal laisse croire qu'une même personne a cotisé deux fois, ou a reçu deux cagnottes.

**Piste :** attribuer des pseudonymes distincts à l'intérieur de chaque tontine (classer les membres par HMAC, puis leur donner des pseudonymes différents) et agrandir les listes de mots.

### 🟡 7. Deux tontines différentes peuvent avoir le même pseudonyme

Test : `test_tontine_pseudonyms_distinct`

Il y a 2 160 combinaisons possibles. Avec 100 tontines, une collision est déjà arrivée dans le test.

```
AssertionError: 100 != 99 : deux tontines différentes avec le même pseudonyme
```

**Piste :** même correction que le bug 6, avec plus de combinaisons.

## Écarts possibles avec le cahier des charges

Ce ne sont pas des bugs de code mais des choix d'interprétation. C'est au client de trancher.

1. **Paiement déclaré après minuit.**
   - **Cas :** un membre envoie l'argent à 23h50 mais saisit la référence à 0h10.
   - **Comportement actuel :** il est compté en retard. Sans l'API Vola, seule l'heure de déclaration est connue.
   - **Avec Vola :** on pourrait utiliser l'heure réelle de la transaction.
2. **Retard au dernier mois.**
   - **Cas :** un membre est encore en retard après la dernière date limite.
   - **Comportement actuel :** il reçoit un SMS, mais ne peut plus payer dans l'application. La question est déjà ouverte dans le README.
3. **Paiement rejeté après le tirage.**
   - **Cas :** un paiement est en attente au moment du tirage, puis rejeté.
   - **Comportement actuel :** le membre ne reçoit pas de SMS de retard ce mois-là. Le retard est bien compté au tirage suivant.

## État

- Les 7 tests en échec restent dans `tontines/tests_spec.py`. Ils passeront une fois les bugs corrigés.
- Les 16 tests d'origine (`tontines/tests.py`) passent toujours.
