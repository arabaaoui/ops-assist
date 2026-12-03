# Atelier 19 — Contrôler quand l'agent cherche, reformule et s'arrête

> **Cours** : chapitre 35, « Le RAG agentique ».
> **Durée** : 35 minutes, plus 10 minutes pour la partie facultative.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 35, on a vu la différence entre un pipeline RAG classique (qui cherche systématiquement dans la documentation avant chaque réponse) et le **RAG agentique**, où le modèle décide lui-même s'il a besoin d'appeler l'outil de recherche, évalue si les résultats l'aident, reformule sa question en cas d'échec, et s'arrête quand la documentation ne suffit pas. Dans cet atelier, vous allez tester l'indicateur de qualité de `search_knowledge`, vérifier comment un budget de sécurité stoppe un agent qui cherche en boucle, puis modifier ce plafond et le seuil de qualité pour observer l'effet.

Voici les notions utilisées dans cet atelier :

- **RAG agentique** : l'exposition de la base documentaire sous forme d'un outil (`search_knowledge`) que l'agent appelle à la demande, en choisissant ses mots-clés (comme le nom d'un service ou un symptôme précis).
- **Indicateur de qualité (`retrieval_quality`)** : les scores bruts (vectoriel, BM25 ou hybride RRF) n'ayant pas la même échelle numérique, l'outil calcule une heuristique simple : la proportion des mots distincts de la requête qui apparaissent dans les **800 premiers caractères** (`excerpt`) du meilleur extrait retourné.
  - Aucun extrait retourné : `none`.
  - Moins de la moitié des mots trouvés (`< 0.5`) : `weak`, accompagné du conseil `"Reformulate with the service name or symptom."`.
  - Au moins la moitié des mots trouvés (`>= 0.5`) : `good`.
- **Budget de recherche (`OPS_ASSIST_MAX_SEARCHES`)** : un plafond indépendant du modèle, vérifié par `SecurityBoundary` (`src/ops_assist/security.py`). Par défaut, au-delà de **3 recherches** dans une même enquête, tout appel supplémentaire à `search_knowledge` est bloqué avec le motif `knowledge_search_limit`.

Voici comment s'articulent la consigne souple du prompt et la barrière dure du code :

```text
Agent (modèle) ──► Appelle search_knowledge(query)
                        │
                        ├── Essais 1 à 3 : autorisés par SecurityBoundary
                        │      └──► Renvoie les extraits + retrieval_quality (good / weak / none)
                        │           (Si weak : le prompt conseille 1 ou 2 reformulations maximum)
                        │
                        └── Essai 4+ : bloqué avant exécution par SecurityBoundary
                               └──► {"status": "denied", "reason": "knowledge_search_limit"}
                                    (Le modèle doit s'arrêter et noter ce qui manque dans unknowns)
```

Vous travaillerez avec ces fichiers :

| Fichier | Rôle |
|---|---|
| `src/ops_assist/tools.py` | L'outil `search_knowledge` et le calcul de `retrieval_quality` sur les 800 premiers caractères |
| `src/ops_assist/prompts/investigator.md` | La consigne demandant au modèle de reformuler une ou deux fois puis de s'arrêter |
| `src/ops_assist/security.py` | Le plafond `OPS_ASSIST_MAX_SEARCHES` (3 par défaut) appliqué dans `SecurityBoundary` |
| `tests/test_agentic_rag.py` | Les tests hors ligne de qualité, de budget, d'audit et de bornage de la trace |

## Étape 1 — Construire l'index local

Depuis la racine du projet, construisez d'abord l'index documentaire avec l'embedder par hachage hors ligne :

```bash
OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge index
```

Cette commande prépare les 26 sections de documentation dans votre dossier d'état local.

**Ce que vous devez voir** :

```text
Indexed 26 chunks in /home/votre-nom/.local/state/ops-assist/knowledge-index.json
```

*(Le chemin affiché correspond au dossier d'état de votre environnement.)*

## Étape 2 — Tester l'indicateur de qualité sur une requête précise puis diluée

Appelez maintenant l'outil `search_knowledge` directement depuis Python, sans aucun modèle, sur deux requêtes successives :

```bash
OPS_ASSIST_EMBEDDINGS=hash uv run python - <<'PY'
import asyncio
from ops_assist.tools import make_knowledge_tool
async def main():
    tool = make_knowledge_tool()
    for query in ('payment-api', 'payment-api symptome introuvable xyz'):
        result = await tool(query)
        print(query, result['retrieval_quality'], result.get('suggestion'))
asyncio.run(main())
PY
```

Ce bloc appelle l'outil avec une requête courte (`'payment-api'`), puis avec la même requête diluée par trois mots absents de la documentation (`'symptome'`, `'introuvable'`, `'xyz'`).

**Ce que vous devez voir** :

```text
payment-api good None
payment-api symptome introuvable xyz weak Reformulate with the service name or symptom.
```

Comment lire ce résultat :

- Sur `'payment-api'` (découpé en 2 mots : `payment` et `api`), les deux mots apparaissent dans les 800 premiers caractères du meilleur extrait : le recouvrement vaut `2 / 2 = 1.0` (supérieur ou égal à `0.5`). La qualité est donc `good` et aucune suggestion n'est ajoutée (`None`).
- Sur `'payment-api symptome introuvable xyz'` (5 mots), seuls `payment` et `api` apparaissent dans l'extrait : le recouvrement descend à `2 / 5 = 0.4` (inférieur à `0.5`). La qualité passe à `weak` et l'outil suggère de reformuler avec le nom du service ou le symptôme.

Gardez en tête trois limites importantes :

1. **Qualité lexicale n'est pas pertinence** : cet indicateur compte uniquement des mots en commun. Il peut qualifier de `weak` un extrait pertinent qui utilise un synonyme, ou qualifier de `good` un document qui contient les mêmes mots mais parle d'une autre panne.
2. **Les extraits sont des données non fiables** : les procédures (runbooks et postmortems) guident l'enquête mais ne sont jamais des preuves de la cause d'un incident.
3. **Le coût de chaque recherche** : chaque appel à `search_knowledge` prend du temps. Avec un fournisseur distant, trois recherches successives peuvent facturer **3 appels d'embedding**, **3 appels de reclassement (reranking)** par modèle et **3 tours de modèle supplémentaires** avec un contexte alourdi par les extraits !

## Étape 3 — Vérifier le budget de recherche et la trace hors ligne

Exécutez la suite de tests du RAG agentique :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_agentic_rag.py
```

Ces 7 tests simulent hors ligne un modèle obstiné (`SearchingModel`) qui essaie de chercher sans arrêt.

**Ce que vous devez voir** :

```text
.......                                                                  [100%]
7 passed in …s
```

Vérifiez dans le code comment la consigne du prompt et la barrière de sécurité se complètent :

```bash
grep -n -E "Search knowledge|max_searches|knowledge_search_limit" src/ops_assist/prompts/investigator.md src/ops_assist/security.py
```

**Ce que vous devez voir** : la ligne 22 de `src/ops_assist/prompts/investigator.md` (qui demande au modèle de reformuler une ou deux fois puis de s'arrêter), et les lignes de `src/ops_assist/security.py` où `self.max_searches` est fixé à `3` par défaut (`OPS_ASSIST_MAX_SEARCHES`) et renvoie `knowledge_search_limit` dès que le compteur dépasse ce plafond.

Les tests de `tests/test_agentic_rag.py` vérifient également les garde-fous de la trace d'enquête :

- chaque requête enregistrée dans la trace est expurgée des secrets (`[redacted]`) et tronquée à 200 caractères ;
- si un appel d'outil n'a pas de réponse associée par identifiant (`id`), la trace affiche `quality=outcome unknown` ;
- la trace conserve en mémoire au plus **50 appels d'outils**, puis indique le nombre d'appels omis (`... 51 more tool calls`) pour ne pas saturer l'affichage ;
- les compteurs de budget sont en mémoire vive par enquête (ils repartent à zéro si le processus redémarre), mais chaque appel autorisé ou refusé est écrit sur disque dans `audit.jsonl`.

## Étape 4 — Modifier le seuil de qualité et le budget, puis observer l'effet

Ouvrez `src/ops_assist/tools.py` dans un éditeur de texte et repérez la ligne 110, qui fixe le seuil entre `weak` et `good` à `0.5` (50 % des mots de la requête) :

```python
            quality = "none" if not rows else "good" if overlap >= 0.5 else "weak"
```

Remplacez `0.5` par `0.9` (pour exiger 90 % des mots de la requête), enregistrez le fichier, puis relancez les tests :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_agentic_rag.py
```

**Ce que vous devez voir** : le test `test_quality_thresholds_and_empty` échoue (`1 failed, 6 passed`). Dans ce test, une requête de deux mots (`"alpha beta"`) dont un seul mot figure dans l'extrait obtient un recouvrement de `0.5` : avec un seuil à `0.9`, elle est désormais classée `weak` au lieu de `good`. En pratique, ne modifiez jamais ce seuil au hasard : mesurez d'abord l'impact sur un jeu de questions annotées.

Remettez `src/ops_assist/tools.py` dans son état d'origine :

```bash
git restore src/ops_assist/tools.py
```

Vous pouvez aussi observer l'effet d'un budget réduit à une seule recherche (`OPS_ASSIST_MAX_SEARCHES=1`) sans modifier aucun fichier :

```bash
OPS_ASSIST_MAX_SEARCHES=1 OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_agentic_rag.py
```

**Ce que vous devez voir** : le test `test_search_limit_trace_and_cli` échoue, car le modèle scripté reçoit le refus `knowledge_search_limit` dès sa 2e recherche (et ses 3e et 4e recherches), alors que le test attendait que seules les recherches au-delà de 3 soient refusées.

Relancez la commande normale sans `OPS_ASSIST_MAX_SEARCHES=1` pour vérifier que les 7 tests passent :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_agentic_rag.py
```

## Vérifier que vous avez réussi

- [ ] Vous avez observé `retrieval_quality` passer de `good` à `weak` quand la requête contient trop de mots absents des extraits.
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_agentic_rag.py` affiche `7 passed`.
- [ ] Vous avez observé l'effet de la modification du seuil `0.5` dans `src/ops_assist/tools.py` et du plafond `OPS_ASSIST_MAX_SEARCHES=1`.
- [ ] Vous savez expliquer pourquoi une consigne dans le prompt ne suffit pas à limiter le nombre de recherches d'un agent.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `FileNotFoundError` sur `knowledge-index.json` | Vous n'avez pas encore construit l'index : lancez l'étape 1 (`OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge index`) |
| `ValueError: OPS_ASSIST_MAX_SEARCHES must be a positive integer` | `OPS_ASSIST_MAX_SEARCHES` doit être un entier supérieur ou égal à `1` (`0` est refusé) |
| `test_agentic_rag.py` échoue encore à la fin de l'atelier | Lancez `git restore src/ops_assist/tools.py` puis vérifiez avec `git status` |

## Pour aller plus loin : observer la trace avec un modèle (facultatif)

Si vous avez configuré un modèle dans votre fichier `.env` (voir la partie facultative de l'[atelier 01](../01-premier-appel/README.md)), lancez une enquête en affichant la trace et l'évolution de la taille du contexte :

```bash
uv run --env-file .env ops-assist investigate "Pourquoi payment-api est lent ?" --show-context
```

**Ce que vous devez voir** : sous le rapport JSON, les lignes `Tool: search_knowledge ... quality=good` (ou `weak` / `knowledge_search_limit`), suivies du tableau qui indique à chaque tour d'agent la taille approximative de la requête envoyée au modèle.

## À retenir

- Dans le **RAG agentique**, l'agent choisit quand appeler `search_knowledge` et peut reformuler une requête dont la qualité (`retrieval_quality`) est jugée faible (`weak`).
- L'indicateur `retrieval_quality` est une simple heuristique de recouvrement de mots sur les 800 premiers caractères : un résultat `good` reste une donnée non fiable et ne prouve jamais la cause d'un incident.
- Comme un modèle peut ignorer son prompt et chercher en boucle, `SecurityBoundary` applique un plafond indépendant (`OPS_ASSIST_MAX_SEARCHES`, fixé à 3 par défaut) qui bloque et audite les appels excédentaires.
