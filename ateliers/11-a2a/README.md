# Atelier 11 — Déléguer une enquête à un autre agent avec A2A

> **Cours** : chapitre 25, « A2A : quand un agent parle à un agent ».
> **Durée** : 30 à 40 minutes, plus 15 minutes pour la partie facultative.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais (sauf pour l'essai facultatif avec un serveur réel).

## Ce que vous allez faire

Au chapitre 25, on a vu qu'un agent n'a pas toujours besoin de tout faire lui-même : avec le protocole **A2A (Agent-to-Agent)**, un agent client (ici l'assistant d'astreinte `oncall_assistant`) peut confier une question d'incident à un autre agent (`ops_assist`) au moyen de messages. L'agent destinataire choisit lui-même comment mener l'enquête et renvoie son rapport final. Dans cet atelier, vous allez inspecter la carte d'identité publiée par l'agent enquêteur, modifier ses paramètres pour voir comment s'annonce l'authentification, puis exécuter et lire un aller-retour complet entre les deux agents hors ligne.

Quelques notions à connaître avant de commencer :

- **La carte d'agent (*Agent Card*)** est la fiche publique de l'agent serveur : elle annonce son nom, son adresse (`url`), ses formats et ses compétences aux clients, ainsi que le mécanisme d'authentification s'il est configuré. Attention : la carte ne fait qu'annoncer la règle ; c'est le serveur qui contrôle réellement le jeton secret à chaque requête.
- **Une compétence de carte A2A (`skills`)** annonce un service complet proposé aux autres agents (ici `investigate`, mener une enquête). Ne la confondez pas avec les *skills* internes vus au chapitre précédent, qui sont des fiches de méthode lues par un agent pour guider son propre raisonnement.
- **Une tâche (*task*)** représente le travail confié à l'agent distant et son état d'avancement (par exemple terminé : `TASK_STATE_COMPLETED`). Son résultat final est livré dans un **artefact**, c'est-à-dire un document structuré produit par la tâche, distinct des messages de suivi. Les sessions des deux agents restent séparées : seules les informations transmises dans les messages sont partagées.

Les protocoles **MCP** et **A2A** répondent à deux besoins complémentaires, et un agent appelé via A2A peut très bien utiliser MCP en interne pendant sa tâche pour lire ses outils d'observation :

| | MCP | A2A |
|---|---|---|
| **Demande** | Appeler un outil précis | Déléguer une question |
| **Découverte** | Liste d'outils et paramètres | Carte et compétences de l'agent |
| **Décision** | Le client pilote les appels | L'agent distant conduit son enquête |
| **Ici** | Lecture des observations sur stdio | Enquête via HTTP local (`127.0.0.1`) |

| Fichier | Rôle |
|---|---|
| `src/ops_assist/a2a_server.py` | Crée la carte A2A, protège les routes par jeton et expose l'enquêteur en lecture seule |
| `apps/oncall_assistant/agent.py` | L'agent d'astreinte client, qui délègue la question et valide le rapport reçu |
| `tests/test_a2a.py` | Les tests hors ligne de l'aller-retour entre les deux agents |

## Étape 1 — Examiner la carte de l'agent

Depuis la racine du projet, affichez la carte générée pour le port local `8000` :

```bash
uv run python - <<'PY'
from ops_assist.a2a_server import build_card
print(build_card(8000))
PY
```

**Ce que vous devez voir** :

```text
name: "ops_assist"
description: "Investigates incidents using alerts, metrics, logs and changes."
supported_interfaces {
  url: "http://127.0.0.1:8000/"
  protocol_binding: "JSONRPC"
  protocol_version: "1.0"
}
version: "1.0.0"
capabilities {
  streaming: true
}
default_input_modes: "text/plain"
default_output_modes: "text/plain"
skills {
  id: "investigate"
  name: "Investigate an incident"
  description: "Investigate an incident question and return a sourced report."
  tags: "incident"
  tags: "investigation"
  examples: "Why is payment slow?"
}
```

Comment lire cette carte :

- Le champ `url` dans `supported_interfaces` est celui qui permet au client de connaître l'adresse du serveur (`http://127.0.0.1:8000/`) et le protocole utilisé (`JSONRPC`). Le serveur écoute uniquement sur l'interface locale (`127.0.0.1`).
- `default_input_modes` et `default_output_modes` indiquent que les échanges se font en texte (`text/plain`).
- Le bloc `skills` annonce la compétence `investigate`, avec un exemple de question (`"Why is payment slow?"`).

## Étape 2 — Modifier l'appel pour annoncer un port différent et un jeton

Relancez la commande en changeant le port à `9000` et en passant un jeton fictif `token="secret-demo"` à `build_card` :

```bash
uv run python - <<'PY'
from ops_assist.a2a_server import build_card
print(build_card(9000, token="secret-demo"))
PY
```

**Ce que vous devez voir** : dans `supported_interfaces`, l'adresse `url` passe à `"http://127.0.0.1:9000/"`, et deux nouveaux blocs `security_schemes` et `security_requirements` apparaissent avec `scheme: "bearer"`. Remarquez que la valeur `"secret-demo"` n'apparaît nulle part dans la carte : la carte reste publique pour indiquer aux clients *comment* s'authentifier (`Authorization: Bearer <jeton>`), sans jamais divulguer le secret.

## Étape 3 — Suivre la délégation complète sans modèle réel

Lancez maintenant la suite de tests A2A :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_a2a.py
```

**Ce que vous devez voir** :

```text
.................                                                        [100%]
…
17 passed, 2 warnings in …s
```

*(Les deux avertissements signalent une méthode dépréciée interne à la bibliothèque ADK ; vous pouvez les ignorer.)*

Ces 17 tests exécutent l'aller-retour complet en mémoire (via un transport ASGI `httpx`), sans serveur externe, sans réseau et sans modèle réel :

1. Le client télécharge la carte sur `/.well-known/agent-card.json`, puis envoie la question `"Why is payment slow?"` via la méthode JSON-RPC `SendStreamingMessage`.
2. L'agent distant reçoit cette question : son modèle scripté choisit d'appeler l'outil `get_alerts` (sans arguments) sur le jeu de données enregistré `payment-latency`, puis construit un rapport sourcé (`replay:payment-latency/alerts`). Comparez les deux niveaux : le client délègue une question en langage naturel (`"Why is payment slow?"`), tandis que l'agent distant traduit cette enquête en appels d'outils précis (`get_alerts()`).
3. Le test vérifie que la tâche se termine à l'état `TASK_STATE_COMPLETED`, que le rapport final figure dans un artefact, et que les requêtes sans jeton ou avec un mauvais jeton sont refusées (`401 Unauthorized`).

## Étape 4 — Lire le code du serveur et du client

Affichez le code des deux côtés de la communication :

```bash
cat src/ops_assist/a2a_server.py
cat apps/oncall_assistant/agent.py
```

**Ce que vous devez voir** (extrait) :

```text
"""Expose the investigator through the ADK A2A application."""
…
def create_app(port: int = 8000, agent=None):
    """Create the A2A ASGI application; allow injection for offline tests."""
    raw = os.environ.get("OPS_ASSIST_A2A_TOKEN")
…
    app = to_a2a(agent, agent_card=build_card(port, token=token))
    if token:
        app.add_middleware(BearerMiddleware, token=token)
    return app
…
"""Delegate once to an A2A investigator and validate its untrusted result."""
…
class OnCallAssistant(BaseAgent):
    """Validate the completed remote output before returning any remote text."""

    timeout_seconds: float = 120.0
…
            try:
                report = IncidentReport.model_validate_json(text)
            except ValidationError as exc:
                # Do not echo untrusted text or validation input in the error.
                raise ValueError(
                    "remote agent returned an invalid report: "
                    f"{exc.error_count()} validation error(s)"
                ) from exc
```

Observez comment chaque côté se protège :

- **Côté serveur (`src/ops_assist/a2a_server.py`)** : `to_a2a` expose l'enquêteur. La fonction `protect` désactive systématiquement les écritures et retire l'outil `rollback_deployment` : un appel A2A s'exécute toujours en lecture seule. Si `OPS_ASSIST_A2A_TOKEN` est défini, `BearerMiddleware` exige l'en-tête `Authorization: Bearer <jeton>` sur tous les appels, tout en laissant la carte publique accessible en `GET /.well-known/agent-card.json` (et si le jeton est défini mais vide, le serveur refuse de démarrer plutôt que de désactiver l'authentification en silence).
- **Côté client (`apps/oncall_assistant/agent.py`)** : l'assistant d'astreinte enveloppe `RemoteA2aAgent` sans utiliser de deuxième modèle, avec un délai total de 120 secondes par défaut (`OPS_ASSIST_A2A_TIMEOUT`). Il considère la réponse de l'agent distant comme **non fiable** : il vérifie que la tâche est terminée (`TASK_STATE_COMPLETED`), que la taille ne dépasse pas 64 Kio, que le JSON respecte le schéma `IncidentReport` et que toute cause affirmée s'appuie sur une vraie observation (`check_observation_support`). Si un agent distant renvoie une réponse incomplète (par exemple `{"summary": "incomplete"}` sans statut ni faits sourcés), le client refuse de conclure et lève une erreur claire sans recopier le texte non fiable.

## Vérifier que vous avez réussi

- [ ] Vous savez nommer le champ de la carte qui indique l'adresse du serveur au client (`supported_interfaces[0].url`).
- [ ] Vous avez vu apparaître `security_schemes` dans la carte en ajoutant `token="secret-demo"` à `build_card`.
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_a2a.py` affiche `17 passed`.
- [ ] Vous savez expliquer la différence entre MCP (appeler un outil) et A2A (déléguer une enquête complète), et comment le client valide le rapport reçu.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `ModuleNotFoundError: No module named 'ops_assist'` | Lancez bien la commande avec `uv run python ...` depuis la racine du projet |
| `SyntaxError` sur le bloc `python - <<'PY'` | Vérifiez que la ligne `PY` finale est seule sur sa ligne, sans espace devant |
| `error: No pyproject.toml found` | Placez-vous à la racine du projet avec `cd ops-assist` |

## Pour aller plus loin : lancer le serveur A2A et protéger les appels (facultatif)

Cette étape facultative utilise votre modèle configuré dans `.env` (voir l'[atelier 01](../01-premier-appel/README.md)) et peut nécessiter son service ou entraîner des frais chez un fournisseur hébergé.

1. **Pour protéger vos appels locaux par un jeton**, ajoutez dans votre fichier `.env` une ligne `OPS_ASSIST_A2A_TOKEN=votre-secret-long` (ne l'écrivez jamais dans un fichier suivi par Git). Sans cette variable, le serveur local n'exige pas d'authentification. Vous pouvez aussi régler le délai maximal en secondes avec `OPS_ASSIST_A2A_TIMEOUT` (120 par défaut) et l'URL de la carte avec `OPS_ASSIST_A2A_CARD_URL`.
2. **Dans un premier terminal**, démarrez le serveur A2A :
   ```bash
   uv run --env-file .env ops-assist a2a-serve --port 8000
   ```
   **Ce que vous devez voir** : le serveur annonce qu'il écoute sur `http://127.0.0.1:8000`.
3. **Dans un second terminal** (toujours à la racine du projet), lancez l'interface web d'ADK :
   ```bash
   uv run --env-file .env adk web apps
   ```
   Ouvrez l'adresse locale affichée dans votre navigateur, sélectionnez `oncall_assistant`, puis posez la question : « Pourquoi le paiement est-il lent ? ». L'assistant délègue l'enquête au serveur A2A et affiche le rapport validé.
4. **Arrêtez les deux processus** en appuyant sur `Ctrl+C` dans chacun des deux terminaux.

**Limites à retenir pour un déploiement partagé** : ce serveur écoute uniquement sur la boucle locale (`127.0.0.1`) et conserve les tâches en mémoire (un redémarrage les efface). Pour exposer un agent A2A à distance en entreprise, il faut placer devant lui un reverse proxy avec chiffrement TLS, réécrire l'adresse publiée dans la carte, et prévoir la persistance des tâches ainsi que la rotation des jetons.

## À retenir

- **A2A** délègue une question entière à un autre agent qui mène sa propre enquête, alors que **MCP** appelle un outil individuel ; les deux peuvent se combiner (un agent A2A peut utiliser MCP en interne).
- La **carte d'agent** est publique et annonce l'adresse, les compétences (`investigate`) et le mode d'authentification, mais c'est le serveur qui contrôle le jeton `Bearer` et force le mode lecture seule.
- Une réponse venue d'un autre agent reste une donnée non fiable : le client doit imposer un délai maximal et valider le format ainsi que les preuves du rapport avant de le présenter.
