# Atelier 29 — Mesurer la latence, le débit et l'effet de la quantification

> **Cours** : chapitre 45, « Dans un GPU : entraînement et inférence ».
> **Durée** : 30 minutes, plus 20 minutes pour la partie facultative avec un modèle local.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais pour le parcours principal (deux variantes d'un modèle local Ollama sont nécessaires uniquement pour la partie facultative).

## Ce que vous allez faire

Au chapitre 45, on a ouvert le capot d'un GPU pour comprendre ce qui distingue l'entraînement de l'inférence, et pourquoi la génération d'une réponse se découpe en deux temps : lire le prompt (**prefill**), puis produire les tokens un par un (**decode**). Dans cet atelier, vous allez vérifier hors ligne comment `ops-assist` mesure le délai du premier texte visible (**TTFT**) et le débit de génération sur des flux simulés, modifier un test pour observer ce qui se passe quand le décompte de tokens est absent, puis préparer la comparaison de deux quantifications (`q4_K_M` et `q8_0`).

Voici les notions du chapitre à garder en tête pendant l'atelier :

- **Entraînement vs inférence** : pendant l'**entraînement**, on ajuste les poids du modèle à partir de données et de gradients ; pendant l'**inférence**, les poids restent fixes et le modèle calcule une réponse.
- **Le *prefill* (pré-remplissage)** traite tous les tokens du prompt et prépare le contexte avant de générer le premier mot. Plus vous allongez le prompt, plus le *prefill* a de tokens à traiter et plus l'attente initiale s'allonge.
- **Le *decode* (décodage)** génère ensuite les tokens de la réponse les uns après les autres, en réutilisant le contexte.
- **Le TTFT (*Time To First Token*, `ttft_seconds`)** est le temps écoulé entre l'envoi de la requête et l'arrivée du premier fragment de texte non vide : il inclut le *prefill* et les délais de transport réseau.
- **Le cache KV (*Key-Value cache*)** garde en mémoire les clés et valeurs d'attention déjà calculées pour éviter de tout recalculer à chaque token du *decode*. Sa consommation mémoire grandit avec la longueur du contexte et avec le nombre de requêtes traitées en parallèle : c'est souvent lui qui limite la taille maximale d'un **lot (*batch*)** sur un GPU.
- **Un lot (*batch*), le *continuous batching* et PagedAttention** : regrouper des requêtes en lot utilise mieux le GPU au prix d'une attente possible ; le *continuous batching* permet d'accepter de nouvelles requêtes et d'en terminer d'autres sans attendre la fin de tout le lot ; **PagedAttention** (présenté par Kwon et al., 2023 dans [*Efficient Memory Management for Large Language Model Serving with PagedAttention*](https://arxiv.org/abs/2309.06180)) gère le cache KV par blocs pour éviter le gaspillage de mémoire, notamment dans le serveur **vLLM**.
- **La quantification** représente les poids avec moins de bits (par exemple 4 bits en `q4_K_M` contre 8 bits en `q8_0`) pour réduire l'empreinte mémoire : selon le matériel et le format, elle peut modifier la vitesse et la qualité des réponses.

```text
[Envoi du prompt] ---(Prefill + transport = TTFT)---> [1er fragment] ---(Decode : tokens/s)---> [Fin du flux + usage]
                                                            |                                          |
                                                            +--- Le cache KV grandit à chaque token ---+
```

| Fichier | Contenu |
|---|---|
| `src/ops_assist/bench.py` | Le banc de mesure de génération en flux (`benchmark`) et les garde-fous de sécurité |
| `tests/test_bench.py` | Les 8 tests hors ligne avec horloge et flux simulés |

## Étape 1 — Exécuter les mesures sur des flux simulés hors ligne

Depuis la racine du projet, lancez les tests du banc de mesure ainsi que la liste des incidents d'évaluation :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_bench.py
uv run ops-assist eval list
```

**Ce que vous devez voir** :

```text
........                                                                 [100%]
…
8 passed, 3 warnings in …s
Dataset version: 1.1.0
payment-latency: Which evidence explains the payment slowdown in this recording?
inc-2026-0412: What explains the checkout request failures in this recording?
inc-2026-0413: What explains the burst of backend reads in this recording?
inc-2026-0414: What interrupted secure connections in this recording?
inc-2026-0415: What prevented database writes in this recording?
inc-2026-0416: Can the intermittent payment failures be attributed to a specific cause?
```

*(Les trois avertissements proviennent d'une déclaration interne de Pydantic dans LiteLLM ; vous pouvez les ignorer.)*

Affichez `tests/test_bench.py` pour voir comment les durées et les débits sont calculés :

```bash
cat tests/test_bench.py
```

Dans `test_benchmark_timing_usage_and_summary`, une horloge simulée (`times = iter([0, 1, 2, 3, 4, 10, 12, 14, 15, 16])`) permet de vérifier les calculs au dixième de seconde près sans aucun appel réseau :

- Le test vérifie la **médiane**, le **minimum** et le **maximum** sur plusieurs générations (`runs`).
- Attention : un fragment reçu du flux (*chunk*, comme `chunk("one")`) peut contenir plusieurs tokens à la fois ! Il ne faut donc **jamais compter les fragments** pour calculer le débit. Le calcul s'appuie sur le nombre de tokens (`completion_tokens`) transmis dans les métadonnées d'usage à la fin du flux (`chunk(tokens=5)`).
- Plus précisément, `decode_tokens_per_second` divise les tokens générés après le premier (`5 - 1 = 4`) par le temps écoulé entre le premier et le dernier fragment de texte : c'est une **approximation du débit observé** (le dernier fragment peut contenir plusieurs tokens, et d'éventuels tokens de raisonnement interne peuvent être inclus dans le total renvoyé ou estimé par LiteLLM).
- `total_seconds` inclut l'arrivée des métadonnées finales et la fin complète du flux.

## Étape 2 — Supprimer le comptage de tokens dans le test et observer l'effet

Que se passe-t-il si un serveur renvoie le texte en flux, mais ne fournit aucun décompte de tokens à la fin ? Vous allez le vérifier en modifiant temporairement le premier test de `tests/test_bench.py`.

Ouvrez `tests/test_bench.py` dans un éditeur de texte et repérez la ligne 26 :

```python
    def completion(**kwargs):
        calls.append(kwargs)
        return iter([chunk("one"), chunk("two"), chunk(tokens=5)])
```

Remplacez `chunk(tokens=5)` par `chunk()` (sans argument `tokens`), enregistrez le fichier, puis relancez les tests :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_bench.py
```

**Ce que vous devez voir** : le test `test_benchmark_timing_usage_and_summary` échoue (`1 failed, 7 passed`). Dans le détail de l'erreur, vous voyez que `output_tokens` et `decode_tokens_per_second` valent désormais `None` au lieu de `5` et `4` ! Sans nombre de tokens disponible (ou sans intervalle de temps mesurable entre deux fragments), `ops-assist` refuse d'inventer un débit et renvoie `None` (comme le vérifie d'ailleurs le test suivant, `test_missing_usage_and_empty_stream`).

Remettez `tests/test_bench.py` dans son état d'origine et vérifiez que les 8 tests repassent au vert :

```bash
git restore tests/test_bench.py
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_bench.py
```

## Étape 3 — Vérifier les garde-fous du banc de mesure

Dans `tests/test_bench.py`, repérez aussi dans `test_guards_and_errors`, `test_environment_endpoint_guard` et `test_prompt_file_size_before_decoding` les trois sécurités appliquées par la commande `ops-assist bench` :

1. **Limite de taille du prompt** : le fichier fourni à `--prompt-file` est limité à **64 Kio** (65 536 octets) avant même d'être décodé en texte.
2. **Protection contre les appels distants involontaires** : l'adresse effective du serveur provient de la configuration du profil, puis de `OLLAMA_API_BASE`, puis de `http://localhost:11434`. Dès que le profil, le modèle ou l'adresse sort de la boucle locale (`localhost`, `127.0.0.1`, `::1`), la commande refuse de démarrer à moins d'ajouter explicitement `--allow-remote`, car un banc de mesure répété sur une API distante peut coûter de l'argent.
3. **Aucun repli de modèle** : pendant un banc de mesure (`bench`), aucun repli automatique (*fallback*) vers un second modèle n'est effectué, afin de ne jamais mélanger les performances de deux modèles différents dans une même mesure.

## Vérifier que vous avez réussi

- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_bench.py` affiche `8 passed`.
- [ ] Vous savez expliquer pourquoi allonger le prompt augmente le *prefill* (et donc le `ttft_seconds`), et pourquoi le cache KV limite la taille d'un lot (*batch*) en mémoire GPU.
- [ ] Vous savez pourquoi il ne faut pas compter les fragments de flux comme des tokens, et vous avez observé que supprimer `tokens=5` rend `decode_tokens_per_second` égal à `None`.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `1 failed` sur `tests/test_bench.py` | Vous avez gardé la modification de l'étape 2 : lancez `git restore tests/test_bench.py` |
| `error: No pyproject.toml found` | Retournez à la racine du projet avec `cd ops-assist` |

## Pour aller plus loin : comparer deux quantifications avec Ollama (facultatif)

Si vous avez déjà installé [Ollama](https://ollama.com) sur votre poste avec deux variantes de quantification d'un même modèle local (par exemple une variante 4 bits `:q4_K_M` et une variante 8 bits `:q8_0`), vous pouvez remplir le tableau comparatif ci-dessous.

1. Créez un fichier de prompt fictif dans `/tmp/ops-prompt.txt` (identique pour les deux essais), puis lancez 3 essais (`--runs 3`) pour chaque variante en remplaçant `example:q4_K_M` et `example:q8_0` par les noms exacts des deux modèles présents dans votre `ollama list` :
   ```bash
   printf 'Analysez une hausse fictive de latence et proposez une vérification.\n' > /tmp/ops-prompt.txt
   OPS_ASSIST_MODELS=ollama_chat/example:q4_K_M uv run ops-assist bench --profile local --runs 3 --prompt-file /tmp/ops-prompt.txt --ollama
   OPS_ASSIST_MODELS=ollama_chat/example:q8_0 uv run ops-assist bench --profile local --runs 3 --prompt-file /tmp/ops-prompt.txt --ollama --json
   ```
   **Ce que vous devez voir** : un tableau (ou du JSON avec `--json`) donnant la médiane, le minimum et le maximum pour `ttft_seconds`, `decode_tokens_per_second` et `total_seconds`. L'option `--ollama` interroge le service local sur le port `11434` pour lire la mémoire totale et GPU (`size_vram`) occupée par le modèle chargé (`null` indique une mesure absente ou indisponible). Répétez les essais à longueur de prompt et limite de génération constantes pour observer la dispersion entre passages.
2. Pour comparer aussi la qualité sur un incident fictif de `eval list`, lancez pour chaque variante :
   ```bash
   OPS_ASSIST_MODELS=ollama_chat/example:q4_K_M uv run ops-assist eval run --profile local --show-reports
   ```
   *(Attention : cette évaluation sur un incident ne mesure pas à elle seule la qualité générale du modèle.)*

| Variante | TTFT médiane | Débit médian tokens/s | Mémoire totale / GPU | Contrôle qualité sur l'incident |
|---|---:|---:|---:|---|
| q4_K_M | à mesurer | à mesurer | à mesurer | à observer |
| q8_0 | à mesurer | à mesurer | à mesurer | à observer |

## À retenir

- L'inférence se divise en **prefill** (lecture du prompt, qui pèse sur le délai initial **TTFT**) et **decode** (génération token par token, appuyée sur le **cache KV** dont la taille en mémoire borne les lots).
- Le débit (`decode_tokens_per_second`) est une approximation calculée à partir du nombre de tokens générés (et jamais du nombre de fragments reçus) ; sans métadonnées de tokens, il est indisponible (`None`).
- **La quantification** (comme `q4_K_M` face à `q8_0`) réduit la mémoire nécessaire aux poids du modèle : son impact sur la vitesse et la qualité se vérifie expérimentalement à prompt et matériel constants.
