# Atelier 14 — Placer une passerelle devant les modèles

> **Cours** : chapitre 30, « La passerelle d'IA ».
> **Durée** : 30 minutes, plus 20 minutes pour l'essai local facultatif.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais pour le parcours principal.

## Ce que vous allez faire

Au chapitre 30, on a vu pourquoi une équipe de production place rarement les clés des fournisseurs d'IA directement dans chaque agent :

- Une **passerelle d'IA** (*AI gateway*, ou proxy) est une porte d'entrée unique placée devant les fournisseurs de modèles. Elle centralise les vraies clés des fournisseurs, les quotas, les budgets et les traces d'appels.
- Un **alias de modèle** est un nom logique (par exemple `ops-primary`) que l'agent demande à la passerelle, sans savoir quel modèle réel répond derrière.
- Une **clé virtuelle** est un jeton créé par la passerelle pour un agent ou une équipe, avec son propre plafond de dépenses et de requêtes par minute. L'agent ne connaît que l'adresse de la passerelle et sa clé virtuelle.
- Un **repli** (*fallback*) consiste à basculer automatiquement vers un second modèle quand le premier est indisponible.

Attention : il existe **deux niveaux de repli indépendants**, et un repli n'est jamais neutre :

```text
┌───────────────────────────┐            ┌──────────────────────────────────────────────┐
│     Agent ops-assist      │            │     Passerelle LiteLLM (127.0.0.1:4000)      │
│                           │            │                                              │
│  Repli côté client (ADK)  │  HTTP /v1  │  Alias : ops-primary                         │
│  sur 429, 500, 502,       │ ─────────► │    ├── 1. Gemini (gemini-2.5-flash-lite)     │
│  503, 504 avant le        │            │    └── 2. Repli proxy -> ops-backup :        │
│  premier fragment         │            │           OpenAI (gpt-4o-mini)               │
└───────────────────────────┘            └──────────────────────────────────────────────┘
```

- **Le repli côté client (ADK)** est géré par `ops-assist` : si un modèle renvoie une erreur HTTP `429`, `500`, `502`, `503` ou `504` **avant** le tout premier fragment de réponse, ADK essaie le modèle suivant de sa liste. En revanche, une erreur de connexion réseau ou une coupure après le premier fragment ne déclenche **pas** ce repli ADK.
- **Le repli côté proxy** est configuré dans la passerelle elle-même (`deploy/litellm/config.yaml`).
- **Conséquences d'un repli** : basculer d'un modèle à un autre peut changer le coût, la latence et le style des réponses. Plus important encore, la passerelle peut envoyer les **mêmes données à un autre fournisseur** (ici, de Google Gemini vers OpenAI) : vous devez toujours vérifier que vos règles de confidentialité autorisent tous les fournisseurs de la chaîne de secours, et garder le repli visible dans vos traces.

| Fichier | Rôle |
|---|---|
| `deploy/litellm/config.yaml` | La configuration de la passerelle LiteLLM (alias, repli, budgets et logs) |
| `src/ops_assist/config.py` | La définition des profils de déploiement, dont le profil `gateway` |
| `src/ops_assist/models.py` | La chaîne de modèles ADK et l'avertissement lors d'un repli côté client |
| `tests/test_gateway.py` | Les tests hors ligne de la configuration, du repli 503 et de l'affichage du modèle |

## Étape 1 — Examiner les profils et la configuration de la passerelle

Depuis la racine du projet, listez d'abord tous les profils connus de `ops-assist` :

```bash
uv run ops-assist profile --list
```

Cette commande affiche chaque profil, l'endroit où tournent les modèles (`location`), les règles de résidence des données (`residency`) et les variables d'environnement requises (`requires`), sans ouvrir aucune connexion réseau.

**Ce que vous devez voir** :

```text
local: Ollama running locally with a tool-capable model. (location: local; residency: Data stays on the configured local host.; requires: none; missing: none)
gemini: Gemini hosted models with a fallback. (location: managed API; residency: Depends on provider and account settings.; requires: GEMINI_API_KEY; missing: GEMINI_API_KEY)
…
mixed: Gemini, OpenAI and Anthropic fallback chain. (location: managed API; residency: Depends on provider and account settings.; requires: GEMINI_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY; missing: GEMINI_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY)
gateway: OpenAI-compatible LiteLLM proxy. (location: gateway; residency: Depends on proxy routing and provider settings.; requires: OPENAI_API_KEY; missing: OPENAI_API_KEY)
vertex: Vertex AI cloud deployment; ADC is also required. (location: dedicated cloud; residency: Depends on configured location and service terms.; requires: VERTEXAI_PROJECT, VERTEXAI_LOCATION; missing: VERTEXAI_PROJECT, VERTEXAI_LOCATION)
…
```

Inspectez maintenant le profil `gateway` en particulier :

```bash
OPS_ASSIST_PROFILE=gateway uv run ops-assist profile
```

**Ce que vous devez voir** :

```text
profile=gateway models=['openai/ops-primary'] fast_models=['openai/ops-primary'] via http://127.0.0.1:4000/v1 incident=payment-latency
Fingerprint: 5de9ce4c68c0a0cf
OPENAI_API_KEY: missing
```

En mode `gateway`, l'agent ne connaît qu'un seul alias (`openai/ops-primary`) et l'adresse locale du proxy (`http://127.0.0.1:4000/v1`). Voyons à quoi correspondent cet alias et son secours dans le fichier de configuration de la passerelle :

```bash
cat deploy/litellm/config.yaml
```

**Ce que vous devez voir** :

```text
# Start the proxy bound to localhost: `litellm --config deploy/litellm/config.yaml --host 127.0.0.1`.
# Without --host, LiteLLM listens on 0.0.0.0 (all interfaces); never expose it without TLS and a master key.
# Proxy credentials are read from the environment; never put values in this file.
model_list:
  - model_name: ops-primary
    litellm_params:
      model: gemini/gemini-2.5-flash-lite
      api_key: os.environ/GEMINI_API_KEY
  - model_name: ops-backup
    litellm_params:
      model: openai/gpt-4o-mini
      api_key: os.environ/OPENAI_PROVIDER_API_KEY
router_settings:
  fallbacks:
    - ops-primary: [ops-backup]
litellm_settings:
  turn_off_message_logging: true
general_settings:
  disable_spend_logs: false
  store_prompts_in_spend_logs: false
  master_key: os.environ/LITELLM_MASTER_KEY
  database_url: os.environ/DATABASE_URL
# Create a virtual key via POST /key/generate with:
# {"models": ["ops-primary", "ops-backup"], "max_budget": 5,
#  "budget_duration": "30d", "rpm_limit": 10, "tpm_limit": 10000}
# Per-key budgets and spend logs require the proxy's PostgreSQL database.
```

Repérez les quatre points clés de ce fichier :

1. **Les deux alias et leurs fournisseurs** : `ops-primary` pointe vers `gemini/gemini-2.5-flash-lite` (Google Gemini), tandis que le secours `ops-backup` pointe vers `openai/gpt-4o-mini` (OpenAI). Ce sont deux fournisseurs distincts, avec des tarifs et des contrats différents.
2. **La règle de repli du proxy** : sous `router_settings.fallbacks`, `ops-primary: [ops-backup]` indique à la passerelle d'essayer `ops-backup` si `ops-primary` échoue.
3. **La protection des contenus dans les logs de dépenses** : `disable_spend_logs: false` active le suivi financier dans la base PostgreSQL, mais `turn_off_message_logging: true` et `store_prompts_in_spend_logs: false` interdisent d'enregistrer le texte des prompts et des réponses dans les callbacks LiteLLM.
4. **Les limites d'une clé virtuelle** : le commentaire en bas du fichier montre le corps JSON envoyé à `POST /key/generate` pour créer une clé virtuelle limitée aux deux alias, à un budget de 5 $ sur 30 jours (`"max_budget": 5`, `"budget_duration": "30d"`), à 10 requêtes par minute (`"rpm_limit": 10`) et à 10 000 tokens par minute (`"tpm_limit": 10000`).

## Étape 2 — Tester le repli ADK et l'affichage du modèle hors ligne

Lancez les tests de la passerelle et du repli côté client sur des modèles simulés :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_gateway.py
```

Cette commande exécute 5 tests sans démarrer de proxy, sans modèle réel et sans clé d'API.

**Ce que vous devez voir** :

```text
.....                                                                    [100%]
…
5 passed, 4 warnings in …s
```

Ouvrez `tests/test_gateway.py` pour voir ce que ces 5 tests démontrent :

- **Repli sur erreur 503 (`test_503_fallback_names_both_models_in_warning`)** : le premier client simulé échoue en `503 Service Unavailable`, le second répond `"answer from b"`, et un avertissement explicite nomme les deux modèles dans les logs (`Model fallback: p/a -> p/b`).
- **Pas de repli sur erreur 400 (`test_non_retriable_error_does_not_log_transition`)** : si la requête elle-même est invalide (`BadRequestError`), ADK ne tente pas le second modèle.
- **Affichage du modèle reçu (`test_cli_shows_provider_reported_model` et `test_investigation_cli_reports_model_versions`)** : la commande `ask` affiche sur `stderr` le champ `model` de la réponse (`Model: actual-backup`), et `investigate` affiche les versions reçues pendant l'enquête (`Models: actual-backup`), ou `unknown` si le fournisseur ne le renseigne pas.

**Attention à un piège important** : si vous interrogez l'agent à travers une passerelle et que la réponse affiche seulement l'alias (`ops-primary`) ou `unknown`, comment savoir quel fournisseur a réellement répondu ? Vous **ne pouvez pas** détecter de façon fiable un repli interne du proxy depuis les seules réponses reçues par le client : pour confirmer quel fournisseur a été appelé, il faut consulter les traces et les logs de dépenses de la passerelle elle-même.

## Étape 3 — Modifier la configuration de la passerelle et vérifier les garde-fous

Le premier test de `tests/test_gateway.py` (`test_gateway_config_and_profile_are_consistent`) vérifie que personne n'a affaibli par erreur la configuration de `deploy/litellm/config.yaml`.

Ouvrez `deploy/litellm/config.yaml` dans votre éditeur de texte :

1. **Adapter un quota de clé virtuelle (exercice sur commentaire)** : à la ligne 24, dans l'exemple commenté `# {"models": ["ops-primary", "ops-backup"], "max_budget": 5, ...}`, voyez comment vous abaisseriez le plafond mensuel à `2` dollars et la limite à `5` requêtes par minute (`"max_budget": 2`, `"rpm_limit": 5`) avant de générer une clé pour un environnement de test.
2. **Tester le garde-fou contre l'enregistrement des prompts** : à la ligne 17, remplacez `turn_off_message_logging: true` par `turn_off_message_logging: false` (comme si quelqu'un activait par erreur l'enregistrement du contenu des messages dans le proxy), enregistrez et relancez le test :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_gateway.py
```

**Ce que vous devez observer** : le test `test_gateway_config_and_profile_are_consistent` échoue immédiatement avec une `AssertionError` sur `config["litellm_settings"]["turn_off_message_logging"] is True`. Les tests automatiques protègent ainsi la configuration de la passerelle contre une fuite accidentelle des prompts dans les logs.

Remettez le fichier dans son état d'origine :

```bash
git restore deploy/litellm/config.yaml
```

Relancez `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_gateway.py` pour vérifier que les 5 tests repassent au vert.

## Vérifier que vous avez réussi

- [ ] Vous avez repéré dans `deploy/litellm/config.yaml` les deux alias (`ops-primary` vers Gemini et `ops-backup` vers OpenAI) et la règle de repli.
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_gateway.py` affiche `5 passed`.
- [ ] Vous savez expliquer pourquoi un repli peut modifier la réponse, la facture et le fournisseur qui reçoit les données, et pourquoi il faut consulter les traces du proxy pour confirmer quel fournisseur a répondu.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `ModuleNotFoundError: Missing dependency No module named 'orjson'. Run pip install 'litellm[proxy]'` | Vous avez lancé la commande `litellm --config ...` de la partie facultative sans installer les extras du serveur proxy : le parcours principal n'en a pas besoin |
| `AssertionError` dans `test_gateway_config_and_profile_are_consistent` | Restaurez le fichier YAML avec `git restore deploy/litellm/config.yaml` |
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |

## Pour aller plus loin : essai local de la passerelle (facultatif)

Ce parcours facultatif démarre réellement le serveur proxy LiteLLM : il exige le paquet `litellm[proxy]`, une base **PostgreSQL** pour les budgets et les logs de dépenses, des clés chez les fournisseurs, et **peut entraîner des frais**.

1. **Préparer l'environnement du proxy hors du dépôt** :
   - Installez `litellm[proxy]` dans un environnement séparé après avoir examiné ses dépendances.
   - Démarrez PostgreSQL et initialisez la base selon la version du proxy installée.
   - Configurez `DATABASE_URL`, `LITELLM_MASTER_KEY`, `GEMINI_API_KEY` et `OPENAI_PROVIDER_API_KEY` pour le processus du proxy, hors du dépôt Git.
   - Démarrez le proxy en l'attachant uniquement à l'interface locale `127.0.0.1` (sans `--host 127.0.0.1`, LiteLLM écoute sur `0.0.0.0`, c'est-à-dire toutes les interfaces réseau : ne l'exposez jamais ainsi sans TLS et sans clé maître) :

   ```bash
   litellm --config deploy/litellm/config.yaml --host 127.0.0.1 --port 4000
   ```

   **Ce que vous devez observer** : le proxy écoute localement sur le port `4000`.
2. **Créer une clé virtuelle pour le client** :
   - Appelez `POST /key/generate` sur le proxy en vous authentifiant avec `LITELLM_MASTER_KEY` et en passant le corps JSON d'exemple du fichier YAML (qui limite les deux alias, le budget sur 30 jours, les requêtes et les tokens par minute).
   - **Ne réutilisez jamais votre vraie clé fournisseur OpenAI comme clé virtuelle du client.** Conservez la clé virtuelle retournée hors du dépôt, puis placez-la dans votre fichier `.env` sur la ligne `OPENAI_API_KEY=...` et réglez `OPS_ASSIST_PROFILE=gateway`.
3. **Appeler l'agent à travers la passerelle** :

   ```bash
   OPS_ASSIST_PROFILE=gateway uv run --env-file .env ops-assist ask "Qu'est-ce que la latence ?"
   ```

   **Ce que vous devez observer** : une réponse sur `stdout` et le modèle déclaré sur `stderr`.
4. **Précautions de confidentialité en production** :
   - `turn_off_message_logging: true` désactive l'enregistrement des contenus dans les callbacks LiteLLM, mais ne lancez **pas** le proxy en mode debug.
   - Vérifiez aussi la configuration des logs de votre hébergeur et les politiques de conservation de chaque fournisseur avant de router des données sensibles. Les métadonnées et les messages peuvent rester visibles ailleurs : ne transmettez que des données autorisées, et mesurez le coût ainsi que la qualité sur un jeu de données fictif avant de modifier une chaîne de production.

## À retenir (et bilan du module 2)

- Une **passerelle d'IA** centralise les clés fournisseurs, les budgets et les quotas derrière une clé virtuelle, tandis que le repli peut se produire côté client (ADK, sur `429/500/502/503/504` avant le premier fragment) ou côté proxy.
- Un **repli** peut changer la facture, la latence, la réponse et le fournisseur qui reçoit vos données : un alias dans la réponse client ne prouve pas qui a répondu, seules les traces du proxy le confirment.
- **Bilan du module 2** : les outils donnent accès aux observations ; MCP les expose au-delà du processus ; les skills décrivent des méthodes ; A2A délègue à un agent ; les rôles définissent les frontières ; la sécurité encadre les actions ; et la passerelle organise les appels aux modèles et leur gouvernance.
