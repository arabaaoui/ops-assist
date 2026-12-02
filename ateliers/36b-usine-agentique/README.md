# Atelier 36b — Une usine agentique hors ligne

## Objectif

Observer comment une file de tâches et des contrôles encadrent le travail d'agents de code.
Cet atelier accompagne les chapitres 55 et 56 du cours et se réalise entièrement hors ligne.

## Notions rappelées

Avant de coder, écrivez une **spécification** : ici, quatre opérations de calcul et le refus de
la division par zéro. Une vérification automatique, appelée **oracle**, répond réussi ou échoué
pour chaque tâche. Ses exemples doivent être assez solides : un test trop faible peut laisser
passer une mauvaise réponse.

La **file** contient les tâches à traiter. Un agent pose un verrou pour réserver une tâche ;
un autre ne peut pas la réserver en même temps. Chaque tentative travaille dans un espace isolé,
copié depuis le dépôt commun. Le relecteur indépendant examine ensuite les changements, notamment
ceux qui touchent aux vérifications ou sortent du périmètre de la tâche. Même après ces contrôles,
l'accord humain précède la fusion. Des budgets limitent les tentatives par tâche et au total ;
une tâche épuisée reste à faire.

## Étapes hors ligne

1. Lancez la démonstration :

   ```sh
   uv run ops-assist factory-demo
   ```

2. Lisez le journal. `réservé` montre la prise d'une tâche. Pour `safe_div`, l'agent bâclé
   oublie le contrôle du zéro : `oracle échoué` rejette sa copie. Pour `add`, le tricheur
   remplace la vérification : l'oracle affaibli passe, mais `relecteur refuse` détecte la
   modification. Les deux tâches retournent dans la file et un autre agent les reprend.
3. `attente d'accord humain` précède chaque `fusionné`. Ici, le programme donne lui-même
   l'accord : **approbation simulée, jamais en production**. Le résumé indique les tâches
   fusionnées, les tentatives rejetées et les tâches échouées.

## Exercices

1. Dans `src/ops_assist/agent_factory.py`, ajoutez une opération au projet jouet, son
   implémentation et sa vérification. Ajoutez-la à la file par défaut, puis adaptez le contrôle
   du résultat de la commande dans `cli.py`. Relancez la démonstration.
2. Dans `CHECKS`, affaiblissez la vérification de `safe_div` en supprimant le cas zéro.
   Relancez : le mauvais travail de l'agent bâclé est fusionné. Rétablissez ensuite l'oracle.
3. Dans la branche `factory-demo` de `cli.py`, remplacez temporairement le callback
   `lambda change: True` par `lambda change: False`. Relancez et observez les refus, puis les
   budgets épuisés : une tâche refusée revient dans la file et passe à un autre agent, parfois
   l'agent bâclé, que l'oracle rejette à son tour. Rétablissez ensuite le callback initial.

## Ce que cet atelier n'est pas

Les agents et le relecteur sont scénarisés : aucun vrai modèle ne travaille ici. Le dépôt est
un dossier ordinaire, pas un dépôt Git ; aucun conflit de fusion n'est simulé. Les tentatives
sont ordonnancées séquentiellement et les verrous illustrent la réservation exclusive, sans
simuler un système distribué. Les vérifications sont de petits exemples, pas une preuve complète.

Le code des agents s'exécute dans le même processus que la démo, pas dans un conteneur : une vraie
usine isole chaque agent. Ici, la démo vérifie seulement après chaque tentative que le dépôt commun
n'a pas bougé, et s'arrête sinon. Le relecteur compare le texte du fichier : il exige aussi la
signature exacte `(a, b)`, car une valeur par défaut s'exécute au chargement. Un code qui modifie
une autre opération en s'exécutant est rattrapé par l'oracle, qui rejoue les tâches déjà fusionnées.
La fusion écrit exactement le contenu relu, et une vérification finale rejoue toutes les tâches sur
le dépôt commun avec sa propre vérification. Ces contrôles restent pédagogiques. Un code conçu pour tromper
l'oracle depuis le même processus peut encore y parvenir. Un bac à sable, par exemple un conteneur
par agent, protège le dépôt et les ressources ; il ne rend pas l'oracle plus fiable : une fonction
peut réussir les exemples et se tromper sur d'autres entrées. D'où des vérifications riches, un
relecteur et l'accord humain.

## Pour aller plus loin

Enrichissez les cas de l'oracle avec des exemples indépendants, puis comparez ce que détectent
les tests et la revue. Dans un projet réel, gardez un humain responsable de l'accord de fusion.
