# Atelier 11b — Suivre le cycle de vie d'une tâche A2A

> **Cours** : chapitre 26, « Le cycle de vie d'une tâche A2A ».
> **Durée** : 30 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 26, on a vu que déléguer une enquête à un autre agent via le protocole **A2A** (*Agent-to-Agent*) ne se résume pas à une question suivie d'une réponse immédiate : l'agent distant peut travailler longtemps, demander une précision en cours de route, produire un rapport, ou être annulé.

Voici le vocabulaire du protocole A2A 1.0 utilisé dans cet atelier :

- **Message** : un échange envoyé par le client ou par l'agent. Il contient une ou plusieurs **Part** (des morceaux de texte ou des données structurées JSON).
- **Task** (tâche) : le travail créé et suivi par le serveur A2A, identifié par son `taskId`.
- **Context** (`contextId`) : l'identifiant de conversation qui relie plusieurs échanges ou plusieurs tâches successives autour d'un même sujet.
- **Artifact** (artefact) : un livrable produit par une tâche. Ici, l'artefact nommé `report` contient deux parties : un texte de synthèse et les alertes lues.

Une tâche traverse des états répartis en **trois familles** :

```text
  [États en cours]             [États interrompus]            [États terminaux (immuables)]
  ────────────────             ───────────────────            ─────────────────────────────
     SUBMITTED          ───►     INPUT_REQUIRED        ───►            COMPLETED
         │                  (attend une précision)
         ▼                                                             FAILED
      WORKING           ───►      AUTH_REQUIRED
         │                  (attend une authentification)              CANCELED
         │
         └────────────────────────────────────────────────►            REJECTED
```

Quelques règles essentielles du protocole A2A 1.0 à connaître avant de commencer :

- **Méthodes A2A 1.0** : les méthodes s'appellent `SendMessage`, `SendStreamingMessage`, `GetTask`, `CancelTask` et `SubscribeToTask` (`message/send` et `tasks/get` appartenaient à la version 0.x).
- **Flux continu (`SendStreamingMessage`)** : le serveur ouvre un flux d'événements SSE (*Server-Sent Events*). Normalement, une `Task` ou un `Message` arrive d'abord, suivi des événements d'état et d'artefact, puis le flux se ferme dès que la tâche atteint un état interrompu ou terminal. *(Limite observable dans cette démo : lors de la reprise d'une tâche interrompue, le SDK A2A commence directement le flux par une mise à jour d'état `WORKING`, sans renvoyer d'objet `Task` initial.)* `SubscribeToTask` permet quant à lui de se réabonner au suivi d'une tâche existante.
- **Envoi synchrone ou non bloquant (`SendMessage`)** : par défaut, `SendMessage` attend la fin ou l'interruption de la tâche avant de répondre ; l'option `configuration.returnImmediately=true` permet de rendre la main tout de suite pendant que la tâche continue.
- **Immuabilité et raffinement** : une tâche dans un état terminal (`COMPLETED`, `CANCELED`, etc.) est **immuable** (on ne peut plus la modifier). Pour affiner son résultat, on crée une **nouvelle tâche** avec le même `contextId` et un champ `referenceTaskIds` qui pointe vers la première tâche.
- **Annulation et idempotence** : une tâche en cours (`WORKING`) peut être annulée avec `CancelTask`. Annuler une tâche déjà terminée en `COMPLETED` renvoie l'erreur `TaskNotCancelableError` (`-32002`). En revanche, la spécification A2A indique : *« Cancel Task operations are idempotent »* (répéter l'annulation d'une tâche déjà annulée reste sans effet et renvoie `CANCELED`). Ici, cette idempotence est assurée par la surcharge `LifecycleHandler` de la démo, car le SDK 1.3.0 seul refuse une seconde annulation.
- **Notifications push (webhooks)** : elles permettent au serveur d'avertir un client par requête HTTP sans garder un flux SSE ouvert. En production, elles exigent de valider l'URL contre le SSRF (*Server-Side Request Forgery*, pour empêcher le serveur d'appeler le réseau interne), d'authentifier les notifications et de prévenir leur rejeu. Elles ne sont pas utilisées dans cette démo hors ligne.

| Fichier | Rôle |
|---|---|
| `src/ops_assist/a2a_lifecycle.py` | Le serveur A2A scénarisé en mémoire et le client de démonstration |
| `tests/test_a2a_lifecycle.py` | Les tests hors ligne d'interruption, de raffinement et d'annulation |

## Étape 1 — Lancer et lire le parcours complet

Depuis la racine du projet, lancez la démonstration hors ligne :

```bash
uv run --frozen ops-assist a2a-lifecycle-demo
```

Cette commande démarre une application A2A en mémoire (sans ouvrir de port réseau et sans appeler de modèle) et enchaîne quatre scénarios : une enquête interrompue puis reprise, une tentative d'annulation après coup, un raffinement, et l'annulation d'une enquête lente.

**Ce que vous devez voir** :

```text
State: TASK_STATE_SUBMITTED
State: TASK_STATE_WORKING — Investigating payment latency.
State: TASK_STATE_INPUT_REQUIRED — Which time window?
State: TASK_STATE_WORKING — Investigating payment latency.
Artifact: report
State: TASK_STATE_COMPLETED
GetTask: TASK_STATE_COMPLETED
CancelTask completed: TaskNotCancelableError (-32002)
State: TASK_STATE_SUBMITTED
State: TASK_STATE_WORKING — Investigating payment latency.
Artifact: report
State: TASK_STATE_COMPLETED
Refinement: new task in the same context
Slow investigation: TASK_STATE_WORKING
CancelTask: TASK_STATE_CANCELED
CancelTask repeated: TASK_STATE_CANCELED
Dispatcher task is not running. Cannot wait for event dispatch.
```

Lisez ces lignes dans l'ordre pour suivre les quatre étapes du cycle de vie :

1. **Interruption et reprise (lignes 1 à 6)** :
   - Le client demande *« Why is payment slow? »*. La tâche passe par `TASK_STATE_SUBMITTED`, puis `TASK_STATE_WORKING`, puis s'arrête sur `TASK_STATE_INPUT_REQUIRED — Which time window?`. Le premier flux SSE se ferme alors.
   - Le client répond *« last 30 minutes »* en rappelant le même `taskId` et le même `contextId`. La même tâche reprend directement en `TASK_STATE_WORKING`, produit l'artefact `report`, et se termine en `TASK_STATE_COMPLETED`.
2. **Immuabilité d'une tâche terminée (lignes 7 et 8)** :
   - `GetTask` confirme que la tâche est bien conservée à l'état `TASK_STATE_COMPLETED`.
   - `CancelTask` sur cette tâche terminée est refusé avec `TaskNotCancelableError (-32002)`.
3. **Raffinement dans le même contexte (lignes 9 à 13)** :
   - Pour affiner le rapport (*« Refine the report »*), le client ne réutilise pas l'ancien `taskId` : il envoie le même `contextId` et place l'ancien identifiant dans `referenceTaskIds`. Une **nouvelle tâche** démarre (`SUBMITTED` -> `WORKING` -> `Artifact: report` -> `COMPLETED`).
4. **Annulation d'une enquête longue et idempotence (lignes 14 à 16)** :
   - Le client lance *« slow investigation »*. Comme le transport en mémoire (`ASGITransport`) met les flux SSE en tampon jusqu'à leur fermeture, le client utilise ici `SendMessage` non bloquant (`returnImmediately: True`) avant d'annuler.
   - Dès que la tâche est en `TASK_STATE_WORKING`, un premier `CancelTask` la passe à `TASK_STATE_CANCELED`. Un second `CancelTask` répété renvoie exactement le même état `TASK_STATE_CANCELED`.

*(La dernière ligne, un message du gestionnaire interne du kit A2A, est normale : elle apparaît à la fermeture du programme.)*

## Étape 2 — Examiner l'interruption, l'immuabilité et le raffinement

Lancez le premier test ciblé de la suite A2A :

```bash
uv run --frozen pytest -q tests/test_a2a_lifecycle.py::test_lifecycle_offline
```

Cette commande exécute le test `test_lifecycle_offline`, qui interdit tout accès socket réseau et vérifie chaque message JSON-RPC échangé.

**Ce que vous devez voir** :

```text
.                                                                        [100%]
1 passed in …s
```

Ouvrez `tests/test_a2a_lifecycle.py` (lignes 25 à 62) pour voir ce que ce test vérifie pas à pas :

- Le premier flux se ferme bien sur `TASK_STATE_INPUT_REQUIRED` avec le texte `"Which time window?"`.
- La reprise transmet `task_id=task_id` et `context_id=context_id` : elle renvoie l'artefact `report` composé de deux parties (`parts[0]["text"]` pour le texte et `parts[1]["data"]["alerts"]` pour les alertes structurées).
- Si le client tente d'envoyer un nouveau `SendMessage` en réutilisant le `task_id` d'une tâche déjà `COMPLETED` (lignes 49 à 54), le serveur refuse de modifier la tâche terminée avec le code d'erreur `-32004`.
- Le raffinement (lignes 55 à 61) crée une tâche avec un nouvel `id` (`new["id"] != task_id`), le même `contextId`, et l'historique contient `"referenceTaskIds": [task_id]`, tandis que la tâche initiale reste intacte.

## Étape 3 — Examiner l'annulation et le stockage des tâches

Lancez maintenant le test dédié à l'annulation :

```bash
uv run --frozen pytest -q tests/test_a2a_lifecycle.py::test_cancel_and_repeat
```

Ce test démarre l'enquête lente en mode non bloquant, attend qu'elle atteigne `TASK_STATE_WORKING`, appelle deux fois `CancelTask`, puis vérifie l'état final avec `GetTask`.

**Ce que vous devez voir** :

```text
.                                                                        [100%]
1 passed in …s
```

Posez-vous la question suivante : dans `src/ops_assist/a2a_lifecycle.py` (ligne 130), le serveur utilise `InMemoryTaskStore()`, qui garde les tâches dans la mémoire vive du processus. **Que se passerait-il si le serveur redémarrait et perdait son stockage en mémoire au milieu d'une enquête ?**

- Un client qui répondrait à une question `INPUT_REQUIRED` en fournissant son `taskId` recevrait une erreur « tâche introuvable » : l'enquête interrompue ne pourrait pas reprendre.
- `GetTask` et `CancelTask` ne retrouveraient plus les tâches en cours ou terminées.
- C'est pourquoi, en production, un serveur A2A qui gère des tâches longues ou interrompues doit persister son `TaskStore` dans une base de données plutôt qu'en mémoire vive.

## Étape 4 — Modifier l'agent scénarisé et observer l'effet

Voyons comment le serveur décide de passer en `TASK_STATE_INPUT_REQUIRED`. Ouvrez `src/ops_assist/a2a_lifecycle.py` dans votre éditeur de texte et regardez les lignes 84 à 87 :

```python
        elif question == "why is payment slow?":
            await updater.requires_input(
                updater.new_agent_message([Part(text="Which time window?")])
            )
```

Remplacez `"Which time window?"` par `"Which service and time window?"` à la ligne 86, enregistrez le fichier, puis relancez la démo :

```bash
uv run --frozen ops-assist a2a-lifecycle-demo
```

**Ce que vous devez voir** : la troisième ligne de la sortie affiche maintenant `State: TASK_STATE_INPUT_REQUIRED — Which service and time window?`, et tout le reste du parcours se déroule jusqu'au bout.

Faites maintenant une seconde expérience : toujours à la ligne 84 de `src/ops_assist/a2a_lifecycle.py`, remplacez `"why is payment slow?"` par `"question sans fenetre"`, enregistrez et relancez `uv run --frozen ops-assist a2a-lifecycle-demo`.

**Ce que vous devez observer** : comme la question initiale du client (`"Why is payment slow?"`) ne déclenche plus la demande de précision, l'agent lit directement les alertes et termine la première tâche en `TASK_STATE_COMPLETED` sans passer par `TASK_STATE_INPUT_REQUIRED`. La vérification `check(first[-1]["status"]["state"] == "TASK_STATE_INPUT_REQUIRED", "lifecycle invariant failed")` de la démo échoue aussitôt avec `RuntimeError: lifecycle invariant failed`.

Remettez le fichier dans son état d'origine :

```bash
git restore src/ops_assist/a2a_lifecycle.py
```

Relancez `uv run --frozen ops-assist a2a-lifecycle-demo` pour vérifier que tout est revenu à la normale.

## Ce que cette démo n'est pas

Cette démonstration isole uniquement la mécanique du protocole A2A :

- L'agent `LifecycleExecutor` est **scénarisé**, sans aucun modèle d'IA, et n'expose que l'outil de lecture `get_alerts`.
- Le stockage des tâches (`InMemoryTaskStore`) est **en mémoire** et disparaît dès l'arrêt du processus.
- Il n'y a ni notifications push ni authentification. Pour la protection par jeton Bearer et le véritable enquêteur ADK exposé en A2A, reportez-vous à l'[atelier 11](../11-a2a/README.md).

## Vérifier que vous avez réussi

- [ ] `uv run --frozen ops-assist a2a-lifecycle-demo` affiche les états `SUBMITTED`, `WORKING`, `INPUT_REQUIRED`, `COMPLETED` et `CANCELED`.
- [ ] Les deux tests `test_lifecycle_offline` et `test_cancel_and_repeat` passent au vert.
- [ ] Vous savez expliquer pourquoi on ne modifie pas une tâche `COMPLETED` et comment on utilise `contextId` + `referenceTaskIds` pour raffiner un résultat.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `RuntimeError: lifecycle invariant failed` | Vous avez modifié la logique des états dans `src/ops_assist/a2a_lifecycle.py` : restaurez le fichier avec `git restore src/ops_assist/a2a_lifecycle.py` |
| `Dispatcher task is not running. Cannot wait for event dispatch.` | Ce message sur `stderr` à la fin de la démo est normal : la commande a réussi si la dernière ligne sur `stdout` est `CancelTask repeated: TASK_STATE_CANCELED` |
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |

## Pour aller plus loin

Si vous souhaitez inspecter comment l'idempotence de `CancelTask` est garantie même lorsque deux requêtes d'annulation arrivent exactement en même temps, lisez les tests `test_concurrent_cancel` et `test_cancel_race_recovers_only_canceled` à la fin de `tests/test_a2a_lifecycle.py` (lignes 150 à 219), puis exécutez tout le fichier de test :

```bash
uv run --frozen pytest -q tests/test_a2a_lifecycle.py
```

## À retenir

- Une tâche A2A passe par des états **en cours** (`SUBMITTED`, `WORKING`), **interrompus** (`INPUT_REQUIRED`, `AUTH_REQUIRED`) et **terminaux** (`COMPLETED`, `FAILED`, `CANCELED`, `REJECTED`).
- Une tâche terminée est **immuable** : on reprend une tâche `INPUT_REQUIRED` avec son `taskId`, mais on raffine une tâche `COMPLETED` en créant une nouvelle tâche dans le même `contextId` avec `referenceTaskIds`.
- L'annulation (`CancelTask`) d'une tâche en cours est **idempotente**, tandis qu'annuler une tâche déjà `COMPLETED` renvoie `TaskNotCancelableError` (`-32002`).
