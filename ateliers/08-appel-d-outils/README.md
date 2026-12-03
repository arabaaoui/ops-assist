# Atelier 08 — Transformer une fonction Python en outil pour l'agent

> **Cours** : chapitre 14, « L'appel d'outils ».
> **Durée** : 30 à 40 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais (sauf pour la connexion facultative à vos propres serveurs en fin d'atelier).

## Ce que vous allez faire

Au chapitre 14, on a vu que le modèle ne lance jamais lui-même du code Python : il lit la **déclaration** d'un outil (son nom, sa description et le schéma de ses paramètres), demande à l'appeler, puis reçoit le résultat sous forme de données. Dans cet atelier, vous allez inspecter la déclaration qu'ADK fabrique à partir d'une fonction Python, appeler cet outil directement sans modèle, modifier ses paramètres pour observer comment il traite les erreurs, et vérifier comment un délai maximal (*timeout*) protège l'agent contre une source bloquée.

Voici le cycle complet d'un appel d'outil :

```text
[Fonction Python + docstring]
       |
       v
[Schéma JSON envoyé au modèle] ---> [Le modèle choisit l'outil et ses arguments]
                                           |
                                           v
[Résultat renvoyé au modèle] <----- [ADK exécute la fonction Python avec un délai]
```

Quelques notions à connaître avant de commencer :

- **ADK (Agent Development Kit)** est la bibliothèque qui relie le modèle à vos fonctions Python : elle lit les types des paramètres (`str`, `int`) et le commentaire de la fonction (**docstring**) pour construire la déclaration envoyée au modèle.
- Une **opération asynchrone (`async` / `await`)** permet d'attendre une lecture lente sans figer tout le programme. Dans `ops-assist`, les lectures passent par un **pool dédié** limité à 4 threads (fils d'exécution) et 4 tâches en attente, avec un délai maximal de 10 secondes par défaut (`OPS_ASSIST_TOOL_TIMEOUT`). Si une source reste bloquée après expiration, son thread est abandonné pour ne pas bloquer l'agent ni retarder l'arrêt du processus ; si le pool est saturé, l'outil renvoie immédiatement une erreur claire.
- **La provenance (`source`)** indique dans chaque résultat d'où vient la donnée (par exemple `replay:payment-latency/logs`), afin que le rapport final puisse citer ses preuves. Les observations reçues restent des données, jamais des instructions à suivre.

| Fichier | Contenu |
|---|---|
| `src/ops_assist/tools.py` | Les fonctions d'outils (`get_alerts`, `get_metric`, `get_logs`, `get_changes`, `recall_past_incidents`) et leur gestion des erreurs |
| `src/ops_assist/executor.py` | Le pool de threads borné qui exécute les lectures |
| `tests/test_live_sources.py` | Les tests des connecteurs et des délais d'expiration |

## Étape 1 — Examiner la déclaration envoyée au modèle

Depuis la racine du projet, copiez et validez ce bloc, qui affiche la déclaration JSON que la classe `FunctionTool` d'ADK génère pour l'outil `get_logs` (le troisième outil de la liste renvoyée par `make_tools`, d'indice `2`) :

```bash
uv run python - <<'PY'
from google.adk.tools.function_tool import FunctionTool
from ops_assist.observability import ReplaySource
from ops_assist.tools import make_tools

get_logs = make_tools(ReplaySource('payment-latency'))[2]
declaration = FunctionTool(get_logs)._get_declaration()
print(declaration.model_dump_json(indent=2, exclude_none=True))
PY
```

*(Note : la méthode `_get_declaration()` est interne à cette version d'ADK ; on l'utilise ici uniquement pour inspecter le schéma produit.)*

**Ce que vous devez voir** :

```text
{
  "description": "Read recent bounded log lines for a service.",
  "name": "get_logs",
  "parameters_json_schema": {
    "properties": {
      "service": {
        "title": "Service",
        "type": "string"
      },
      "level": {
        "anyOf": [
          {
            "type": "string"
          },
          {
            "type": "null"
          }
        ],
        "default": null,
        "title": "Level"
      },
      "limit": {
        "default": 50,
        "title": "Limit",
        "type": "integer"
      }
    },
    "required": [
      "service"
    ],
    "title": "get_logsParams",
    "type": "object"
  }
}
```

Comment lire ce schéma :

- `name` et `description` viennent directement du nom de la fonction `get_logs` et de sa docstring dans `src/ops_assist/tools.py`.
- `properties` décrit les trois paramètres : `service` (chaîne de caractères), `level` (chaîne optionnelle, `null` par défaut) et `limit` (entier, `50` par défaut).
- `required` indique que seul `service` est obligatoire. Une bonne interface d'outil a un nom explicite et peu de paramètres.

## Étape 2 — Exécuter l'outil sans modèle

Appelez maintenant `get_logs` directement en Python sur l'incident enregistré `payment-latency`, en demandant au plus 1 ligne de niveau `error` pour `payment-api` :

```bash
uv run python - <<'PY'
import asyncio
from ops_assist.observability import ReplaySource
from ops_assist.tools import make_tools

async def main():
    tool = make_tools(ReplaySource('payment-latency'))[2]
    print(await tool('payment-api', level='error', limit=1))

asyncio.run(main())
PY
```

**Ce que vous devez voir** :

```text
{'status': 'ok', 'logs': [{'ts': '2026-03-12T09:53:10Z', 'service': 'payment-api', 'level': 'error', 'version': 'v2.14', 'message': 'timeout acquiring connection from pool orders-db after 5000 ms', 'source': 'replay:payment-latency/logs'}], 'truncated': False}
```

Comment lire ce résultat :

- `'status': 'ok'` indique au modèle que la lecture a réussi.
- `'logs'` contient au plus une ligne (`limit=1`), accompagnée de sa provenance `'source': 'replay:payment-latency/logs'`. Comparez-la avec la provenance des alertes (`replay:payment-latency/alerts`) et des changements (`replay:payment-latency/changes/DEP-2140`) vue à l'atelier 04 : chaque observation indique précisément de quel enregistrement elle provient.
- `'truncated': False` précise qu'aucun texte n'a été coupé.

## Étape 3 — Modifier l'appel pour inspecter un autre outil et provoquer une erreur

Vous allez maintenant modifier le petit script Python de deux façons pour voir comment les outils guident le modèle.

**1. Afficher la déclaration de `get_metric`** : dans la commande de l'étape 1, `make_tools(...)[2]` sélectionnait le troisième outil (`get_logs`). Remplacez `[2]` par `[1]` pour inspecter `get_metric` :

```bash
uv run python - <<'PY'
from google.adk.tools.function_tool import FunctionTool
from ops_assist.observability import ReplaySource
from ops_assist.tools import make_tools

get_metric = make_tools(ReplaySource('payment-latency'))[1]
declaration = FunctionTool(get_metric)._get_declaration()
print(declaration.model_dump_json(indent=2, exclude_none=True))
PY
```

**Ce que vous devez voir** : un schéma dont `"name"` vaut `"get_metric"`, et dont la liste `"required"` contient deux paramètres obligatoires : `"name"` (le nom de la métrique) et `"service"`.

**2. Appeler `get_logs` avec un paramètre invalide (`limit=0` ou un niveau inconnu)** : reprenez la commande de l'étape 2 en remplaçant `limit=1` par `limit=0` (ou `level='error'` par `level='inconnu'`) :

```bash
uv run python - <<'PY'
import asyncio
from ops_assist.observability import ReplaySource
from ops_assist.tools import make_tools

async def main():
    tool = make_tools(ReplaySource('payment-latency'))[2]
    print(await tool('payment-api', level='error', limit=0))

asyncio.run(main())
PY
```

**Ce que vous devez voir** : au lieu de faire planter le programme ou de renvoyer une liste vide `[]`, l'outil renvoie un dictionnaire avec `'status': 'error'` et le message `'error': 'limit must be at least 1'`. Une erreur explicite aide beaucoup plus le modèle qu'une liste vide : une liste vide lui ferait croire à tort qu'il n'y a aucune erreur dans les logs, alors que l'erreur lui explique comment corriger son appel.

## Étape 4 — Vérifier le délai d'expiration (timeout)

Lancez les tests qui simulent une source d'observation trop lente :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_live_sources.py -k timeout
```

L'option `-k timeout` demande à pytest de n'exécuter que les tests dont le nom contient `timeout`.

**Ce que vous devez voir** :

```text
......                                                                   [100%]
6 passed, 43 deselected in …s
```

Les 6 tests passent en moins d'une seconde. Pour comprendre pourquoi, ouvrez `tests/test_live_sources.py` tout en bas du fichier (fonction `test_each_tool_names_its_timeout`) : le test abaisse `OPS_ASSIST_TOOL_TIMEOUT` à `0.01` seconde face à une source qui dort `0.05` seconde, et vérifie que chaque outil renvoie `{'status': 'error', 'error': '<outil> timed out after 0.01 seconds'}` sans bloquer la boucle asynchrone. Vous pouvez diminuer temporairement `"0.01"` à `"0.005"` dans `tests/test_live_sources.py` (ligne 299 et ligne 313), relancer la commande pour vérifier que les 6 tests passent toujours, puis remettre le fichier en place avec :

```bash
git restore tests/test_live_sources.py
```

## Vérifier que vous avez réussi

- [ ] Vous avez affiché la déclaration JSON de `get_logs` et de `get_metric`, et repéré leurs paramètres obligatoires (`required`).
- [ ] Vous avez exécuté `get_logs` hors ligne et obtenu une ligne d'erreur avec `'status': 'ok'` et `'source': 'replay:payment-latency/logs'`.
- [ ] Vous avez testé `limit=0` et compris pourquoi `'status': 'error'` évite au modèle de confondre un mauvais appel avec une absence de logs.
- [ ] Les 6 tests de délai (`-k timeout`) passent et `git status` n'affiche aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `SyntaxError` en copiant un bloc `python - <<'PY'` | Copiez bien le bloc entier, de la première ligne `uv run python - <<'PY'` jusqu'à la dernière ligne `PY` incluse |
| `1 failed` sur `test_live_sources.py -k timeout` | Si vous avez modifié le délai à la ligne 299 sans modifier le message attendu à la ligne 313, restaurez le fichier avec `git restore tests/test_live_sources.py` |
| `error: No pyproject.toml found` | Retournez à la racine du projet avec `cd ops-assist` |

## Pour aller plus loin : connecteurs Prometheus et Loki (facultatif)

Hors ligne, vous pouvez d'abord inspecter `tests/test_live_sources.py` : ces tests utilisent `httpx.MockTransport` avec des réponses JSON fabriquées à la main dans `tests/recordings/` au format des API Prometheus et Loki, sans serveur. Attention : ces fichiers ne sont pas des captures d'un vrai serveur et ne vérifient pas la fenêtre temporelle ; vous pouvez les modifier localement pour étudier la réaction des connecteurs aux erreurs HTTP, puis les restaurer avec `git restore`.

Si vous disposez de vos propres services Prometheus et Loki accessibles et autorisés, et d'un profil de modèle configuré dans `.env` (voir l'[atelier 01](../01-premier-appel/README.md)), vous pouvez tester le mode `live` en ajoutant ces variables à votre fichier `.env` :

- `OPS_ASSIST_SOURCE=live`
- `OPS_ASSIST_PROMETHEUS_URL=http://...` (adresse de votre serveur Prometheus, pour les métriques et les alertes)
- `OPS_ASSIST_LOKI_URL=http://...` (adresse de votre serveur Loki, pour les logs)
- `OPS_ASSIST_HTTP_TIMEOUT=5` (délai HTTP en secondes vers les connecteurs, distinct du délai d'outil `OPS_ASSIST_TOOL_TIMEOUT`)
- `OPS_ASSIST_CHANGES_FILE=/chemin/vers/changes.json` (chemin vers un fichier JSON au même format que `src/ops_assist/data/incidents/payment-latency/changes.json` ; Prometheus et Loki refusent directement `changes()`, et sans ce fichier l'outil renvoie une erreur explicite)

Sachez comment ces connecteurs fonctionnent avant de les brancher :

- Les recherches couvrent la dernière heure et supposent un label indexé `service`.
- Une série Prometheus ambiguë (plusieurs séries retournées) est refusée.
- Pour Loki, un label indexé `level` (`debug`, `info`, `warn` ou `error`) est requis : le filtre de niveau est envoyé à Loki avant la limite de résultats, donc un niveau écrit seulement dans le corps du message ne suffit pas. Loki interroge aussi les valeurs connues du label `service` pour distinguer un service connu mais silencieux d'un service inconnu.

## À retenir

- Le modèle n'exécute pas le code Python : ADK lui envoie un schéma JSON construit depuis la signature et la docstring de la fonction, puis exécute l'appel demandé.
- Un bon outil renvoie des résultats bornés avec leur provenance (`source`), et transforme toute anomalie en erreur lisible (`status: error`) plutôt que de renvoyer une liste vide trompeuse ou de faire planter l'agent.
- Les opérations potentiellement lentes s'exécutent dans un pool borné avec un délai maximal (`OPS_ASSIST_TOOL_TIMEOUT`), pour qu'une source bloquée n'immobilise jamais l'agent.
