# Atelier 34b — Construire ses évaluations, pas à pas

## Objectif

Construire une petite évaluation à partir d'erreurs, puis examiner sa fiabilité.
Cet atelier complète l'atelier 33 et se réalise entièrement hors ligne.

## Notions rappelées

Une **task** est une tâche à résoudre ; un **trial** est une tentative pour cette tâche.
Le **transcript** conserve la trace de la tentative, tandis que l'**outcome** est son résultat.
Un **grader** (correcteur) évalue ce résultat : privilégiez d'abord les règles de code vérifiables,
puis, lorsque nécessaire, un juge par modèle et une revue humaine. Notez le résultat recherché
plutôt qu'une séquence rigide d'appels d'outils : plusieurs chemins peuvent réussir.

L'analyse d'erreurs commence par la lecture des traces. Le codage ouvert décrit librement
ce qui s'est passé ; le codage axial regroupe ensuite ces observations en catégories de pannes
et les compte. En pratique, commencez par 20 à 50 tâches issues d'échecs réels, puis enrichissez
le jeu. Ici, dix traces fictives sont dérivées de rapports existants ; les notes et catégories
illustrent la méthode, elles ne sont pas issues de vraies enquêtes.

Une évaluation de **capacité** explore ce que l'agent ne sait pas encore bien faire ; une
évaluation de **régression** vérifie qu'une correction ne se perd pas. Un 0 % répété invite à
vérifier la tâche et son correcteur avant de conclure que l'agent est incapable. Un 100 % sur
un petit jeu peut masquer des erreurs absentes du jeu ou une contamination des exemples.

Pour calibrer un juge, comparez ses verdicts binaires aux annotations humaines. Ici, positif
signifie « réussi » : le TPR est la part des réussites humaines reconnues, le TNR la part des
échecs humains reconnus. Avec beaucoup plus de réussites que d'échecs, l'accord brut peut être
élevé même si le juge laisse passer des échecs. Utilisez les désaccords pour améliorer le juge,
puis mesurez de nouveau. Ce cycle illustre le développement piloté par les évals.

Pour chaque tâche, **pass@k** compte une réussite si au moins un des k essais réussit ;
**pass^k** exige que tous réussissent. Les taux affichés sont empiriques sur les groupes de k
essais réalisés. Si chaque essai réussit indépendamment avec une probabilité de 0,75, l'estimation
analytique de pass^3 vaut 0,75³ = 0,421875 ; l'indépendance est une hypothèse, pas une garantie.

Un jeu tenu à l'écart ne sert pas à ajuster le correcteur ou l'agent : il sert ensuite à évaluer
la généralisation. Séparez les cas par identité, et évitez aussi les cas quasi identiques entre
les deux jeux. Un jeu public ou déjà consulté ne constitue pas un véritable jeu secret.

## Étapes hors ligne

1. Lancez les cinq étapes :

   ```sh
   uv run ops-assist eval workshop
   ```

   Résultat attendu : trois catégories (4, 3 et 3 notes), un échec détecté, un accord de 95 %
   mais un TNR de 50 %, les taux des essais puis une séparation de 8 et 2 identifiants.
   Le cas de régression réutilise l'incident et son corrigé existants. Pour publier un nouvel
   incident, il faudrait aussi ses enregistrements, son corrigé et une version du manifeste.

## Exercices

1. Dans `src/ops_assist/data/eval/workshop-notes.json`, ajoutez une note avec un nouvel
   identifiant et un code. Ajoutez sa catégorie au dictionnaire `CATEGORIES` dans
   `src/ops_assist/eval_workshop.py`, puis relancez la commande et examinez le compte.
2. Dans `scripted_judge`, rendez le juge plus sévère, par exemple en renvoyant toujours
   `False`. Relancez et comparez TPR et TNR : quels succès et échecs sont désormais manqués ?
3. Dans les groupes passés à `reliability` dans `src/ops_assist/cli.py`, remplacez les trois
   essais de chaque incident par huit résultats booléens. Comparez les pass^k empiriques ;
   calculez aussi 0,75³ et 0,75⁸ sous l'hypothèse d'essais indépendants.

## Ce que cet atelier n'est pas

Le juge est simulé et déterministe ; les annotations humaines sont fictives. Les effectifs sont
petits et ne donnent aucune garantie statistique. Les contrôles lexicaux de `score_report`
ne comprennent pas le sens et peuvent manquer des erreurs. La séparation de dix traces
synthétiques, dérivées de deux rapports, ne fournit pas un véritable jeu indépendant.

## Pour aller plus loin

Lisez les transcriptions de vrais échecs, faites annoter un échantillon indépendant et révisez
les catégories et les correcteurs à partir des désaccords. Conservez un jeu tenu à l'écart pour
mesurer les changements après développement.
