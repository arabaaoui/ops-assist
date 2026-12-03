# Atelier 33 — Évaluer des rapports d'incident et appliquer un seuil de publication

> **Cours** : chapitre 50, « Les évaluations ».
> **Durée** : 30 minutes, plus 15 minutes pour la partie facultative.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais (sauf pour l'évaluation en ligne facultative).

## Ce que vous allez faire

Au chapitre 50, on a vu qu'on ne pilote pas un agent à l'intuition : il faut mesurer ses rapports avec des critères reproductibles et fixer une règle claire avant de publier une nouvelle version. Dans cet atelier, vous allez noter hors ligne deux rapports d'incident enregistrés (l'un valide, l'autre erroné), modifier le rapport valide pour observer le basculement du score, calculer les taux de réussite par incident et globaux, puis inspecter la porte de publication (*gate*) et son seuil de 80 %.

Voici les notions que vous allez manipuler :

- **Évaluation hors ligne (`eval check-reports`) vs évaluation en ligne (`eval run`)** : l'évaluation hors ligne note des rapports JSON déjà enregistrés sur le disque, sans appeler aucun modèle ; l'évaluation en ligne relance l'enquête complète sur chaque incident avec votre fournisseur de modèle configuré.
- **Contrôles déterministes vs LLM juge (*LLM-as-a-judge*)** : dans les deux modes, les mêmes contrôles déterministes vérifient la validité du format, le statut, la cause, les sources requises et l'absence de conclusions interdites. Attention : ces contrôles sont **lexicaux** (ils vérifient la présence de champs et de termes attendus sans comprendre réellement le sens ; il faut toujours inspecter les erreurs et les faux positifs). Un modèle utilisé comme juge ajouterait du coût, de la variance et des biais sans garantir une vérité de référence : il n'est pas utilisé ici, ce qui rend la notation gratuite et reproductible.
- **Taux de réussite (*pass rate*)** : le nombre de rapports réussis divisé par le nombre total de rapports évalués. Si une enquête plante avec une erreur d'exécution, elle compte comme un échec et reste au dénominateur. Le **taux par incident** permet de repérer un cas fragile que la moyenne globale masquerait.
- **Répétitions (`--repeat N`) et variance** : les réponses d'un modèle peuvent varier d'un essai à l'autre, même avec une graine fixe (que tous les fournisseurs ne garantissent pas). Répéter chaque incident expose cette variance, sans constituer une garantie statistique sur six cas.
- **Un seuil (*threshold*) et une porte (*gate*)** : un seuil est une règle de décision explicite, pas une preuve universelle de qualité. Le fichier `src/ops_assist/evals/threshold.yaml` associe la valeur `0.8` (80 %) à la version `1.1.0` du jeu de données : sur 6 essais, 5 réussites sur 6 (83,3 %) franchissent la porte, tandis que 4 sur 6 (66,7 %) sont refusées. Ce choix pédagogique tolère un échec sur six mais ne prouve pas qu'une version est prête pour la production. La porte refuse automatiquement un jeu d'une autre version : changer le jeu oblige à revoir le seuil.

```text
[Rapports JSON enregistrés] ---> [Contrôles déterministes : schéma, statut, sources, interdits]
                                                        |
                                                        v
                                 [Taux par incident + Taux global (Pass rate)]
                                                        |
                                                        v
                                 [Porte (--gate) : version == 1.1.0 et taux >= 0.8 ?]
```

| Fichier | Contenu |
|---|---|
| `tests/fixtures/evaluation/passing/payment-latency.json` | Un rapport de référence valide pour l'incident `payment-latency` |
| `tests/fixtures/evaluation/failing/payment-latency.json` | Un rapport volontairement erroné réservé aux tests |
| `src/ops_assist/evals/threshold.yaml` | La politique de seuil (`0.8`) associée à la version `1.1.0` du jeu |

## Étape 1 — Afficher les cas et calculer un taux par incident

Depuis la racine du projet, affichez la version et les six cas du jeu d'évaluation :

```bash
uv run ops-assist eval list
```

**Ce que vous devez voir** :

```text
Dataset version: 1.1.0
payment-latency: Which evidence explains the payment slowdown in this recording?
inc-2026-0412: What explains the checkout request failures in this recording?
inc-2026-0413: What explains the burst of backend reads in this recording?
inc-2026-0414: What interrupted secure connections in this recording?
inc-2026-0415: What prevented database writes in this recording?
inc-2026-0416: Can the intermittent payment failures be attributed to a specific cause?
```

Avant de lancer la notation automatique, vérifions comment se calculent le **taux par incident** et le **taux global** sur plusieurs répétitions :

- Supposons que vous évaluiez 3 incidents avec 3 répétitions chacun (`--repeat 3`), et que vous obteniez respectivement **3/3**, **2/3** et **0/3** réussites.
- Les **taux par incident** valent `3/3 = 100,0 %`, `2/3 = 66,7 %` et `0/3 = 0,0 %`.
- Le **taux global** vaut `(3 + 2 + 0) / 9 = 5 / 9 = 55,6 %`. Remarquez l'intérêt du détail par incident : il montre immédiatement que le deuxième incident est instable (2 sur 3) et que le troisième échoue systématiquement (0 sur 3).

## Étape 2 — Noter le rapport de référence valide hors ligne

Évaluez le dossier contenant le rapport de référence valide :

```bash
uv run ops-assist eval check-reports tests/fixtures/evaluation/passing
```

**Ce que vous devez voir** :

```text
payment-latency.json: PASS
payment-latency: 100.0%
Pass rate: 100.0%
```

Comment lire cette sortie :

- Chaque fichier JSON brut du dossier porte l'identifiant de l'incident comme nom (ici `payment-latency.json` ; une enveloppe sauvegardée par `eval run` peut aussi contenir les champs `incident_id` et `report`).
- La commande note tous les fichiers présents dans le dossier sans exiger que les six incidents du jeu soient couverts.
- Le rapport respecte le schéma, le statut attendu (`root_cause_identified`), les quatre sources requises (`alerts`, `metrics`, `logs`, `changes`) et cite `payment-api` et `DEP-2140` : il obtient `PASS`, un taux de `100.0%`, et la commande renvoie un code de sortie égal à `0`.

## Étape 3 — Noter le rapport volontairement erroné

Évaluez maintenant le dossier contenant la donnée volontairement fausse :

```bash
uv run ops-assist eval check-reports tests/fixtures/evaluation/failing
```

**Ce que vous devez voir** :

```text
payment-latency.json: FAIL
payment-latency: 0.0%
Pass rate: 0.0%
```

Ce fichier (`tests/fixtures/evaluation/failing/payment-latency.json`) contient `"status": "insufficient_data"` et une liste de faits vide `[]`, alors que l'incident `payment-latency` contient toutes les preuves attendues : il reçoit `FAIL`, un taux de `0.0%`, et la commande se termine avec un code de sortie `1` (non nul, ce qui signale un échec aux scripts automatisés). Sachez qu'un fichier JSON mal formé, un identifiant d'incident inconnu ou un dossier vide provoque lui aussi un échec immédiat.

## Étape 4 — Modifier un rapport valide et inspecter la politique de seuil

Vous allez modifier le statut du rapport valide pour observer le changement de score hors ligne, puis examiner le fichier de seuil.

Ouvrez `tests/fixtures/evaluation/passing/payment-latency.json` dans un éditeur de texte :

```json
{"summary":"The evidence needs review.","status":"root_cause_identified","facts":[{"statement":"Observed","source":"replay:payment-latency/alerts"},{"statement":"Observed","source":"replay:payment-latency/metrics"},{"statement":"Observed","source":"replay:payment-latency/logs"},{"statement":"Observed","source":"replay:payment-latency/changes"}],"hypotheses":[{"statement":"payment-api and DEP-2140 may explain the incident.","confidence":0.7,"supporting_facts":[0]}],"unknowns":["Further evidence is needed."]}
```

Remplacez `"status":"root_cause_identified"` par `"status":"insufficient_data"`, enregistrez le fichier, puis relancez :

```bash
uv run ops-assist eval check-reports tests/fixtures/evaluation/passing
```

**Ce que vous devez voir** : même si les quatre faits et l'hypothèse sont toujours là, le rapport passe de `PASS` (`100.0%`) à `FAIL` (`0.0%`), car le statut ne correspond plus aux statuts acceptés par le corrigé de `payment-latency`.

Remettez aussitôt le fichier dans son état d'origine et vérifiez que le score revient à `100.0%` :

```bash
git restore tests/fixtures/evaluation/passing/payment-latency.json
uv run ops-assist eval check-reports tests/fixtures/evaluation/passing
```

Affichez enfin la politique de seuil :

```bash
cat src/ops_assist/evals/threshold.yaml
```

Vous y lisez `dataset_version: 1.1.0`, `value: 0.8` et sa justification. Réfléchissez à deux questions importantes avant de choisir un seuil en équipe :

1. **Pourquoi 80 % sur 6 cas ne suffit pas à écarter un risque rare ?** Sur seulement 6 scénarios, un défaut grave mais qui ne se produit que dans 5 % des incidents réels a de fortes chances de ne même pas être représenté — et s'il touche 1 des 6 cas (par exemple l'abstention sur `inc-2026-0416`), un score de 5 sur 6 (83,3 %) franchit quand même le seuil de 80 % !
2. **Quel autre seuil proposer selon le coût des échecs ?** Si publier une cause fausse coûte très cher aux équipes d'astreinte, on peut exiger un seuil plus strict (par exemple `0.9` sur 3 répétitions, soit au moins 17 réussites sur 18, ou `1.0` sur les cas d'abstention), en ne modifiant `threshold.yaml` qu'après revue.

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist eval check-reports tests/fixtures/evaluation/passing` affiche `PASS` et `100.0%`.
- [ ] `uv run ops-assist eval check-reports tests/fixtures/evaluation/failing` affiche `FAIL` et `0.0%`.
- [ ] Vous savez calculer les taux par incident (`100 %`, `66,7 %`, `0 %`) et le taux global (`55,6 %`) pour des résultats `3/3`, `2/3` et `0/3`.
- [ ] Vous avez modifié le statut dans `passing/payment-latency.json`, observé le passage à `FAIL`, puis restauré le fichier (`git status` est propre).

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `payment-latency.json: FAIL` sur le dossier `passing` | Vous avez gardé la modification de l'étape 4 : lancez `git restore tests/fixtures/evaluation/passing/payment-latency.json` |
| `error: No pyproject.toml found` | Retournez à la racine du projet avec `cd ops-assist` |

## Pour aller plus loin : évaluation en ligne avec `--gate` (facultatif)

Sans fournisseur de modèle, restez sur les étapes précédentes : aucun appel de modèle n'est nécessaire pour maîtriser cet atelier.

Si votre fournisseur de modèle est disponible et configuré dans `.env` (voir l'[atelier 01](../01-premier-appel/README.md)), vous pouvez lancer l'évaluation complète en ligne avec 3 répétitions par incident et activer la porte de publication (`--gate`) :

```bash
uv run --env-file .env ops-assist eval run --profile local --repeat 3 --gate
```

**Ce que vous devez voir** : le résultat de chaque essai, le taux de réussite pour chacun des 6 incidents, puis le taux global. Grâce à `--gate`, la commande vérifie `src/ops_assist/evals/threshold.yaml` et renvoie un code de sortie non nul (`1`) si le taux global est inférieur à `0.8` ou si la version du jeu de données ne correspond plus à `1.1.0`.

Pour aller plus loin dans la démarche d'évaluation :

- Comparez deux séries de répétitions avec la même configuration pour repérer les incidents dont le score oscille d'un essai à l'autre.
- Si vous ajoutez de nouveaux cas fictifs représentatifs, pensez à versionner le jeu de données (atelier 21) et à réévaluer le seuil dans `threshold.yaml`.
- Conservez toujours un jeu de test indépendant et privé pour mesurer la vraie capacité de généralisation : un jeu public présent dans le dépôt finit souvent par être appris indirectement au fil des réglages de prompt.

## À retenir

- **L'évaluation hors ligne (`check-reports`)** vérifie instantanément et sans modèle que le système de notation et les rapports de référence respectent le contrat attendu ; **l'évaluation en ligne (`eval run`)** applique les mêmes règles déterministes aux réponses d'un modèle.
- Regardez toujours le **taux par incident** et répétez les essais (`--repeat`) : une bonne moyenne globale peut cacher un échec systématique sur un cas critique ou une forte variance.
- Un **seuil de publication (`threshold.yaml`, `--gate`)** est une règle de décision liée à une version précise du jeu de données (`1.1.0`), jamais une garantie absolue pour la production.
