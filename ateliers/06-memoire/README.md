# Atelier 06 — Distinguer contexte, session et mémoire à long terme

> **Cours** : chapitre 12, « La mémoire d'un agent ».
> **Durée** : 40 minutes, plus 10 minutes pour la partie facultative.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 12, on a vu que le mot « mémoire » recouvre trois réalités très différentes dans un agent : ce qu'on envoie au modèle à l'instant présent, le fil d'une conversation en cours, et les souvenirs résumés qu'on garde d'une enquête à l'autre. Dans cet atelier, vous allez manipuler la mémoire à long terme de `ops-assist`, vérifier comment les secrets y sont filtrés, tester la limite de rappel en modifiant le code, et observer comment une session reprend son historique.

Voici les trois mécanismes à ne pas confondre :

| Mécanisme | Ce qu'il contient | Durée de vie | Où il est stocké dans `ops-assist` |
|---|---|---|---|
| **Contexte** | Tout ce que le modèle reçoit sur son bureau pour un seul appel (prompt, question, résultats d'outils) | Un seul appel au modèle | En mémoire vive le temps de l'appel |
| **État de session** | Les événements complets (questions, appels d'outils, réponses) et le rapport d'une enquête en cours | Une enquête (ou plusieurs tours si on reprend la session) | En mémoire vive par défaut, ou dans un fichier SQLite si `OPS_ASSIST_SESSION_DB` est défini |
| **Mémoire à long terme** | Uniquement le nom du service (`service`) et le résumé validé (`summary`) des incidents passés | D'une enquête à l'autre, jusqu'à suppression explicite | Dans un fichier JSON Lines (`reports.jsonl`) |

La persistance des sessions (SQLite) et la mémoire à long terme (`reports.jsonl`) sont donc deux stockages complètement distincts.

Vous travaillerez avec ces fichiers :

| Fichier | Rôle |
|---|---|
| `src/ops_assist/memory.py` | Lecture, écriture, filtrage des secrets et oubli dans `reports.jsonl` |
| `tests/test_module1.py` | Tests hors ligne de la mémoire, du filtrage de secrets et de la limite de rappel |
| `tests/test_sessions.py` | Tests hors ligne de la persistance SQLite et de la reprise de session |

## Étape 1 — Interroger et nettoyer la mémoire à long terme

Par défaut, `ops-assist` range sa mémoire à long terme dans votre dossier personnel (`~/.local/state/ops-assist/reports.jsonl`). Pour travailler dans un dossier neuf et isolé pendant cet atelier, placez la variable `OPS_ASSIST_MEMORY_DIR=/tmp/ops-assist-atelier-memory` devant la commande :

```bash
OPS_ASSIST_MEMORY_DIR=/tmp/ops-assist-atelier-memory uv run ops-assist memory list
```

Cette commande lit les résumés d'incidents enregistrés dans `/tmp/ops-assist-atelier-memory/reports.jsonl`.

**Ce que vous devez voir** : la commande affiche une liste vide `[]`, car aucun résumé d'incident n'a encore été enregistré dans ce dossier temporaire.

Vous pouvez aussi demander à l'agent d'oublier tous les résumés associés à un service précis, par exemple `payment-api` :

```bash
OPS_ASSIST_MEMORY_DIR=/tmp/ops-assist-atelier-memory uv run ops-assist memory forget --service payment-api
```

Cette commande retire les résumés du service `payment-api` tout en conservant ceux des autres services.

**Ce que vous devez voir** : une ligne qui indique le nombre de résumés retirés (ici `0 entries removed`, car aucun résumé n'était encore enregistré pour ce service).

## Étape 2 — Examiner le filtrage des secrets et les règles de mémoire

Affichez le code de la mémoire à long terme :

```bash
cat src/ops_assist/memory.py
```

**Ce que vous devez voir** : le contenu du fichier `src/ops_assist/memory.py`, avec la constante `MAX_RECALL = 10`, l'expression régulière `SECRET`, et les trois fonctions `list_memories`, `remember` et `forget`.

Repérez quatre points essentiels dans ce fichier :

1. **Ce qui est enregistré** : dans `remember` (lignes 57 à 72), seuls deux champs sont écrits dans `reports.jsonl` pour chaque service affecté : `"service"` et `"summary"`.
2. **Pourquoi il faut filtrer** : le résumé (`summary`) d'un rapport validé peut recopier un extrait de logs contenant par accident un mot de passe, un jeton `Bearer`, une clé d'API (`sk-...`, `AIza...`, `ghp_...`) ou une adresse e-mail.
3. **Les limites du filtre** : l'expression régulière `SECRET` remplace ces motifs connus par `[redacted]`. C'est un filtre heuristique simple : il réduit le risque, mais il ne garantit pas l'absence de toute donnée sensible. De plus, un rapport validé sur la forme ne prouve pas que la cause résumée était exacte.
4. **L'oubli par service** : la fonction `forget` (lignes 75 à 97) réécrit le fichier en ne gardant que les entrées des autres services.

Lancez maintenant le test qui vérifie l'enregistrement, le masquage des secrets et l'oubli d'un service :

```bash
uv run pytest -q tests/test_module1.py -k memory
```

Ce test utilise des données fictives, un dossier temporaire et un modèle scripté hors ligne : il enregistre un résumé contenant un mot de passe, un jeton et un e-mail pour deux services (`s` et `other`), vérifie qu'ils sont masqués, supprime le service `s` avec `memory forget`, et vérifie que le service `other` reste présent.

**Ce que vous devez voir** : Pytest affiche deux points `..` suivis d'une ligne indiquant que les deux tests sélectionnés ont réussi (`passed`).

## Étape 3 — Modifier la limite de rappel et observer l'effet

Quand l'agent appelle son outil de mémoire (`recall_past_incidents`), il ne charge pas des centaines d'anciens rapports dans son contexte : la constante `MAX_RECALL = 10` dans `src/ops_assist/memory.py` limite le rappel aux dix résumés les plus récents.

Ouvrez `src/ops_assist/memory.py` dans un éditeur de texte. À la ligne 12, remplacez :

```python
MAX_RECALL = 10
```

par :

```python
MAX_RECALL = 5
```

Enregistrez le fichier, puis lancez toute la suite `tests/test_module1.py` :

```bash
uv run pytest -q tests/test_module1.py
```

**Ce que vous devez voir** : le test `test_tools_cap_and_handle_failures` échoue (`FAILED`). Il enregistre 12 incidents fictifs et vérifie que l'outil `recall` renvoie les 10 derniers : avec `MAX_RECALL = 5`, l'outil n'en renvoie plus que 5.

Remettez le fichier dans son état d'origine :

```bash
git restore src/ops_assist/memory.py
```

Relancez `uv run pytest -q tests/test_module1.py` : tous les tests doivent à nouveau réussir.

## Étape 4 — Vérifier la persistance et la reprise de session

Contrairement à la mémoire à long terme qui ne garde qu'un court résumé par service, la **session** conserve tous les événements d'une enquête (questions, appels d'outils et réponses brutes).

Lisez le fichier de test des sessions :

```bash
cat tests/test_sessions.py
```

**Ce que vous devez voir** : quatre tests qui vérifient le comportement de `OPS_ASSIST_SESSION_DB` et de l'option `--session`.

Dans `test_sqlite_session_persists_and_cli_resumes` (lignes 47 à 82), suivez les deux enquêtes scriptées :

```mermaid
flowchart TD
    E1["Enquête 1 : First question"] --> S1["Crée une session, par exemple abc123,<br/>dans sessions.db (SQLite)"]
    S1 --> T1["Enregistre les événements du tour 1<br/>et le rapport dans l'état de session"]
    T1 --> E2["Enquête 2 : Second question<br/>avec --session abc123 et le même sessions.db"]
    E2 --> S2["Relit l'historique : le modèle reçoit<br/>First question et les événements du tour 1"]
    S2 --> T2["Ajoute les événements du tour 2<br/>et exige un nouveau rapport valide"]
```

Exécutez ces tests hors ligne :

```bash
uv run pytest -q tests/test_sessions.py
```

**Ce que vous devez voir** : Pytest affiche quatre points `....` suivis du résumé confirmant que les 4 tests ont réussi (`passed`).

Retenez deux règles de sécurité importantes sur les sessions SQLite :

- **Même fichier obligatoire** : pour reprendre une session avec `--session ID`, il faut pointer vers le même fichier `OPS_ASSIST_SESSION_DB`. Une autre base SQLite ne contient pas cet historique.
- **Protection des données brutes** : contrairement à `reports.jsonl` qui ne garde que le résumé filtré, la base SQLite de session contient les messages et les résultats d'outils **non expurgés** (y compris des lignes de logs brutes). Protégez les permissions de ce fichier SQLite et supprimez-le plus rapidement que les résumés de mémoire à long terme.

## Vérifier que vous avez réussi

- [ ] `OPS_ASSIST_MEMORY_DIR=/tmp/ops-assist-atelier-memory uv run ops-assist memory list` affiche `[]`.
- [ ] Vous savez expliquer la différence entre le contexte d'un tour, la session SQLite et le fichier `reports.jsonl`.
- [ ] Vous avez vu `tests/test_module1.py` échouer en changeant `MAX_RECALL`, puis réussir après `git restore src/ops_assist/memory.py`.
- [ ] `uv run pytest -q tests/test_sessions.py` réussit.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |
| `memory list` affiche d'anciens résumés au lieu de `[]` | Vérifiez que vous avez bien écrit `OPS_ASSIST_MEMORY_DIR=/tmp/ops-assist-atelier-memory` sur la même ligne, juste devant `uv run` |
| `test_module1.py` échoue encore à la fin de l'atelier | Lancez `git restore src/ops_assist/memory.py` pour remettre `MAX_RECALL = 10` |

## Pour aller plus loin : reprendre une session avec un modèle (facultatif)

Si vous avez configuré un modèle local (Ollama) ou hébergé dans votre fichier `.env` (voir la partie facultative de l'[atelier 01](../01-premier-appel/README.md)), vous pouvez tester la reprise de session en conditions réelles :

```bash
OPS_ASSIST_SESSION_DB=/tmp/ops-assist-sessions.db uv run --env-file .env ops-assist investigate "Pourquoi le paiement est-il lent ?"
```

**Ce que vous devez voir** : à la fin du rapport d'enquête, une ligne affiche l'identifiant de la session créée, sous la forme `Session: <identifiant>`.

Copiez cet identifiant et remplacez `REMPLACER_PAR_ID_SESSION` dans la commande suivante pour poser une seconde question dans la même session :

```bash
OPS_ASSIST_SESSION_DB=/tmp/ops-assist-sessions.db uv run --env-file .env ops-assist investigate "Quelles inconnues restent à vérifier ?" --session REMPLACER_PAR_ID_SESSION
```

**Ce que vous devez voir** : un second rapport qui tient compte de la première enquête, suivi du même identifiant `Session: ...`.

Réflexion d'architecture : si vous mettiez cet agent en production, quelle durée de conservation choisiriez-vous pour le fichier SQLite des sessions (qui contient les sorties d'outils brutes) par rapport au fichier `reports.jsonl` (qui ne contient que les résumés validés) ?

## À retenir

- Le **contexte** ne dure qu'un appel, la **session** garde le fil complet d'une enquête (en mémoire vive ou dans SQLite), et la **mémoire à long terme** ne garde que le résumé validé par service (`reports.jsonl`).
- La mémoire à long terme limite le rappel aux 10 derniers résumés (`MAX_RECALL`) et applique un filtre de secrets heuristique qui ne dispense pas de rester vigilant sur le contenu des logs.
- Le fichier SQLite de session (`OPS_ASSIST_SESSION_DB`) contient les résultats d'outils bruts non expurgés : il doit être protégé et purgé plus vite que les résumés.
