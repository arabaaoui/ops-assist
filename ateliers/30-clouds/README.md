# Atelier 30 — Comparer les profils d'exécution locale, API et cloud

> **Cours** : chapitre 46, « Les clouds pour l'IA ».
> **Durée** : 30 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais pour le parcours principal.

## Ce que vous allez faire

Au chapitre 46, on a vu que le choix de l'endroit où tourne le modèle d'IA engage la confidentialité des données, la latence et la facture. Dans `ops-assist`, les profils de déploiement se répartissent en **quatre grandes familles** :

- **Sur site / local (`local`)** : vous exécutez le modèle sur votre propre matériel (ici avec Ollama). Les données restent sur l'hôte local, sans frais au token, mais la vitesse dépend directement de votre processeur, de votre RAM et de votre GPU.
- **API managée (`managed API` : `gemini`, `openai`, `anthropic`, `mistral`, `openrouter`, `mixed`)** : le modèle est hébergé et mutualisé chez le fournisseur, accessible avec une simple clé d'API.
- **Passerelle (`gateway`)** : une porte d'entrée unique reçoit les requêtes de l'agent et les route vers un ou plusieurs fournisseurs (comme vu à l'atelier 14).
- **Cloud dédié (`dedicated cloud` : `vertex`, `bedrock`, `azure`)** : désigne ici un service d'IA configuré dans **votre propre compte cloud** (Google Cloud Vertex AI, AWS Bedrock, Microsoft Azure). Attention : cela vous donne le contrôle IAM, réseau et contractuel de votre compte cloud, mais **ne garantit ni un matériel physique exclusif ni l'absence de traitement partagé** chez l'hébergeur.

```text
                       ┌──► local          (Ollama sur votre machine)
                       │
Agent ops-assist ──────┼──► managed API    (Gemini, OpenAI, Anthropic, Mistral...)
(OPS_ASSIST_PROFILE)   │
                       ├──► gateway        (Proxy LiteLLM -> fournisseurs)
                       │
                       └──► dedicated cloud (Compte GCP Vertex, AWS Bedrock, Azure)
```

Quelques principes essentiels avant d'inspecter ces profils :

- **La confidentialité** dépend des données envoyées, des contrats signés (notamment le non-réentraînement sur vos données), des logs conservés et des droits d'accès.
- **La résidence des données** (le lieu géographique où elles sont traitées) dépend des régions choisies, du type de déploiement et des règles du fournisseur. **Choisir un profil dans `ops-assist` ne prouve jamais à lui seul que toutes les données restent dans une région donnée.**
- **La latence** additionne le transport réseau, le temps d'attente en file et la vitesse de génération ; **le coût** additionne les tokens, l'infrastructure, le réseau et l'exploitation.

| Fichier | Rôle |
|---|---|
| `src/ops_assist/config.py` | La définition des profils, de leur lieu d'exécution et des variables requises |
| `src/ops_assist/cli.py` | Les commandes `profiles` et `profile`, et la vérification avant tout appel |
| `tests/test_cloud_profiles.py` | Les 19 tests hors ligne des contrats de profils cloud |

## Étape 1 — Lister tous les profils et inspecter les profils cloud

Depuis la racine du projet, affichez la liste complète des profils de déploiement :

```bash
uv run ops-assist profiles
```

Cette commande inspecte les profils hors ligne et indique pour chacun son lieu (`location`), un rappel sur la résidence des données (`residency`), les variables d'environnement requises (`requires`) et celles qui manquent actuellement sur votre poste (`missing`), **sans jamais afficher la valeur d'un secret**.

**Ce que vous devez voir** :

```text
local: Ollama running locally with a tool-capable model. (location: local; residency: Data stays on the configured local host.; requires: none; missing: none)
gemini: Gemini hosted models with a fallback. (location: managed API; residency: Depends on provider and account settings.; requires: GEMINI_API_KEY; missing: GEMINI_API_KEY)
api: Alias of the gemini profile, retained for existing workshops. (location: managed API; residency: Depends on provider and account settings.; requires: GEMINI_API_KEY; missing: GEMINI_API_KEY)
openai: OpenAI hosted model. (location: managed API; residency: Depends on provider and account settings.; requires: OPENAI_API_KEY; missing: OPENAI_API_KEY)
anthropic: Anthropic hosted model. (location: managed API; residency: Depends on provider and account settings.; requires: ANTHROPIC_API_KEY; missing: ANTHROPIC_API_KEY)
mistral: Mistral hosted model. (location: managed API; residency: Depends on provider and account settings.; requires: MISTRAL_API_KEY; missing: MISTRAL_API_KEY)
openrouter: OpenRouter hosted model. (location: managed API; residency: Depends on provider and account settings.; requires: OPENROUTER_API_KEY; missing: OPENROUTER_API_KEY)
mixed: Gemini, OpenAI and Anthropic fallback chain. (location: managed API; residency: Depends on provider and account settings.; requires: GEMINI_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY; missing: GEMINI_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY)
gateway: OpenAI-compatible LiteLLM proxy. (location: gateway; residency: Depends on proxy routing and provider settings.; requires: OPENAI_API_KEY; missing: OPENAI_API_KEY)
vertex: Vertex AI cloud deployment; ADC is also required. (location: dedicated cloud; residency: Depends on configured location and service terms.; requires: VERTEXAI_PROJECT, VERTEXAI_LOCATION; missing: VERTEXAI_PROJECT, VERTEXAI_LOCATION)
bedrock: Bedrock cloud deployment using environment credentials. (location: dedicated cloud; residency: Inference profile may route across regions; check service terms.; requires: AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION_NAME; missing: AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION_NAME)
azure: Azure deployment; deployment name must match the configured model. (location: dedicated cloud; residency: Depends on deployment type, region and service terms.; requires: AZURE_API_KEY, AZURE_API_BASE, AZURE_API_VERSION; missing: AZURE_API_KEY, AZURE_API_BASE, AZURE_API_VERSION)
```

Inspectez maintenant de plus près les profils `vertex` et `azure` :

```bash
OPS_ASSIST_PROFILE=vertex uv run ops-assist profile
OPS_ASSIST_PROFILE=azure uv run ops-assist profile
```

**Ce que vous devez voir** :

```text
profile=vertex models=['vertex_ai/gemini-3.1-flash-lite'] fast_models=['vertex_ai/gemini-3.1-flash-lite'] incident=payment-latency
Fingerprint: 2f32d38b2c33f3c0
VERTEXAI_PROJECT: missing
VERTEXAI_LOCATION: missing
profile=azure models=['azure/gpt-4o'] fast_models=['azure/gpt-4o'] incident=payment-latency
Fingerprint: 648c8b2beb4dab1a
AZURE_API_KEY: missing
AZURE_API_BASE: missing
AZURE_API_VERSION: missing
```

Relevons les variables requises et les particularités des **trois profils cloud** :

| Profil cloud | Modèle configuré par défaut | Variables requises | Point de vigilance sur la résidence et l'accès |
|---|---|---|---|
| **`vertex`** | `vertex_ai/gemini-3.1-flash-lite` | `VERTEXAI_PROJECT`, `VERTEXAI_LOCATION` (+ **ADC**) | **ADC** (*Application Default Credentials*) est la chaîne de recherche d'identifiants de Google Cloud ; elle n'est pas vérifiée hors ligne |
| **`bedrock`** | `bedrock/us.anthropic.claude-3-5-haiku-20241022-v1:0` | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION_NAME` | Le préfixe `us.` désigne un **profil d'inférence inter-régions** AWS : même avec une région choisie dans `AWS_REGION_NAME`, l'appel peut être routé vers d'autres régions américaines |
| **`azure`** | `azure/gpt-4o` | `AZURE_API_KEY`, `AZURE_API_BASE`, `AZURE_API_VERSION` | Le nom du déploiement créé dans votre ressource Azure doit correspondre au nom du modèle (`gpt-4o`) |

Notez également que si vous surchargez directement le modèle avec la variable `OPS_ASSIST_MODELS=...`, `ops-assist` désactive le contrôle des variables du profil, car le modèle choisi à la main peut appartenir à un tout autre fournisseur.

## Étape 2 — Tester le contrôle des variables en passant un paramètre

Voyons comment `ops-assist` réagit lorsqu'une partie seulement de la configuration cloud est fournie, ou lorsqu'on tente d'appeler un modèle mal configuré.

Affichez d'abord le profil `bedrock` en lui passant uniquement une région fictive `AWS_REGION_NAME=eu-west-3` sur la ligne de commande :

```bash
OPS_ASSIST_PROFILE=bedrock AWS_REGION_NAME=eu-west-3 uv run ops-assist profile
```

**Ce que vous devez observer** :

- Le modèle affiché est `bedrock/us.anthropic.claude-3-5-haiku-20241022-v1:0`.
- La ligne `AWS_REGION_NAME` passe de `missing` à `set` (présente), **sans jamais afficher la valeur `eu-west-3`** à l'écran (pour éviter qu'un identifiant ou un secret ne soit capturé dans un partage d'écran ou un log de terminal).
- Les deux autres variables (`AWS_ACCESS_KEY_ID` et `AWS_SECRET_ACCESS_KEY`) restent marquées `missing`.

Essayez maintenant de lancer une question avec le profil `vertex` alors que ses variables manquent :

```bash
OPS_ASSIST_PROFILE=vertex uv run ops-assist ask "Test hors ligne"
```

**Ce que vous devez observer** : la commande s'arrête immédiatement avec un code d'erreur **avant** d'ouvrir la moindre connexion réseau, et indique sur la sortie d'erreur quelles variables manquent (`VERTEXAI_PROJECT`, `VERTEXAI_LOCATION`).

## Étape 3 — Exécuter les tests automatiques des profils cloud

Lancez la suite de tests dédiée aux profils cloud :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_cloud_profiles.py
```

Cette commande vérifie les 19 contrats de configuration pour `vertex`, `bedrock` et `azure`, entièrement hors ligne.

**Ce que vous devez voir** :

```text
...................                                                      [100%]
…
19 passed, 1 warning in …s
```

Ces 19 tests garantissent quatre règles de sécurité et de fiabilité :

1. Chaque profil cloud demande exactement ses variables obligatoires, et refuse une variable remplie uniquement d'espaces (`"  "`).
2. Les quatre commandes qui appellent un modèle (`ask`, `investigate`, `eval run` et `bench`) bloquent l'exécution **avant** tout appel réseau s'il manque une seule variable.
3. La commande `profiles` indique quelles variables manquent (`missing`), mais n'affiche jamais la valeur d'une clé présente dans l'environnement.
4. La classe du modèle vérifie elle aussi les variables juste avant de générer du contenu, au cas où l'agent serait appelé directement depuis du code Python.

Pour synthétiser vos observations, comparez les quatre modes d'exécution selon nos trois critères d'ingénierie :

| Lieu d'exécution | Confidentialité et résidence | Latence typique | Structure de coût |
|---|---|---|---|
| **Local (`local`)** | Données sur la machine locale ; maîtrise totale | Dépend du matériel local (lent sur CPU, rapide sur bon GPU) | 0 € par token ; coût du poste ou du serveur local |
| **API managée (`gemini`, `openai`...)** | Infrastructure partagée du fournisseur ; dépend des options du compte | Faible à moyenne (réseau + file d'attente mutualisée) | Facturation à l'usage (tokens d'entrée et de sortie) |
| **Passerelle (`gateway`)** | Ajoute un point de contrôle interne, mais un repli peut changer de fournisseur | Ajoute un saut réseau local ou interne très court | Coût des tokens fournisseurs + hébergement du proxy et de sa base |
| **Cloud dédié (`vertex`, `bedrock`, `azure`)** | Intégré à l'IAM et aux contrats de votre compte cloud ; vérifier la région et les profils inter-régions | Faible si déployé dans la même région cloud que vos services | Facturation au token dans le compte cloud (ou capacité réservée) |

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist profiles` liste les 12 profils avec leur lieu (`location`) et leurs variables requises.
- [ ] Vous savez citer les variables requises pour `vertex`, `bedrock` et `azure` sans jamais afficher la valeur d'un secret.
- [ ] Vous savez expliquer pourquoi le profil `bedrock` par défaut (`us.anthropic...`) ne garantit pas que les données restent dans une seule région.
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_cloud_profiles.py` affiche `19 passed`.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `Missing required environment variables for profile 'vertex'` | C'est le comportement normal du garde-fou tant que vous n'avez pas configuré de compte cloud |
| `UserWarning: [GEMINI_VIA_LITELLM]` pendant `pytest` | Cet avertissement de la bibliothèque ADK est normal et n'empêche pas les 19 tests de passer |
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |

## Pour aller plus loin : configurer un compte cloud (facultatif)

Si vous disposez déjà d'un compte cloud professionnel ou personnel et souhaitez tester un appel réel (**attention : cette étape utilise le réseau et peut être facturée**), renseignez les variables correspondantes dans votre fichier `.env` (jamais dans un fichier suivi par Git) :

- **Pour Google Cloud (`vertex`)** : renseignez `OPS_ASSIST_PROFILE=vertex`, `VERTEXAI_PROJECT=...` et `VERTEXAI_LOCATION=...` dans `.env`, et configurez **ADC** (*Application Default Credentials*, par exemple avec `gcloud auth application-default login`).
- **Pour AWS (`bedrock`)** : renseignez `OPS_ASSIST_PROFILE=bedrock`, `AWS_ACCESS_KEY_ID=...`, `AWS_SECRET_ACCESS_KEY=...` et `AWS_REGION_NAME=...` (ainsi que `AWS_SESSION_TOKEN=...` si vous utilisez des identifiants temporaires). Vérifiez si vous utilisez un modèle régional ou un profil d'inférence inter-régions.
- **Pour Microsoft Azure (`azure`)** : renseignez `OPS_ASSIST_PROFILE=azure`, `AZURE_API_KEY=...`, `AZURE_API_BASE=...` et `AZURE_API_VERSION=...`. Le nom de votre déploiement Azure doit correspondre à `gpt-4o` ; s'il porte un autre nom, adaptez le profil dans un fichier personnalisé pointé par `OPS_ASSIST_PROFILES_FILE`.

Avant tout appel distant, vérifiez comment confirmer un critère de résidence des données (par exemple « traitement en Union européenne uniquement ») : ne vous fiez pas au seul nom du profil dans le code, mais contrôlez la région exacte de la ressource dans la console cloud, la désactivation du routage inter-régions et l'avenant contractuel de traitement des données (DPA) du fournisseur.

Vous pouvez alors tester une question fictive avec `--env-file .env` :

```bash
OPS_ASSIST_PROFILE=vertex uv run --env-file .env ops-assist ask 'Explain a fictional latency spike.'
```

## À retenir

- On change de lieu d'exécution (local, API managée, passerelle, cloud dédié) avec `OPS_ASSIST_PROFILE`, et `ops-assist` vérifie la présence de chaque variable requise **avant** tout appel réseau, sans jamais afficher les secrets.
- Un profil « cloud dédié » (`vertex`, `bedrock`, `azure`) s'intègre à votre compte cloud, mais ne garantit ni un matériel exclusif ni une région unique (attention aux profils d'inférence inter-régions comme `us.` sur Bedrock).
- Avant d'envoyer des données d'incident à un service cloud, vérifiez toujours ses contrats de confidentialité, la région effective de déploiement, la latence et le coût complet.
