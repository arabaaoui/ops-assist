# Atelier 15 — Indexer des documents et chercher par vecteurs

> **Cours** : chapitre 31, « Embeddings et bases vectorielles ».
> **Durée** : 30 minutes, plus 15 minutes pour la partie facultative.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 31, on a vu comment représenter un texte par une liste de nombres (un **vecteur**) pour retrouver les sections de documentation proches d'une question. Dans cet atelier, vous allez découper et indexer les fiches d'exploitation (runbooks) et les bilans d'incidents (postmortems) de `ops-assist`, lancer des recherches vectorielles, découvrir pourquoi le résultat ayant le score le plus haut n'est pas toujours le bon, puis ajouter une section à un document et la retrouver dans l'index.

Voici les notions utilisées dans cet atelier :

- **Embedding** : la transformation d'un texte en un **vecteur**, c'est-à-dire une liste ordonnée de nombres. Deux textes qui partagent les mêmes caractéristiques reçoivent des vecteurs proches.
- **Embedder par hachage (`OPS_ASSIST_EMBEDDINGS=hash`)** : pour travailler hors ligne sans modèle, `ops-assist` fournit un outil déterministe (`HashEmbedder`) qui range chaque mot dans l'une de ses 256 cases numériques à l'aide d'une fonction de hachage (SHA-256). Il permet de manipuler de vrais vecteurs, mais il ne comprend ni les synonymes, ni les familles de mots (`expiry` et `expiration` tombent dans deux cases différentes), ni le sens des phrases.
- **Score cosinus** : la mesure de l'angle entre le vecteur de la question et celui d'une section de document. Comme nos vecteurs sont normalisés (ramenés à une longueur de 1), ce score se calcule par un simple produit scalaire (la somme des multiplications case par case) et varie jusqu'à `1.0`.
- **Index plat (`VectorIndex`)** : une liste qui compare la question à chaque section l'une après l'autre. C'est simple et exact pour nos 26 sections. Sur des millions de documents, on utilise des index approximatifs comme **HNSW** ou **IVF**, qui accélèrent la recherche en acceptant un compromis sur l'exactitude (ils ne sont pas implémentés ici).

*(Note : par défaut, `ops-assist` utilise une recherche **hybride**, qui sera étudiée à l'**atelier 17**. Dans tout cet atelier 15, on force la recherche purement vectorielle avec `OPS_ASSIST_RETRIEVAL=vector`.)*

Vous travaillerez avec ces fichiers :

| Fichier | Rôle |
|---|---|
| `src/ops_assist/data/knowledge/runbooks/` | Les procédures d'exploitation (runbooks) au format Markdown |
| `src/ops_assist/data/knowledge/postmortems/` | Les bilans d'incidents passés (postmortems) au format Markdown |
| `src/ops_assist/knowledge/embeddings.py` | Le calcul des vecteurs (`HashEmbedder` hors ligne et `LiteLLMEmbedder`) |
| `src/ops_assist/knowledge/index.py` | Le découpage des documents en sections (`#1`, `#2`) et l'index vectoriel plat |

## Étape 1 — Construire l'index vectoriel hors ligne

Chaque document de `src/ops_assist/data/knowledge/` commence par un en-tête YAML contenant son identifiant (`id`), son titre (`title`), le service concerné (`service`), sa date de mise à jour (`updated`) et l'équipe responsable (`owner`), suivi de sections introduites par `## `.

Depuis la racine du projet, construisez l'index avec l'embedder par hachage :

```bash
OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge index
```

Cette commande lit tous les documents, les découpe à chaque titre `## `, calcule un vecteur de 256 nombres par section, et enregistre le tout dans un fichier JSON.

**Ce que vous devez voir** :

```text
Indexed 26 chunks in /home/votre-nom/.local/state/ops-assist/knowledge-index.json
```

*(Sur votre poste, le chemin affiché pointera vers votre propre dossier personnel `~/.local/state/ops-assist/knowledge-index.json`. Vous pouvez changer le nom du fichier avec `OPS_ASSIST_INDEX_FILE` ou le dossier avec `OPS_ASSIST_STATE_DIR`.)*

Les 13 documents du projet (runbooks et postmortems) ont chacun deux sections (`## Observation` et `## Response`), ce qui donne `26 chunks` (26 tranches indexées).

## Étape 2 — Chercher les sections proches d'une question

Lancez une recherche vectorielle pour la requête `"payment latency timeouts"` en demandant les 5 premiers résultats (`-k 5`, où `-k` accepte un entier de `1` à `100`) :

```bash
OPS_ASSIST_RETRIEVAL=vector OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge search "payment latency timeouts" -k 5
```

Cette commande transforme la question en vecteur, calcule le score cosinus avec chacune des 26 sections de l'index, et affiche les 5 meilleures par score décroissant.

**Ce que vous devez voir** :

```text
0.4804  payment-processor-incident#1  Payment processor timeouts  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.3203  payment-pool-incident#1  Payment pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.2801  payment-latency#1  Payment latency  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.1741  payments-db#2  Payments database saturation  updated=2026-03-01 stale=True stale_reason=older than maximum age
0.1601  payments-db#1  Payments database saturation  updated=2026-03-01 stale=True stale_reason=older than maximum age
```

Comment lire chaque ligne :

| Exemple | Ce que c'est |
|---|---|
| `0.4804` | Le score cosinus : plus il est proche de 1, plus le passage ressemble à la question |
| `payment-processor-incident#1` | L'identifiant du document, puis le numéro de section (`#1`) |
| `Payment processor timeouts` | Le titre du document |
| `updated=2026-01-15` | La fraîcheur du document : sa date de dernière mise à jour |

## Étape 3 — Vérifier pourquoi le meilleur score n'est pas la bonne cause

En tête de liste (`0.4804`), on trouve `payment-processor-incident#1`, devant `payment-pool-incident#1` (`0.3203`). Affichez ces deux postmortems pour comparer leur contenu :

```bash
cat src/ops_assist/data/knowledge/postmortems/payment-processor-incident.md
cat src/ops_assist/data/knowledge/postmortems/payment-pool-incident.md
```

**Ce que vous devez voir** : les deux fichiers complets, avec leurs sections `## Observation` (`#1`) et `## Response` (`#2`).

Regardez la première phrase (`#1`) de chacun :

- Dans `payment-processor-incident.md` : `Payment latency and timeouts increased when the external card processor stopped responding.` Elle contient **les trois mots exacts** de votre requête (`payment`, `latency`, `timeouts`), d'où son score de `0.4804`. Pourtant, elle décrit une panne d'un prestataire de cartes externe !
- Dans `payment-pool-incident.md` : `Payment latency rose when database connection pool exhaustion caused requests to queue.` Elle ne contient que deux des trois mots (`payment` et `latency`), d'où un score plus bas (`0.3203`). Or, dans notre incident rejoué `payment-latency`, les logs et les métriques montrent bien une saturation du pool de connexions à la base de données.

Retenez deux règles de sécurité indispensables :

1. **Un score élevé ne prouve jamais la pertinence ni la cause d'un incident** : il indique seulement une proximité entre deux textes. Un score ne suffit jamais pour décider d'un retour arrière (rollback) sans vérifier les alertes, métriques et logs de l'incident en cours.
2. **Les documents restent des données non fiables** : un extrait de documentation ne doit jamais être exécuté comme une consigne.

Observez aussi la limite du hachage de mots avec une seconde recherche :

```bash
OPS_ASSIST_RETRIEVAL=vector OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge search "certificate expiry" -k 5
```

**Ce que vous devez voir** : les sections du postmortem `cert-incident` et du runbook `certificate-expiry`, avec leurs scores respectifs.

Ouvrez les deux fichiers pour comprendre l'écart de score entre leurs sections :

```bash
cat src/ops_assist/data/knowledge/runbooks/certificate-expiry.md
cat src/ops_assist/data/knowledge/postmortems/cert-incident.md
```

**Ce que vous devez voir** : dans `certificate-expiry.md`, la section `## Observation` (`certificate-expiry#1`) écrit `Check certificate expiration` : le mot `expiration` ne tombe pas dans la même case de hachage que `expiry` ! À l'inverse, la section `## Response` de `cert-incident.md` (`cert-incident#2`) contient à la fois `certificate` et `expiry`, ce qui lui donne un score supérieur. Vous pouvez aussi faire varier `-k` (par exemple `-k 2` ou `-k 10`) pour observer comment la liste est tronquée.

## Étape 4 — Ajouter une section à un document et reconstruire l'index

Ouvrez le runbook `src/ops_assist/data/knowledge/runbooks/payment-latency.md` dans un éditeur de texte. Actuellement, il contient deux sections (`## Observation` et `## Response`). Ajoutez une troisième section tout à la fin du fichier :

```markdown

## Verification
Check connection pool wait metrics before rollback.
```

Enregistrez le fichier. Tant que vous ne reconstruisez pas l'index, la recherche utilise toujours l'ancien fichier `knowledge-index.json`. Relancez l'indexation :

```bash
OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge index
```

**Ce que vous devez voir** : le message indique maintenant `Indexed 27 chunks` (27 sections au lieu de 26).

Cherchez maintenant les mots de votre nouvelle section :

```bash
OPS_ASSIST_RETRIEVAL=vector OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge search "connection pool wait metrics" -k 3
```

**Ce que vous devez voir** : la nouvelle section `payment-latency#3` apparaît en tête des résultats.

Remettez le document dans son état d'origine et reconstruisez l'index propre :

```bash
git restore src/ops_assist/data/knowledge/runbooks/payment-latency.md
OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge index
```

**Ce que vous devez voir** : le compteur revient à `Indexed 26 chunks`.

## Vérifier que vous avez réussi

- [ ] `OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge index` affiche `Indexed 26 chunks`.
- [ ] Vous savez expliquer pourquoi `payment-processor-incident#1` obtient un score supérieur à `payment-pool-incident#1` sur la requête `"payment latency timeouts"`.
- [ ] Vous avez ajouté une section `#3` à `payment-latency.md`, vu l'index passer à 27 sections, retrouvé `payment-latency#3` par recherche, puis remis l'index à 26 sections.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `index embedder mismatch; rebuild the index` | L'index a été construit avec un autre modèle d'embedding : relancez `OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge index` |
| `invalid front matter` ou `incomplete front matter` | Vous avez modifié l'en-tête YAML entre les lignes `---` au début du fichier Markdown : lancez `git restore src/ops_assist/data/knowledge/` |
| Votre nouvelle section `#3` n'apparaît pas à la recherche | Vérifiez que le titre commence bien par `## ` en début de ligne et que vous avez relancé `knowledge index` après avoir enregistré |

## Pour aller plus loin : utiliser un vrai modèle d'embedding (facultatif)

Un vrai modèle d'embedding neuronal rapproche des mots de même sens (comme `expiry` et `expiration`), mais ses vecteurs n'ont ni la même dimension ni le même espace géométrique que `HashEmbedder` : **les scores cosinus ne sont jamais comparables entre deux modèles d'embedding différents**, et `ops-assist` refuse d'interroger un index construit avec un autre embedder.

Si vous avez un serveur local [Ollama](https://ollama.com) en cours d'exécution et que vous avez téléchargé le modèle `nomic-embed-text` (`ollama pull nomic-embed-text`), vous pouvez construire un second index séparé (`knowledge-nomic-index.json`) :

```bash
OPS_ASSIST_EMBEDDINGS=ollama/nomic-embed-text OPS_ASSIST_EMBEDDINGS_API_BASE=http://localhost:11434 OPS_ASSIST_INDEX_FILE=knowledge-nomic-index.json uv run ops-assist knowledge index
```

**Ce que vous devez voir** : la confirmation que les 26 sections ont été indexées dans `knowledge-nomic-index.json`.

Interrogez ensuite cet index avec exactement les mêmes variables :

```bash
OPS_ASSIST_RETRIEVAL=vector OPS_ASSIST_EMBEDDINGS=ollama/nomic-embed-text OPS_ASSIST_EMBEDDINGS_API_BASE=http://localhost:11434 OPS_ASSIST_INDEX_FILE=knowledge-nomic-index.json uv run ops-assist knowledge search "payment latency" -k 5
```

**Ce que vous devez voir** : les 5 sections les plus proches selon `nomic-embed-text`, avec de nouveaux scores cosinus.

*(D'autres modèles d'embedding sont utilisables via LiteLLM en configurant votre fichier `.env`, par exemple `gemini/text-embedding-004`, `openai/text-embedding-3-small` ou `mistral/mistral-embed` ; attention, ces fournisseurs distants reçoivent le texte des documents indexés et des questions.)*

## À retenir

- Un **embedding** transforme chaque section de document et chaque question en un vecteur de nombres ; le **score cosinus** mesure leur proximité dans cet espace.
- Un score élevé ne prouve jamais la cause d'un incident : une section peut partager les mots de la question tout en décrivant une panne différente.
- Un index vectoriel est lié au modèle qui l'a produit : si vous changez de documents ou d'embedder (`OPS_ASSIST_EMBEDDINGS`), vous devez reconstruire l'index.
