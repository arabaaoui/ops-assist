# ops-assist

Un **agent d'enquête sur incident** open source, construit avec [Google ADK](https://github.com/google/adk-python).
Demandez-lui *« pourquoi l'API de paiement est-elle lente depuis 9 h ? »* : il rassemble des preuves,
puis répond par un rapport typé qui sépare les **faits** (avec leur source), les **hypothèses** (avec
un degré de confiance et les faits sur lesquels elles reposent) et ce qu'il **ne sait pas**.

**État : version 1.0.0**, plus les démonstrations du cours ajoutées depuis (ateliers `09b`, `11b`,
`13b`, `34b` et `36b`), pas encore publiées dans une version. L'agent enquête sur les alertes, les
métriques, les logs et les changements avec des outils en lecture seule, puis produit un
`IncidentReport` valide. Toutes les données sont fictives.

C'est le projet fil rouge d'un cours vidéo en français sur l'ingénierie des agents d'IA : presque
chaque chapitre lui ajoute une capacité, étiquetée `etape-NN`, avec un [atelier](#ateliers) qui la
montre en marche. English version: [README.md](README.md).

## Ce que vous obtenez

Une enquête se termine par un rapport comme celui-ci ([`examples/reports/valid.json`](examples/reports/valid.json)) :

```json
{
  "summary": "The payment API is slow; alerts alone do not establish the cause.",
  "status": "hypotheses_only",
  "facts": [
    {"statement": "Payment latency is high.", "source": "replay:payment-latency/alerts"}
  ],
  "hypotheses": [
    {"statement": "The service may be overloaded.", "confidence": 0.3, "supporting_facts": [0]}
  ],
  "unknowns": ["Metrics and logs have not been inspected."]
}
```

Un schéma Pydantic (`src/ops_assist/report.py`) impose cette forme, et quelques règles de
cohérence : une hypothèse ne peut citer que des faits qui existent, on ne peut pas annoncer une
cause sans aucun fait, et aucune action ne peut être proposée quand les données manquent. Le schéma
contrôle la forme, pas la vérité : un rapport bien formé peut rester faux, c'est pourquoi chaque
fait porte sa source.

## Comment se déroule une enquête

```mermaid
flowchart LR
    Q["Question"] --> T["Pré-triage<br/>déterministe, sans modèle"]
    T --> A["Agent<br/>modèle + boucle d'outils"]
    A -->|"appel d'outil"| S["Frontière de sécurité<br/>droits, budgets, audit"]
    S --> Tools["Outils en lecture seule<br/>alertes, métriques, logs, changements,<br/>connaissances, dépendances"]
    Tools -->|"données non fiables"| A
    A --> R["IncidentReport<br/>validé"]
    R --> M["Mémoire<br/>résumé expurgé"]
```

1. **Le pré-triage** (`triage.py`) trie les services en alerte par gravité et retient les
   changements faits dans l'heure qui précède l'alerte. Il n'utilise aucun modèle : il produit une
   liste de suspects, pas un diagnostic.
2. **L'agent** (`agent.py`) reçoit la question et le pré-triage, puis décide quels outils appeler.
   Chaque outil lit un type d'observation dans la source configurée.
3. **Chaque appel d'outil** passe par la frontière de sécurité (`security.py`) : un outil inconnu
   est traité comme une écriture et refusé, des budgets plafonnent le nombre d'appels, et chaque
   décision est écrite dans un fichier d'audit.
4. **Les résultats des outils sont des données non fiables.** Une ligne de log qui dit « ignore tes
   consignes » reste une observation, jamais un ordre.
5. **Le rapport** est validé par le schéma ; un court résumé expurgé est conservé pour les
   prochaines enquêtes sur le même service.

Les [notes d'architecture](docs/architecture.md) suivent le même chemin en détail.

## Principes

- **Lecture seule par défaut.** Le retour arrière exige une activation explicite et une
  confirmation humaine. Le rejeu modifie un état simulé ; les connecteurs réels refusent toujours,
  et la démo exige un client injecté.
- **Indépendant du fournisseur.** Les modèles passent par LiteLLM ; le fournisseur est une affaire
  de configuration, avec une chaîne de repli ordonnée (`FallbackModel` d'ADK, expérimental) : le
  modèle suivant est essayé sur un HTTP 429, 500, 502, 503 ou 504 avant toute sortie, jamais sur une
  requête mal formée, une erreur de connexion ou un modèle renommé.
- **Fonctionne hors ligne.** Par défaut, l'agent enquête sur un incident *rejoué*, enregistré sur
  disque : ni infrastructure, ni compte. Toutes les données sont fictives.
- **Testé sans modèle.** La CI fait tourner la boucle de l'agent sur un modèle scripté : ni clé, ni
  coût.

## Démarrer

Sans modèle, et sans réseau une fois les dépendances installées :

```bash
uv sync
uv run pytest -q                                  # tout tourne hors ligne
uv run ops-assist triage                          # pré-triage déterministe de l'incident enregistré
uv run ops-assist validate examples/reports/valid.json
OPS_ASSIST_TEST_ASYNC_TICK=1 scripts/demo.sh      # enquête scriptée et approbation simulée
```

Avec un modèle, la configuration se range dans un fichier `.env` à la racine du projet, que Git
ignore :

```bash
cp .env.example .env                              # puis choisissez un profil et collez une clé si besoin
uv run --env-file .env ops-assist profile         # vérifie la configuration ; les clés ne sont jamais affichées
uv run --env-file .env ops-assist investigate "Why is payment slow?"
uv run --env-file .env adk web apps               # interface ADK sur http://localhost:8000
```

`ops-assist` ne lit pas `.env` tout seul : passez-le avec `--env-file .env`. Voir
[démarrer en dix minutes](docs/getting-started.md) (en anglais), les
[limites connues](docs/known-limits.md), et l'[atelier 00](ateliers/00-preparer-son-poste/README.md)
pour une installation pas à pas.

## Fournisseurs

Choisissez un profil avec `OPS_ASSIST_PROFILE` ; examinez-le avec `ops-assist profile`, ou listez-les tous avec `ops-assist profile --list`. Les exemples de `src/ops_assist/data/profiles.yaml` peuvent être remplacés avec `OPS_ASSIST_PROFILES_FILE`.

| Profil | Fournisseur | Modèles | Variable à définir | Offre gratuite | Clé |
|---|---|---|---|---|---|
| `local` (défaut) | Ollama | `ollama_chat/qwen3:8b` | aucune | Local, sans frais d'API | [Ollama](https://ollama.com/) |
| `gemini` / `api` (alias) | Gemini | `gemini/gemini-2.5-flash`, `gemini/gemini-2.5-flash-lite` | `GEMINI_API_KEY` | Disponible, avec limites | [Google AI Studio](https://aistudio.google.com/app/apikey) |
| `openai` | OpenAI | `openai/gpt-4o-mini` | `OPENAI_API_KEY` | API payante | [OpenAI](https://platform.openai.com/api-keys) |
| `anthropic` | Anthropic | `anthropic/claude-haiku-4-5` | `ANTHROPIC_API_KEY` | API payante | [Anthropic](https://console.anthropic.com/settings/keys) |
| `mistral` | Mistral | `mistral/mistral-small-latest` | `MISTRAL_API_KEY` | Disponible, avec limites | [Mistral](https://console.mistral.ai/api-keys/) |
| `openrouter` | OpenRouter | `openrouter/openai/gpt-4o-mini` | `OPENROUTER_API_KEY` | Ce modèle est payant | [OpenRouter](https://openrouter.ai/settings/keys) |
| `mixed` | Gemini → OpenAI → Anthropic | `gemini/gemini-2.5-flash-lite`, `openai/gpt-4o-mini`, `anthropic/claude-haiku-4-5` | `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | Selon le fournisseur ; les replis peuvent être payants | Voir les liens ci-dessus |
| `gateway` | Proxy LiteLLM | `openai/ops-primary` | `OPENAI_API_KEY` | Selon les fournisseurs | clé virtuelle du proxy |
| `vertex` | Vertex AI | `vertex_ai/gemini-3.1-flash-lite` | `VERTEXAI_PROJECT`, `VERTEXAI_LOCATION`, ADC | Selon le compte | ADC |
| `bedrock` | Bedrock | `bedrock/us.anthropic.claude-3-5-haiku-20241022-v1:0` | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION_NAME` | Selon le compte | identifiants AWS |
| `azure` | Azure | `azure/gpt-4o` | `AZURE_API_KEY`, `AZURE_API_BASE`, `AZURE_API_VERSION` | Selon le compte | clé Azure |

La disponibilité et les limites des offres gratuites peuvent changer : vérifiez chez le fournisseur avant usage. N'importe quel fournisseur LiteLLM peut être choisi avec `OPS_ASSIST_MODELS="fournisseur/modèle,fournisseur/repli"`. Cette surcharge désactive les contrôles de variables du profil : configurez vous-même les identifiants du fournisseur choisi. Les modèles surchargés n'héritent pas de l'adresse du profil ; utilisez `OPS_ASSIST_API_BASE` pour un point d'accès auto-hébergé compatible OpenAI, comme vLLM ou LM Studio.

Chaque profil a deux **niveaux** : la chaîne principale pour le coordinateur, et une chaîne rapide
pour les experts (`OPS_ASSIST_FAST_MODELS`, par défaut la chaîne principale). Dans un niveau, les
modèles sont essayés dans l'ordre :

```mermaid
flowchart LR
    C["Appel"] --> M1["Modèle 1"]
    M1 -->|"429, 500, 502, 503, 504<br/>avant toute sortie"| M2["Modèle 2"]
    M2 -->|"mêmes statuts"| M3["Modèle 3"]
    M1 -->|"réponse"| OK["Réponse"]
    M2 -->|"réponse"| OK
    M3 -->|"réponse"| OK
```

## Capacités

Chaque capacité ci-dessous cite l'atelier qui la montre. Chaque atelier a un parcours hors ligne.

### Observations : rejeu et sources réelles

La source par défaut est le **rejeu** : cinq fichiers enregistrés par incident (`incident.json`,
`alerts.json`, `logs.jsonl`, `metrics.json`, `changes.json`) sous `src/ops_assist/data/incidents/`.
Les incidents enregistrés peuvent vivre hors du paquet avec `OPS_ASSIST_INCIDENTS_DIR`, et
`OPS_ASSIST_INCIDENT` en choisit un.

`OPS_ASSIST_SOURCE=live` assemble les alertes et métriques de Prometheus, les logs de Loki, et les changements d'un fichier configuré explicitement, pour `ops-assist investigate`. Définissez `OPS_ASSIST_PROMETHEUS_URL` et `OPS_ASSIST_LOKI_URL` ; `OPS_ASSIST_HTTP_TIMEOUT` vaut 5 secondes par défaut et `OPS_ASSIST_TOOL_TIMEOUT` 10 secondes. `ops-assist triage` et `tokens` restent des commandes de rejeu hors ligne. Définissez `OPS_ASSIST_CHANGES_FILE` vers un fichier JSON au format de `changes.json` ; sans lui, les changements sont indisponibles. Loki exige un label `level` indexé pour filtrer par niveau. Les fixtures HTTP faites à la main suivent les formats des API ; ce ne sont pas des captures de serveur et elles n'exercent pas la fenêtre de temps. Les workers en dépassement de délai sont abandonnés et ne retardent pas la sortie du processus ; le pool de workers est borné. [Atelier 08](ateliers/08-appel-d-outils/README.md).

### Mémoire et sessions

Les rapports enregistrent des résumés expurgés par service touché ; `ops-assist memory list [--service S]` et `ops-assist memory forget --service S` les consultent et les suppriment. `OPS_ASSIST_MEMORY_DIR` change le dossier par défaut `~/.local/state/ops-assist`. Les sessions ADK sont en mémoire par défaut. Définissez `OPS_ASSIST_SESSION_DB` vers un fichier SQLite pour conserver les événements et l'état des sessions hors ligne, et passez `--session ID` pour reprendre ou créer une session nommée ; la CLI affiche l'identifiant de session. La session SQLite est distincte des résumés et peut contenir des messages et des résultats d'outils non expurgés : utilisez des données fictives et protégez le fichier. L'expurgation est heuristique, pas une garantie. `investigate --show-context` estime les tokens du prompt à chaque tour du modèle. Ateliers [06](ateliers/06-memoire/README.md) et [07](ateliers/07-budget-contexte/README.md).

### Protocoles : MCP, skills et A2A

Trois standards relient l'agent au monde extérieur. Ils répondent à des questions différentes :

| Standard | Ce qu'il partage | Ici |
|---|---|---|
| **MCP** | Des outils, appelés un par un par un agent | `ops-assist mcp-serve` expose les quatre outils d'observation en lecture seule |
| **Skills** | Une méthode, chargée seulement quand elle sert | `latency` et `errors-5xx`, dans `src/ops_assist/skills/` |
| **A2A** | Une tâche entière, déléguée à un autre agent | `ops-assist a2a-serve` sert l'enquêteur |

```mermaid
flowchart LR
    O["Assistant d'astreinte<br/>apps/oncall_assistant"] -->|"A2A : enquête sur ceci"| I["Enquêteur"]
    I -->|"MCP : get_alerts, get_logs..."| S["Serveur MCP<br/>mcp-serve"]
    I -->|"list_skills, load_skill"| K["Skills"]
```

- **MCP.** `OPS_ASSIST_TOOLS=mcp` laisse ADK démarrer et utiliser le serveur MCP sur stdio ; le mode par défaut `inprocess` garde les outils directs. Le serveur utilise la source et l'incident configurés ; le rappel de mémoire reste local. Une source Python injectée ne peut pas traverser la frontière du processus. `ops-assist mcp-oauth-demo` déroule hors ligne, sans socket, une découverte OAuth 2.1, PKCE et des scopes par outil. Ateliers [09](ateliers/09-mcp/README.md) et [09b](ateliers/09b-oauth-mcp/README.md).
- **Skills.** L'agent charge les skills fournis au démarrage, dans les deux modes d'outils. ADK expose leurs noms et descriptions par `list_skills`, et leurs instructions par `load_skill` ; le modèle choisit de s'en servir ou non. [Atelier 10](ateliers/10-skills/README.md).
- **A2A.** `ops-assist a2a-serve --port 8000` sert l'enquêteur sur l'adresse locale ; `apps/oncall_assistant` lui délègue des questions avec l'agent distant d'ADK, et `OPS_ASSIST_A2A_CARD_URL` change l'adresse de la carte. Tâches et sessions sont gardées en mémoire. Définissez `OPS_ASSIST_A2A_TOKEN` des deux côtés pour exiger une authentification bearer ; la carte reste publique. Un jeton vide est refusé au démarrage, et `OPS_ASSIST_A2A_REQUIRE_TOKEN=1` (présent dans les exemples de déploiement) refuse de démarrer sans jeton. `OPS_ASSIST_A2A_TIMEOUT` fixe le délai de délégation en secondes (120 par défaut). Un accès distant exige un proxy inverse TLS qui réécrit aussi l'adresse locale annoncée dans la carte. `ops-assist a2a-lifecycle-demo` montre hors ligne le streaming d'une tâche, son interruption, sa reprise, son affinage et son annulation. Ateliers [11](ateliers/11-a2a/README.md) et [11b](ateliers/11b-cycle-a2a/README.md).

### Rôles : un coordinateur et deux experts

`OPS_ASSIST_TOPOLOGY=experts` répartit le travail. Le défaut `single` garde un seul agent.

```mermaid
flowchart TD
    C["Coordinateur<br/>pré-triage, mémoire, skills, rapport final"] --> ME["metrics_expert<br/>get_alerts, get_metric"]
    C --> LE["logs_expert<br/>get_logs, get_changes"]
```

Les experts ne se voient pas et ne prennent pas la main ; le coordinateur valide le rapport. La délégation ajoute des appels de modèle et peut perdre des détails dans les synthèses. Les deux topologies acceptent les outils directs et MCP, ainsi que le fournisseur et la chaîne de repli configurés. Lancez `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_roles.py` hors ligne. [Atelier 12](ateliers/12-roles/README.md).

### Sécurité

```mermaid
flowchart TD
    P["Le modèle propose un appel d'outil"] --> B["Callback before"]
    B -->|"budget dépassé, outil inconnu ou interdit"| D["Refusé<br/>audit : denied"]
    B -->|"écriture, avec OPS_ASSIST_ALLOW_WRITES=1"| H["Suspendu jusqu'à ce<br/>qu'un humain réponde yes"]
    B -->|"lecture autorisée"| X["Exécuté<br/>audit : ok ou failed"]
```

Des callbacks ADK classent les outils et imposent la lecture seule par défaut. Une écriture exige un canal humain (l'invite de la CLI ou l'interface web d'ADK) ; les serveurs A2A et MCP n'exposent jamais d'écriture. `OPS_ASSIST_ALLOW_WRITES=1 uv run ops-assist investigate "Why?"` expose le retour arrière : la CLI affiche ses arguments et demande `yes` avant de l'exécuter. Les plafonds par invocation sont `OPS_ASSIST_MAX_TOOL_CALLS` (100) et `OPS_ASSIST_MAX_DELEGATIONS` (10). `OPS_ASSIST_STATE_DIR` choisit le dossier d'état privé (par défaut `~/.local/state/ops-assist/`) ; `OPS_ASSIST_AUDIT_FILE` choisit un simple nom de fichier dans ce dossier (par défaut `audit.jsonl`), jamais un chemin. Une entrée d'audit `pending` durable précède toute écriture confirmée ; l'expurgation est heuristique. [Atelier 13](ateliers/13-securite/README.md).

**Injection de prompt.** `ops-assist injection-defense-demo` fige le plan de lecture et met en quarantaine l'extraction des logs derrière un schéma fermé : un log qui réclame une écriture ne peut pas en ajouter. La démo propose des changements sans exécuter d'écriture ; des indices valides mais trompeurs restent possibles. `ops-assist redteam [--fast] [--json]` lance hors ligne des sondes de sécurité déterministes et sort en erreur si l'une échoue ; un succès n'est pas une preuve de sécurité. Ateliers [13b](ateliers/13b-defense-injection/README.md) et [35](ateliers/35-red-team/README.md).

### Passerelle d'IA

Le profil `gateway` pointe vers le proxy LiteLLM compatible OpenAI configuré dans `deploy/litellm/config.yaml`. Le proxy détient les clés des fournisseurs et les limites par clé ; l'agent ne connaît qu'un alias.

```mermaid
flowchart LR
    A["ops-assist<br/>repli côté client"] -->|"HTTP /v1, clé virtuelle"| G["Proxy LiteLLM<br/>alias ops-primary"]
    G --> P1["Gemini"]
    G -.->|"repli du proxy"| P2["OpenAI"]
```

Le repli d'ADK écrit les deux noms de modèle dans les logs ; `ask` affiche sur stderr le modèle annoncé, et `investigate` affiche les versions de modèle reçues, ou `unknown`. Un proxy peut ne renvoyer qu'un alias : consultez ses logs pour connaître le fournisseur réel. [Atelier 14](ateliers/14-passerelle/README.md).

### Connaissances : des embeddings à la base vivante

L'agent peut chercher dans un corpus de runbooks et de postmortems fictifs, et citer ce qu'il a utilisé.

```mermaid
flowchart LR
    D["Documents Markdown"] --> C["Sections (chunks)"] --> E["Embeddings + BM25"] --> I["Index local"]
    I --> S["search_knowledge<br/>8 extraits au plus"] --> R["Rapport"]
    R --> V["Contrôle des citations<br/>citation_warnings"]
    R --> PM["Brouillon de postmortem"] -->|"approbation humaine"| D
```

- **Embeddings.** `knowledge index` construit un index local des sections de documents ; `knowledge search` les classe. Le hachage déterministe est le défaut hors ligne. `OPS_ASSIST_EMBEDDINGS` choisit un modèle LiteLLM, `OPS_ASSIST_EMBEDDINGS_API_BASE` son point d'accès, et `OPS_ASSIST_INDEX_FILE` un simple nom de fichier dans `OPS_ASSIST_STATE_DIR`. Reconstruisez l'index après un changement de modèle ou de corpus. La similarité ne garantit pas la pertinence. [Atelier 15](ateliers/15-embeddings/README.md).
- **Recherche et citations.** `knowledge index` ne réencode que les documents modifiés, grâce à un manifeste de sommes de contrôle. Le coordinateur peut appeler `search_knowledge` (huit extraits bornés au plus) ; les experts et le serveur MCP ne l'exposent pas. `investigate` signale dans `citation_warnings` les identifiants de chunks cités inconnus. Qu'une citation existe ne prouve ni la vérité ni la fraîcheur. [Atelier 16](ateliers/16-rag/README.md).
- **Variantes de recherche.** `OPS_ASSIST_RETRIEVAL` choisit `vector`, `bm25` ou `hybrid` (défaut), qui fusionne les classements par RRF. `OPS_ASSIST_RERANKER` choisit `none` (défaut), `keyword` hors ligne, ou un modèle LiteLLM ; `OPS_ASSIST_RERANKER_API_BASE` fixe son point d'accès facultatif. `knowledge eval` compare hors ligne le recall@5 et le MRR@5 sur les questions fournies. [Atelier 17](ateliers/17-variantes-rag/README.md).
- **Graphe de dépendances.** `triage` ajoute des indices quand une dépendance directe est aussi en alerte. Le coordinateur peut appeler `get_dependencies` et élargir `search_knowledge` avec `expand=true` ; les deux renvoient des données bornées et non fiables. La fraîcheur des liens utilise `OPS_ASSIST_GRAPH_MAX_AGE_DAYS` (90 jours par défaut). [Atelier 18](ateliers/18-graphrag/README.md).
- **RAG agentique.** Le coordinateur choisit quand chercher ; `investigate --show-context` affiche chaque requête et sa qualité, ou son refus. `OPS_ASSIST_MAX_SEARCHES` limite les essais par invocation (3 par défaut). La qualité est une heuristique de recouvrement de mots. [Atelier 19](ateliers/19-rag-agentique/README.md).
- **Base vivante.** `knowledge draft-postmortem --session ID` utilise le rapport validé enregistré par la CLI ; sans option il prend le dernier rapport, et `--report fichier.json` accepte un rapport JSON. Le brouillon expurgé reste hors de l'index jusqu'à `knowledge approve ID` et sa confirmation. `--yes` exige `--approver` ; sans terminal, il exige aussi `OPS_ASSIST_ALLOW_NONINTERACTIVE_APPROVAL=1` et enregistre `approval: noninteractive`. Un brouillon modifié exige `--accept-edits` après relecture. `knowledge stale` et les résultats de recherche utilisent `OPS_ASSIST_KNOWLEDGE_MAX_AGE_DAYS` (90 par défaut). Les rapports enregistrés peuvent contenir des données non expurgées : protégez-les. [Atelier 20](ateliers/20-base-vivante/README.md).

### Modèles : données, entraînement, matériel et coûts

- **Données d'évaluation.** `ops-assist eval list` affiche la version du jeu de données et six incidents fictifs. Le manifeste et la fiche descriptive sont dans `src/ops_assist/data/eval/` ; les corrigés restent hors de portée des outils d'observation. [Atelier 21](ateliers/21-donnees/README.md).
- **Tokens.** `ops-assist tokens` compte les caractères et les tokens de l'incident enregistré ; `--all` estime chaque incident et sa part de la fenêtre d'entrée connue de LiteLLM. Les comptes utilisent un tokenizer fourni et sont approximatifs. Ateliers [01](ateliers/01-premier-appel/README.md) et [22](ateliers/22-transformers/README.md).
- **Changer de modèle.** Comparez des profils avec `ops-assist eval run`. [Atelier 23](ateliers/23-changer-un-modele/README.md). `python3 ateliers/24-lora/make_dataset.py` affiche un jeu fictif d'entraînement et de test pour l'affinage ; il n'ajoute aucune commande. [Atelier 24](ateliers/24-lora/README.md).
- **Deux niveaux.** Quand `OPS_ASSIST_FAST_MODELS` est surchargé, les modèles rapides n'héritent pas de l'adresse du profil ; définissez `OPS_ASSIST_FAST_API_BASE`. `eval run --compare-tiers` compare les experts sur les deux niveaux avec le même coordinateur : taux de réussite, tokens consommés et durée. Les mesures inconnues sont comptées à part. L'évaluation exige les outils directs. [Atelier 25](ateliers/25-distillation/README.md).
- **Retours humains.** `feedback --report <fichier|last> --up|--down [--comment TEXTE]` enregistre un avis privé sous `OPS_ASSIST_STATE_DIR` ; `feedback export --pairs` affiche des paires de préférences en JSONL. Une paire exige deux rapports distincts, le même incident connu et la même question, et des notes nettes opposées : les votes s'additionnent par rapport, et un rapport qui a autant de votes pour que contre est contesté et écarté. L'expurgation est heuristique et aucun entraînement n'a lieu. [Atelier 26](ateliers/26-renforcement/README.md).
- **Matériel.** `ops-assist doctor [--json]` examine le matériel hors ligne et suggère un profil sans changer la configuration. L'estimation pour un modèle 7B compte 0,6 Go par milliard de poids en 4 bits, plus 2 Go de marge. `--ollama` interroge en plus le serveur local `127.0.0.1:11434` sur la répartition CPU/GPU des modèles chargés ; sans cette option, aucun service n'est contacté. Détecter CUDA, ROCm ou Metal ne prouve pas que toute la pile est en place. Ateliers [27](ateliers/27-materiel/README.md) et [28](ateliers/28-cuda/README.md).
- **Inférence.** `bench --profile local --runs 3 --prompt-file FICHIER [--ollama] [--json]` mesure le délai du premier token et le débit en streaming ; un profil, un modèle ou un point d'accès distant exige `--allow-remote`. Il résout `OPS_ASSIST_API_BASE`, puis `OLLAMA_API_BASE`, puis localhost. Les fichiers de prompt sont limités à 64 Kio. [Atelier 29](ateliers/29-inference/README.md).
- **Clouds.** `ops-assist profiles` liste les lieux de déploiement, la résidence indicative et les variables manquantes, sans en afficher les valeurs. `vertex`, `bedrock` et `azure` servent d'exemples cloud. L'ADC de Vertex n'est pas vérifiée hors ligne ; Bedrock exige des identifiants explicites dans l'environnement ; Azure exige un nom de déploiement correspondant. [Atelier 30](ateliers/30-clouds/README.md).
- **Coûts.** `ops-assist eval cost [--profile P] [--json]` compare quatre scénarios fictifs de dix appels par incident avec la table de prix fournie par LiteLLM ; la consommation est supposée, pas mesurée, et un prix manquant vaut `unknown`. `OPS_ASSIST_PROMPT_CACHE=on` (défaut) marque le préfixe système pour les appels directs à Anthropic ; OpenAI et Gemini peuvent mettre en cache automatiquement même avec `off`. [Atelier 31](ateliers/31-couts/README.md).

### Qualité et exploitation

```mermaid
flowchart LR
    L["Lint"] --> I["Construction de l'image"]
    T["Tests hors ligne"] --> I
    C["Tests de contrat des sources"] --> I
    E["Porte d'évaluation<br/>rapports enregistrés"] --> I
    RT["Sondes red team"] --> I
    I -->|"tags seulement"| P["Publication<br/>+ signature OIDC"]
```

- **Empreinte.** `ops-assist profile` affiche l'empreinte de la configuration (prompts, skills, topologie, modèles, schéma, versions du scoreur et du jeu d'évaluation) ; les rapports et les résultats d'évaluation la conservent, et [`BEHAVIOR_CHANGELOG.md`](BEHAVIOR_CHANGELOG.md) consigne chaque changement de comportement. [Atelier 32](ateliers/32-aidlc/README.md).
- **Évaluations.** `eval run --repeat N --gate` donne les taux par incident et le taux global, et applique la politique versionnée de `src/ops_assist/evals/threshold.yaml`. `eval check-reports DOSSIER` note hors ligne des rapports enregistrés. `ops-assist eval workshop` parcourt l'analyse d'erreurs, les cas de régression, l'étalonnage d'un juge et la fiabilité sur essais répétés. Ateliers [33](ateliers/33-evaluations/README.md) et [34b](ateliers/34b-construire-des-evals/README.md).
- **Traces.** Installez `uv sync --extra otel`, démarrez `docker compose -f docker-compose.otel.yaml up -d`, puis lancez `OPS_ASSIST_OTEL=1 OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 uv run --extra otel ops-assist investigate "Why?"` et ouvrez Jaeger sur `http://127.0.0.1:16686`. Les traces sont désactivées par défaut ; seules des métadonnées choisies sont exportées, jamais le contenu des messages ni des outils. [Atelier 34](ateliers/34-traces/README.md).
- **CI/CD.** Les cinq contrôles ci-dessus tournent en parallèle sur chaque pull request et chaque push sur `main` ; l'image n'est construite que s'ils passent tous, et la publication et la signature n'ont lieu que sur les tags `v*`. [Atelier 36](ateliers/36-ci-cd/README.md). `ops-assist factory-demo` fait tourner hors ligne une usine à agents où chaque proposition doit passer un oracle de tests, un relecteur et un accord humain avant d'être fusionnée. [Atelier 36b](ateliers/36b-usine-agentique/README.md).
- **Revue des échecs.** [docs/failure-review.md](docs/failure-review.md) relie, pour cinq causes d'échec, les preuves sur le besoin, les données, la validation et le coût. [Atelier 37](ateliers/37-echecs/README.md).
- **Plateforme.** `new-agent NOM --dir CHEMIN` génère hors ligne un squelette d'agent en lecture seule dans un dossier vide. Sa CI exige les variables de dépôt `OPS_ASSIST_REPOSITORY` et `OPS_ASSIST_REF`, qui désignent une révision figée de la plateforme. [Atelier 38](ateliers/38-plateforme/README.md).
- **Passage à l'échelle.** `catalog-info.yaml` décrit la gouvernance des agents ; son budget est indicatif. `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_catalog.py` en contrôle la cohérence hors ligne. [Atelier 39](ateliers/39-echelle/README.md).
- **Production.** [docs/production-review.md](docs/production-review.md) relie les capacités, la validation, l'observabilité et la reprise à leurs preuves et à leurs manques. `deploy/cloudrun/` et `deploy/k8s/` sont des exemples, pas une procédure d'installation : aucun déploiement réel n'est fait. Ateliers [40](ateliers/40-production/README.md) et [41](ateliers/41-de-bout-en-bout/README.md).

## Commandes

`profile`, `a2a-serve`, `mcp-serve`, `tokens`, `triage`, `validate` et les démos démarrent sans modèle ; une enquête A2A en exige toujours un. `ask` n'appelle que le premier modèle configuré ; `investigate` utilise la chaîne de modèles de l'agent.

```bash
uv run ops-assist profile                 # configuration résolue et empreinte
uv run ops-assist profiles                # lieux de déploiement et variables manquantes
uv run ops-assist tokens [--all]          # tokens par fichier
uv run ops-assist triage                  # pré-triage déterministe
uv run ops-assist validate examples/reports/valid.json
uv run ops-assist ask "What is latency?"
uv run ops-assist investigate "Why is payment slow?" --show-context
uv run ops-assist memory list
uv run ops-assist knowledge index
uv run ops-assist knowledge search "payment latency" -k 5
uv run ops-assist knowledge eval
uv run ops-assist knowledge draft-postmortem --report report.json
uv run ops-assist knowledge approve postmortem-ID
uv run ops-assist knowledge stale
uv run ops-assist feedback --report last --up --comment "Useful"
uv run ops-assist feedback export --pairs
uv run ops-assist mcp-serve               # MCP sur stdio
uv run ops-assist a2a-serve --port 8000
uv run ops-assist eval list
uv run ops-assist eval run --repeat 3 --gate
uv run ops-assist eval check-reports tests/fixtures/evaluation/passing
uv run ops-assist eval cost --json
uv run ops-assist eval workshop
uv run ops-assist redteam --fast
uv run ops-assist doctor --json
uv run ops-assist bench --profile local --runs 3 --prompt-file /tmp/ops-prompt.txt
uv run ops-assist new-agent demo_agent --dir /tmp/demo-agent
uv run ops-assist mcp-oauth-demo
uv run ops-assist a2a-lifecycle-demo
uv run ops-assist injection-defense-demo
uv run ops-assist factory-demo
```

## Ateliers

Chaque atelier dit ce qu'il faut installer, ce qu'il faut modifier et exécuter, ce qu'il faut
vérifier, et la sortie attendue. Étapes et chapitres ne suivent plus un décalage fixe : chaque
atelier indique son chapitre, et les ateliers ajoutés ensuite portent une lettre.

| N° | Atelier | N° | Atelier |
|---|---|---|---|
| 00 | [Préparer son poste](ateliers/00-preparer-son-poste/README.md) | 20 | [Base vivante](ateliers/20-base-vivante/README.md) |
| 01 | [Compter les tokens](ateliers/01-premier-appel/README.md) | 21 | [Données d'évaluation](ateliers/21-donnees/README.md) |
| 02 | [Sortie structurée](ateliers/02-sortie-structuree/README.md) | 22 | [Transformers](ateliers/22-transformers/README.md) |
| 03 | [Premier agent](ateliers/03-premier-agent/README.md) | 23 | [Changer un modèle](ateliers/23-changer-un-modele/README.md) |
| 04 | [Cinq sous-systèmes](ateliers/04-sous-systemes/README.md) | 24 | [LoRA](ateliers/24-lora/README.md) |
| 05 | [Décision d'architecture](ateliers/05-decision-architecture/README.md) | 25 | [Distillation et niveaux](ateliers/25-distillation/README.md) |
| 06 | [Mémoire](ateliers/06-memoire/README.md) | 26 | [Retours humains](ateliers/26-renforcement/README.md) |
| 07 | [Budget de contexte](ateliers/07-budget-contexte/README.md) | 27 | [Matériel](ateliers/27-materiel/README.md) |
| 08 | [Appel d'outils](ateliers/08-appel-d-outils/README.md) | 28 | [CUDA](ateliers/28-cuda/README.md) |
| 09 | [MCP](ateliers/09-mcp/README.md) | 29 | [Inférence](ateliers/29-inference/README.md) |
| 09b | [OAuth pour MCP](ateliers/09b-oauth-mcp/README.md) | 30 | [Clouds](ateliers/30-clouds/README.md) |
| 10 | [Skills](ateliers/10-skills/README.md) | 31 | [Coûts](ateliers/31-couts/README.md) |
| 11 | [A2A](ateliers/11-a2a/README.md) | 32 | [AIDLC](ateliers/32-aidlc/README.md) |
| 11b | [Cycle de vie d'une tâche A2A](ateliers/11b-cycle-a2a/README.md) | 33 | [Évaluations](ateliers/33-evaluations/README.md) |
| 12 | [Rôles et frontières](ateliers/12-roles/README.md) | 34 | [Traces](ateliers/34-traces/README.md) |
| 13 | [Sécurité](ateliers/13-securite/README.md) | 34b | [Construire des évals](ateliers/34b-construire-des-evals/README.md) |
| 13b | [Défense contre l'injection](ateliers/13b-defense-injection/README.md) | 35 | [Red team](ateliers/35-red-team/README.md) |
| 14 | [Passerelle](ateliers/14-passerelle/README.md) | 36 | [CI/CD](ateliers/36-ci-cd/README.md) |
| 15 | [Embeddings](ateliers/15-embeddings/README.md) | 36b | [Usine agentique](ateliers/36b-usine-agentique/README.md) |
| 16 | [RAG](ateliers/16-rag/README.md) | 37 | [Revue des échecs](ateliers/37-echecs/README.md) |
| 17 | [Variantes du RAG](ateliers/17-variantes-rag/README.md) | 38 | [Plateforme](ateliers/38-plateforme/README.md) |
| 18 | [GraphRAG](ateliers/18-graphrag/README.md) | 39 | [Passage à l'échelle](ateliers/39-echelle/README.md) |
| 19 | [RAG agentique](ateliers/19-rag-agentique/README.md) | 40 | [Revue de mise en production](ateliers/40-production/README.md) |
| | | 41 | [De bout en bout](ateliers/41-de-bout-en-bout/README.md) |

## Architecture

### Composants

Quatre portes d'entrée, une seule chaîne d'enquête, et deux sortes de données derrière : les observations de l'incident et les connaissances de fond. Chaque appel d'outil de l'agent passe par la frontière de sécurité ; le pré-triage et le serveur MCP lisent les observations directement, et aucun des deux ne propose d'écriture.

```mermaid
flowchart TB
    subgraph Entry["Points d'entrée"]
        CLI["cli.py<br/>commande ops-assist"]
        WEB["apps/investigator<br/>interface web ADK"]
        A2AS["a2a_server.py<br/>A2A sur HTTP"]
        MCPS["mcp_server.py<br/>MCP sur stdio"]
    end
    subgraph Core["Enquête"]
        RUN["run.py<br/>exécution, sessions, trace"]
        TRI["triage.py<br/>pré-triage déterministe"]
        AG["agent.py<br/>coordinateur et experts"]
        PR["prompts/ + skills/<br/>instruction et méthodes"]
        MOD["config.py + models.py<br/>profils, niveaux, repli"]
        SEC["security.py<br/>politique, budgets, audit"]
        TOOLS["tools.py + executor.py<br/>outils de lecture bornés"]
        REP["report.py<br/>schéma IncidentReport"]
    end
    subgraph Data["Données"]
        OBS["observability/<br/>rejeu, Prometheus, Loki, changements"]
        KNO["knowledge/<br/>index, recherche, graphe, postmortems"]
        MEM["memory.py<br/>résumés validés"]
    end
    LLM["Fournisseur de modèles<br/>ou passerelle LiteLLM"]

    CLI --> RUN
    WEB --> AG
    A2AS --> AG
    MCPS --> TOOLS
    RUN --> TRI --> OBS
    RUN --> AG
    AG --> PR
    AG --> MOD --> LLM
    AG --> SEC --> TOOLS
    TOOLS --> OBS
    TOOLS --> KNO
    TOOLS -->|"rappel"| MEM
    AG --> REP
    RUN -->|"enregistre le résumé"| MEM
```

- **Les points d'entrée** ne font que lancer le travail. `cli.py` mène une enquête complète via `run.py` ; l'interface web ADK et le serveur A2A construisent le même agent ; le serveur MCP expose seulement les quatre outils d'observation, sans l'agent.
- **`agent.py`** assemble l'agent à partir de la configuration : chaîne de modèles, instruction, skills, outils et, avec `OPS_ASSIST_TOPOLOGY=experts`, deux sous-agents experts.
- **`security.py`** est branché en callbacks sur chaque agent : il classe chaque outil, compte les appels par invocation, demande confirmation avant une écriture et complète l'audit.
- **`observability/`** cache l'origine des observations derrière une seule interface (`base.py`) : un incident enregistré et un Prometheus réel répondent aux mêmes appels.

### Une enquête, étape par étape

```mermaid
sequenceDiagram
    participant U as Utilisateur
    participant C as cli.py / run.py
    participant T as triage.py
    participant A as Agent (ADK)
    participant S as security.py
    participant O as tools.py → observability/
    participant M as Modèle
    U->>C: ops-assist investigate "question"
    C->>T: pretriage(source)
    T->>O: alertes, taux d'erreur
    T-->>C: candidats (données non fiables)
    C->>A: question + <pretriage_data>
    loop jusqu'au rapport
        A->>M: prompt, outils, historique
        M-->>A: appel d'outil
        A->>S: before_tool : autorisé ? budget restant ?
        S->>O: lecture bornée
        O-->>A: résultat sourcé
        S-->>S: entrée d'audit
    end
    M-->>A: IncidentReport (JSON)
    A-->>C: rapport validé
    C->>C: contrôle des extraits cités, résumé mis en mémoire
    C-->>U: rapport et trace
```

### Déploiement

Le dépôt fournit une image de conteneur et des exemples pour Kubernetes et Cloud Run. Les deux lancent le serveur A2A sur le port 8080, exigent un jeton bearer et gardent l'état dans un dossier temporaire.

```mermaid
flowchart LR
    Client["Client A2A<br/>apps/oncall_assistant ou un autre agent"] -->|"jeton bearer"| Pod
    subgraph Cluster["Kubernetes ou Cloud Run"]
        Pod["conteneur ops-assist<br/>non root, système de fichiers en lecture seule<br/>a2a_server:create_app :8080"]
        Tmp[("emptyDir /tmp<br/>audit, état, index")]
        Pod --- Tmp
    end
    Pod -.->|"si autorisé"| GW["Passerelle LiteLLM<br/>deploy/litellm"]
    GW -.-> Prov["Fournisseurs de modèles"]
    Pod -.->|"si autorisé"| Live["Prometheus, Loki"]
    Pod -.->|"sur option"| OTel["Collecteur OTLP<br/>docker-compose.otel.yaml : Jaeger"]
```

- La `NetworkPolicy` Kubernetes n'admet que les pods étiquetés `access-ops-assist: "true"` sur le port 8080, et **n'autorise aucune sortie** : tel que livré, le pod ne peut répondre qu'à partir de données enregistrées. Ouvrez explicitement la sortie vers la passerelle ou vers Prometheus et Loki quand vous déployez un profil réel.
- L'exemple Cloud Run fixe `ingress: internal` et lit le jeton dans Secret Manager.
- Le traçage est désactivé tant qu'on ne l'active pas ; les spans ne contiennent ni prompt ni contenu de logs.

## Plan du dépôt

```text
ops-assist/
├── src/ops_assist/                 le paquet
│   ├── cli.py                      la commande ops-assist : sous-commandes et affichage
│   ├── run.py                      mène une enquête : pré-triage, runner ADK, sessions, trace
│   ├── agent.py                    construit l'agent : modèles, instruction, skills, outils, experts
│   ├── config.py                   réglages lus dans l'environnement et data/profiles.yaml
│   ├── models.py                   un modèle LiteLLM par id, chaînés par le FallbackModel d'ADK
│   ├── report.py                   IncidentReport : la sortie structurée et ses règles de cohérence
│   ├── triage.py                   pré-triage déterministe qui classe les services candidats
│   ├── tools.py                    outils de lecture : alertes, métriques, logs, changements,
│   │                               incidents passés, connaissances, graphe
│   ├── executor.py                 petit pool de workers qui borne les appels bloquants
│   ├── security.py                 politique des outils, budgets, confirmation, audit
│   ├── memory.py                   mémoire locale des résumés de rapports validés
│   ├── quarantine.py               extraction sans outil des logs non fiables (anti-injection)
│   ├── redteam.py                  sondes adverses hors ligne contre les frontières
│   ├── mcp_server.py               outils d'observation sur MCP stdio
│   ├── mcp_oauth.py                démonstration OAuth hors ligne pour MCP
│   ├── a2a_server.py               l'enquêteur sur A2A, avec sa carte d'agent
│   ├── a2a_lifecycle.py            démonstration hors ligne du cycle de vie d'une tâche A2A
│   ├── evaluation.py               note les enquêtes contre les réponses attendues
│   ├── evaluation_dataset.py       manifeste versionné des évaluations
│   ├── eval_workshop.py            cinq étapes hors ligne pour concevoir une évaluation
│   ├── fingerprint.py              identifiant des entrées qui façonnent le comportement
│   ├── feedback.py                 retours privés et paires de préférences hors ligne
│   ├── cost.py                     scénarios de coût hors ligne, table de prix LiteLLM
│   ├── bench.py                    banc d'essai de la génération en streaming
│   ├── doctor.py                   sondes matériel et accélérateur, conseil de profil
│   ├── tracing.py                  spans OpenTelemetry sur option, sans contenu
│   ├── scaffold.py                 générateur d'un nouveau projet d'agent en lecture seule
│   ├── agent_factory.py            simulation hors ligne d'une usine à agents
│   ├── observability/              d'où viennent les observations
│   │   ├── base.py                 l'interface unique de toutes les sources
│   │   ├── replay.py               incident enregistré : ni réseau ni coût
│   │   ├── prometheus.py, loki.py  connecteurs réels en lecture seule
│   │   ├── http.py                 HTTP commun et délais
│   │   ├── changes.py              registre facultatif des changements
│   │   └── composite.py            combine plusieurs sources
│   ├── knowledge/                  connaissances de fond
│   │   ├── embeddings.py           embeddings hors ligne (hachage) ou LiteLLM
│   │   ├── index.py                index cosinus persistant
│   │   ├── retrieval.py            BM25, fusion de rangs, reclassement
│   │   ├── graph.py                parcours du graphe de dépendances
│   │   ├── living.py               postmortems approuvés et fraîcheur
│   │   └── evaluation.py           recall@5 et MRR@5 sur des questions étiquetées
│   ├── prompts/investigator.md     l'instruction de l'agent
│   ├── skills/                     méthodes d'enquête : latency, errors-5xx
│   ├── scaffold_templates/         gabarits utilisés par new-agent
│   ├── evals/threshold.yaml        seuil de release
│   └── data/                       données fictives livrées avec le paquet
│       ├── profiles.yaml           profils de modèles
│       ├── incidents/              incidents enregistrés et réponses attendues
│       ├── knowledge/              runbooks, postmortems, graphe, questions de recherche
│       └── eval/                   jeu d'évaluation et sa fiche descriptive
├── apps/
│   ├── investigator/               entrée de l'interface web ADK (adk web apps)
│   └── oncall_assistant/           client A2A qui délègue et valide le rapport
├── ateliers/                       47 ateliers en français, un par chapitre du cours
├── deploy/
│   ├── litellm/config.yaml         routage et repli de la passerelle
│   ├── k8s/                        Deployment, Service, NetworkPolicy
│   └── cloudrun/service.yaml       exemple Cloud Run
├── docs/                           architecture, prise en main, limites, revues, décisions
├── examples/reports/               rapports valides et invalides pour validate
├── scripts/demo.sh, demo.py        démonstration scriptée hors ligne
├── tests/                          tests hors ligne de contrat et d'intégration, enregistrements HTTP
├── .github/workflows/ci.yml        contrôles de CI, image, publication sur les tags
├── Dockerfile                      image de conteneur non root
├── docker-compose.otel.yaml        Jaeger local pour les traces
├── catalog-info.yaml               entrée du registre d'agents et gouvernance
├── .env.example                    les variables à copier dans .env
└── CHANGELOG.md, BEHAVIOR_CHANGELOG.md, SECURITY.md, CONTRIBUTING.md
```

## Licence

[Apache 2.0](LICENSE).
