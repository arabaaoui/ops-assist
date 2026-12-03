# Atelier 16 — Construire et vérifier une recherche RAG

> **Cours** : chapitre 32, « Au-delà du RAG simple ».
> **Durée** : 35 à 45 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais pour le parcours principal ; un modèle configuré comme à l'[atelier 01](../01-premier-appel/README.md) pour la partie facultative.

## Ce que vous allez faire

Au chapitre 32, on a vu comment le **RAG** (*Retrieval-Augmented Generation*, génération enrichie par recherche documentaire) permet à l'agent de consulter des procédures internes (**runbooks**) et des bilans d'incidents passés (**postmortems**) avant de rédiger son rapport.

Dans `ops-assist`, cette chaîne documentaire repose sur cinq notions :

- **Document** : un fichier Markdown doté d'un en-tête YAML contenant un identifiant (`id`), un titre (`title`), un service (`service`), un responsable (`owner`) et une date de mise à jour (`updated`).
- **Chunk** (morceau) : chaque section découpée au niveau d'un titre Markdown (`#`, `##`, …) devient un morceau indépendant, repéré par un identifiant stable (`payment-latency#1`, `payment-latency#2`, …) tant que l'ordre des sections ne change pas.
- **Embedding et similarité cosinus** : un *embedder* transforme chaque chunk en vecteur de nombres ; la recherche calcule la proximité (similarité cosinus) entre le vecteur de la question et ceux de l'index. Par défaut, `ops-assist` utilise un hachage déterministe hors ligne (`OPS_ASSIST_EMBEDDINGS=hash`), sans clé ni réseau.
- **Manifeste d'indexation incrémentale** : l'index JSON (`knowledge-index.json`) stocke `manifest`, `chunks` et `vectors`. Pour chaque document, le manifeste retient `id`, `checksum` (empreinte SHA-256 du texte) et `chunk_count` : si un seul document change, seuls ses vecteurs sont recalculés ; s'il est supprimé, ses chunks disparaissent ; si l'on change de modèle d'embedding, tout l'index est reconstruit dans le nouvel espace vectoriel.
- **Contrôle des citations** : un runbook décrit une procédure, il ne prouve jamais la cause de l'incident en cours, et tout résultat d'outil reste une donnée non fiable (jamais une instruction). Lorsque l'agent cite un identifiant de chunk dans son rapport, `ops-assist` vérifie que cet identifiant existe réellement dans l'index et signale toute citation inconnue dans `citation_warnings`.

```text
Documents (.md) ──► Découpage par titre (chunks) ──► Embeddings ──► knowledge-index.json
                                                                           │
Rapport avec citation_warnings ◄── Vérification des IDs ◄── search_knowledge (max 8 extraits)
```

| Fichier | Rôle |
|---|---|
| `src/ops_assist/data/knowledge/runbooks/payment-latency.md` | Exemple de runbook découpé en chunks lors de l'indexation |
| `src/ops_assist/knowledge/index.py` | Découpage par section, manifeste incrémental et index vectoriel |
| `tests/test_rag.py` | Les 15 tests hors ligne d'indexation incrémentale, de plafonds et de citations |

## Étape 1 — Indexer la base documentaire hors ligne

Depuis la racine du projet, construisez l'index local des documents livrés avec `ops-assist` :

```bash
uv run ops-assist knowledge index
```

Par défaut, cette commande utilise le hachage déterministe hors ligne (`OPS_ASSIST_EMBEDDINGS=hash`) et écrit l'index dans le dossier d'état local (`~/.local/state/ops-assist/knowledge-index.json`, ou dans le dossier défini si vous préfixez la commande par `OPS_ASSIST_STATE_DIR=/tmp/ops-assist-rag`).

**Ce que vous devez voir** :

```text
Indexed 26 chunks in /home/votre-nom/.local/state/ops-assist/knowledge-index.json
```

(Le début du chemin affiché dépend de votre dossier personnel.)

Relancez immédiatement `uv run ops-assist knowledge index` : la commande lit le `manifest` de `knowledge-index.json`, constate qu'aucun `checksum` n'a changé et réutilise les 26 vecteurs existants sans les recalculer.

## Étape 2 — Rechercher des sections et comparer les requêtes

Interrogez maintenant l'index pour trouver les 5 chunks les plus proches de `"payment latency"` :

```bash
uv run ops-assist knowledge search "payment latency" -k 5
```

`-k 5` demande les 5 meilleurs candidats selon le score de similarité.

**Ce que vous devez voir** :

```text
0.0328  payment-pool-incident#1  Payment pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.0323  payment-processor-incident#1  Payment processor timeouts  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.0317  payment-latency#1  Payment latency  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.0312  payments-db#2  Payments database saturation  updated=2026-03-01 stale=True stale_reason=older than maximum age
0.0308  payments-db#1  Payments database saturation  updated=2026-03-01 stale=True stale_reason=older than maximum age
```

Comment lire ces cinq lignes :

- La première colonne (`0.0328`) est le score de similarité ; viennent ensuite l'identifiant du chunk (`payment-pool-incident#1`), le titre du document, sa date `updated` et son état de fraîcheur (`stale=True` si la date dépasse l'âge maximal autorisé).
- **Attention au piège du classement** : le premier résultat (`payment-pool-incident#1`) n'est pas automatiquement le plus pertinent pour votre incident, et le runbook `payment-latency#1` n'arrive qu'en troisième position. De plus, un score élevé sur un document ancien (`stale=True`) peut orienter vers une procédure obsolète.

Testez maintenant l'effet de la formulation et du paramètre `-k` (les exercices 1 et 2) :

```bash
uv run ops-assist knowledge search "connection pool" -k 5
uv run ops-assist knowledge search "payment latency" -k 1
uv run ops-assist knowledge search "payment latency" -k 8
```

**Ce que vous devez voir** :

- Avec `"connection pool"`, l'ordre et les sections retournées changent par rapport à `"payment latency"`.
- Avec `-k 1`, vous ne voyez que `payment-pool-incident#1` et vous manquez `payment-latency#1` : un top-k trop court peut rater la bonne procédure.
- Avec `-k 8`, des sections supplémentaires portant sur d'autres pannes apparaissent en fin de liste : un top-k trop large ajoute du bruit dans le contexte du modèle. C'est pourquoi l'outil `search_knowledge` exposé au coordinateur plafonne toujours sa réponse à **8 résultats** maximum et **800 caractères** par extrait.

## Étape 3 — Modifier un runbook et observer l'indexation incrémentale

Voyons comment le découpage par titre et le manifeste réagissent lorsqu'on modifie un document. Affichez d'abord le runbook `src/ops_assist/data/knowledge/runbooks/payment-latency.md` :

```bash
cat src/ops_assist/data/knowledge/runbooks/payment-latency.md
```

**Ce que vous devez voir** : l'en-tête YAML (`id: payment-latency`), suivi de deux sections `## Observation` (`payment-latency#1`) et `## Response` (`payment-latency#2`). Remarquez que chaque titre `##` crée une frontière de chunk : si une explication importante est coupée entre deux sections, un chunk isolé peut perdre une partie de son contexte.

Ouvrez `src/ops_assist/data/knowledge/runbooks/payment-latency.md` dans votre éditeur de texte, ajoutez une troisième section à la fin du fichier, puis enregistrez :

```markdown

## Verification
Check that p95 latency returns below baseline after recovery.
```

Relancez l'indexation :

```bash
uv run ops-assist knowledge index
```

**Ce que vous devez voir** : le message affiche désormais `Indexed 27 chunks` au lieu de `26 chunks`. Grâce au `manifest` de l'index, seul le document `payment-latency` (dont le `checksum` a changé et dont `chunk_count` est passé de 2 à 3) a vu ses vecteurs recalculés ; tous les autres documents ont conservé leurs vecteurs existants.

Remettez le runbook dans son état d'origine, puis réindexez :

```bash
git restore src/ops_assist/data/knowledge/runbooks/payment-latency.md
uv run ops-assist knowledge index
```

**Ce que vous devez voir** : le compteur revient à `Indexed 26 chunks`.

## Étape 4 — Vérifier le contrôle des citations avec les tests hors ligne

Que se passe-t-il si le modèle invente une référence documentaire comme `fake#999`, ou s'il prend un runbook pour une preuve de cause racine ? Lancez la suite de tests RAG :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_rag.py
```

**Ce que vous devez voir** :

```text
...............                                                          [100%]
15 passed in …s
```

Ces 15 tests vérifient hors ligne (sans modèle ni embedding distant) quatre garanties essentielles :

1. **Citation existante (`payment-latency#1`)** : l'identifiant est reconnu dans l'index, mais `citation_warnings` rappelle qu'un document de connaissance est un guide et non une observation de l'incident (`knowledge, not observation`).
2. **Citation inventée (`fake#999`)** : le rapport reste lisible pour ne pas faire planter l'enquête, mais la citation fantôme est signalée dans `citation_warnings` et sur la sortie d'erreur de la CLI (`Unknown knowledge citation: fake#999`).
3. **Index indisponible** : si l'index n'a pas été construit, les citations ne sont pas considérées comme vérifiées (`Knowledge citations could not be verified: index unavailable`).
4. **Cause racine (`root_cause_identified`)** : un rapport qui conclut à une cause racine en ne citant qu'un runbook, sans aucun fait issu des outils d'observation (`alerts`, `metrics`, `logs`, `changes`), est rejeté. Même lorsqu'une citation existe dans l'index, cela prouve seulement que l'identifiant existe, pas que le résumé du modèle est fidèle : comparez toujours les extraits aux observations réelles et faites relire les recommandations par un humain.

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist knowledge index` indexe 26 chunks hors ligne.
- [ ] Vous avez comparé les résultats de `knowledge search` entre `"payment latency"` et `"connection pool"`, ainsi qu'entre `-k 1` et `-k 8`.
- [ ] Vous avez vu le total passer à 27 chunks après l'ajout d'une section dans `payment-latency.md`, puis revenir à 26 après `git restore`.
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_rag.py` affiche `15 passed`.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `No such file or directory: '.../knowledge-index.json'` lors d'une recherche | Construisez d'abord l'index avec `uv run ops-assist knowledge index` |
| `invalid front matter` ou `incomplete front matter` lors de l'indexation | L'en-tête YAML entre `---` d'un fichier Markdown a été abîmé : lancez `git restore src/ops_assist/data/knowledge/runbooks/payment-latency.md` |
| `k must be between 1 and 100` | Choisissez une valeur de `-k` comprise entre 1 et 100 |

## Pour aller plus loin : enquête RAG avec un modèle configuré (facultatif)

Si vous avez configuré un modèle dans `.env` comme à l'[atelier 01](../01-premier-appel/README.md) et construit l'index à l'étape 1, lancez :

```bash
uv run --env-file .env ops-assist investigate "Why is payment slow?"
```

**Ce que vous devez voir** : dans la trace des outils, observez l'appel éventuel à `search_knowledge` (avec l'indicateur `quality=good` ou `quality=weak`) et vérifiez dans le rapport JSON le champ `citation_warnings`. Si le modèle cite un runbook, vérifiez que chaque hypothèse retenue s'appuie aussi sur une observation réelle de l'incident (`alerts`, `metrics`, `logs` ou `changes`).

## À retenir

- **Découpage et manifeste incrémental** : les documents sont découpés par titre en chunks (`id#n`), et le manifeste (`checksum`, `chunk_count`) évite de recalculer les vecteurs des documents inchangés.
- **Un score élevé n'est pas une vérité** : le premier résultat dépend de la formulation et du choix de `-k`, un chunk coupé peut manquer de contexte, et un document `stale=True` peut être obsolète.
- **Un runbook guide mais ne prouve rien** : toute cause racine doit s'appuyer sur des observations de l'incident, et le contrôle des citations signale les identifiants inconnus ou non vérifiables dans `citation_warnings`.
