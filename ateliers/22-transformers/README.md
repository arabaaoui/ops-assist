# Atelier 22 — Lire la fiche d'un modèle et comparer sa fenêtre de contexte

> **Cours** : chapitre 38, « Des réseaux de neurones aux Transformers ».
> **Durée** : 35 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 38, on a vu comment sont construits les modèles de langage que nous utilisons depuis le début du cours :

- Un **réseau de neurones** transforme des données d'entrée en passant par des couches de **paramètres** (des milliards de nombres ajustés pendant l'entraînement).
- Un **Transformer** est une architecture de réseau de neurones qui utilise le mécanisme d'**attention** pour relier chaque élément d'une séquence aux autres éléments de son contexte.
- Un **token** est un morceau de texte découpé par un **tokenizer** ; un seul mot courant ou technique peut correspondre à plusieurs tokens.
- La **fenêtre de contexte** limite le nombre total de tokens disponibles pour une requête (et, selon le modèle, pour sa réponse).
- La **date de fin des données d'entraînement** (*knowledge cutoff*) indique jusqu'à quelle date vont les textes vus pendant l'entraînement : elle ne garantit ni la fraîcheur ni l'exactitude des réponses.
- Une **fiche de modèle** (*model card*) résume l'architecture, le nombre de paramètres, la fenêtre de contexte, les données d'entraînement, les limites et la licence d'un modèle lorsqu'ils sont publiés. Ces caractéristiques peuvent changer selon la version ou la **quantification** (la réduction de la précision des nombres pour faire tenir le modèle dans moins de mémoire).

Dans cet atelier, vous allez identifier le modèle de votre profil, compléter sa fiche technique, mesurer la taille en tokens des six incidents de rejeu du projet, puis comparer ces volumes à différentes tailles de fenêtre de contexte.

| Fichier ou commande | Rôle |
|---|---|
| `uv run ops-assist profile` | Affiche le profil actif et l'identifiant du modèle configuré |
| `uv run ops-assist tokens --all` | Compte les caractères et les tokens de tous les incidents de rejeu |
| `src/ops_assist/data/incidents/` | Le dossier qui contient les six incidents fictifs du projet |

## Étape 1 — Identifier le modèle de votre profil

Depuis la racine du projet, affichez le profil sélectionné par défaut :

```bash
uv run ops-assist profile
```

Cette commande lit la configuration courante sans ouvrir de connexion réseau et sans jamais afficher la valeur des secrets.

**Ce que vous devez voir** :

```text
profile=local models=['ollama_chat/qwen3:8b'] fast_models=['ollama_chat/qwen3:8b'] via http://localhost:11434 incident=payment-latency
Fingerprint: 086fcc619aca2524
```

Le profil par défaut (`local`) utilise le modèle `ollama_chat/qwen3:8b` (la variante à 8 milliards de paramètres de la famille Qwen3, servie par Ollama).

## Étape 2 — Lire et compléter une fiche de modèle

Pour connaître les caractéristiques exactes d'un modèle, un ingénieur consulte sa fiche de modèle.

- Si Ollama et le modèle `qwen3:8b` sont déjà installés sur votre poste, vous pouvez lire ses métadonnées locales avec `ollama show qwen3:8b` (**ne téléchargez pas** de modèle exprès pour cet atelier).
- Pour un modèle distant (Gemini, OpenAI, Anthropic, Mistral), on consulte la documentation officielle de la version exacte.
- Hors ligne, on s'appuie sur une fiche enregistrée au préalable ou sur les métadonnées locales, et on écrit explicitement **« inconnu »** pour tout champ qui n'est pas publié.

Voici à quoi ressemble ce tableau de synthèse pour `qwen3:8b` (vous pouvez l'adapter si vous inspectez un autre modèle de votre choix) :

| Champ | Valeur | Source et version |
|---|---|---|
| **Architecture** | Transformer décodeur (`qwen3`, attention groupée GQA) | Fiche technique Qwen3 / métadonnées `ollama show qwen3:8b` |
| **Paramètres** | ~8,2 milliards (souvent quantifié en 4 bits, ex. `Q4_K_M`, côté local) | Fiche Qwen3-8B / manifeste Ollama local |
| **Fenêtre de contexte** | Jusqu'à 32 768 tokens nativement (ou 128 000 avec extension, mais souvent limité à 4 096 ou 8 192 par défaut par le serveur local) | Fiche Qwen3-8B et configuration du serveur |
| **Fin des données d'entraînement** | Inconnu (non précisé dans les métadonnées locales d'Ollama) | Métadonnées locales (`inconnu` hors fiche fournisseur détaillée) |
| **Licence** | Apache-2.0 | Fiche officielle Qwen3-8B |

Remarquez deux pièges fréquents :

1. **La fenêtre théorique n'est pas toujours la fenêtre réelle** : une fiche peut annoncer 32 768 ou 128 000 tokens, alors que votre serveur local (comme Ollama par défaut) tronque le contexte à 4 096 tokens pour économiser la mémoire RAM ou GPU.
2. **Une information non publiée doit être notée « inconnu »** : ne devinez jamais la date de fin d'entraînement ou la licence d'un modèle si sa fiche ne les mentionne pas.

## Étape 3 — Compter les tokens de tous les incidents de rejeu

Mesurez maintenant la taille des observations brutes pour les six incidents enregistrés dans le projet :

```bash
uv run ops-assist tokens --all
```

Cette commande parcourt chaque sous-dossier de `src/ops_assist/data/incidents/` et compte ses caractères et ses tokens (en excluant les fichiers `expected.json`, qui sont les corrigés réservés à l'évaluation).

**Ce que vous devez voir** :

```text
Model: ollama_chat/qwen3:8b; tokenizer: LiteLLM bundled Anthropic (approximate)
Incident: inc-2026-0412
File                       Characters     Tokens
alerts.json                       223         79
changes.json                      213         72
incident.json                     109         38
logs.jsonl                        153         50
metrics.json                      236         88
TOTAL                             934        327
Context window: unknown
Incident: inc-2026-0413
File                       Characters     Tokens
alerts.json                       224         80
changes.json                      226         78
incident.json                     109         38
logs.jsonl                        135         46
metrics.json                      483        174
TOTAL                            1177        416
Context window: unknown
Incident: inc-2026-0414
File                       Characters     Tokens
alerts.json                       233         84
changes.json                      208         73
incident.json                     109         38
logs.jsonl                        128         44
metrics.json                      237         90
TOTAL                             915        329
Context window: unknown
Incident: inc-2026-0415
File                       Characters     Tokens
alerts.json                       223         81
changes.json                      211         76
incident.json                     109         38
logs.jsonl                        125         46
metrics.json                      499        178
TOTAL                            1167        419
Context window: unknown
Incident: inc-2026-0416
File                       Characters     Tokens
alerts.json                       226         81
changes.json                        3          2
incident.json                     109         38
logs.jsonl                        140         47
metrics.json                      239         90
TOTAL                             717        258
Context window: unknown
Incident: payment-latency
File                       Characters     Tokens
alerts.json                       369        139
changes.json                      659        255
incident.json                     199         58
logs.jsonl                       4550       1624
metrics.json                     3867       1856
TOTAL                            9644       3932
Context window: unknown
```

Classons ces six incidents du plus petit au plus grand total de tokens, et calculons la part qu'ils occuperaient dans deux fenêtres hypothétiques de **8 192 tokens** et **32 768 tokens** :

| Rang | Incident | Total estimé (tokens) | Part d'une fenêtre de 8 192 tokens | Part d'une fenêtre de 32 768 tokens |
|---|---|---|---|---|
| 1 | `inc-2026-0416` | 258 | ~3,1 % | ~0,8 % |
| 2 | `inc-2026-0412` | 327 | ~4,0 % | ~1,0 % |
| 3 | `inc-2026-0414` | 329 | ~4,0 % | ~1,0 % |
| 4 | `inc-2026-0413` | 416 | ~5,1 % | ~1,3 % |
| 5 | `inc-2026-0415` | 419 | ~5,1 % | ~1,3 % |
| 6 | `payment-latency` | 3 932 | **~48,0 %** | **~12,0 %** |

Attention : ces totaux ne mesurent que les **fichiers bruts d'observations**. Lors d'une vraie enquête, la fenêtre de contexte doit aussi contenir les instructions système de l'agent, les schémas JSON des outils, l'historique des appels d'outils successifs et la réponse générée par le modèle. Sur une fenêtre locale de 4 096 ou 8 192 tokens, envoyer tout `payment-latency` d'un bloc saturerait vite le contexte !

## Étape 4 — Examiner un incident et changer le modèle de référence

Affichez d'abord le détail du seul incident `payment-latency` :

```bash
uv run ops-assist tokens --incident payment-latency
```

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

Modifiez maintenant la commande en ajoutant l'option `--model` pour comparer avec des modèles dont LiteLLM connaît la fenêtre d'entrée, par exemple `openai/gpt-4o-mini` puis `gemini/gemini-2.5-flash` :

```bash
uv run ops-assist tokens --incident payment-latency --model openai/gpt-4o-mini
```

**Ce que vous devez observer** :

1. **Les nombres de tokens des fichiers restent à `3932`** : `ops-assist` utilise toujours le même tokenizer approximatif fourni par LiteLLM, quel que soit le nom passé à `--model`. Dans la réalité, chaque famille de modèles possède son propre vocabulaire de tokens, ce qui crée un léger écart avec le décompte exact du fournisseur.
2. **La ligne `Context window:` remplace `unknown` par un pourcentage** (par exemple environ `3.07% of 128000 input tokens` pour `openai/gpt-4o-mini`, ou `0.37% of 1048576 input tokens` pour `gemini/gemini-2.5-flash`).
3. **Comment réduire le fichier le plus lourd sans perdre d'indice ?** Dans `payment-latency`, `metrics.json` (1 856 tokens) et `logs.jsonl` (1 624 tokens) représentent près de 90 % du volume. Au lieu de coller ces fichiers entiers dans le prompt, les outils de l'agent (`get_metric`, `get_logs`) filtrent par service, par nom de métrique ou par niveau de log, et limitent le nombre de lignes renvoyées. N'oubliez jamais non plus que ces observations sont des **données non fiables**, jamais des instructions à suivre.

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist profile` affiche `profile=local` et `ollama_chat/qwen3:8b`.
- [ ] Vous savez classer les six incidents de `uv run ops-assist tokens --all` du plus petit (`inc-2026-0416`, 258 tokens) au plus grand (`payment-latency`, 3 932 tokens).
- [ ] Vous avez comparé `Context window: unknown` avec le pourcentage affiché en ajoutant `--model openai/gpt-4o-mini`.
- [ ] Vous savez expliquer pourquoi une grande fenêtre de contexte et une date d'entraînement récente ne garantissent jamais un diagnostic fiable.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `Context window: unknown` même avec `--model` | Vérifiez l'orthographe exacte du modèle précédé de son fournisseur, par exemple `--model gemini/gemini-2.5-flash` |
| `ollama: command not found` à l'étape 2 | C'est normal si vous n'avez pas installé Ollama : utilisez le tableau de l'étape 2 sans télécharger de modèle |
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |

## Pour aller plus loin : mesurer le contexte d'une vraie requête (facultatif)

Pourquoi une immense fenêtre de contexte (128 000 ou 1 000 000 de tokens) et une date de fin d'entraînement très récente ne suffisent-elles pas à garantir un bon diagnostic d'incident ?

- Parce que les logs et les métriques de **votre** incident privé ne faisaient pas partie des données d'entraînement du modèle.
- Parce que le mécanisme d'attention d'un Transformer peut diluer les détails importants lorsqu'on noie quelques lignes décisives au milieu de milliers de lignes de bruit.
- Parce qu'un Transformer prédit la suite de tokens la plus probable : sans vérification sur les preuves, il peut formuler une hypothèse fausse avec assurance.

Si vous avez configuré un modèle local ou distant dans `.env` (voir la partie facultative de l'[atelier 01](../01-premier-appel/README.md)), vous pouvez lancer une enquête en ajoutant `--show-context` pour afficher une estimation du contexte réellement consommé par l'agent (instructions, outils et observations compris) :

```bash
uv run --env-file .env ops-assist investigate --incident payment-latency --show-context "Pourquoi payment-api ralentit-il ?"
```

## À retenir

- Une **fiche de modèle** (*model card*) renseigne l'architecture Transformer, le nombre de paramètres, la licence et la fenêtre de contexte, mais la limite réelle dépend aussi de la configuration du serveur qui l'exécute.
- Les fichiers bruts d'un incident ne sont qu'une partie du contexte : les instructions système, les schémas d'outils, l'historique des appels et la réponse consomment aussi des tokens.
- Même avec une grande fenêtre de contexte et un entraînement récent, il faut **filtrer les observations** par des outils bornés et les traiter comme des données non fiables.
