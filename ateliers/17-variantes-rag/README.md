# Atelier 17 — Comparer les variantes de recherche du RAG

> **Cours** : chapitre 33, « Les variantes du RAG ».
> **Durée** : 35 à 45 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais (sauf pour le reclassement facultatif par modèle en fin d'atelier).

## Ce que vous allez faire

Au chapitre 33, on a vu qu'une recherche documentaire unique rate souvent des passages utiles : la recherche par vecteurs comprend la proximité de thème mais peut ignorer un terme technique exact, tandis que la recherche par mots-clés trouve les termes exacts mais trébuche sur les reformulations. Dans cet atelier, vous allez indexer le corpus fictif de procédures (*runbooks*) et de bilans (*postmortems*) d'`ops-assist`, comparer quatre méthodes de recherche sur une même question, mesurer leur qualité sur un jeu de dix questions, puis modifier une question avec des synonymes pour observer l'effet sur les scores.

Voici les notions que vous allez manipuler :

- **Un *chunk*** est une section découpée et identifiée d'un document du corpus (par exemple `pool-exhaustion#1`, la première section de la fiche `pool-exhaustion`).
- **Un *embedding*** transforme le texte d'un *chunk* ou d'une question en un vecteur de nombres. La **recherche vectorielle (`vector`)** classe les *chunks* par **similarité cosinus** (proximité d'angle entre le vecteur de la question et celui du *chunk*). Hors ligne, l'option `hash` construit ce vecteur de façon déterministe en hachant les mots.
- **BM25 (`bm25`)** est une **recherche lexicale** : elle marque des points quand les mots exacts de la question apparaissent dans le *chunk*, en tenant compte de leur fréquence, de leur rareté dans le corpus et de la longueur du texte.
- **La recherche hybride (`hybrid`)** combine les classements vectoriel et BM25 grâce à la **fusion RRF (*Reciprocal Rank Fusion*)** : elle additionne les inverses des rangs (`1 / (60 + rang)`) sans jamais comparer directement les scores bruts des deux méthodes, qui n'ont pas la même échelle.
- **Le reclassement (*reranking*)** examine les candidats déjà trouvés (jusqu'à 20 *chunks*) et peut modifier leur ordre final. Le reclassement hors ligne par mots-clés (`keyword`) compte combien de mots distincts de la question figurent dans chaque *chunk* candidat.
- **Le Rappel@5 (*recall@5*)** mesure, pour chaque question, quelle fraction des sections attendues apparaît parmi les 5 premiers résultats, puis en fait la moyenne sur toutes les questions.
- **Le MRR@5 (*Mean Reciprocal Rank* à 5)** prend l'inverse du rang de la toute première section attendue trouvée dans le top 5 (`1` si elle est 1re, `1/2 = 0,5` si elle est 2e, `0` si aucune section attendue n'est dans le top 5), puis en fait la moyenne.

```text
                       +---> [Vectorielle : similarité cosinus] ---+
                       |                                           |
[Question] ------------+                                           +---> [Fusion RRF (hybrid)] ---> [Reranker] ---> Top 5
                       |                                           |
                       +---> [BM25 : mots exacts et fréquence] ----+
```

Rappelez-vous deux garde-fous importants :

1. Les réponses attendues dans un jeu d'évaluation reposent sur des **jugements humains** : les scores dépendent donc du jeu choisi.
2. Les documents retrouvés par le RAG restent des **données non fiables** : ce ne sont ni des instructions à exécuter, ni des observations prouvant la cause de l'incident en cours.

| Fichier | Contenu |
|---|---|
| `src/ops_assist/knowledge/index.py` | Découpage des documents en *chunks* et index vectoriel |
| `src/ops_assist/knowledge/retrieval.py` | Recherche BM25, fusion RRF (`fuse`) et reclassement (`KeywordOverlapReranker`, `LLMReranker`) |
| `src/ops_assist/knowledge/evaluation.py` | Calcul du Rappel@5 et du MRR@5 sur les quatre variantes |
| `src/ops_assist/data/knowledge/eval/questions.yaml` | Les 10 questions d'évaluation et leurs identifiants de *chunks* attendus |

## Étape 1 — Construire l'index hors ligne

Depuis la racine du projet, construisez l'index avec l'*embedding* par hachage hors ligne (`OPS_ASSIST_EMBEDDINGS=hash`) :

```bash
OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge index
```

Cette commande découpe les fiches du corpus en *chunks*, calcule leurs vecteurs par hachage et enregistre l'index local (par défaut dans `~/.local/state/ops-assist/knowledge-index.json` ; si vous souhaitez travailler dans un dossier d'état vierge et isolé, vous pouvez aussi préfixer vos commandes par `OPS_ASSIST_STATE_DIR=/tmp/ops-rag-etat`).

**Ce que vous devez voir** : une ligne de la forme `Indexed ... chunks in .../knowledge-index.json`, qui indique le nombre de sections indexées et le chemin du fichier créé.

## Étape 2 — Comparer les trois modes de recherche et le reclassement

Lancez la même recherche `"database connection leak"` avec les trois modes (`vector`, `bm25`, `hybrid`) :

```bash
OPS_ASSIST_RETRIEVAL=vector uv run ops-assist knowledge search "database connection leak"
OPS_ASSIST_RETRIEVAL=bm25 uv run ops-assist knowledge search "database connection leak"
OPS_ASSIST_RETRIEVAL=hybrid uv run ops-assist knowledge search "database connection leak"
```

**Ce que vous devez voir** (les trois blocs de 5 lignes s'affichent l'un après l'autre) :

```text
0.3780  payment-pool-incident#2  Payment pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.3482  pool-exhaustion#1  Database pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.3203  payment-pool-incident#1  Payment pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.3203  payments-db#1  Payments database saturation  updated=2026-03-01 stale=True stale_reason=older than maximum age
0.2801  payment-latency#1  Payment latency  updated=2026-01-15 stale=True stale_reason=older than maximum age
4.5075  payment-pool-incident#2  Payment pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
2.6394  pool-exhaustion#1  Database pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
2.4570  payment-pool-incident#1  Payment pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
2.4570  payments-db#1  Payments database saturation  updated=2026-03-01 stale=True stale_reason=older than maximum age
2.2982  payment-latency#1  Payment latency  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.0328  payment-pool-incident#2  Payment pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.0323  pool-exhaustion#1  Database pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.0317  payment-pool-incident#1  Payment pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.0312  payments-db#1  Payments database saturation  updated=2026-03-01 stale=True stale_reason=older than maximum age
0.0308  payment-latency#1  Payment latency  updated=2026-01-15 stale=True stale_reason=older than maximum age
```

Comment lire ces trois listes :

- Chaque ligne affiche le score, l'identifiant du *chunk* (comme `payment-pool-incident#2`), le titre du document et l'état de fraîcheur (`updated` et `stale`).
- Observez la première colonne : les scores vectoriels (`0.3780`), les scores BM25 (`4.5075`) et les scores RRF hybrides (`0.0328`) ont des **échelles complètement différentes**. Il ne faut jamais comparer la valeur numérique d'un score BM25 à celle d'un score vectoriel : comparez uniquement les **rangs** (l'ordre des identifiants).
- L'option `hybrid` est le mode par défaut d'`ops-assist` ; elle reconstruit l'index lexical BM25 en mémoire à partir des mêmes *chunks*.

Ajoutez maintenant le reclassement déterministe par mots-clés (`OPS_ASSIST_RERANKER=keyword`) aux candidats hybrides :

```bash
OPS_ASSIST_RERANKER=keyword uv run ops-assist knowledge search "database connection leak"
```

**Ce que vous devez voir** :

```text
0.0328  payment-pool-incident#2  Payment pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.0323  pool-exhaustion#1  Database pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.0317  payment-pool-incident#1  Payment pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.0312  payments-db#1  Payments database saturation  updated=2026-03-01 stale=True stale_reason=older than maximum age
0.0308  payment-latency#1  Payment latency  updated=2026-01-15 stale=True stale_reason=older than maximum age
```

Le reclassement examine jusqu'à 20 candidats trouvés par la recherche hybride et les trie selon le nombre de mots de la question qu'ils contiennent (le score affiché dans la première colonne reste celui de la recherche initiale).

## Étape 3 — Évaluer les quatre variantes sur les dix questions

Lancez l'évaluation hors ligne sur les dix questions de `src/ops_assist/data/knowledge/eval/questions.yaml` :

```bash
uv run ops-assist knowledge eval
```

Cette commande construit son propre index en mémoire avec le hachage (`HashEmbedder`), même si un autre fournisseur d'*embeddings* est configuré ailleurs.

**Ce que vous devez voir** :

```text
vector: recall@5=0.575 MRR@5=0.675
bm25: recall@5=0.783 MRR@5=1.000
hybrid: recall@5=0.758 MRR@5=0.795
hybrid+rerank: recall@5=0.783 MRR@5=0.808
```

Voici ces résultats résumés en tableau sur le corpus fourni, avec le hachage et les cinq premiers résultats :

| Méthode | Rappel@5 | MRR@5 |
| --- | ---: | ---: |
| vector | 0,575 | 0,675 |
| bm25 | 0,783 | 1,000 |
| hybrid | 0,758 | 0,795 |
| hybrid+rerank | 0,783 | 0,808 |

Pour bien comprendre comment ces deux colonnes sont calculées, faisons un petit calcul à la main :

- Supposons qu'une question attende **deux** sections pertinentes, et que la recherche les place aux **rangs 2 et 6**.
- Comme on ne regarde que les **5 premiers résultats** (top 5), seule la section du rang 2 est retenue (celle du rang 6 est hors du top 5). Le **Rappel@5** pour cette question vaut donc `1 / 2 = 0,500`.
- La première section attendue apparaît au **rang 2** : son **rang réciproque (MRR@5)** vaut donc `1 / 2 = 0,500`.

Attention à l'interprétation du tableau : ces chiffres décrivent uniquement ce petit jeu de 10 questions où les mots des questions recouppent fortement ceux des fiches ; ils ne prouvent pas que BM25 est toujours supérieur en général.

## Étape 4 — Tester une autre requête et modifier une question avec des synonymes

Vous allez faire deux manipulations pour observer quand les classements changent.

**1. Comparer les recherches sur `"certificate expiry"`** :

```bash
OPS_ASSIST_RETRIEVAL=vector uv run ops-assist knowledge search "certificate expiry"
OPS_ASSIST_RETRIEVAL=bm25 uv run ops-assist knowledge search "certificate expiry"
OPS_ASSIST_RETRIEVAL=hybrid uv run ops-assist knowledge search "certificate expiry"
```

**Ce que vous devez voir** : observez quels identifiants (`certificate-expiry#1`, `certificate-expiry#2`, `cert-incident#1`, `cert-incident#2`) changent de rang entre `vector`, `bm25` et `hybrid`. Testez aussi une requête avec des synonymes qui ne partagent pas les mots exacts du document (par exemple `"tls renewal"` avec `OPS_ASSIST_RERANKER=keyword`) : si un *chunk* attendu ne contient aucun mot exact de la requête ou ne figure pas parmi les candidats initiaux, le reclassement `keyword` ne peut pas le faire remonter.

**2. Modifier une question du jeu d'évaluation avec des synonymes** :

Ouvrez `src/ops_assist/data/knowledge/eval/questions.yaml` dans un éditeur de texte. La première ligne contient :

```yaml
- question: How can I diagnose and renew an expiring certificate?
  expected: [certificate-expiry#1, certificate-expiry#2, cert-incident#1, cert-incident#2]
```

Remplacez cette question par des synonymes, par exemple :

```yaml
- question: How to check and replace an outdated TLS credential?
  expected: [certificate-expiry#1, certificate-expiry#2, cert-incident#1, cert-incident#2]
```

Enregistrez le fichier et relancez l'évaluation :

```bash
uv run ops-assist knowledge eval
```

**Ce que vous devez voir** : les scores de `vector`, `bm25`, `hybrid` et `hybrid+rerank` diminuent (notamment le `MRR@5` de `bm25`, qui n'est plus égal à `1.000`), car le hachage de mots et BM25 reposent sur le recouvrement lexical exact et sont sensibles aux synonymes.

Remettez le fichier dans son état d'origine :

```bash
git restore src/ops_assist/data/knowledge/eval/questions.yaml
uv run ops-assist knowledge eval
```

Les quatre lignes doivent retrouver exactement les scores du tableau de l'étape 3.

## Vérifier que vous avez réussi

- [ ] Vous avez indexé le corpus hors ligne et comparé `vector`, `bm25`, `hybrid` et `OPS_ASSIST_RERANKER=keyword`.
- [ ] Vous savez expliquer pourquoi on compare les rangs et non les scores bruts entre `vector`, `bm25` et `hybrid`.
- [ ] Vous savez calculer le Rappel@5 (`0,5`) et le MRR@5 (`0,5`) quand deux sections attendues arrivent aux rangs 2 et 6.
- [ ] Vous avez modifié une question dans `questions.yaml`, observé la baisse des scores face aux synonymes, puis restauré le fichier (`git status` est propre).

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `FileNotFoundError` lors de `knowledge search` | Vous n'avez pas encore créé l'index : lancez d'abord l'étape 1 (`OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge index`) |
| `index embedder mismatch; rebuild the index` | L'index existant a été créé avec un autre mode d'*embedding* : relancez `OPS_ASSIST_EMBEDDINGS=hash uv run ops-assist knowledge index` |
| Les scores de `knowledge eval` ne correspondent plus au tableau | Restaurez le fichier de questions avec `git restore src/ops_assist/data/knowledge/eval/questions.yaml` |

## Pour aller plus loin : reclassement par modèle et pistes avancées (facultatif)

Pour rester hors ligne, gardez toujours `OPS_ASSIST_RERANKER=keyword` ou `none`.

Si vous disposez d'un modèle configuré dans `.env` (voir l'[atelier 01](../01-premier-appel/README.md)), vous pouvez activer le **reclassement par modèle (`LLMReranker`)** en définissant `OPS_ASSIST_RERANKER` avec un identifiant LiteLLM (et optionnellement `OPS_ASSIST_RERANKER_API_BASE` pour l'adresse de votre serveur) dans `.env`, puis en lançant `uv run --env-file .env ops-assist knowledge search "database connection leak"`. Attention : cet essai appelle le fournisseur configuré pour chaque *chunk* candidat et peut entraîner des frais. Le modèle reçoit la question et un extrait, et doit répondre uniquement par un chiffre de `0` à `3`. Si le fournisseur renvoie une erreur ou une réponse mal formée, `ops-assist` conserve le classement initial, émet un avertissement, et l'outil de l'agent signale `reranked: false` avec une raison courte (`provider error` ou `invalid score`).

Deux pistes de conception évoquées au chapitre 33 prolongent ce que vous avez vu (elles ne sont pas implémentées dans `ops-assist`) :

- **Le RAG correctif (*Corrective RAG*)** évalue la qualité des passages retrouvés et déclenche une nouvelle recherche reformulée s'ils sont insuffisants (dans `ops-assist`, l'outil `search_knowledge` se contente d'indiquer `retrieval_quality: weak` et de suggérer à l'agent de reformuler une ou deux fois).
- **Self-RAG** est une famille de méthodes où le modèle apprend à décider quand chercher et à auto-critiquer ses passages générés.
- Enfin, pour comparer solidement des variantes en production, il faudrait un jeu d'évaluation plus large, annoté indépendamment des auteurs du corpus et couvrant de nombreux synonymes.

## À retenir

- **La recherche vectorielle**, **BM25** et leur **fusion RRF (`hybrid`)** sont complémentaires : la fusion RRF combine leurs rangs sans mélanger des échelles de scores incompatibles.
- **Le reclassement (`reranker`)** affine l'ordre des candidats déjà trouvés, mais ne peut pas inventer un document que la première étape a manqué ; en cas d'erreur d'un reclasseur par modèle, il faut toujours pouvoir revenir au classement initial.
- **Rappel@5** et **MRR@5** mesurent la capacité à retrouver les bonnes sections sur un jeu donné, mais les extraits retrouvés restent des données non fiables et ne prouvent jamais à eux seuls la cause d'un incident.
