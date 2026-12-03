# Atelier 26 — Recueillir des retours humains et exporter des paires de préférences

> **Cours** : chapitre 42, « L'apprentissage par renforcement ».
> **Durée** : 30 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 42, on a vu comment les retours humains et les récompenses servent à aligner un modèle après son pré-entraînement :

- **L'apprentissage par renforcement (RL)** optimise des décisions à partir de récompenses.
- **Le RLHF** (*Reinforcement Learning from Human Feedback*) utilise les préférences d'annotateurs humains pour entraîner un modèle de récompense, qui guide ensuite le modèle de langage.
- **Le DPO** (*Direct Preference Optimization*) exploite directement des **paires de réponses** — une réponse préférée (`chosen`) et une réponse rejetée (`rejected`) pour une même question (`prompt`) — afin d'ajuster un modèle. Dans cet atelier, le format d'export s'inspire de DPO, mais **aucun entraînement n'est effectué**.
- **Une récompense vérifiable** s'appuie sur un contrôle objectif et programmable (par exemple : vérifier que le rapport respecte le schéma JSON et que chaque source citée existe). Les **modèles de raisonnement** consacrent davantage de calcul à résoudre un problème en s'appuyant sur ce type de récompense, mais leur raisonnement apparent ne prouve pas à lui seul la justesse de la réponse.
- **La loi de Goodhart** rappelle qu'une mesure utilisée comme objectif à maximiser finit par être contournée : par exemple, récompenser un agent au nombre de causes identifiées le pousse à inventer une cause au lieu de reconnaître un manque de données (`insufficient_data`).

Dans `ops-assist`, la commande `feedback` permet aux opérateurs de noter un rapport (`--up` ou `--down`) et d'exporter des paires de préférences propres :

```text
Rapports JSON notés (--up / --down)
         │
         ▼
┌────────────────────────────────────────────────────────┐
│ 1. Validation du schéma + expurgation (_redact)        │
│    Masque les secrets (token=..., password=...) et     │
│    calcule l'empreinte sha256 du rapport.              │
└────────────────────────────────────────────────────────┘
         │
         ▼
┌────────────────────────────────────────────────────────┐
│ 2. Regroupement par (incident_id, question)            │
│    Additionne les votes de chaque rapport : un rapport │
│    à égalité (+1 et -1) est contesté et écarté.        │
└────────────────────────────────────────────────────────┘
         │
         ▼
Paires exportées : {"prompt": "...", "chosen": "...", "rejected": "..."}
```

| Fichier | Rôle |
|---|---|
| `src/ops_assist/feedback.py` | La collecte des retours, l'expurgation des secrets et la construction des paires |
| `src/ops_assist/report.py` | Le schéma `IncidentReport` et le contrôle `check_observation_support` |
| `tests/test_feedback.py` | Les tests d'expurgation, de dédoublonnage et de votes contestés |

## Étape 1 — Créer deux rapports fictifs pour une même question

Depuis la racine du projet, créez deux fichiers JSON dans `/tmp` qui représentent deux réponses différentes à la même question (`"Que se passe-t-il ?"`) sur le même incident (`"incident-fictif"`) :

```bash
cat > /tmp/ops-feedback-good.json <<'JSON'
{"incident_id":"incident-fictif","question":"Que se passe-t-il ?","report":{"summary":"Données insuffisantes.","status":"insufficient_data"}}
JSON
cat > /tmp/ops-feedback-bad.json <<'JSON'
{"incident_id":"incident-fictif","question":"Que se passe-t-il ?","report":{"summary":"Une autre analyse.","status":"insufficient_data"}}
JSON
```

**Ce que vous devez voir** : la commande n'affiche rien, ce qui signifie que les deux fichiers `/tmp/ops-feedback-good.json` et `/tmp/ops-feedback-bad.json` ont bien été créés.

## Étape 2 — Enregistrer une préférence puis exporter une paire

`ops-assist` enregistre les fichiers de retour privés dans le sous-dossier `knowledge/feedback/` de son dossier d'état (`OPS_ASSIST_STATE_DIR`). Pour travailler dans un dossier d'état vierge sans toucher au reste de votre poste, passez un nom de dossier neuf (`/tmp/ops-etat-26`) au début de chaque commande.

Enregistrez d'abord un vote positif (`--up`) sur le premier rapport, puis demandez l'export des paires :

```bash
OPS_ASSIST_STATE_DIR=/tmp/ops-etat-26 uv run ops-assist feedback --report /tmp/ops-feedback-good.json --up --comment "À vérifier"
OPS_ASSIST_STATE_DIR=/tmp/ops-etat-26 uv run ops-assist feedback export --pairs
```

**Ce que vous devez voir** : la première commande affiche `Feedback saved`. La seconde commande (`export --pairs`) n'affiche aucune ligne, car on ne peut pas former une paire de préférences tant qu'on n'a qu'un rapport apprécié sans rapport rejeté en face.

Enregistrez maintenant un vote négatif (`--down`) sur le second rapport et relancez l'export :

```bash
OPS_ASSIST_STATE_DIR=/tmp/ops-etat-26 uv run ops-assist feedback --report /tmp/ops-feedback-bad.json --down
OPS_ASSIST_STATE_DIR=/tmp/ops-etat-26 uv run ops-assist feedback export --pairs
```

**Ce que vous devez voir** : la première commande affiche `Feedback saved`, et la seconde affiche une ligne JSON contenant trois champs :

- **`"prompt"`** : la question posée (`"Que se passe-t-il ?"`).
- **`"chosen"`** : la chaîne JSON du rapport préféré (`"Données insuffisantes."`).
- **`"rejected"`** : la chaîne JSON du rapport rejeté (`"Une autre analyse."`).

Voici ce que `src/ops_assist/feedback.py` fait en coulisses lors de cet enregistrement :

- **Expurgation heuristique des secrets** : le commentaire et les champs textuels du rapport sont nettoyés par une règle heuristique (qui remplace par exemple `password=...` ou `token=...` par `[redacted]`), sans garantie exhaustive. L'empreinte `sha256:` identifie le rapport de manière unique.
- **Métadonnées obligatoires pour l'appariement** : un fichier contenant uniquement un rapport JSON brut (sans `incident_id` ni `question`) peut être noté, mais il ne produira jamais de paire. Après une enquête lancée en ligne de commande, l'option `--report last` utilise automatiquement le dernier rapport enregistré et ses métadonnées (les anciens rapports sans métadonnées ne sont pas appariés).

## Étape 3 — Tester les votes contestés, les paires multiples et les questions différentes

Faites maintenant trois expériences en modifiant vos votes et vos fichiers JSON :

1. **Noter le même rapport dans les deux sens (vote contesté)** : donnez un vote négatif (`--down`) au rapport `ops-feedback-good.json` qui avait déjà reçu un vote positif (`--up`), puis relancez l'export :

   ```bash
   OPS_ASSIST_STATE_DIR=/tmp/ops-etat-26 uv run ops-assist feedback --report /tmp/ops-feedback-good.json --down
   OPS_ASSIST_STATE_DIR=/tmp/ops-etat-26 uv run ops-assist feedback export --pairs
   ```

   **Ce que vous devez observer** : `export --pairs` n'affiche plus aucune paire ! Les votes d'un même rapport s'additionnent (`+1` pour `--up`, `-1` pour `--down`). Un rapport qui a reçu autant de votes pour que de votes contre a un score net de `0` : il est considéré comme **contesté** et n'est utilisé dans aucune paire. Ainsi, un rapport ne se compare jamais à lui-même et aucune paire n'est jamais exportée dans les deux sens. Redonnez-lui un vote positif pour rétablir la paire :

   ```bash
   OPS_ASSIST_STATE_DIR=/tmp/ops-etat-26 uv run ops-assist feedback --report /tmp/ops-feedback-good.json --up
   ```

2. **Ajouter un deuxième rapport préféré pour le même incident** : créez un troisième fichier `/tmp/ops-feedback-good-2.json` avec un texte différent mais le même `incident_id` et la même `question`, puis votez `--up` :

   ```bash
   cat > /tmp/ops-feedback-good-2.json <<'JSON'
   {"incident_id":"incident-fictif","question":"Que se passe-t-il ?","report":{"summary":"Deuxième rapport prudent.","status":"insufficient_data"}}
   JSON
   OPS_ASSIST_STATE_DIR=/tmp/ops-etat-26 uv run ops-assist feedback --report /tmp/ops-feedback-good-2.json --up
   OPS_ASSIST_STATE_DIR=/tmp/ops-etat-26 uv run ops-assist feedback export --pairs
   ```

   **Ce que vous devez observer** : `export --pairs` affiche maintenant **deux lignes JSON**. Comme il y a 2 rapports préférés (`chosen`) et 1 rapport rejeté (`rejected`) pour le même couple `(incident_id, question)`, l'outil exporte les $2 \times 1 = 2$ paires possibles.

3. **Changer la question d'un rapport rejeté** : créez un rapport rejeté dont la question est `"Autre question ?"` au lieu de `"Que se passe-t-il ?"`, votez `--down` dessus et relancez `export --pairs`.
   **Ce que vous devez observer** : le nombre de paires exportées reste à **2**. Pourquoi aucune paire supplémentaire n'est-elle créée ? Parce que l'appariement regroupe strictement les rapports ayant à la fois le même `incident_id` **et** la même `question` : comparer deux réponses à des questions différentes fausserait l'évaluation ou l'entraînement.

## Étape 4 — Concevoir une récompense vérifiable et anticiper son contournement

Dans `src/ops_assist/report.py`, la fonction `check_observation_support` vérifie une règle simple avant d'accepter un rapport : chaque fait affirmé dans `facts` doit comporter un champ `source` non vide, et si le statut est `root_cause_identified`, la liste `facts` ne peut pas être vide.

Réfléchissez aux deux questions suivantes (loi de Goodhart) :

- **Quelle récompense vérifiable plus stricte pourriez-vous coder pour une source citée ?** Au lieu de vérifier seulement que la chaîne `source` n'est pas vide, vous pouvez vérifier que l'identifiant cité (par exemple `replay:payment-latency/changes/DEP-2140` ou `ALR-1042`) existe réellement dans les fichiers de l'incident et a bien été lu par un outil pendant la trace d'enquête.
- **Comment un modèle optimisé uniquement sur cette récompense pourrait-il encore la contourner ?** Il pourrait citer une source bien réelle (comme `replay:payment-latency/alerts`) tout en écrivant à côté une affirmation inventée qui ne figure pas dans cette alerte ! C'est pourquoi une préférence humaine ou une récompense vérifiable de format ne suffit jamais seule : il faut combiner contrôles de faits, contrôles de sécurité et revue humaine.

Vous pouvez vérifier que tous les garde-fous du module de retours fonctionnent en lançant sa suite de tests hors ligne :

```bash
uv run pytest -q tests/test_feedback.py
```

**Ce que vous devez observer** : les 5 tests de `tests/test_feedback.py` passent au vert (`5 passed`).

## Vérifier que vous avez réussi

- [ ] Vous avez créé les rapports fictifs et vu `export --pairs` rester vide tant qu'il n'y avait qu'un vote `--up`, puis produire une ligne JSON après le vote `--down`.
- [ ] Vous avez vérifié qu'un rapport contesté (autant de `--up` que de `--down`) disparaît de l'export.
- [ ] Vous avez observé les 2 paires exportées après l'ajout d'un second rapport préféré sur la même question.
- [ ] Vous savez expliquer la différence entre RLHF et DPO, ainsi qu'un exemple de la loi de Goodhart sur les rapports d'incident.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `ValueError: feedback requires --report and exactly one of --up or --down` | Ajoutez `--up` ou `--down` (mais pas les deux en même temps) à la commande `feedback --report ...` |
| `export --pairs` affiche d'anciens essais | Changez le nom du dossier d'état au début de la commande, par exemple `OPS_ASSIST_STATE_DIR=/tmp/ops-etat-26-neuf` |
| `JSONDecodeError` lors de la lecture du rapport | Vérifiez que le bloc `cat > /tmp/... <<'JSON'` a été copié en entier jusqu'au mot `JSON` final |

## Pour aller plus loin : du retour opérateur au jeu d'évaluation

Avant d'envisager le moindre entraînement ou ajustement de modèle (*fine-tuning*, DPO ou RLHF) :

1. **Construisez d'abord un jeu d'évaluation séparé**, revu et corrigé par des humains à partir de ces retours.
2. **Analysez les désaccords entre opérateurs** : si deux ingénieurs votent en sens inverse sur un même rapport, réunissez-les pour clarifier la consigne d'évaluation plutôt que de moyenner leurs votes à l'aveugle.
3. **Vérifiez la représentativité et l'absence de fuite** (*data leakage*) entre les exemples qui servent à améliorer l'agent et ceux qui servent à le noter.
4. **Ne prenez jamais les exports pour une vérité automatique** : une préférence est une opinion située, et un export utilisateur reste une donnée non fiable.

## À retenir (et bilan du module 4)

- **RLHF** s'appuie sur un modèle de récompense entraîné sur les retours humains, tandis que **DPO** ajuste directement un modèle sur des paires `(prompt, chosen, rejected)` ; dans les deux cas, une préférence humaine ou un vote contesté ne prouve pas qu'un rapport est exact.
- **Loi de Goodhart** : toute récompense automatique (nombre de causes, présence d'une citation) peut être contournée par le modèle si elle n'est pas associée à une vérification de fidélité aux faits, de sécurité et à une revue humaine.
- **Bilan du module 4** : vous avez exploré la préparation des données, les Transformers, le choix de modèle, LoRA, la distillation et les retours humains — chaque méthode exige une évaluation rigoureuse avant de conclure à un gain réel en opération.
