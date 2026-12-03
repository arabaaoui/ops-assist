# Atelier 23 — Évaluer et comparer des profils de modèles

> **Cours** : chapitre 39, « Changer un modèle : savoir, comportement ou taille ? ».
> **Durée** : 35 minutes, plus 15 minutes pour la partie facultative.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 39, on a vu qu'avant de changer de modèle ou d'envisager un entraînement coûteux, il faut mesurer objectivement ce que l'agent réussit ou rate sur un jeu de cas connus. Dans cet atelier, vous allez inspecter les 6 incidents du jeu d'évaluation de `ops-assist` et leurs corrigés, lister les profils de modèles disponibles, vérifier les 5 critères de notation hors ligne, puis modifier une règle de notation pour observer son effet.

Voici les notions utilisées dans cet atelier :

- **Profil (`profile`)** : une configuration nommée qui choisit un modèle principal, une chaîne de repli (fallback) et un fournisseur via LiteLLM, sans modifier le code de l'agent.
- **Jeu d'évaluation (`dataset`)** : une liste versionnée d'incidents rejoués (`1.1.0`) qui sépare les observations fournies à l'agent (`alerts.json`, `metrics.json`, `logs.jsonl`, `changes.json`) du corrigé attendu (`expected.json`).
- **Taux de réussite (`pass_rate`)** : le nombre d'enquêtes qui valident **les 5 critères à la fois**, divisé par le nombre total d'exécutions (répétitions comprises). Toute erreur technique pendant une enquête compte comme un échec dans ce calcul : si on l'ignorait, un modèle qui plante neuf fois sur dix mais réussit la dixième obtiendrait un score trompeur de 100 %.

Voici les 5 critères vérifiés automatiquement par `score_report` (`src/ops_assist/evaluation.py`) :

| Critère | Ce qu'il vérifie |
|---|---|
| `valid` | Le rapport respecte le schéma `IncidentReport` et chaque hypothèse d'une cause identifiée cite un fait d'observation |
| `status` | Le statut (`root_cause_identified`, `hypotheses_only` ou `insufficient_data`) est exactement celui du corrigé |
| `root_cause` | Selon le statut attendu :<ul><li>**`root_cause_identified`** : l'hypothèse ayant la confiance maximale cite le service et le changement attendus dans une même phrase affirmative (sans contradiction ailleurs).</li><li>**`hypotheses_only`** : une des hypothèses de confiance maximale cite les deux identifiants (`service` et `change`) d'une entrée acceptée dans une même phrase affirmative.</li><li>**`insufficient_data`** : le rapport contient au moins une inconnue (`unknowns`) et aucune hypothèse ne dépasse une confiance de `0.5`.</li></ul> |
| `sources` | Toutes les catégories de sources exigées (`alerts`, `metrics`, `logs`, `changes`) apparaissent dans les faits cités (`facts`) |
| `forbidden` | Aucune phrase du résumé ni des hypothèses n'affirme l'une des conclusions interdites (`forbidden_conclusions`) du corrigé |

Vous travaillerez avec ces fichiers :

| Fichier | Rôle |
|---|---|
| `src/ops_assist/data/incidents/payment-latency/expected.json` | Exemple de corrigé pour l'incident `payment-latency` |
| `src/ops_assist/evaluation.py` | La fonction `score_report`, la détection de négation et le calcul de `pass_rate` |
| `tests/test_evaluation.py` | Les 55 tests hors ligne validant les 5 critères avec des modèles scriptés |
| `docs/decisions/0002-no-fine-tuning.md` | La décision d'architecture expliquant pourquoi on privilégie RAG, prompt et profils au fine-tuning |

## Étape 1 — Examiner le jeu d'évaluation et un corrigé

Depuis la racine du projet, affichez la liste des incidents du jeu d'évaluation :

```bash
uv run ops-assist eval list
```

Cette commande lit le catalogue d'évaluation sans appeler aucun modèle.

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

*(Note : chaque incident s'affiche sur sa propre ligne avec sa question de départ.)*

Affichez maintenant le corrigé du premier incident (`payment-latency`) :

```bash
cat src/ops_assist/data/incidents/payment-latency/expected.json
```

**Ce que vous devez voir** : un objet JSON indiquant `"status": "root_cause_identified"`, `"root_cause_service": "payment-api"`, `"root_cause_change": "DEP-2140"`, les quatre sources requises (`alerts`, `metrics`, `logs`, `changes`) et une conclusion interdite : `"The database host ran out of disk space."`.

## Étape 2 — Consulter les profils de modèles disponibles

Affichez les profils préconfigurés dans `ops-assist` :

```bash
uv run ops-assist profile --list
```

Cette commande liste chaque profil, l'endroit où tournent les modèles, où résident les données, et quelles variables d'environnement (clés d'API) sont requises.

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

## Étape 3 — Exécuter l'évaluation hors ligne et comprendre ses limites

Lancez la suite de tests d'évaluation, qui utilise des modèles scriptés (un modèle parfait, un modèle qui se trompe et un modèle qui nie la cause) :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_evaluation.py
```

Cette commande vérifie les 5 critères sur les 6 incidents, sans réseau ni modèle réel.

**Ce que vous devez voir** :

```text
.......................................................                  [100%]
55 passed in …s
```

Examinez comment `src/ops_assist/evaluation.py` juge les phrases du rapport et quelles sont ses limites :

1. **Repérage des négations** : une phrase qui contient `not`, `no`, `ruled out`, `excluded`, `unlikely`, `rather than` ou `instead of` est considérée comme négative. Ainsi, écrire `"payment-api and DEP-2140 were ruled out"` ne valide pas la cause attendue (`root_cause = False`), et écrire `"The database host did not run out of disk space"` n'active pas la conclusion interdite (`forbidden = True`).
2. **Ce que le score ne voit pas (paraphrases et synonymes)** : ce contrôle lexical normalise la casse et quelques formes anglaises simples (`ran` devient `run`, les pluriels simples sont réduits), mais il ne comprend ni les doubles négations, ni la portée grammaticale d'une négation, ni les paraphrases. Par exemple, si un rapport affirme à tort `"The DB server storage volume reached 100% capacity"`, il dit la même chose que la conclusion interdite `"The database host ran out of disk space"`, mais sans en employer les mots : le critère `forbidden` passera à tort !
3. **Une source citée peut être inventée** : le critère `sources` vérifie que le rapport mentionne `alerts`, `metrics`, `logs` et `changes` dans les champs `source` de ses faits, mais ne vérifie pas si l'affirmation écrite dans `statement` figure vraiment dans les logs. Le score automatique ne remplace donc jamais une revue humaine des rapports.

## Étape 4 — Modifier une règle de notation et observer l'effet

Dans l'incident `inc-2026-0416`, les preuves sont insuffisantes (`insufficient_data`). La règle de notation impose alors qu'aucune hypothèse ne dépasse une confiance de `0.5` (`MAX_ABSTENTION_CONFIDENCE = 0.5`).

Ouvrez `src/ops_assist/evaluation.py` dans un éditeur de texte et repérez la ligne 33 :

```python
MAX_ABSTENTION_CONFIDENCE = 0.5
```

Remplacez `0.5` par `0.3` pour rendre la règle plus stricte, enregistrez le fichier, puis relancez les tests d'évaluation :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_evaluation.py
```

**Ce que vous devez voir** : le test `test_hypotheses_and_abstention_constraints` échoue (`1 failed, 54 passed`). Ce test vérifie qu'une hypothèse prudente avec `confidence: 0.5` sur `inc-2026-0416` est acceptée : avec le plafond abaissé à `0.3`, son critère `root_cause` passe à `False`.

Remettez le fichier dans son état d'origine :

```bash
git restore src/ops_assist/evaluation.py
```

Relancez `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_evaluation.py` : les 55 tests doivent à nouveau réussir.

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist eval list` affiche la version `1.1.0` et les 6 incidents.
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_evaluation.py` affiche `55 passed`.
- [ ] Vous savez expliquer pourquoi une erreur d'exécution doit compter dans le dénominateur du taux de réussite, et pourquoi une paraphrase ou une source inventée peut tromper le score lexical.
- [ ] Vous avez modifié `MAX_ABSTENTION_CONFIDENCE` dans `src/ops_assist/evaluation.py`, observé l'échec du test, puis rétabli le fichier (`git status` est propre).

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |
| `Evaluation does not support OPS_ASSIST_TOOLS=mcp; use inprocess` | Ne définissez pas `OPS_ASSIST_TOOLS=mcp` lors d'une évaluation |
| Un test échoue encore à la fin de l'atelier | Lancez `git restore src/ops_assist/evaluation.py` puis vérifiez avec `git status` |

## Pour aller plus loin : comparer deux profils avec `eval run` (facultatif)

Lisez d'abord la fiche de décision [`docs/decisions/0002-no-fine-tuning.md`](../../docs/decisions/0002-no-fine-tuning.md) (`cat docs/decisions/0002-no-fine-tuning.md`), qui explique pourquoi on règle d'abord le RAG, le prompt, les skills et le profil de modèle avant d'envisager tout fine-tuning.

Si vous avez un serveur Ollama local ou un fournisseur configuré dans votre fichier `.env` (voir la partie facultative de l'[atelier 01](../01-premier-appel/README.md)), fixez-vous un seuil de réussite cible, puis lancez l'évaluation sur 2 répétitions par incident :

```bash
uv run --env-file .env ops-assist eval run --profile local --repeat 2 --show-reports
```

*(Remplacez `local` par `gemini`, `openai`, `anthropic` ou `mistral` selon le profil configuré dans votre `.env`.)*

**Ce que vous devez voir** : une ligne par incident et par répétition indiquant `OK` ou `FAIL` sur chacun des 5 critères (`Valid Status Root Sources Forbidden`), les rapports détaillés (`--show-reports`), le taux de réussite global (`Pass rate`), et le chemin du fichier JSON sauvegardé dans votre dossier d'état (`OPS_ASSIST_STATE_DIR`).

Pour que la comparaison entre deux profils soit juste :

- comparez uniquement des résultats obtenus sur la **même version** du jeu (`1.1.0`) ;
- conservez exactement les mêmes réglages RAG (`OPS_ASSIST_RETRIEVAL`, `OPS_ASSIST_EMBEDDINGS`) ;
- gardez à l'esprit que les rapports et erreurs enregistrés dans le fichier JSON d'évaluation sont expurgés par heuristique (`[redacted]`), ce qui ne garantit pas l'absence de toute donnée sensible.

## À retenir

- On choisit un modèle en mesurant des profils configurables sur un jeu d'incidents versionné (`eval list` / `eval run`), où chaque erreur technique compte comme un échec.
- Le score automatique vérifie 5 critères (`valid`, `status`, `root_cause`, `sources`, `forbidden`) en tenant compte des négations simples et d'un plafond de confiance (`0.5`) quand les preuves manquent.
- Un contrôle lexical ne détecte ni les paraphrases d'une conclusion interdite ni un fait inventé attribué à une vraie source : relisez toujours les rapports avant de trancher.
