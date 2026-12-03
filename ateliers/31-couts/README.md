# Atelier 31 — Simuler l'effet du cache de prompt et des modèles rapides sur les coûts

> **Cours** : chapitre 47, « Cache de prompt et leviers de coût ».
> **Durée** : 30 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 47, on a vu que le coût d'une enquête dépend de trois leviers : réutiliser le début stable du prompt grâce au **cache de préfixe**, confier les sous-tâches d'extraction à un **modèle rapide** moins cher, et limiter la longueur des **sorties**. Dans cet atelier, vous allez simuler hors ligne une enquête de dix appels sur quatre scénarios, comparer les économies obtenues, vérifier comment un tarif inconnu est signalé, puis modifier la longueur de sortie dans le simulateur pour mesurer son impact.

Voici les notions utilisées dans cet atelier :

- **Tokens d'entrée et de sortie** : les fournisseurs facturent séparément les tokens envoyés dans le contexte (`input_cost_per_token`) et les tokens générés dans la réponse (`output_cost_per_token`, généralement plus coûteux).
- **Cache de préfixe (prompt cache)** : à ne pas confondre avec un cache de réponses (qui renvoie un texte figé sans appeler le modèle). Le cache de préfixe réutilise les calculs du début stable de la requête (le prompt système et la définition des outils) tout en laissant le modèle calculer une **nouvelle réponse** pour la question et les nouvelles observations. Si ce début change ou est trop court, le cache ne s'applique plus.
- **Création vs lecture du cache** : au premier appel d'un agent, le préfixe est mis en cache (certains fournisseurs comme Anthropic facturent un tarif de création `cache_creation_input_token_cost`). Aux appels suivants du même agent, ce préfixe est relu à un tarif réduit (`cache_read_input_token_cost`).
- **Niveau rapide (`OPS_ASSIST_FAST_MODELS`)** : en topologie à experts, le coordinateur garde le modèle principal (`OPS_ASSIST_MODELS`), tandis que les deux experts (`metrics_expert` et `logs_expert`) utilisent un modèle plus petit et moins cher.

Voici comment une requête se découpe entre préfixe stable et partie variable :

```text
┌───────────────────────────────────────────────────┬───────────────────────────────────────────────┐
│ Préfixe stable (4 096 tokens simulés par rôle)    │ Partie variable (+200 tokens à chaque appel)  │
│ - Consigne système (INSTRUCTION)                  │ - Question et pré-triage                      │
│ - Déclarations des outils (schémas JSON)          │ - Résultats d'outils (données non fiables)    │
└───────────────────────────────────────────────────┴───────────────────────────────────────────────┘
  ▲ Mis en cache au 1er appel du rôle,                ▲ Toujours facturé au plein tarif d'entrée
    relu à tarif réduit aux appels suivants
```

Vous travaillerez avec ces fichiers :

| Fichier | Rôle |
|---|---|
| `src/ops_assist/cost.py` | Le simulateur hors ligne de 10 appels et la lecture de la carte de tarifs LiteLLM |
| `tests/test_cost.py` | Les tests de stabilité du préfixe, de l'interrupteur de cache et des calculs de coût |

## Étape 1 — Vérifier le jeu d'incidents

Depuis la racine du projet, affichez les incidents sur lesquels porte la simulation :

```bash
uv run ops-assist eval list
```

Cette commande affiche la version du jeu et les 6 incidents fictifs.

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

## Étape 2 — Simuler l'effet du cache de préfixe sur 10 appels

Lancez l'estimation de coût en utilisant le même modèle (`openai/gpt-4o-mini`) pour le coordinateur et les experts :

```bash
OPS_ASSIST_MODELS=openai/gpt-4o-mini \
OPS_ASSIST_FAST_MODELS=openai/gpt-4o-mini \
uv run ops-assist eval cost
```

Cette commande ne contacte aucun serveur : elle consulte la table de prix locale embarquée dans LiteLLM et simule un scénario fixe de 10 appels par incident.

**Ce que vous devez voir** :

```text
Scripted estimate in USD; 10 calls per incident, not measured usage
Incident                 cache off / fast off   cache on / fast off   cache off / fast on   cache on / fast on
payment-latency                     $0.011250             $0.009100  n/a (no distinct fast tier)  n/a (no distinct fast tier)
inc-2026-0412                       $0.011250             $0.009100  n/a (no distinct fast tier)  n/a (no distinct fast tier)
inc-2026-0413                       $0.011250             $0.009100  n/a (no distinct fast tier)  n/a (no distinct fast tier)
inc-2026-0414                       $0.011250             $0.009100  n/a (no distinct fast tier)  n/a (no distinct fast tier)
inc-2026-0415                       $0.011250             $0.009100  n/a (no distinct fast tier)  n/a (no distinct fast tier)
inc-2026-0416                       $0.011250             $0.009100  n/a (no distinct fast tier)  n/a (no distinct fast tier)
```

Comment lire ce tableau :

- **Le scénario simulé** : sur les 10 appels, le coordinateur en fait 6, l'expert métriques 2, et l'expert logs 2. Le premier appel envoie `6 000` tokens d'entrée, chaque appel suivant ajoute `200` tokens d'entrée, et chaque réponse produit `150` tokens de sortie. Comme ce scénario fixe ne dépend pas du contenu de l'incident, les 6 lignes affichent les mêmes montants.
- **`cache off` (`$0.011250`) vs `cache on` (`$0.009100`)** : chacun des 3 rôles (coordinateur, expert métriques, expert logs) paie le plein tarif lors de son premier appel, puis bénéficie du tarif réduit de lecture du cache sur son préfixe de `4 096` tokens lors de ses appels suivants (5 relectures pour le coordinateur, 1 pour chaque expert).
- **`n/a (no distinct fast tier)`** : comme `OPS_ASSIST_FAST_MODELS` est identique à `OPS_ASSIST_MODELS`, il n'y a pas de niveau rapide distinct à comparer.

## Étape 3 — Combiner cache de préfixe et experts rapides

Choisissons maintenant `gemini/gemini-2.5-flash` comme modèle principal (coordinateur) et `openai/gpt-4o-mini` comme modèle rapide (experts), avec la sortie `--json` :

```bash
OPS_ASSIST_MODELS=gemini/gemini-2.5-flash \
OPS_ASSIST_FAST_MODELS=openai/gpt-4o-mini \
uv run ops-assist eval cost --json
```

Cette commande calcule les quatre combinaisons (cache désactivé ou activé, experts rapides désactivés ou activés).

**Ce que vous devez voir** :

```text
[
  {
    "incident": "payment-latency",
    "cache_off_fast_off": 0.02445,
    "cache_on_fast_off": 0.016708559999999997,
    "cache_off_fast_on": 0.01941,
    "cache_on_fast_on": 0.013266,
    "reasons": {},
    "notes": []
  },
…
```

Observez la baisse progressive sur les quatre colonnes :

| Scénario | Coût simulé pour 10 appels | Ce qui change |
|---|---|---|
| `cache_off_fast_off` | `$0.024450` | Les 10 appels utilisent `gemini-2.5-flash` sans cache |
| `cache_off_fast_on` | `$0.019410` | Les 4 appels des experts passent sur `gpt-4o-mini` |
| `cache_on_fast_off` | `$0.016709` | Le préfixe de `4 096` tokens est mis en cache après le 1er appel de chaque rôle |
| `cache_on_fast_on` | `$0.013266` | Les deux leviers (cache de préfixe + experts rapides) sont combinés |

Attention aux règles de prudence du calculateur et de l'interrupteur de cache :

1. **Un prix absent n'est jamais zéro** : testez un nom de modèle inconnu de la carte LiteLLM avec `OPS_ASSIST_MODELS=unknown/model uv run ops-assist eval cost`. Le tableau affiche `unknown` (`null` en JSON), jamais `$0`. De même, un tarif nul sur un modèle hébergé est rejeté comme `unknown` ; seul un modèle local Ollama (`ollama/...` ou `ollama_chat/...`) affiche `$0 (local)`. Les tarifs `vertex_ai/...` sont résolus via le catalogue local de LiteLLM.
2. **Fournisseurs pris en charge par la simulation de cache** : le simulateur modélise le cache pour Anthropic direct (`anthropic/`), OpenAI (`openai/`) et Gemini (`gemini/`). Pour un autre fournisseur (comme `bedrock/` ou `ollama_chat/`), la liste `notes` signale `Cache not simulated for ...` et les montants avec ou sans cache restent identiques.
3. **Ce que fait réellement `OPS_ASSIST_PROMPT_CACHE`** : par défaut (`on`), `ops-assist` ajoute un marqueur explicite de cache (`cache_control: {"type": "ephemeral"}`) sur l'instruction système pour les appels Anthropic directs, et `OPS_ASSIST_PROMPT_CACHE=off` retire ce marqueur. En revanche, OpenAI et Gemini gèrent leur cache de préfixe de façon **automatique ou implicite** côté fournisseur : passer `OPS_ASSIST_PROMPT_CACHE=off` ne désactive pas leur cache automatique. Lors d'un appel réel, vérifiez toujours les compteurs de cache dans la trace (`cached_input_tokens`, où une valeur absente veut dire « inconnu » et non zéro).
4. **Le prix ne dit rien de la qualité** : le simulateur garde le nombre de tokens fixe. Avant d'adopter un modèle rapide pour vos experts, mesurez toujours sa qualité d'extraction (comme à l'atelier 25 avec `eval run --compare-tiers`).

## Étape 4 — Réduire la longueur des sorties et mesurer l'impact

Voyons l'effet du troisième levier : des réponses plus concises. Ouvrez `src/ops_assist/cost.py` dans un éditeur de texte et repérez les lignes 136 à 141 :

```python
                    usage = {
                        "input": 6000 + turn * 200,
                        "output": 150,
                        "cached": cached,
                        "write": write,
                    }
```

Remplacez `"output": 150,` par `"output": 75,` (soit deux fois moins de tokens générés à chaque appel), enregistrez le fichier, puis relancez la commande de l'étape 2 :

```bash
OPS_ASSIST_MODELS=openai/gpt-4o-mini \
OPS_ASSIST_FAST_MODELS=openai/gpt-4o-mini \
uv run ops-assist eval cost
```

**Ce que vous devez voir** : les deux premières colonnes (`cache off / fast off` et `cache on / fast off`) diminuent par rapport à `$0.011250` et `$0.009100`. Même si `150` tokens de sortie semblent peu face à `6 000` tokens d'entrée, chaque token de sortie est facturé plusieurs fois le prix d'un token d'entrée et ne bénéficie jamais du cache de préfixe !

Remettez `src/ops_assist/cost.py` dans son état d'origine :

```bash
git restore src/ops_assist/cost.py
```

Vérifiez ensuite que tous les tests hors ligne du module de coûts et de stabilité du préfixe passent :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_cost.py
```

**Ce que vous devez voir** : Pytest exécute les tests de `tests/test_cost.py` et confirme qu'ils ont tous réussi (`passed`).

## Vérifier que vous avez réussi

- [ ] Vous avez comparé les 4 colonnes de `uv run ops-assist eval cost` et compris pourquoi `fast on` affiche `n/a` quand le modèle rapide est identique au modèle principal.
- [ ] Vous savez expliquer la différence entre la création du cache au premier appel d'un rôle et sa lecture aux appels suivants.
- [ ] Vous avez observé la baisse de coût en passant `"output"` de `150` à `75` dans `src/ops_assist/cost.py`, puis remis le fichier en état.
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_cost.py` réussit et `git status` est propre.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |
| Toutes les colonnes affichent `$0 (local)` | Vous n'avez pas précisé `OPS_ASSIST_MODELS=...` devant la commande : le profil par défaut est `local` (Ollama, gratuit) |
| `tests/test_cost.py` échoue à la fin de l'atelier | Lancez `git restore src/ops_assist/cost.py` pour remettre `"output": 150` |

## Pour aller plus loin

Ces estimations scénarisées servent à comparer des ordres de grandeur hors ligne : elles ne modélisent pas les frais de stockage temporel du cache, ni les variations du nombre réel d'appels d'une enquête à l'autre. En production, rapprochez toujours les compteurs d'usage de la trace (`input_tokens`, `cached_input_tokens`, `output_tokens`) de la facture réelle de votre fournisseur.

## À retenir

- Pour que le **cache de préfixe** réduise le prix des tokens d'entrée, placez les éléments stables (instructions système et outils) tout au début de la requête, et les éléments variables (question et résultats d'outils) à la fin.
- Confier les sous-agents d'observation à un **modèle rapide** (`OPS_ASSIST_FAST_MODELS`) et borner la longueur des **sorties** réduisent la facture, à condition de vérifier par des évaluations que la qualité ne baisse pas.
- Un tarif absent de la carte locale est toujours signalé comme **`unknown`** (`null`), jamais comme gratuit (`$0`), et l'interrupteur `OPS_ASSIST_PROMPT_CACHE=off` retire le marqueur Anthropic explicite sans couper les caches automatiques côté OpenAI ou Gemini.
