# Atelier 04 — Suivre une enquête à travers les cinq sous-systèmes

> **Cours** : chapitre 9, « Les cinq sous-systèmes d'un agent ».
> **Durée** : 40 à 50 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 9, on a vu qu'un agent d'IA ne se résume pas à un modèle qui répond à une question : il s'organise en **cinq sous-systèmes** qui se passent le relais tout au long d'une enquête. Dans cet atelier, vous allez suivre le parcours complet d'une alerte jusqu'au rapport final, associer chaque événement de l'enquête au bon sous-système, puis modifier une observation fictive pour voir comment elle traverse la chaîne.

Voici les cinq sous-systèmes que vous allez observer :

- **La perception** reçoit les observations venues de l'extérieur : alertes, métriques, logs et changements.
- **Le raisonnement** choisit quoi examiner à l'étape suivante et distingue les faits observés des simples hypothèses.
- **L'action** émet un appel vers un outil pour aller lire une source de données.
- **La communication** construit et valide le rapport final, ou échange des messages avec un autre agent.
- **La mémoire** conserve des résumés d'incidents passés dans un fichier pour les retrouver plus tard, sans réentraîner les poids du modèle.

Un même événement peut traverser plusieurs sous-systèmes : quand l'agent demande les alertes, l'**émission** de la demande est une **action**, mais la **réception** du résultat par le modèle relève de la **perception**.

```text
[Perception : observations reçues]
       |
       v
[Raisonnement : choisir quoi examiner] ---> [Action : appeler get_alerts]
       |                                           |
       | (indices suffisants)                      +---> (résultat renvoyé à la Perception)
       v
[Communication : rapport validé] ---------> [Mémoire : résumé stocké dans reports.jsonl]
                                                   |
                                                   +---> (relu plus tard par un outil)
```

Vous utiliserez ces fichiers du projet, dont toutes les données et tous les services sont fictifs :

| Fichier | Rôle dans l'agent |
|---|---|
| `src/ops_assist/triage.py` | Le pré-triage déterministe exécuté avant l'enquête |
| `tests/test_agent_loop.py` | Le test hors ligne de la boucle d'enquête avec un modèle scripté |
| `docs/architecture.md` | La description des cinq sous-systèmes et de leurs limites |
| `src/ops_assist/prompts/investigator.md` | L'instruction système qui guide le raisonnement de l'enquêteur |
| `src/ops_assist/memory.py` | La sauvegarde locale et la relecture des résumés d'incidents |
| `src/ops_assist/a2a_server.py` et `apps/oncall_assistant/agent.py` | La communication entre deux agents via le protocole A2A |

## Étape 1 — Lancer le pré-triage déterministe

Depuis la racine du projet, lancez le tri initial de l'incident enregistré par défaut (`payment-latency`) :

```bash
uv run ops-assist triage
```

Cette commande lit les fichiers de l'incident et regroupe les premiers indices sans appeler aucun modèle.

**Ce que vous devez voir** :

```text
{
  "affected_services": [
    "payment-api"
  ],
  "firing_alert_ids": [
    "ALR-1042",
    "ALR-1043"
  ],
  "earliest_since": "2026-03-12T09:02:00Z",
  "suspect_changes": [
    {
      "id": "DEP-2140",
      "ts": "2026-03-12T08:55:00Z",
      "service": "payment-api",
      "kind": "deployment",
      "author": "ci-bot",
      "version": "v2.14",
      "previous_version": "v2.13",
      "summary": "new fraud check performs one extra query per payment",
      "source": "replay:payment-latency/changes/DEP-2140"
    }
  ],
  "warnings": [],
  "dependency_hints": [],
  "truncated": false
}
```

Comment lire ce résultat :

- `affected_services` indique que le service touché est `payment-api`.
- `firing_alert_ids` liste les deux alertes actives (`ALR-1042` et `ALR-1043`), déclenchées à partir de `09:02:00Z`.
- `suspect_changes` repère le déploiement `DEP-2140` survenu quelques minutes plus tôt (`08:55:00Z`), avec sa provenance (`source`). Ce pré-triage prépare le travail du raisonnement à partir des observations brutes.

## Étape 2 — Exécuter la boucle de l'agent hors ligne et classer ses événements

Lancez maintenant la suite de tests de la boucle d'agent avec **pytest**, l'outil qui exécute les vérifications automatiques du projet :

```bash
uv run pytest -q tests/test_agent_loop.py
```

Cette commande fait tourner l'agent de bout en bout avec un **modèle scripté** (`ScriptedModel`), un faux modèle codé en Python qui imite les décisions d'un LLM sans réseau ni clé.

**Ce que vous devez voir** :

```text
.....                                                                    [100%]
5 passed in …s
```

Chacun des cinq points `.` représente un test réussi. Affichez maintenant le fichier `tests/test_agent_loop.py` pour associer chaque étape du test à son sous-système :

```bash
cat tests/test_agent_loop.py
```

Repérez dans `ScriptedModel` et `test_the_agent_calls_get_alerts_and_returns_a_valid_report` les quatre frontières suivantes :

1. **Raisonnement** : la condition `if not responses:` vérifie si le modèle dispose déjà d'observations. Comme il n'en a pas encore, il décide d'interroger les alertes.
2. **Action** : l'instruction `types.FunctionCall(name="get_alerts", args={})` émet l'appel de l'outil `get_alerts`.
3. **Perception** : au tour suivant, la réponse de l'outil arrive dans `responses[-1].response`, avec les alertes `ALR-1042` et `ALR-1043` et leur source `replay:payment-latency/alerts`. Les deux tests suivants (`test_an_unexpected_source_failure_comes_back_as_data` et `test_an_observation_error_keeps_its_message`) montrent que même si une source tombe en panne, l'erreur revient sous forme de donnée (`{"status": "error", ...}`) sans faire planter la boucle.
4. **Communication** : le modèle produit le dictionnaire `report`, puis ADK vérifie sa structure avec `IncidentReport.model_validate(session.state["report"])`. Attention : cette validation de format vérifie que le rapport respecte le schéma attendu, mais elle ne prouve pas que la cause avancée est vraie.

## Étape 3 — Lire l'architecture, le prompt et la mémoire

Affichez le document d'architecture du projet :

```bash
cat docs/architecture.md
```

**Ce que vous devez voir** (extrait du début du document) :

```text
# Five subsystems in ops-assist

An investigation starts with observations and ends with a validated report. The pre-triage is deterministic; the agent remains responsible for investigating the evidence.
…
## Perception

The observation interface and replay source live in `src/ops_assist/observability/base.py` and `src/ops_assist/observability/replay.py`. ADK invokes tools that obtain observations; it does not supply this incident source. Prometheus supplies alerts and metrics, Loki supplies logs, and the composite source uses an explicitly configured changes file; without it, changes are unavailable. Streaming alerts remain future work.

## Reasoning and planning

The deterministic pre-triage in `src/ops_assist/triage.py` selects candidates, while `src/ops_assist/agent.py`, `src/ops_assist/models.py` and `src/ops_assist/prompts/investigator.md` configure the model and instruction. ADK runs the model and its tool loop; planning is implicit in model choices, not a guaranteed plan. Explicit planning is future work; incident evaluation is described below.
…
```

Ce document rappelle les limites importantes de chaque sous-système :

- Dans le **raisonnement**, la planification reste implicite dans les choix du modèle : rien ne garantit l'ordre des appels. Ouvrez `src/ops_assist/prompts/investigator.md` : l'étape 3 (`Separate facts (observed in a tool result, with their source) from hypotheses (inferred)`) et l'étape 4 (`If the evidence is not enough, say so and list what is missing`) demandent au modèle de séparer les faits observés des hypothèses et d'expliciter les incertitudes (`unknowns`).
- Dans la **mémoire**, ouvrez `src/ops_assist/memory.py` : la fonction `remember` enregistre le résumé validé d'un rapport dans `reports.jsonl` (après masquage heuristique des secrets), et `list_memories` permet de le relire. Cette conservation sert à retrouver des expériences passées : ce n'est pas un apprentissage qui modifie les poids du modèle. De même, les sessions ADK (en mémoire par défaut, ou dans SQLite si `OPS_ASSIST_SESSION_DB` est défini) conservent l'historique d'une conversation sans entraîner le modèle.
- Dans la **communication entre agents** (section *A2A delegation*), comparez `src/ops_assist/a2a_server.py` et `apps/oncall_assistant/agent.py` : l'assistant d'astreinte délègue la question à travers une frontière HTTP locale via `RemoteA2aAgent`, et le serveur A2A (`to_a2a`) renvoie un `IncidentReport` que le client valide avant de l'afficher.

## Étape 4 — Modifier une observation et observer l'effet

Vous allez modifier une alerte enregistrée pour observer comment un changement dans la perception se répercute sur le tri. Ouvrez le fichier `src/ops_assist/data/incidents/payment-latency/alerts.json` dans un éditeur de texte :

```text
[
  {"id": "ALR-1042", "name": "HighLatencyP95", "service": "payment-api", "severity": "warning",
   "since": "2026-03-12T09:02:00Z", "summary": "p95 latency above 750 ms for 5 minutes"},
  {"id": "ALR-1043", "name": "ErrorRateElevated", "service": "payment-api", "severity": "info",
   "since": "2026-03-12T09:10:00Z", "summary": "5xx rate above 1 % for 5 minutes"}
]
```

Remplacez `"ALR-1042"` par `"ALR-9999"`, enregistrez le fichier, puis relancez le tri et le test de la boucle :

```bash
uv run ops-assist triage
uv run pytest -q tests/test_agent_loop.py
```

**Ce que vous devez voir** :

- Dans la sortie de `triage`, la liste `firing_alert_ids` affiche désormais `"ALR-9999"` à la place de `"ALR-1042"`.
- Le premier test de `tests/test_agent_loop.py` échoue (`1 failed, 4 passed`), car il vérifie que le modèle a bien perçu les identifiants `"ALR-1042"` et `"ALR-1043"`.

Remettez le fichier dans son état d'origine, puis vérifiez que les 5 tests repassent au vert :

```bash
git restore src/ops_assist/data/incidents/payment-latency/alerts.json
uv run pytest -q tests/test_agent_loop.py
```

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist triage` affiche `payment-api`, les alertes `ALR-1042` et `ALR-1043`, et le changement `DEP-2140`.
- [ ] `uv run pytest -q tests/test_agent_loop.py` affiche `5 passed`.
- [ ] Vous savez classer l'émission de `get_alerts` comme **action**, sa réponse comme **perception**, le choix de l'appeler comme **raisonnement**, et la validation du rapport comme **communication**.
- [ ] Vous avez modifié `alerts.json`, observé l'effet sur le tri et le test, puis restauré le fichier (`git status` n'affiche plus aucun fichier modifié).

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |
| `1 failed, 4 passed` sur `test_agent_loop.py` | Vous avez gardé la modification dans `alerts.json` : lancez `git restore src/ops_assist/data/incidents/payment-latency/alerts.json` |
| `No such file or directory` sur `cat docs/architecture.md` | Vérifiez que vous êtes bien dans le dossier `ops-assist` avec `ls` |

## Pour aller plus loin (facultatif)

Cet exercice de conception se fait sur papier, sans modèle ni réseau :

1. Dessinez le schéma des cinq sous-systèmes en remplaçant la source de rejeu (`ReplaySource`) par des sources réelles fictives : Prometheus pour les alertes et les métriques, Loki pour les logs, et un fichier explicite pour les changements. Notez que seul le sous-système de **perception** change de connecteur : les outils exposés à l'agent gardent le même contrat.
2. Prenez quelques minutes pour noter par écrit une limite observée dans cette architecture (par exemple : la validation du format `IncidentReport` ne prouve pas que la cause est exacte) et une question à explorer dans la suite du cours.

## À retenir

- Une enquête traverse cinq sous-systèmes : **perception** (recevoir les observations), **raisonnement** (choisir quoi lire et séparer faits et hypothèses), **action** (appeler un outil), **communication** (produire un rapport structuré) et **mémoire** (conserver des résumés sans réentraîner le modèle).
- Un appel d'outil franchit une frontière dans les deux sens : l'émettre est une action, recevoir son résultat (ou son erreur) est une perception.
- Valider le schéma d'un rapport garantit sa forme, jamais la vérité de ses conclusions : il faut toujours comparer les affirmations aux observations et expliciter les incertitudes.
