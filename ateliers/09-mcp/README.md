# Atelier 09 — Exposer et appeler des outils avec MCP

> **Cours** : chapitre 21, « MCP, un standard pour atteindre les outils » ; chapitre 22, « MCP en pratique ».
> **Durée** : 30 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Aux chapitres 21 et 22, on a vu que **MCP** (*Model Context Protocol*) est un standard qui sépare l'agent des outils qu'il utilise :

- Un **serveur MCP** expose des outils (leurs noms, leurs descriptions et le schéma de leurs arguments). Lorsqu'on le lui demande, c'est le serveur qui exécute la fonction Python et renvoie le résultat : le modèle d'IA n'exécute jamais le code lui-même.
- Un **client MCP** se connecte au serveur, découvre la liste des outils disponibles, puis les appelle avec des arguments.
- Le **transport stdio** (entrée et sortie standard) relie un client et un serveur sur la même machine : le client lance le serveur comme un sous-processus et échange des messages JSON-RPC sur son entrée standard (`stdin`) et sa sortie standard (`stdout`). La sortie standard (`stdout`) est strictement réservée au protocole MCP ; les logs de diagnostic du serveur passent sur la sortie d'erreur (`stderr`).

```text
┌───────────────────────────┐   requêtes JSON-RPC (stdin)    ┌───────────────────────────┐
│        Client MCP         │ ─────────────────────────────► │        Serveur MCP        │
│   (script ou agent ADK)   │ ◄───────────────────────────── │   ops-assist mcp-serve    │
└───────────────────────────┘   réponses JSON-RPC (stdout)   └───────────────────────────┘
                                                                           │
                                                                           ▼ stderr
                                                             INFO: Starting ops-assist MCP server
```

Dans ce projet, le SDK MCP 2 appelle `MCPServer` la classe qui s'appelait auparavant `FastMCP`. Le serveur MCP de `ops-assist` réutilise exactement les mêmes fonctions bornées en lecture seule que l'agent en mode direct (`inprocess`).

Vous allez voir comment le serveur démarre, écrire un appel client MCP hors ligne pour découvrir et interroger les quatre outils d'observation, modifier cet appel pour tester d'autres outils et les cas d'erreur, puis vérifier comment l'agent ADK consomme ce serveur MCP.

| Fichier | Rôle |
|---|---|
| `src/ops_assist/mcp_server.py` | Le serveur MCP qui expose les quatre outils d'observation sur `stdio` |
| `src/ops_assist/tools.py` | Les fonctions bornées partagées entre le mode direct et le serveur MCP |
| `src/ops_assist/agent.py` | Le branchement de l'agent ADK sur le serveur MCP quand `OPS_ASSIST_TOOLS=mcp` |
| `tests/test_mcp.py` | Les tests hors ligne de parité, d'enveloppe MCP et de sécurité |

## Étape 1 — Comprendre comment le serveur MCP est lancé

Le serveur MCP se lance avec la sous-commande `mcp-serve` :

```bash
uv run ops-assist mcp-serve
```

Cette commande démarre `src/ops_assist/mcp_server.py`, qui utilise par défaut les données de rejeu (`replay`). Comme le serveur attend des messages JSON-RPC d'un client MCP sur son entrée standard (`stdin`), **aucun affichage interactif n'apparaît** à part sa ligne de démarrage sur la sortie d'erreur (`stderr`).

Si vous avez tapé cette commande seul dans votre terminal, appuyez sur **Ctrl+C** pour l'arrêter et reprendre la main. À l'étape suivante, c'est le client Python qui lancera et fermera ce serveur automatiquement.

## Étape 2 — Découvrir et appeler les outils depuis un client MCP

Depuis la racine du projet, copiez et collez ce bloc complet dans votre terminal :

```bash
OPS_ASSIST_SOURCE=replay OPS_ASSIST_INCIDENT=payment-latency uv run python - <<'PY'
import asyncio
import os
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    params = StdioServerParameters(command=sys.executable,
        args=['-m', 'ops_assist.mcp_server'], env={
            'OPS_ASSIST_SOURCE': os.environ['OPS_ASSIST_SOURCE'],
            'OPS_ASSIST_INCIDENT': os.environ['OPS_ASSIST_INCIDENT']})
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print([tool.name for tool in (await session.list_tools()).tools])
            print((await session.call_tool('get_alerts', {})).structured_content)

asyncio.run(main())
PY
```

Ce script Python lance le serveur MCP local en sous-processus, ouvre une session MCP (`session.initialize()`), demande la liste des outils (`session.list_tools()`), appelle l'outil `get_alerts` sans argument, puis ferme proprement la session et le processus serveur en sortant des blocs `async with`.

**Ce que vous devez voir** :

```text
['get_alerts', 'get_metric', 'get_logs', 'get_changes']
{'status': 'ok', 'alerts': [{'id': 'ALR-1042', 'name': 'HighLatencyP95', 'service': 'payment-api', 'severity': 'warning', 'since': '2026-03-12T09:02:00Z', 'summary': 'p95 latency above 750 ms for 5 minutes', 'source': 'replay:payment-latency/alerts'}, {'id': 'ALR-1043', 'name': 'ErrorRateElevated', 'service': 'payment-api', 'severity': 'info', 'since': '2026-03-12T09:10:00Z', 'summary': '5xx rate above 1 % for 5 minutes', 'source': 'replay:payment-latency/alerts'}], 'truncated': False}
INFO:__main__:Starting ops-assist MCP server
```

Comment lire cette sortie :

- **Première ligne** : les quatre outils d'observation découverts par le client (`get_alerts`, `get_metric`, `get_logs`, `get_changes`). Vous remarquerez que l'outil de rappel de mémoire (`recall_past_incidents`) n'apparaît pas dans cette liste : le serveur MCP n'expose que la liste blanche `MCP_EXPOSED_TOOLS` des quatre outils d'observation en lecture seule, tandis que le rappel de mémoire reste une fonction locale dans le processus principal de l'agent.
- **Deuxième ligne** : le contenu structuré (`structured_content`) renvoyé par `get_alerts`. On y retrouve `'status': 'ok'`, les deux alertes de `payment-api` et leur provenance `'source': 'replay:payment-latency/alerts'`.
- **Sur `stderr`** : le message `INFO:__main__:Starting ops-assist MCP server` a été écrit sur la sortie d'erreur pour ne pas polluer le flux JSON-RPC sur `stdout`.

## Étape 3 — Modifier l'appel client pour tester d'autres outils et les cas d'erreur

Dans la commande de l'étape 2, la ligne qui appelle l'outil est :

```python
            print((await session.call_tool('get_alerts', {})).structured_content)
```

Vous allez modifier cette ligne trois fois pour explorer les autres outils et comprendre comment MCP distingue une erreur de protocole d'une erreur métier :

1. **Lire les changements d'un service** : remplacez `'get_alerts', {}` par `'get_changes', {'service': 'payment-api'}` et relancez le bloc dans le terminal.
   - **Ce que vous devez observer** : la deuxième ligne affiche `'status': 'ok'` et la liste `changes` contenant les changements de `payment-api` (`CHG-311` et `DEP-2140`), chacun accompagné de sa provenance `'source'` (par exemple `'replay:payment-latency/changes/DEP-2140'`).
2. **Lire une seule ligne de log** : remplacez l'appel par `'get_logs', {'service': 'payment-api', 'limit': 1}` et relancez.
   - **Ce que vous devez observer** : la liste `logs` ne contient qu'un seul événement, et le champ `'truncated'` vaut `True` pour signaler que d'autres lignes existent. Le dictionnaire reçu est strictement identique à celui de la fonction Python appelée directement en mode `inprocess`.
3. **Demander une métrique inconnue** : remplacez l'appel par `'get_metric', {'name': 'unknown', 'service': 'payment-api'}` et relancez.
   - **Ce que vous devez observer** : le script ne plante pas ! L'échange MCP réussit, mais le dictionnaire `structured_content` contient `'status': 'error'` avec un message indiquant que la métrique est inconnue.
   - **Pourquoi est-ce important ?** Il y a deux niveaux d'erreur bien distincts : une **erreur de protocole** (le serveur MCP est tombé, le nom de l'outil n'existe pas ou la connexion a expiré) et un **`status: error` renvoyé par l'outil** (le protocole a fonctionné normalement, et l'outil informe proprement le modèle que le service ou la métrique demandé n'existe pas).

## Étape 4 — Vérifier la consommation par l'agent ADK sans modèle réel

L'agent ADK peut utiliser les outils soit directement dans son propre processus (`OPS_ASSIST_TOOLS=inprocess`, le choix par défaut), soit à travers le serveur MCP (`OPS_ASSIST_TOOLS=mcp`). Lancez la suite de tests MCP hors ligne :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_mcp.py
```

Cette commande exécute les 8 tests de `tests/test_mcp.py` avec un modèle scripté (sans réseau ni clé d'API). La variable `OPS_ASSIST_TEST_ASYNC_TICK=1` accélère uniquement le réveil de la boucle asynchrone des sous-processus pendant les tests.

**Ce que vous devez voir** :

```text
........                                                                 [100%]
8 passed in …s (0:01:19)
```

Voici ce que ces 8 tests vérifient dans `src/ops_assist/agent.py` et `src/ops_assist/mcp_server.py` :

- **Parité exacte** : pour les quatre outils (`get_alerts`, `get_metric`, `get_logs`, `get_changes`), la réponse via MCP est identique au mode direct `inprocess`.
- **Boucle de l'agent** : l'agent ADK démarre le serveur enfant, lui transmet la configuration de source (`OPS_ASSIST_SOURCE`) et l'incident choisi (`OPS_ASSIST_INCIDENT`, y compris quand on passe `--incident` en ligne de commande), reçoit l'enveloppe MCP et produit son rapport.
- **Cloisonnement et limites du sous-processus** :
  - Les clés secrètes des modèles (comme `OPENAI_API_KEY`) ne sont **pas** copiées dans l'environnement du serveur MCP enfant.
  - Le serveur MCP fonctionne toujours en lecture seule, même si `OPS_ASSIST_ALLOW_WRITES` est défini.
  - Le pré-triage et le rappel de mémoire (`recall_past_incidents`) restent exécutés dans le processus principal.
  - Si du code Python tente d'injecter directement un objet `ObservationSource` en mémoire tout en demandant `OPS_ASSIST_TOOLS=mcp`, `ops-assist` le refuse explicitement : un objet Python en mémoire ne peut pas traverser la frontière d'un sous-processus `stdio`.

## Vérifier que vous avez réussi

- [ ] Le script client de l'étape 2 affiche la liste `['get_alerts', 'get_metric', 'get_logs', 'get_changes']` et les deux alertes de `payment-latency`.
- [ ] Vous avez modifié l'appel client pour interroger `get_changes`, `get_logs` (avec `limit: 1`) et `get_metric` sur une métrique inconnue (`status: error`).
- [ ] Vous savez expliquer pourquoi `recall_past_incidents` n'est pas dans la liste MCP et pourquoi une source Python injectée en mémoire est refusée en mode `mcp`.
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_mcp.py` affiche `8 passed`.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| Le terminal reste bloqué après `uv run ops-assist mcp-serve` | C'est normal : le serveur attend des messages JSON-RPC sur `stdin`. Appuyez sur **Ctrl+C** pour l'arrêter |
| `KeyError: 'OPS_ASSIST_SOURCE'` à l'étape 2 | Vous avez oublié le début de la première ligne (`OPS_ASSIST_SOURCE=replay OPS_ASSIST_INCIDENT=payment-latency`) avant `uv run python` |
| `SyntaxError` en modifiant l'appel à l'étape 3 | Vérifiez que les accolades `{...}` et les apostrophes autour des noms de clés (`'service': 'payment-api'`) sont bien fermées |

## Pour aller plus loin : sécurité des serveurs MCP tiers et essai réel (facultatif)

### Contrôler un serveur MCP tiers avant de l'installer

Un serveur MCP tiers n'est **pas** une simple fiche descriptive d'outils : c'est du **code tiers exécuté sur votre machine**. Avant d'installer ou de brancher un serveur MCP externe :

1. Examinez son origine, son dépôt et figez sa version exacte (pas de téléchargement flottant non vérifié).
2. Lisez les commandes qu'il exécute et les dépendances qu'il télécharge.
3. Vérifiez ses accès au réseau, aux fichiers locaux, aux variables d'environnement, aux secrets et aux cookies du navigateur, puis limitez ses permissions au strict nécessaire.
4. Contrôlez la liste des outils exposés et les données qu'ils envoient vers l'extérieur.
5. Refaites cette revue de sécurité avant toute mise à jour du serveur MCP.

### Lancer une enquête complète en mode MCP (facultatif)

Si vous avez configuré un modèle local (Ollama) ou hébergé dans votre fichier `.env` (voir la partie facultative de l'[atelier 01](../01-premier-appel/README.md)), vous pouvez lancer l'agent d'enquête en lui demandant de passer par le serveur MCP grâce à `OPS_ASSIST_TOOLS=mcp` :

```bash
OPS_ASSIST_TOOLS=mcp uv run --env-file .env ops-assist investigate "Pourquoi le service payment-api est-il lent ?"
```

**Ce que vous devez voir** : le même rapport d'enquête qu'en mode direct (`inprocess`), mais chaque appel aux quatre outils d'observation est passé par le sous-processus `ops-assist mcp-serve` en JSON-RPC sur `stdio`.

## À retenir

- **MCP** standardise la découverte (`list_tools`) et l'appel (`call_tool`) d'outils entre un client et un serveur séparé ; c'est le serveur qui exécute le code, jamais le modèle.
- Avec le transport **stdio**, `stdout` est réservé aux messages JSON-RPC du protocole et les logs du serveur doivent passer sur `stderr`.
- Un serveur MCP tiers s'exécute sur votre poste : il doit être audité et cloisonné (versions figées, secrets non transmis, lecture seule) avant toute utilisation ou mise à jour.
