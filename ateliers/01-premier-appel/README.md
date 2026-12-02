# Atelier 01 — Compter les tokens d'un incident

> **Cours** : chapitre 4, « Le LLM de l'intérieur : des morceaux de mots à la suite », et chapitre 5 pour la fenêtre de contexte.
> **Durée** : 20 minutes, plus 15 minutes pour la partie facultative.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 4, on a vu que le modèle ne lit pas des mots mais des **tokens**, des morceaux de mots, et que tout se compte en tokens : la place sur le bureau du modèle, le temps et la facture. Dans cet atelier, vous allez mesurer combien de tokens coûterait l'envoi d'un incident entier au modèle, voir quelle partie pèse le plus, puis modifier les données et observer l'effet.

Vous travaillez sur un incident enregistré et fictif, `payment-latency` : le service de paiement d'Alice ralentit. Ses données sont cinq fichiers, rangés dans `src/ops_assist/data/incidents/payment-latency/` :

| Fichier | Contenu |
|---|---|
| `incident.json` | La fiche de l'incident : quel service, depuis quand |
| `alerts.json` | Les alertes déclenchées |
| `logs.jsonl` | Les logs du service, une ligne par événement |
| `metrics.json` | Les métriques : compteurs et durées, minute par minute |
| `changes.json` | Les derniers changements, comme un déploiement |

## Étape 1 — Compter les tokens

Depuis la racine du projet, tapez :

```bash
uv run ops-assist tokens
```

Cette commande lit les cinq fichiers et compte, pour chacun, ses caractères et ses tokens. Elle n'appelle aucun modèle.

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

Comment lire ce tableau :

- **Characters** : le nombre de caractères du fichier. **Tokens** : le nombre de morceaux que le modèle lirait.
- La première ligne nomme le **tokenizer**, l'outil qui découpe le texte en tokens. Chaque fournisseur a le sien ; on en utilise un seul ici, pour tous les modèles. Le compte est donc une **approximation**, proche mais pas exacte.
- **Context window: unknown** : la taille de la fenêtre de contexte du modèle local n'est pas connue de l'outil. On la verra à l'étape 3.

À vous : quel fichier pèse le plus en caractères ? Et en tokens ? Les logs ont plus de caractères que les métriques, mais moins de tokens. Un token ne correspond donc pas toujours au même nombre de caractères : les chiffres et les signes, nombreux dans les métriques, se découpent en morceaux plus petits.

## Étape 2 — Modifier les données, et mesurer l'effet

On va ajouter une ligne de log, comme si le service en avait écrit une de plus. Ouvrez le fichier `src/ops_assist/data/incidents/payment-latency/logs.jsonl` dans un éditeur de texte. Chaque ligne est un événement, par exemple :

```text
{"ts": "2026-03-12T08:10:00Z", "service": "payment-api", "level": "info", "version": "v2.13", "message": "payment authorized in 180 ms"}
```

Copiez la première ligne, collez-la à la fin du fichier, et enregistrez. Puis relancez le comptage :

```bash
uv run ops-assist tokens
```

**Ce que vous devez voir** : la ligne `logs.jsonl` passe de 4550 à 4687 caractères, et de 1624 à 1676 tokens. Le total passe de 3932 à 3984 tokens.

Une seule ligne de log coûte donc environ 50 tokens. Un vrai service écrit des milliers de lignes par heure : envoyer tous les logs au modèle à chaque question remplirait vite son bureau. C'est pourquoi, plus tard dans la formation, l'agent ne lira que la bonne tranche de logs.

Remettez le fichier dans son état d'origine :

```bash
git restore src/ops_assist/data/incidents/payment-latency/logs.jsonl
```

Relancez `uv run ops-assist tokens` : le total doit être revenu à 3932.

## Étape 3 — Comparer à la taille du bureau

```bash
uv run ops-assist tokens --model gemini/gemini-2.5-flash
```

`--model` indique pour quel modèle compter. Cette commande n'appelle pas Gemini : elle consulte seulement la taille connue de sa fenêtre de contexte.

**Ce que vous devez voir** : le même tableau, avec une dernière ligne différente :

```text
Context window: 0.37% of 1048576 input tokens (approximate)
```

L'incident entier occupe moins de 1 % de la fenêtre de ce modèle, qui accepte un peu plus d'un million de tokens. Les comptes de tokens, eux, n'ont pas changé : on utilise le même tokenizer pour tous les modèles.

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist tokens` affiche un total de 3932 tokens.
- [ ] Vous avez vu le total passer à 3984 après l'ajout d'une ligne de log, puis revenir à 3932.
- [ ] Vous savez dire quel fichier pèse le plus en tokens, et pourquoi un token ne vaut pas toujours le même nombre de caractères.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |
| Le total ne change pas après la modification | Vérifiez que le fichier est enregistré, et que vous avez modifié celui de `payment-latency` |
| Le total ne revient pas à 3932 | Relancez la commande `git restore` de l'étape 2, puis vérifiez avec `git status` |

## Pour aller plus loin : un premier vrai appel (facultatif)

Jusqu'ici, aucun modèle n'a été appelé. La commande `ask` envoie une question à un vrai modèle, sans outil ni agent. Il vous faut l'une de ces deux options :

- **Un modèle local, gratuit** : installez [Ollama](https://ollama.com), puis téléchargez une fois le modèle avec `ollama pull qwen3:8b`. Comptez environ 5 Go d'espace disque, et un ordinateur récent.
- **Un modèle hébergé** : créez une clé d'API chez un fournisseur, puis indiquez au projet le fournisseur et la clé. Pour Gemini, par exemple : `export OPS_ASSIST_PROFILE=gemini` et `export GEMINI_API_KEY=votre-clé`. Les autres fournisseurs sont dans le [tableau des fournisseurs](../../README.fr.md#fournisseurs). Un fournisseur hébergé peut facturer chaque appel. Ne mettez jamais votre clé dans un fichier du projet.

Vérifiez la configuration, sans que la clé s'affiche :

```bash
uv run ops-assist profile
```

Puis posez une question :

```bash
uv run ops-assist ask "Expliquez la latence en une phrase"
```

**Ce que vous devez voir** : une phrase de réponse. Elle varie d'un appel à l'autre : posez deux fois la même question, ou reformulez-la, et comparez. Une réponse du modèle n'est pas une preuve sur l'incident : c'est une suite plausible, comme on l'a vu au chapitre 5.

## À retenir

- Tout ce qu'on envoie au modèle se compte en tokens, et chaque ligne de données a un coût.
- Le nombre de tokens dépend du contenu : les chiffres et les signes coûtent plus cher que le texte courant.
- Un incident tient largement dans la fenêtre d'un grand modèle, mais un service réel produit bien plus de logs : il faudra choisir ce qu'on envoie.
