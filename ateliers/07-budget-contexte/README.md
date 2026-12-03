# Atelier 07 — Gérer le contexte comme un budget

> **Cours** : chapitre 13, « Le contexte comme budget ».
> **Durée** : 40 à 50 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais pour le parcours principal ; un modèle configuré comme à l'[atelier 01](../01-premier-appel/README.md) pour la partie facultative.

## Ce que vous allez faire

Au chapitre 13, on a vu que le **contexte** envoyé au modèle à chaque tour de boucle contient tout ce dont il a besoin pour réfléchir : ses instructions (le prompt système), la question de l'utilisateur, les schémas des outils et du rapport, ainsi que tous les résultats renvoyés par les outils aux tours précédents. Plus ce contexte grossit, plus l'appel coûte cher et plus le modèle risque de passer à côté d'un indice noyé au milieu d'un grand volume de texte.

Pour maîtriser ce budget sans aveugler l'agent, `ops-assist` combine trois techniques :

- **Sélectionner** : ne présenter au départ que les indices les plus utiles (c'est le rôle du **pré-tri**, ou *triage*).
- **Résumer** : remplacer une longue série de mesures par quelques valeurs clés et les points proches d'un saut brutal.
- **Plafonner** : fixer une limite stricte au nombre de lignes de logs et à la longueur de chaque message.

Toute réduction comporte cependant un compromis : résumer ou couper peut masquer un détail utile. Une petite taille de contexte ne garantit pas à elle seule un bon diagnostic, et un rapport au format valide ne prouve jamais une cause.

| Fichier | Rôle |
|---|---|
| `src/ops_assist/tools.py` | Les outils de lecture et leurs règles de plafonnement et de résumé |
| `src/ops_assist/triage.py` | Le pré-tri qui sélectionne les services touchés et les changements suspects |
| `tests/test_module1.py` | Les tests du module 1 (outils, plafonds, mémoire et pré-tri) |

## Étape 1 — Comparer le poids des fichiers de l'incident

Depuis la racine du projet, mesurez le poids brut des cinq fichiers de l'incident fictif `payment-latency` :

```bash
uv run ops-assist tokens --incident payment-latency
```

Cette commande estime localement le nombre de caractères et de tokens de chaque fichier, sans appeler de modèle.

**Ce que vous devez voir** :

```text
Model: ollama_chat/qwen3:8b; tokenizer: LiteLLM bundled Anthropic (approximate)
File                       Characters     Tokens
alerts.json                       369        139
changes.json                      659        255
incident.json                     199         58
logs.jsonl                       4550       1624
metrics.json                     3867       1856
TOTAL                            9644       3932
Context window: unknown
```

Comparez la ligne `logs.jsonl` (4550 caractères, 1624 tokens) et la ligne `alerts.json` (369 caractères, 139 tokens) : les logs et les métriques représentent à eux seuls près de 90 % des tokens de l'incident. Rappelez-vous aussi que ce tokenizer local donne une **approximation** : chaque fournisseur de modèle découpe le texte légèrement différemment.

## Étape 2 — Sélectionner les pistes avec le pré-tri

Au lieu d'envoyer les cinq fichiers entiers dès le premier tour, lancez le pré-tri automatique :

```bash
uv run ops-assist triage
```

Cette commande croise les alertes actives et les changements récents pour extraire uniquement les éléments suspects.

**Ce que vous devez voir** :

```text
{
  "affected_services": [
    "payment-api"
  ],
  "firing_alert_ids": [
    "ALR-1042",
    "ALR-1043"
  ],
  "earliest_since": "2026-03-12T09:02:00Z",
  "suspect_changes": [
    {
      "id": "DEP-2140",
      "ts": "2026-03-12T08:55:00Z",
      "service": "payment-api",
      "kind": "deployment",
      "author": "ci-bot",
      "version": "v2.14",
      "previous_version": "v2.13",
      "summary": "new fraud check performs one extra query per payment",
      "source": "replay:payment-latency/changes/DEP-2140"
    }
  ],
  "warnings": [],
  "dependency_hints": [],
  "truncated": false
}
```

Comment lire ce résultat :

- `affected_services` et `firing_alert_ids` résument les alertes actives sur `payment-api`.
- `earliest_since` retient le début de la première alerte (`09:02:00Z`).
- `suspect_changes` ne garde que le déploiement `DEP-2140` sur `payment-api` survenu peu avant (`08:55:00Z`), en écartant les changements sur d'autres services qui encombreraient le contexte.

## Étape 3 — Vérifier le plafonnement des logs et le résumé des métriques

Lorsque l'agent appelle ensuite `get_logs` ou `get_metric`, le code de `src/ops_assist/tools.py` applique deux garde-fous :

1. **Plafonnement des logs** : `get_logs` renvoie au maximum 200 lignes, et chaque texte est coupé à **300 caractères**.
2. **Résumé des métriques** : au-delà de **60 points**, `get_metric` ne renvoie plus toute la série. Il calcule les statistiques (`min`, `max`, `mean`, premier et dernier point) et ne conserve que **10 points** autour du plus grand saut entre deux mesures consécutives.

Vérifiez ces deux règles avec le test unitaire dédié :

```bash
uv run pytest -q tests/test_module1.py -k tools
```

**Ce que vous devez voir** :

```text
.                                                                        [100%]
1 passed, 5 deselected in …s
```

Pour voir concrètement la réduction obtenue sur une série fictive de 1000 points, exécutez cette commande :

```bash
uv run python -c 'import asyncio,json; from ops_assist.tools import make_tools; S=type("S",(),{"metric":lambda self,n,s:{"points":[[i,i] for i in range(1000)]}}); raw=S().metric("m","s"); capped=asyncio.run(make_tools(S())[1]("m","s")); print("brut",len(json.dumps(raw)),"plafonné",len(json.dumps(capped)))'
```

**Ce que vous devez voir** :

```text
brut 11792 plafonné 235
```

La série brute occupe 11 792 caractères en JSON, contre 235 caractères après résumé et plafonnement (le gain exact en tokens dépend ensuite du tokenizer).

Affichez maintenant la fonction `test_tools_cap_and_handle_failures` dans `tests/test_module1.py` pour observer ce que ce résumé fait perdre :

```bash
grep -n -E -A 25 "def test_tools_cap_and_handle_failures" tests/test_module1.py
```

**Ce que vous devez voir** : les lignes du test qui construisent une série de 100 points (valant `0` jusqu'à l'indice 34, puis `100` à partir de l'indice 35) et vérifient que seuls 10 points autour du saut `[35, 100]` sont conservés.

Réfléchissez à la limite de ce résumé :

- Avec seulement la moyenne (`mean`), le minimum (`min`), le maximum (`max`) et 10 points autour du plus grand saut, il est impossible de reconstruire les 90 autres points de la série.
- Si une seconde anomalie plus petite se produit loin du plus grand saut (par exemple un bref rebond à l'indice 85), elle ne figure ni dans les 10 points retenus ni dans les extrêmes : le résumé la masque complètement.

## Étape 4 — Modifier un plafond et observer l'effet

Ouvrez `src/ops_assist/tools.py` dans votre éditeur de texte. À la ligne 243 (dans `get_metric`), repérez la ligne qui découpe la fenêtre de 10 points autour du saut :

```python
points=points[start : start + 10],
```

Remplacez `10` par `5` pour ne garder que 5 points autour du saut, puis enregistrez le fichier. Relancez le test des outils :

```bash
uv run pytest -q tests/test_module1.py -k tools
```

**Ce que vous devez voir** : le test échoue (`1 failed`) sur la vérification `len(series["points"]) == 10`, car l'outil ne renvoie plus que 5 points au lieu de 10.

Remettez `src/ops_assist/tools.py` dans son état d'origine :

```bash
git restore src/ops_assist/tools.py
```

Relancez `uv run pytest -q tests/test_module1.py -k tools` : le test doit à nouveau passer (`1 passed`).

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist tokens --incident payment-latency` affiche 4550 caractères pour `logs.jsonl` et 369 pour `alerts.json`.
- [ ] `uv run ops-assist triage` identifie `payment-api` et le déploiement suspect `DEP-2140`.
- [ ] La comparaison entre la série brute et la série plafonnée affiche `brut 11792 plafonné 235`.
- [ ] Vous savez expliquer comment une anomalie éloignée du plus grand saut peut disparaître dans le résumé d'une métrique.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |
| `SyntaxError` ou échec persistant dans `test_module1.py` | Restaurez le fichier d'outils avec `git restore src/ops_assist/tools.py` |
| Une erreur de module manquant | Réinstallez l'environnement local avec `uv sync` |

## Pour aller plus loin : observer la croissance du contexte tour par tour (facultatif)

Si vous avez configuré un modèle dans `.env` comme à l'[atelier 01](../01-premier-appel/README.md), ajoutez l'option `--show-context` à la commande `investigate` :

```bash
uv run --env-file .env ops-assist investigate "Pourquoi le paiement est-il lent ?" --show-context
```

**Ce que vous devez voir** : après le rapport et la liste des outils appelés, un tableau final `Turn | Agent | Approximate tokens of the serialized request (not the provider's count)`.

Comparez le nombre de tokens d'un tour au suivant : à chaque tour, la requête envoyée au modèle grandit parce qu'elle accumule les réponses des outils appelés aux tours précédents. Ce tableau estime localement les tokens de la requête sérialisée à chaque tour ; il ne reflète ni le décompte interne exact du fournisseur ni une facture exacte. Vous pouvez aussi tester d'autres incidents fictifs avec `--incident` pour vérifier que la réduction du contexte ne dégrade pas la qualité du diagnostic, en comparant toujours les affirmations du modèle aux observations réelles.

## À retenir

- **Sélectionner, résumer, plafonner** : le pré-tri cible les éléments suspects, les séries de plus de 60 points sont résumées autour du plus grand saut, et les logs sont bornés en nombre et à 300 caractères par message.
- **Compromis de réduction** : chaque réduction économise des tokens mais peut masquer un indice (comme une anomalie secondaire éloignée du saut principal) ; explicitez toujours les incertitudes restantes.
- **Bilan du module 1** : vous savez désormais compter les tokens, valider un rapport structuré, connecter des outils dans une boucle agentique, séparer sous-systèmes, workflow, mémoire et budget de contexte, et argumenter les limites d'une enquête automatisée.
