# Atelier 10 — Guider l'agent avec des skills

> **Cours** : chapitre 24, « MCP ou skills ».
> **Durée** : 30 à 40 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais pour le parcours principal ; un modèle configuré comme à l'[atelier 01](../01-premier-appel/README.md) pour la partie facultative.

## Ce que vous allez faire

Au chapitre 24, on a distingué deux briques que l'on confond souvent lorsqu'on équipe un agent :

- **MCP** (*Model Context Protocol*) est un **protocole d'accès aux outils** : un client découvre les outils proposés par un serveur, puis les appelle pour lire des alertes, une métrique ou des logs et récupérer des données avec leur provenance.
- Un **skill** est une **fiche de méthode en instructions** qui explique à l'agent comment mener un type d'enquête précis (par exemple une enquête de latence ou une enquête sur des erreurs 5xx). À lui seul, un skill ne fournit aucune donnée et n'exécute aucun outil d'observation.

Les deux approches se complètent : **MCP donne l'accès aux observations**, tandis que **le skill propose une démarche**. Pour éviter d'alourdir le prompt de départ avec toutes les méthodes possibles, ADK utilise un `SkillToolset` qui expose deux outils au modèle :

1. `list_skills {}` renvoie seulement les noms et les descriptions des skills, ce qui coûte peu de tokens.
2. `load_skill {"skill_name": "latency"}` charge les instructions complètes du skill choisi.

Chaque skill suit le format *Agent Skills* : un dossier portant le nom du skill et contenant un fichier `SKILL.md`. Ce fichier commence par un en-tête YAML entre deux lignes `---` avec `name` (identique au nom du dossier) et `description` (quand utiliser ce skill), suivi du corps Markdown qui décrit la méthode.

| Fichier | Rôle |
|---|---|
| `src/ops_assist/skills/latency/SKILL.md` | La méthode d'enquête pour un problème de lenteur |
| `src/ops_assist/skills/errors-5xx/SKILL.md` | La méthode d'enquête pour une hausse d'erreurs HTTP 5xx |
| `src/ops_assist/agent.py` | La fonction `load_skills()` qui valide et charge les skills au démarrage |
| `tests/test_skills.py` | Les tests hors ligne de validation et de chargement dans la boucle ADK |

## Étape 1 — Lire et comparer les deux skills fournis

Depuis la racine du projet, affichez les deux fichiers `SKILL.md` inclus dans le paquet :

```bash
cat src/ops_assist/skills/latency/SKILL.md
cat src/ops_assist/skills/errors-5xx/SKILL.md
```

Cette commande affiche les deux fiches de méthode sans appeler de modèle.

**Ce que vous devez voir** :

```text
---
name: latency
description: Use when users report slow requests, slowness, latency, high p95/p99, timeouts, or increased response time.
---
# Latency investigation

1. Call `get_alerts` to establish the affected service, onset, and scope. Call `recall_past_incidents` for relevant history; treat prior incidents as leads, not evidence of this cause.
2. Call `get_metric` for the affected service and incident window. Replay examples are `http_request_duration_p95_seconds`, `http_error_ratio`, `cpu_usage_ratio`, and `db_pool_connections_in_use`; other sources may name metrics differently. Compare percentiles and baseline: averages can hide tail latency. Check errors and saturation alongside request latency.
3. Call `get_logs` for the affected service and examine timestamps, timeouts, and dependency errors. Compare signs of local saturation (CPU or pool exhaustion) with slow or failing dependencies; do not assume either mechanism without evidence.
4. Call `get_changes` and compare the onset with changes on the same service. A decoy change on another service is not evidence of a cause; timing alone is not causation.
5. Conclude `root_cause_identified` only when onset aligns with a change on the same service AND a log or metric establishes a mechanism linking that change to the symptom. Otherwise use `hypotheses_only` and state the unknowns and evidence needed. Cite sources for facts, distinguish competing hypotheses, and do not invent observations.
---
name: errors-5xx
description: Use for 5xx errors, 500/502/503/504 responses, a rising error rate, or failing requests.
---
# 5xx investigation

1. Call `get_alerts` to establish the affected service, onset, and scope. Call `recall_past_incidents` for relevant history; past incidents are leads, not evidence of this cause.
2. Call `get_metric` for the affected service and incident window. Replay examples are `http_error_ratio`, `http_request_duration_p95_seconds`, `cpu_usage_ratio`, and `db_pool_connections_in_use`; other sources may name metrics differently. Compare error rate and latency with baseline, distinguishing failing requests from total traffic; averages can hide tail latency.
3. Call `get_logs` for the affected service and inspect error codes, timestamps, and dependency failures. Compare local saturation (CPU or pool exhaustion) with dependency failure; require evidence for the mechanism.
4. Call `get_changes` and compare the onset with changes on the same service. A decoy change on another service is not evidence of a cause; timing alone is not causation.
5. Conclude `root_cause_identified` only when onset aligns with a change on the same service AND a log or metric establishes a mechanism linking that change to the errors. Otherwise use `hypotheses_only` and state the unknowns and evidence needed. Cite sources for facts, distinguish competing hypotheses, and do not invent observations.
```

Comparez les deux fichiers :

- **Ce qui est commun aux deux méthodes** : l'ordre général des vérifications (`get_alerts` et `recall_past_incidents`, puis `get_metric`, `get_logs`, `get_changes`) et la règle de preuve finale (distinguer les faits sourcés des hypothèses et des inconnues, ignorer un changement leurre sur un autre service, et ne conclure `root_cause_identified` que si un changement sur le même service concorde en horaire **et** qu'un log ou une métrique prouve le mécanisme).
- **Ce qui est propre à chaque méthode** : l'en-tête `description` (mots-clés de lenteur contre codes 500/502/503/504), la priorité donnée aux percentiles de durée dans `latency` contre la distinction entre requêtes en erreur et trafic total dans `errors-5xx`, et ce qu'on cherche dans les logs (timeouts contre codes d'erreur).
- **Rôle de chacun** : si vous voulez lire la valeur d'une métrique, il vous faut un **outil** (en direct ou via MCP), car un skill ne lit aucune donnée. Si vous voulez rappeler à l'agent de comparer le 95e centile (`p95`) plutôt qu'une moyenne trompeuse, c'est le rôle d'un **skill**.

## Étape 2 — Charger et valider les métadonnées des skills

Lors de la création de l'agent, la fonction `load_skills()` utilise `load_skill_from_dir` d'ADK pour vérifier tous les dossiers de `src/ops_assist/skills/`. Exécutez cette commande :

```bash
uv run python - <<'PY'
from ops_assist.agent import load_skills

for skill in load_skills():
    print(skill.name, ':', skill.description)
PY
```

**Ce que vous devez voir** :

```text
latency : Use when users report slow requests, slowness, latency, high p95/p99, timeouts, or increased response time.
errors-5xx : Use for 5xx errors, 500/502/503/504 responses, a rising error rate, or failing requests.
```

C'est exactement ce résumé court que l'outil `list_skills` présente au modèle pour qu'il choisisse la bonne fiche sans charger d'emblée tous les textes complets.

## Étape 3 — Observer la découverte des skills dans la boucle ADK

Vérifiez maintenant comment un modèle scripté découvre les deux skills avec `list_skills`, puis charge la méthode choisie avec `load_skill` :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_skills.py
```

**Ce que vous devez voir** :

```text
.........                                                                [100%]
9 passed in …s
```

Ces 9 tests vérifient hors ligne que :

- les deux skills sont valides et citent les vrais noms d'outils et de métriques de rejeu ;
- la boucle ADK expose bien `SkillToolset` (aussi bien en mode local qu'avec `OPS_ASSIST_TOOLS=mcp`, où les outils d'observation passent par MCP tandis que les skills restent disponibles) ;
- un fichier `SKILL.md` mal formé ou sans corps d'instructions bloque immédiatement le démarrage de l'agent en indiquant le chemin du fichier fautif.

## Étape 4 — Retirer `description` d'un skill et observer l'erreur d'ADK

Testons la validation au démarrage. Ouvrez `src/ops_assist/skills/latency/SKILL.md` dans votre éditeur de texte. Supprimez la ligne 3 (`description: Use when users report slow requests...`), enregistrez le fichier, puis relancez la commande de chargement de l'étape 2 :

```bash
uv run python - <<'PY'
from ops_assist.agent import load_skills

for skill in load_skills():
    print(skill.name, ':', skill.description)
PY
```

**Ce que vous devez voir** : une erreur `ValueError` qui mentionne le chemin `src/ops_assist/skills/latency/SKILL.md` et indique que le champ obligatoire `description` manque dans l'en-tête YAML. Sans description, le modèle ne saurait pas quand appeler ce skill : ADK refuse donc de démarrer.

Remettez le fichier dans son état d'origine :

```bash
git restore src/ops_assist/skills/latency/SKILL.md
```

Vous pouvez aussi réfléchir à une évolution du skill `errors-5xx` : si vous vouliez lui ajouter une étape de vérification des dépendances avec `get_dependencies`, il faudrait quand même exiger une preuve dans `get_logs` ou `get_metric` montrant que la dépendance appelée renvoie effectivement des erreurs ou des timeouts.

Relancez `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_skills.py` pour vérifier que les 9 tests passent à nouveau.

## Vérifier que vous avez réussi

- [ ] Vous savez expliquer pourquoi lire une métrique relève d'un outil (ou de MCP), alors que définir l'ordre des vérifications relève d'un skill.
- [ ] La commande Python de l'étape 2 affiche `latency` et `errors-5xx` avec leurs descriptions.
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_skills.py` affiche `9 passed`.
- [ ] Vous avez vu l'erreur produite par ADK lorsqu'on retire `description` de `SKILL.md`, puis restauré le fichier.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `ValueError: Invalid skill file .../SKILL.md` | Vous n'avez pas encore restauré le fichier modifié à l'étape 4 : lancez `git restore src/ops_assist/skills/latency/SKILL.md` |
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |
| La commande `cat` affiche `No such file or directory` | Vérifiez l'orthographe exacte de `src/ops_assist/skills/latency/SKILL.md` |

## Pour aller plus loin : observer le chargement d'un skill par un vrai modèle (facultatif)

Si vous avez configuré un fournisseur de modèle dans `.env` comme à l'[atelier 01](../01-premier-appel/README.md), lancez une enquête interactive :

```bash
uv run --env-file .env ops-assist investigate "Pourquoi le paiement est-il lent ?"
```

Vous pouvez aussi combiner les outils MCP et les skills en préfixant la commande par `OPS_ASSIST_TOOLS=mcp`.

**Ce que vous devez voir** : dans la trace des outils appelés, observez si le modèle appelle `list_skills` et `load_skill`. Gardez trois règles de prudence à l'esprit :

- **Le suivi d'un skill n'est pas garanti** : contrairement aux règles communes du prompt général (`src/ops_assist/prompts/investigator.md`), qui sont toujours présentes dans le contexte, un skill n'est chargé que si le modèle choisit de l'appeler. Les règles de sécurité et de format doivent donc toujours rester dans l'instruction générale et dans le code.
- **Un skill est une instruction, pas une preuve** : vérifiez toujours que les conclusions du rapport reposent sur les observations renvoyées par les outils.
- **Méfiez-vous des skills tiers** : avant d'installer ou d'utiliser un skill externe, lisez intégralement son fichier `SKILL.md` ainsi que ses éventuelles ressources ou scripts pour vérifier qu'il ne contient ni ordre malveillant ni exécution non désirée.

## À retenir

- **MCP donne l'accès aux outils, un skill donne une méthode** : un skill guide le raisonnement de l'agent mais ne lit aucune donnée par lui-même.
- **Chargement à la demande** : ADK valide l'en-tête YAML (`name`, `description`) au démarrage, puis expose `list_skills` et `load_skill` pour ne charger la méthode complète que lorsqu'elle est utile.
- **Un skill guide sans garantir** : les règles critiques (sécurité, distinction entre faits et hypothèses) doivent rester dans l'instruction générale et dans les contrôles du code.
