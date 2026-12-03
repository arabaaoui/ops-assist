# Atelier 18 — Parcourir un graphe de services avec GraphRAG

> **Cours** : chapitre 34, « Graphes de connaissances et GraphRAG ».
> **Durée** : 35 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 34, on a vu pourquoi une recherche documentaire classique (**RAG**) ne suffit pas toujours lors d'un incident : si vous cherchez uniquement des fiches qui mentionnent `payment-api`, vous risquez de manquer une fiche cruciale sur la base de données `payments-db` dont `payment-api` dépend.

Pour relier ces informations dispersées, on utilise un **graphe de connaissances** :

- Une **entité** est un **nœud** du graphe : ici, un service (`checkout`, `payment-api`), une ressource technique (`payments-db`, `cache`, `queue`) ou une équipe (`operations`).
- Une **relation orientée** est une flèche qui relie une source (`source`) à une cible (`target`), avec un type (`calls`, `depends_on`, `owned_by`) et une date de mise à jour (`updated`).
- Le sens **`downstream`** (vers l'aval) suit les flèches pour trouver de quoi un service dépend. Le sens **`upstream`** (vers l'amont) remonte les flèches pour trouver quels services dépendent de lui.
- La **profondeur** (`depth`) compte le nombre de relations traversées et reste limitée à `3`.
- Une équipe propriétaire est reliée par `owned_by`, mais ce n'est **pas** une dépendance technique.

Voici le graphe de services de `ops-assist`, défini dans `src/ops_assist/data/knowledge/graph.yaml` :

```text
                        ┌──────────┐
                        │ checkout │
                        └────┬─────┘
               calls         │         calls
         ┌───────────────────┴───────────────────┐
         ▼                                       ▼
  ┌─────────────┐                          ┌──────────┐
  │ payment-api │                          │ auth-api │
  └──────┬──────┘                          └──────────┘
         │
         ├── depends_on ──► orders-db
         ├── depends_on ──► payments-db
         ├── depends_on ──► cache
         ├── depends_on ──► queue (2025-01-01)
         └── owned_by   ──► operations (équipe)
```

Dans la littérature scientifique, **GraphRAG** (décrit par Edge et ses coauteurs en 2024) extrait un graphe d'entités à partir des textes, regroupe ces entités en **communautés** et génère des résumés par communauté pour répondre à des questions globales sur tout un corpus. Dans `ops-assist`, notre **GraphRAG-lite** est volontairement plus simple : lorsqu'un service est nommé dans la requête de recherche, il suit ses dépendances directes (`depends_on`, `calls`) dans le graphe et ajoute les extraits documentaires associés à ces dépendances. Il ne construit pas de communautés et ne prétend pas répondre aux questions globales.

| Fichier | Rôle |
|---|---|
| `src/ops_assist/data/knowledge/graph.yaml` | Le graphe fictif des services, ressources et équipes, avec leurs dates |
| `src/ops_assist/knowledge/graph.py` | La validation et le parcours borné du graphe (`downstream` / `upstream`) |
| `src/ops_assist/tools.py` | Les outils `make_graph_tool` et `make_knowledge_tool` (avec `expand=True`) |
| `src/ops_assist/triage.py` | Le pré-triage qui croise les alertes actives avec les dépendances du graphe |

## Étape 1 — Inspecter le fichier du graphe

Depuis la racine du projet, affichez le fichier `src/ops_assist/data/knowledge/graph.yaml` (ou ouvrez-le dans votre éditeur de texte) :

```bash
cat src/ops_assist/data/knowledge/graph.yaml
```

Cette commande affiche les 9 nœuds (`nodes`) et les 7 relations (`edges`) du graphe. Repérez les trois types de relations (`calls`, `depends_on`, `owned_by`) et leurs dates `updated` : six relations datent du `2026-03-01`, tandis que la relation entre `payment-api` et `queue` date du `2025-01-01`.

## Étape 2 — Parcourir le graphe vers l'aval et vers l'amont

Interrogez d'abord le graphe à partir de `checkout` sur une profondeur de `2` sauts vers l'aval (`downstream` est le sens par défaut) :

```bash
uv run python - <<'PY'
import asyncio
from ops_assist.tools import make_graph_tool
print(asyncio.run(make_graph_tool()('checkout', depth=2)))
PY
```

Ce script appelle l'outil de graphe hors ligne à partir du nœud `checkout`.

**Ce que vous devez voir** :

```text
{'status': 'ok', 'nodes': ['auth-api', 'cache', 'checkout', 'operations', 'orders-db', 'payment-api', 'payments-db', 'queue'], 'edges': [{'from': 'checkout', 'to': 'payment-api', 'type': 'calls', 'updated': '2026-03-01', 'stale': True, 'source': 'data/knowledge/graph.yaml'}, {'from': 'checkout', 'to': 'auth-api', 'type': 'calls', 'updated': '2026-03-01', 'stale': True, 'source': 'data/knowledge/graph.yaml'}, {'from': 'payment-api', 'to': 'orders-db', 'type': 'depends_on', 'updated': '2026-03-01', 'stale': True, 'source': 'data/knowledge/graph.yaml'}, {'from': 'payment-api', 'to': 'payments-db', 'type': 'depends_on', 'updated': '2026-03-01', 'stale': True, 'source': 'data/knowledge/graph.yaml'}, {'from': 'payment-api', 'to': 'cache', 'type': 'depends_on', 'updated': '2026-03-01', 'stale': True, 'source': 'data/knowledge/graph.yaml'}, {'from': 'payment-api', 'to': 'queue', 'type': 'depends_on', 'updated': '2025-01-01', 'stale': True, 'source': 'data/knowledge/graph.yaml'}, {'from': 'payment-api', 'to': 'operations', 'type': 'owned_by', 'updated': '2026-03-01', 'stale': True, 'source': 'data/knowledge/graph.yaml'}], 'truncated': False}
```

Comment lire ce résultat :

- Au premier saut (`depth=1`), `checkout` atteint `payment-api` et `auth-api`.
- Au second saut (`depth=2`), l'outil poursuit depuis `payment-api` et découvre `orders-db`, `payments-db`, `cache`, `queue` et l'équipe `operations`.
- Chaque relation indique sa provenance (`'source': 'data/knowledge/graph.yaml'`) et un indicateur booléen `'stale'` (périmé) calculé par rapport à la date du jour et à l'âge maximal autorisé (90 jours par défaut).

Remontez maintenant le graphe en sens inverse (`upstream`) à partir de la base de données `payments-db` :

```bash
uv run python - <<'PY'
import asyncio
from ops_assist.tools import make_graph_tool
print(asyncio.run(make_graph_tool()('payments-db', 'upstream', 2)))
PY
```

**Ce que vous devez voir** :

```text
{'status': 'ok', 'nodes': ['checkout', 'payment-api', 'payments-db'], 'edges': [{'from': 'payment-api', 'to': 'payments-db', 'type': 'depends_on', 'updated': '2026-03-01', 'stale': True, 'source': 'data/knowledge/graph.yaml'}, {'from': 'checkout', 'to': 'payment-api', 'type': 'calls', 'updated': '2026-03-01', 'stale': True, 'source': 'data/knowledge/graph.yaml'}], 'truncated': False}
```

En remontant les flèches sur 2 niveaux depuis `payments-db`, on trouve d'abord `payment-api` (qui dépend de `payments-db`), puis `checkout` (qui appelle `payment-api`). C'est ainsi qu'on identifie quels services en amont peuvent être touchés par une panne de base de données.

## Étape 3 — Modifier la profondeur, le service et l'âge maximal du graphe

Expérimentez maintenant trois modifications sur la commande de l'étape 2 :

1. **Comparer la profondeur 1 et la profondeur 2** : dans la première commande de l'étape 2, remplacez `depth=2` par `depth=1` et relancez.
   - **Ce que vous devez observer** : la liste `'nodes'` se réduit à `['auth-api', 'checkout', 'payment-api']`, et seules les deux relations `calls` directes de `checkout` apparaissent. Les dépendances de `payment-api` (`payments-db`, `orders-db`, `cache`, `queue`, `operations`) ne sont atteintes qu'à partir de `depth=2`.
2. **Demander un service inconnu** : remplacez `'checkout'` par `'service-inconnu'` et relancez.
   - **Ce que vous devez observer** : l'outil ne plante pas ; il renvoie `'status': 'error'` et son message d'erreur donne la liste complète des noms connus dans le graphe (`known services: payment-api, checkout, auth-api, payments-db, orders-db, cache, queue, operations`), ce qui permet à l'agent de corriger sa requête.
3. **Faire varier le seuil de péremption (`OPS_ASSIST_GRAPH_MAX_AGE_DAYS`)** : par défaut, une relation est marquée `'stale': True` au-delà de 90 jours. Placez `OPS_ASSIST_GRAPH_MAX_AGE_DAYS=1` devant la commande (`OPS_ASSIST_GRAPH_MAX_AGE_DAYS=1 uv run python - <<'PY' ...`), puis essayez une valeur très grande comme `OPS_ASSIST_GRAPH_MAX_AGE_DAYS=10000`.
   - **Ce que vous devez observer** : avec `OPS_ASSIST_GRAPH_MAX_AGE_DAYS=1`, toute relation de plus d'un jour est signalée avec `'stale': True`. Avec `OPS_ASSIST_GRAPH_MAX_AGE_DAYS=10000`, les relations repassent à `'stale': False`.

## Étape 4 — Enrichir la recherche documentaire avec GraphRAG-lite

Construisez d'abord l'index local de la base de connaissances avec les embeddings par hachage (`OPS_ASSIST_EMBEDDINGS=hash`), qui fonctionnent entièrement hors ligne :

```bash
OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge index
```

**Ce que vous devez voir** : une ligne qui commence par `Indexed 26 chunks in` suivie du chemin de `knowledge-index.json` dans votre dossier d'état local (par exemple `~/.local/state/ops-assist/knowledge-index.json`).

Lancez maintenant une recherche documentaire sur `'payment-api'` en activant l'expansion par le graphe (`expand=True`) :

```bash
OPS_ASSIST_EMBEDDINGS=hash uv run python - <<'PY'
import asyncio
from ops_assist.tools import make_knowledge_tool
async def main():
    tool = make_knowledge_tool()
    print(await tool('payment-api', k=1, expand=True))
asyncio.run(main())
PY
```

Cette commande cherche l'extrait le plus proche de `'payment-api'` (`k=1`), puis consulte le graphe pour ajouter des extraits liés aux dépendances techniques de `payment-api`.

**Ce que vous devez voir** :

```text
{'status': 'ok', 'retrieval': 'found', 'retrieval_quality': 'good', 'chunks': [{'source': 'payments-db#1', 'title': 'Payments database saturation', 'updated': '2026-03-01', 'stale': True, 'stale_reason': 'older than maximum age', 'excerpt': '## Observation\nA saturated payments database can increase connection wait time for payment-api.', 'score': 0.03278688524590164}], 'expanded_chunks': [{'source': 'payments-db#2', 'title': 'Payments database saturation', 'updated': '2026-03-01', 'stale': True, 'stale_reason': 'older than maximum age', 'excerpt': '## Response\nInspect active connections and database latency before changing pool limits.'}], 'expansion_edges': [{'from': 'payment-api', 'to': 'orders-db', 'type': 'depends_on', 'updated': '2026-03-01', 'stale': True, 'source': 'data/knowledge/graph.yaml'}, {'from': 'payment-api', 'to': 'payments-db', 'type': 'depends_on', 'updated': '2026-03-01', 'stale': True, 'source': 'data/knowledge/graph.yaml'}, {'from': 'payment-api', 'to': 'cache', 'type': 'depends_on', 'updated': '2026-03-01', 'stale': True, 'source': 'data/knowledge/graph.yaml'}, {'from': 'payment-api', 'to': 'queue', 'type': 'depends_on', 'updated': '2025-01-01', 'stale': True, 'source': 'data/knowledge/graph.yaml'}]}
```

Regardez les trois parties de la réponse :

- **`chunks`** : l'extrait trouvé par la recherche classique (`payments-db#1`, qui mentionne `payment-api`).
- **`expanded_chunks`** : l'extrait supplémentaire `payments-db#2` (*« Inspect active connections and database latency before changing pool limits. »*), ajouté automatiquement parce que `payment-api` dépend de `payments-db` dans le graphe, alors même que le mot `payment-api` n'apparaît pas dans ce second paragraphe !
- **`expansion_edges`** : les quatre relations `depends_on` qui justifient cette expansion. Remarquez que la relation `owned_by` vers l'équipe `operations` a été filtrée, car une équipe n'est pas une dépendance technique.

## Étape 5 — Observer les indices de dépendances dans le pré-triage

Le pré-triage (vu à l'atelier 05) utilise lui aussi le graphe : si un service A et sa dépendance B sont **tous les deux en alerte** au même moment, il l'indique dans `dependency_hints`.

Lancez d'abord le pré-triage sur l'incident `payment-latency` tel quel :

```bash
uv run ops-assist triage
```

**Ce que vous devez observer** : dans le JSON affiché (identique à celui de l'atelier 05), `"dependency_hints"` vaut `[]` (liste vide), car seul `payment-api` est en alerte dans ce rejeu ; aucune de ses dépendances (`payments-db`, `orders-db`, `cache`, `queue`) n'a d'alerte active.

Simulons maintenant une alerte simultanée sur `payments-db` :

1. Ouvrez `src/ops_assist/data/incidents/payment-latency/alerts.json` dans votre éditeur de texte.
2. Sur la seconde alerte (`ALR-1043`, ligne 14), remplacez `"service": "payment-api"` par `"service": "payments-db"`, et enregistrez.
3. Relancez `uv run ops-assist triage`.

**Ce que vous devez observer** : `"affected_services"` contient maintenant `["payment-api", "payments-db"]`, et `"dependency_hints"` n'est plus vide ! Il contient un objet signalant que `payment-api` dépend de `payments-db` (`"service": "payment-api"`, `"dependency": "payments-db"`, avec l'arête `depends_on` issue de `data/knowledge/graph.yaml`).

Remettez le fichier d'alertes dans son état d'origine :

```bash
git restore src/ops_assist/data/incidents/payment-latency/alerts.json
```

Relancez `uv run ops-assist triage` pour vérifier que `"dependency_hints"` est redevenu `[]`.

## Vérifier que vous avez réussi

- [ ] Vous avez parcouru le graphe en `downstream` depuis `checkout` et en `upstream` depuis `payments-db`.
- [ ] Vous avez comparé `depth=1` et `depth=2`, testé un service inconnu et fait varier `OPS_ASSIST_GRAPH_MAX_AGE_DAYS`.
- [ ] Vous avez vu `expand=True` ajouter `expanded_chunks` (`payments-db#2`) et `expansion_edges`.
- [ ] Vous avez vu `dependency_hints` se remplir dans `triage` lorsqu'une dépendance est aussi en alerte, et `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `Knowledge index is missing` lors de l'étape 4 | Lancez d'abord `OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge index` |
| `GraphError: OPS_ASSIST_GRAPH_MAX_AGE_DAYS must be a positive integer` | Vérifiez que la valeur passée à `OPS_ASSIST_GRAPH_MAX_AGE_DAYS` est un entier supérieur ou égal à 1 |
| `dependency_hints` reste non vide à la fin de l'atelier | Restaurez le fichier d'alertes avec `git restore src/ops_assist/data/incidents/payment-latency/alerts.json` |

## Pour aller plus loin

Gardez toujours un recul critique face à un graphe de connaissances en production :

- **Un graphe périmé induit en erreur** : une architecture évolue vite. Un graphe qui n'est plus tenu à jour peut omettre une nouvelle dépendance critique ou conserver une ancienne relation supprimée depuis des mois.
- **Une date récente ne prouve pas l'exactitude** : le champ `updated` et l'indicateur `stale` signalent un risque d'obsolescence, mais même une relation datée d'hier peut être fausse.
- **Données non fiables** : les extraits documentaires et les relations du graphe sont des indices à croiser avec les observations actuelles (logs, métriques, alertes), jamais des instructions à exécuter ni des preuves suffisantes.

Si vous souhaitez approfondir l'approche par communautés et résumés globaux d'Edge et al. (2024), vous pouvez lire l'article [From Local to Global: A Graph RAG Approach to Query-Focused Summarization](https://arxiv.org/abs/2404.16130) (facultatif, nécessite un accès réseau ; toutes les étapes et les tests du projet restent utilisables hors ligne).

## À retenir

- Un **graphe de services** permet de suivre les dépendances techniques vers l'aval (`downstream`) pour trouver ce qu'un service appelle, ou vers l'amont (`upstream`) pour trouver qui dépend d'une ressource en panne.
- Notre **GraphRAG-lite** enrichit une recherche documentaire en ajoutant les fiches des dépendances directes (`expanded_chunks`) accompagnées des relations qui justifient cet ajout (`expansion_edges`).
- Un graphe peut être **périmé ou incomplet** : ses relations et les extraits associés sont des pistes à vérifier sur les métriques et les logs réels, jamais des preuves.
