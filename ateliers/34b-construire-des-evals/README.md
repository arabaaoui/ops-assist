# Atelier 34b — Construire et calibrer ses évaluations pas à pas

> **Cours** : chapitre 52, « Construire ses évaluations, pas à pas ».
> **Durée** : 35 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 52 (qui prolonge l'atelier 33), on a vu comment transformer des pannes observées en une suite d'évaluation fiable sans se laisser piéger par un juge trop indulgent ou par des scores flatteurs. Dans cet atelier, vous allez exécuter les cinq étapes du parcours de construction d'évaluations de `ops-assist`, ajouter une catégorie de panne à l'analyse d'erreurs, modifier le comportement du juge simulé, et observer comment la fiabilité chute quand on exige que plusieurs essais consécutifs réussissent.

Voici les notions utilisées dans cet atelier :

- **Task, trial, transcript et outcome** : une **task** est un cas à résoudre (un incident) ; un **trial** est une tentative de l'agent sur ce cas ; le **transcript** conserve toute la trace de la tentative (messages et appels d'outils) ; l'**outcome** est le résultat final (le rapport `IncidentReport`).
- **Grader (correcteur)** : la fonction qui note l'**outcome**. On privilégie d'abord des règles de code déterministes (`score_report`), puis si besoin un juge par modèle calibré sur des annotations humaines. On évalue le résultat final plutôt qu'un ordre rigide d'appels d'outils, car plusieurs chemins d'enquête peuvent aboutir au bon diagnostic.
- **Codage ouvert et codage axial** : en lisant les traces d'échec, on écrit d'abord une note libre sur ce qui a raté (**codage ouvert**), puis on regroupe ces notes en quelques familles de pannes que l'on compte (**codage axial**).
- **Évaluation de capacité vs régression** : une évaluation de **capacité** explore les cas difficiles où l'agent échoue encore ; une évaluation de **régression** verrouille un cas corrigé pour s'assurer qu'il ne régresse plus.
- **TPR et TNR d'un juge** : en prenant « réussi » comme classe positive par rapport aux annotations humaines, le **TPR** (sensibilité) est la part des vraies réussites reconnues par le juge, et le **TNR** (spécificité) est la part des vrais échecs détectés par le juge.
- **`pass@k` vs `pass^k`** : sur `k` essais d'une même tâche, **`pass@k`** vaut 1 si **au moins un** essai réussit ; **`pass^k`** vaut 1 seulement si **les `k` essais réussissent tous**.
- **Jeu tenu à l'écart (`holdout`)** : un sous-ensemble de cas mis de côté dès le départ, qu'on ne regarde jamais pour régler le prompt ou le correcteur, afin de mesurer la généralisation finale.

Vous travaillerez avec ces fichiers :

| Fichier | Rôle |
|---|---|
| `src/ops_assist/data/eval/workshop-notes.json` | Les 10 notes d'analyse d'erreurs associées aux traces fictives `trace-01` à `trace-10` |
| `src/ops_assist/eval_workshop.py` | Les 5 fonctions pédagogiques : `error_analysis`, `regression_case`, `calibrate_judge`, `reliability` et `split_holdout` |
| `src/ops_assist/cli.py` | La commande `ops-assist eval workshop` qui orchestre les 5 étapes |

## Étape 1 — Lancer les cinq étapes de conception d'une évaluation

Depuis la racine du projet, exécutez la commande de l'atelier :

```bash
uv run ops-assist eval workshop
```

Cette commande déroule hors ligne les cinq étapes sur des données pédagogiques embarquées.

**Ce que vous devez voir** :

```text
1. Error analysis: cause not sourced: 4, unknown not admitted: 3, wrong service: 3
2. Regression: payment-latency failure detected by score_report
3. Judge: TP=18 TN=1 FP=1 FN=0; agreement=95%, TPR=100%, TNR=50%
4. Reliability: trial=55.6%, pass@3=66.7%, pass^3=33.3%; 0.75^3=0.422 (independent-trial estimate)
5. Split: 8 development, 2 holdout; overlap=[]
```

Voici comment lire chacune de ces 5 lignes :

1. **Error analysis** : les 10 notes de `workshop-notes.json` sont regroupées en 3 catégories de pannes : 4 rapports où la cause manque d'une source (`cause not sourced`), 3 où l'agent cache son incertitude (`unknown not admitted`), et 3 qui accusent le mauvais service (`wrong service`). En situation réelle, démarrez avec 20 à 50 traces d'échecs réels.
2. **Regression** : l'échec `trace-08` est transformé en test de régression sur `payment-latency`, et l'outil vérifie immédiatement que le correcteur `score_report` attrape bien cette erreur. *(Note : un score de `0 %` répété doit d'abord faire vérifier si la tâche ou le correcteur ne contient pas d'erreur ; à l'inverse, un `100 %` sur un petit jeu peut cacher des cas absents ou une contamination. Pour publier un tout nouvel incident dans le jeu officiel, il faudrait aussi ajouter ses fichiers d'observations, son `expected.json` et incrémenter la version du manifeste.)*
3. **Judge** : sur 20 rapports annotés par un humain (18 réussites et 2 échecs), le juge simulé approuve les 18 réussites (`TP=18`, `FN=0`, soit `TPR=100%`), mais ne bloque qu'un seul des 2 échecs (`TN=1`, `FP=1`, soit **`TNR=50%`**). Bien que l'accord brut (`agreement`) atteigne **95 %** (19 sur 20), ce juge laisse passer la moitié des mauvais rapports !
4. **Reliability** : sur 3 incidents testés 3 fois chacun (`[True, True, True]`, `[True, False, True]`, `[False, False, False]`), le taux par essai est de `5 / 9 = 55.6%`. Deux incidents sur trois réussissent au moins une fois (`pass@3 = 66.7%`), mais un seul réussit les trois fois de suite (`pass^3 = 33.3%`). Même si un essai indépendant réussissait 75 % du temps (`0.75`), la probabilité de réussir 3 fois de suite ne serait que de $0{,}75^3 \approx 0{,}422$ (42,2 %).
5. **Split** : les 10 identifiants sont séparés en 8 cas de développement et 2 cas tenus à l'écart (`holdout`), sans aucun chevauchement (`overlap=[]`). En pratique, vérifiez aussi qu'aucun cas du `holdout` n'est quasi identique à un cas de développement, et ne consultez jamais un jeu public comme s'il était secret.

## Étape 2 — Ajouter une note et une catégorie d'erreur

Ouvrez d'abord le fichier des notes `src/ops_assist/data/eval/workshop-notes.json` dans un éditeur de texte. Il contient 10 objets JSON (`trace-01` à `trace-10`). Juste avant le crochet fermant `]` à la fin du fichier, ajoutez une virgule après le bloc `trace-10`, puis ajoutez une onzième note avec un nouvel identifiant `trace-11` et un nouveau code `missing_logs` :

```json
  {
    "report_id": "trace-10",
    "text": "The payment service was missed.",
    "code": "wrong_service"
  },
  {
    "report_id": "trace-11",
    "text": "Logs were never checked before blaming the service.",
    "code": "missing_logs"
  }
]
```

Ouvrez ensuite `src/ops_assist/eval_workshop.py` et ajoutez ce code au dictionnaire `CATEGORIES` (lignes 16 à 20) :

```python
CATEGORIES = {
    "missing_source": "cause not sourced",
    "unadmitted_unknown": "unknown not admitted",
    "wrong_service": "wrong service",
    "missing_logs": "logs not checked",
}
```

Enregistrez les deux fichiers et relancez :

```bash
uv run ops-assist eval workshop
```

**Ce que vous devez voir** : la ligne `1. Error analysis:` affiche maintenant quatre catégories, dont `logs not checked: 1`, et la ligne `5. Split:` répartit désormais les 11 identifiants (`9 development, 2 holdout`).

## Étape 3 — Modifier le juge et les essais de fiabilité

Dans `src/ops_assist/eval_workshop.py`, repérez la fonction `scripted_judge` aux lignes 94 à 96 :

```python
def scripted_judge(example):
    """Simulate an overly lenient judge without any model call."""
    return example["judge_passed"]
```

Rendez ce juge volontairement intraitable en remplaçant `return example["judge_passed"]` par :

```python
    return False
```

Enregistrez et relancez :

```bash
uv run ops-assist eval workshop
```

**Ce que vous devez voir** : sur la ligne `3. Judge:`, `TNR` monte à `100%` (les 2 échecs sont bien refusés : `TN=2, FP=0`), mais `TPR` chute à `0%` (`TP=0, FN=18`) et l'accord tombe à `10%` : le juge rejette désormais toutes les bonnes réponses ! Calibrer un juge consiste à examiner les désaccords (`FP` et `FN`) pour corriger ses règles jusqu'à ce que `TPR` **et** `TNR` soient tous deux élevés.

Enfin, ouvrez `src/ops_assist/cli.py` autour de la ligne 290, où la fonction `reliability` est appelée avec 3 essais par incident :

```python
                result = reliability(
                    {"a": [True, True, True], "b": [True, False, True], "c": [False, False, False]}
                )
```

Remplacez chaque liste de 3 booléens par 8 booléens (par exemple `[True] * 8` pour `"a"`, `[True, False] * 4` pour `"b"` et `[False] * 8` pour `"c"`), enregistrez et relancez `uv run ops-assist eval workshop`.

**Ce que vous devez voir** : la ligne `4. Reliability:` affiche désormais `pass@8` et `pass^8`. Remarquez à quel point l'exigence de réussite systématique est sévère : si un essai indépendant a 75 % de chances de réussir ($0{,}75$), il passe de $0{,}75^3 \approx 0{,}422$ sur 3 essais à seulement $0{,}75^8 \approx 0{,}100$ (10 %) sur 8 essais consécutifs ! *(Rappelez-vous aussi qu'en réalité, les essais d'un même modèle sur une même question ne sont pas toujours statistiquement indépendants.)*

Remettez maintenant les trois fichiers dans leur état d'origine :

```bash
git restore src/ops_assist/data/eval/workshop-notes.json src/ops_assist/eval_workshop.py src/ops_assist/cli.py
```

Relancez `uv run ops-assist eval workshop` pour vérifier que vous retrouvez la sortie exacte de l'étape 1.

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist eval workshop` affiche les 5 étapes sans erreur.
- [ ] Vous savez expliquer pourquoi un accord global de `95 %` peut cacher un mauvais juge (`TNR = 50 %`) lorsque les échecs sont rares dans l'échantillon.
- [ ] Vous savez distinguer `pass@k` (au moins un succès sur `k`) et `pass^k` (`k` succès sur `k`).
- [ ] Vous avez testé l'ajout d'une catégorie, la modification de `scripted_judge` et le passage à 8 essais, puis remis le dépôt au propre (`git status` ne montre aucune modification).

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `KeyError` lors de `eval workshop` après l'étape 2 | Le code écrit dans `workshop-notes.json` ne figure pas dans le dictionnaire `CATEGORIES` de `src/ops_assist/eval_workshop.py` |
| `ValueError: incidents require the same positive number of trials` | Les trois listes passées à `reliability(...)` dans `src/ops_assist/cli.py` n'ont pas exactement le même nombre d'éléments |
| Vous voulez tout remettre à zéro | Lancez `git restore src/ops_assist/data/eval/workshop-notes.json src/ops_assist/eval_workshop.py src/ops_assist/cli.py` |

## Pour aller plus loin : ce que cet atelier n'est pas

Les données de `eval workshop` sont une **maquette pédagogique** :

- le juge (`scripted_judge`) est simulé et déterministe, et les 20 annotations humaines (`LABELED`) sont fictives ;
- les effectifs (10 notes, 20 étiquettes, 3 groupes) sont trop petits pour offrir une garantie statistique ;
- les contrôles lexicaux de `score_report` ne comprennent pas le sens des phrases ;
- les 10 traces étant dérivées de deux rapports existants, le découpage `8 development / 2 holdout` illustre le code de séparation mais ne constitue pas un vrai jeu indépendant.

Sur votre propre projet, lisez de vraies traces d'échec, faites annoter un échantillon indépendant par des humains du métier, révisez vos catégories et vos correcteurs à partir des désaccords, et gardez un vrai jeu `holdout` intouché jusqu'à la validation finale.

## À retenir

- Construisez vos évaluations à partir des **échecs observés** (codage ouvert puis regroupement en catégories), et évaluez le **résultat final** (*outcome*) plutôt qu'une liste rigide d'appels d'outils.
- Ne jugez jamais un évaluateur automatique à son seul pourcentage d'accord global : vérifiez séparément sa détection des réussites (**TPR**) et sa détection des échecs (**TNR**).
- Un agent qui réussit une fois sur trois peut avoir un bon **`pass@3`**, mais aura un **`pass^3`** nul : pour un agent autonome, c'est la régularité (`pass^k`) et la tenue sur un jeu tenu à l'écart (`holdout`) qui comptent.
