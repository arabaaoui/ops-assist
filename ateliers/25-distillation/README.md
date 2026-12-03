# Atelier 25 — Comparer un modèle principal et un modèle rapide pour les sous-agents

> **Cours** : chapitre 41, « La distillation ».
> **Durée** : 30 minutes, plus 15 minutes pour la partie facultative.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais (sauf pour la comparaison facultative sur vos propres modèles).

## Ce que vous allez faire

Au chapitre 41, on a vu le principe de la **distillation** : entraîner un modèle plus petit (**l'élève**) à partir des exemples ou des distributions produits par un grand modèle (**l'enseignant**), afin que l'élève reproduise ce comportement avec moins de ressources à l'exécution. **Cet atelier ne réalise aucun entraînement ni transfert automatique de connaissances.** Remplacer un grand modèle par un petit modèle dans un fichier de configuration n'est pas une distillation, mais cela permet de **mesurer** si un modèle élève déjà existant suffit pour une partie de l'agent.

Dans `ops-assist`, lorsque la topologie à sous-agents (`experts`) est activée, vous pouvez garder le modèle principal (`models`) pour le coordinateur qui rédige le rapport final, et confier un modèle plus léger et rapide (`fast_models`) aux deux sous-agents chargés de collecter les faits (`metrics_expert` et `logs_expert`) :

```text
[Coordinateur : chaîne principale (models)]
        |
        +---> [metrics_expert : chaîne rapide (fast_models)]
        |
        +---> [logs_expert    : chaîne rapide (fast_models)]
```

Quelques repères importants avant de commencer :

- **Pourquoi distinguer coordinateur et experts ?** Un expert qui appelle `get_metric` ou `get_logs` a souvent besoin de moins de capacité de synthèse que le coordinateur, mais il doit quand même appeler ses outils correctement et rapporter ses sources sans rien inventer.
- **Attention à la moyenne trompeuse** : une baisse de qualité sur le modèle rapide peut ne toucher que les **cas rares** ou la capacité d'**abstention** (`insufficient_data`), tout en laissant un score moyen flatteur.
- **Tokens et durée** : les nombres de tokens ne se comparent pas directement en coût d'un modèle ou d'un fournisseur à l'autre, et la durée dépend aussi de la machine, de la charge et du nombre d'appels effectués.
- **Conditions d'utilisation et licences** : avant d'entraîner un modèle élève sur les sorties d'un enseignant, vérifiez toujours les conditions du fournisseur de l'enseignant, les licences des modèles et des données, et les droits de redistribution. Ne supposez jamais que toute sortie d'API est autorisée pour l'entraînement, et ne transmettez que des données autorisées (toutes les données de ce projet sont fictives).

| Fichier | Contenu |
|---|---|
| `src/ops_assist/data/profiles.yaml` | Les profils de déploiement et leurs chaînes de modèles |
| `src/ops_assist/evaluation.py` | L'évaluation comparée (`evaluate_tiers`) entre chaîne principale et chaîne rapide |
| `tests/test_distillation.py` | Les 16 tests hors ligne du routage par niveaux et du comptage de tokens |

## Étape 1 — Inspecter les deux chaînes de modèles du profil

Depuis la racine du projet, affichez la configuration active (aucun modèle n'est appelé) :

```bash
uv run ops-assist profile
```

**Ce que vous devez voir** :

```text
profile=local models=['ollama_chat/qwen3:8b'] fast_models=['ollama_chat/qwen3:8b'] via http://localhost:11434 incident=payment-latency
Fingerprint: 086fcc619aca2524
```

Comment lire cette sortie :

- Par défaut, la chaîne principale (`models`) et la chaîne rapide (`fast_models`) sont **identiques** (`['ollama_chat/qwen3:8b']`). Si vous lanciez une comparaison avec cette configuration par défaut, les deux passages utiliseraient exactement le même modèle : cela ne testerait aucun modèle plus petit et ne prouverait évidemment aucune distillation.
- Un profil peut définir sa propre liste `fast_models` dans `src/ops_assist/data/profiles.yaml`, ou vous pouvez la remplacer par la variable `OPS_ASSIST_FAST_MODELS`. Si vous remplacez uniquement `OPS_ASSIST_MODELS`, le niveau rapide `fast_models` suit ce remplacement par défaut.

## Étape 2 — Modifier la chaîne rapide hors ligne et observer l'effet

Vous allez définir une chaîne rapide distincte dans `src/ops_assist/data/profiles.yaml` pour observer comment `ops-assist` sépare les deux niveaux sans accès réseau.

Ouvrez `src/ops_assist/data/profiles.yaml` dans un éditeur de texte. Au début du fichier, sous le profil `local:`, repérez la ligne 7 :

```yaml
  local:
    location: local
    residency: Data stays on the configured local host.
    description: Ollama running locally with a tool-capable model.
    models: ["ollama_chat/qwen3:8b"]
    api_base: http://localhost:11434
    requires_env: []
```

Ajoutez juste en dessous de `models: ["ollama_chat/qwen3:8b"]` une ligne `fast_models` (avec les mêmes 4 espaces au début) :

```yaml
    models: ["ollama_chat/qwen3:8b"]
    fast_models: ["ollama_chat/qwen3:1.7b"]
```

Enregistrez le fichier, puis relancez :

```bash
uv run ops-assist profile
```

**Ce que vous devez voir** : la ligne affiche désormais `models=['ollama_chat/qwen3:8b']` pour le coordinateur et `fast_models=['ollama_chat/qwen3:1.7b']` pour les experts. (Vous obtiendriez le même effet sur une seule commande avec `OPS_ASSIST_FAST_MODELS=ollama_chat/qwen3:1.7b uv run ops-assist profile`.)

Remettez le fichier `profiles.yaml` dans son état d'origine avant de passer aux tests :

```bash
git restore src/ops_assist/data/profiles.yaml
uv run ops-assist profile
```

Vérifiez que `fast_models` est revenu à `['ollama_chat/qwen3:8b']`.

## Étape 3 — Exécuter les tests hors ligne du routage et des mesures

Lancez la suite de tests dédiée avec les modèles simulés :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_distillation.py
```

**Ce que vous devez voir** :

```text
................                                                         [100%]
…
16 passed, 1 warning in …s (0:01:17)
```

*(L'avertissement signale simplement que la fonction de repli entre modèles d'ADK est marquée expérimentale.)*

Affichez `tests/test_distillation.py` pour voir ce que ces 16 tests vérifient sans réseau :

```bash
cat tests/test_distillation.py
```

Repérez quatre mécanismes essentiels :

1. **Routage séparé (`test_tiers_construct_distinct_models`)** : en topologie `experts`, le coordinateur garde `models` tandis que chaque sous-agent (`metrics_expert`, `logs_expert`) reçoit la chaîne `fast_models`.
2. **Alternance et paramètres fixes (`test_tiers_interleave_and_fix_generation`)** : lors d'une comparaison `--compare-tiers`, la commande alterne `main` et `fast` à chaque incident et à chaque répétition, repart à neuf à chaque enquête, et fixe la température à `0` ainsi que la graine à `42` (`seed=42`) lorsque le fournisseur les accepte (certains fournisseurs ignorent la graine : la variance d'échantillonnage demeure).
3. **Comptage des tokens (`test_scripted_usage_with_and_without_metadata` et `test_unmeasured_request_is_unknown_not_previous_count`)** : le total additionne les métadonnées renvoyées par le fournisseur lorsqu'elles sont présentes, estime les autres appels à partir du texte (`approximate_calls`), et compte à part comme inconnus (`unknown_calls`) les appels impossibles à mesurer. Les appels échoués avant tout retour ne sont pas comptabilisés : le total peut donc être incomplet.
4. **Garde-fous avant exécution (`test_mcp_refused_before_evaluation` et `test_fast_keys_checked_before_evaluation`)** : le mode `OPS_ASSIST_TOOLS=mcp` est refusé avant l'évaluation (utilisez `OPS_ASSIST_TOOLS=inprocess`), et la présence des clés d'API requises par `fast_models` est vérifiée avant de lancer le premier appel.

Réfléchissez aussi à deux pièges classiques d'évaluation :

- **Quand la moyenne masque un défaut grave** : sur 6 incidents, si le modèle rapide réussit les 5 premiers à 100 % mais échoue à 0 % sur `inc-2026-0416` (parce qu'il invente une cause au lieu de répondre `insufficient_data`), son score moyen reste de 83,3 % alors qu'il ne sait plus s'abstenir. Il faut toujours examiner les résultats **par incident** (`incident_pass_rates`).
- **Construire un jeu de test indépendant avant d'entraîner un élève** : si vous entraînez un jour un modèle élève sur des sorties autorisées d'un enseignant (voir le format hors ligne à l'atelier 24), vous ne devez jamais mesurer sa qualité finale sur les incidents qui ont servi à produire les exemples d'entraînement. Il faut mettre de côté un jeu d'incidents nouveaux (*holdout*) portant sur d'autres pannes et d'autres formulations.

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist profile` affiche `models` et `fast_models`.
- [ ] Vous avez modifié `fast_models` dans `profiles.yaml`, observé le changement avec `profile`, puis restauré le fichier (`git status` est propre).
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_distillation.py` affiche `16 passed`.
- [ ] Vous savez expliquer pourquoi configurer `fast_models` permet de tester un modèle élève pour les sous-agents, sans être en soi un entraînement par distillation.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `ValueError: fast_models` après édition de `profiles.yaml` | Vérifiez l'alignement YAML (4 espaces devant `fast_models:`) ou restaurez avec `git restore src/ops_assist/data/profiles.yaml` |
| `Evaluation does not support OPS_ASSIST_TOOLS=mcp` | Revenez au mode par défaut `OPS_ASSIST_TOOLS=inprocess` |
| `error: No pyproject.toml found` | Retournez à la racine du projet avec `cd ops-assist` |

## Pour aller plus loin : comparer deux vrais modèles (facultatif)

Si vous disposez de deux modèles accessibles (par exemple deux tailles d'un modèle local dans Ollama, ou deux modèles chez votre fournisseur configuré dans `.env` comme expliqué à l'[atelier 01](../01-premier-appel/README.md)), vous pouvez mesurer l'écart réel de qualité, de tokens et de durée. Attention : cette étape appelle les modèles choisis sur les 6 incidents et peut utiliser le réseau ou entraîner des frais.

1. Dans votre fichier `.env`, définissez l'identifiant LiteLLM du modèle principal et celui du modèle plus petit en remplaçant les noms d'exemple ci-dessous par vos deux modèles :
   ```text
   OPS_ASSIST_MODELS=ollama_chat/qwen3:8b
   OPS_ASSIST_FAST_MODELS=ollama_chat/qwen3:1.7b
   ```
2. Lancez l'évaluation comparative avec 2 répétitions par incident (et `--show-reports` si vous souhaitez lire les rapports détaillés et identifier les critères qui expliquent un écart de score) :
   ```bash
   uv run --env-file .env ops-assist eval run --compare-tiers --repeat 2 --show-reports
   ```
3. **Ce que vous devez voir** : une ligne `main:` (où coordinateur et experts utilisent tous deux `OPS_ASSIST_MODELS`) et une ligne `fast:` (où le coordinateur garde `OPS_ASSIST_MODELS` et les experts utilisent `OPS_ASSIST_FAST_MODELS`), chacune avec le taux de réussite, le total de tokens, le nombre d'appels estimés ou inconnus, la durée et le chemin du fichier JSON sauvegardé. N'oubliez pas que le score automatique repose sur des règles littérales : il ne remplace pas une relecture humaine des réponses avant un déploiement.

## À retenir

- **La distillation** entraîne un modèle élève sur les sorties d'un enseignant (sous réserve que les conditions du fournisseur et les licences l'autorisent) ; le routage `models` / `fast_models` permet de mesurer si un modèle plus petit suffit déjà pour les sous-agents de collecte.
- Pour comparer équitablement deux niveaux, il faut **alterner les essais**, fixer les paramètres d'échantillonnage et regarder les taux **par incident** (notamment sur l'abstention) plutôt que la seule moyenne.
- Les compteurs de tokens combinent métadonnées du fournisseur, estimations sur le texte (`approximate_calls`) et appels non mesurables (`unknown_calls`), et ne remplacent pas une revue humaine de la qualité des rapports.
