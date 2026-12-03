# Atelier 32 — Suivre les versions du comportement avec un fingerprint

> **Cours** : chapitre 49, « Du SDLC à l'AIDLC ».
> **Durée** : 30 à 40 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 49, on a comparé deux cycles de développement :

- Le **SDLC** (*Software Development Life Cycle*, cycle de vie logiciel classique) organise la conception, le code, les tests et la livraison d'un programme.
- L'**AIDLC** (*AI Development Life Cycle*) y ajoute le suivi des **prompts**, des **skills**, des **modèles**, des **données** et des **évaluations**.

Pourquoi cette différence ? Parce que dans un agent d'IA, modifier une phrase dans un fichier de prompt, retoucher un skill ou changer l'ordre des modèles peut transformer le comportement de l'agent **sans qu'aucune ligne de code Python ait bougé**. Il faut donc versionner ensemble le code, les prompts, les skills, le schéma de sortie, les modèles, le jeu d'évaluation et le **scorer** (la fonction qui note les réponses).

Pour éviter qu'un changement silencieux passe inaperçu, `ops-assist` calcule une empreinte appelée **fingerprint** (les 16 premiers caractères d'un hachage SHA-256) :

```mermaid
flowchart TD
    I["Prompts (.md) + skills (SKILL.md) + agent.py + topologie<br/>+ profil et liste ordonnée de modèles (models, fast_models)<br/>+ schéma IncidentReport + SCORER_VERSION<br/>+ version du jeu d'évaluation"] -->|"SHA-256, sans clés d'API ni adresses de serveur"| F["Empreinte : 086fcc619aca2524"]
    F -->|"vérifiée contre"| C["la 1re entrée de BEHAVIOR_CHANGELOG.md"]
```

Trois distinctions importantes à garder en tête :

1. **Un fingerprint est un identifiant de configuration (*build*), pas une preuve de qualité** : il dit avec quels ingrédients l'agent tourne, pas si ses réponses sont bonnes.
2. **Une version de modèle ne garantit pas une réponse identique** : même avec le même fingerprint, l'échantillonnage du modèle et les services ou données externes (non couverts par ce hachage local) peuvent faire varier le résultat.
3. **Les secrets et adresses sont exclus** : une clé d'API (`GEMINI_API_KEY`, `OPENAI_API_KEY`) ou une adresse de serveur (`OPS_ASSIST_API_BASE`) ne modifie jamais le fingerprint, afin que deux postes utilisant des clés différentes partagent le même identifiant et qu'aucun secret ne figure dans le journal.

| Fichier | Rôle |
|---|---|
| `src/ops_assist/fingerprint.py` | Calcul du fingerprint et constante `SCORER_VERSION` |
| `BEHAVIOR_CHANGELOG.md` | Journal versionné des changements de comportement et de leurs évaluations |
| `tests/test_fingerprint.py` | Les 4 tests hors ligne qui vérifient la stabilité du fingerprint et le journal |

## Étape 1 — Afficher le profil par défaut et son fingerprint

Depuis la racine du projet (sans aucune variable `OPS_ASSIST_*` qui surchargerait le profil par défaut), affichez le profil actif :

```bash
uv run ops-assist profile
```

(Dans un environnement où le paquet est déjà actif dans le `PATH`, `ops-assist profile` produit exactement la même sortie.)

**Ce que vous devez voir** :

```text
profile=local models=['ollama_chat/qwen3:8b'] fast_models=['ollama_chat/qwen3:8b'] via http://localhost:11434 incident=payment-latency
Fingerprint: 086fcc619aca2524
```

La seconde ligne affiche `Fingerprint: 086fcc619aca2524`. Cette valeur résume l'état exact des prompts, des skills, d'`agent.py`, de la topologie par défaut (`single`), du profil `local`, de ses listes ordonnées `models` et `fast_models`, du schéma de rapport, de `SCORER_VERSION` et de la version du jeu de test.

Comparez maintenant ce fingerprint par défaut avec une surcharge locale du modèle sur une seule commande, toujours sans appeler de modèle :

```bash
OPS_ASSIST_MODELS=ollama_chat/llama3.1:8b uv run ops-assist profile
```

**Ce que vous devez voir** : la ligne `Fingerprint:` affiche une nouvelle valeur hexadécimale différente de `086fcc619aca2524`, car l'identifiant du modèle (et l'ordre des modèles dans la chaîne de repli ou le palier rapide) fait partie des entrées du comportement. En revanche, les autres profils ne remplacent pas l'entrée de référence du profil par défaut dans `BEHAVIOR_CHANGELOG.md`.

## Étape 2 — Lire le journal `BEHAVIOR_CHANGELOG.md`

Affichez le journal des changements de comportement à la racine du projet :

```bash
cat BEHAVIOR_CHANGELOG.md
```

**Ce que vous devez voir** : la liste chronologique inversée des changements, dont la toute première entrée est `## 2026-11-17 — fingerprint 086fcc619aca2524`.

Comment lire ce journal :

- La première entrée porte exactement le fingerprint `086fcc619aca2524` que vous avez obtenu à l'étape 1.
- Chaque entrée indique **ce qui a changé** (`Change:`), **pourquoi** (`Why:`) et **comment le changement a été évalué** (`Evaluation:`).
- Pour les entrées anciennes où aucune évaluation sur modèle réel n'avait été sauvegardée à l'époque, le journal indique honnêtement `Evaluation: historical live evaluation not recorded` au lieu d'inventer un score après coup.

## Étape 3 — Exécuter les contrôles hors ligne du fingerprint

Lancez la suite de tests dédiée au fingerprint :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 .venv/bin/pytest -q tests/test_fingerprint.py
```

(Vous pouvez aussi l'exécuter avec `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_fingerprint.py`.)

**Ce que vous devez voir** :

```text
....                                                                     [100%]
4 passed in …s
```

Ces 4 tests vérifient sans réseau ni modèle que :

1. le moindre changement dans un prompt, un skill, `agent.py`, la topologie, le profil, `models`, `fast_models`, `deterministic`, le schéma `IncidentReport`, `SCORER_VERSION` ou la version du jeu de données modifie immédiatement le fingerprint ;
2. changer une clé d'API (`OPENAI_API_KEY`) ou l'URL d'un serveur (`api_base`) ne modifie **pas** le fingerprint ;
3. chaque rapport d'enquête sauvegardé (`last.json`) et chaque résultat d'évaluation enregistre le fingerprint de la configuration qui l'a produit ;
4. la première section de `BEHAVIOR_CHANGELOG.md` correspond bien au fingerprint actuel du profil par défaut.

## Étape 4 — Modifier un prompt, observer le changement de fingerprint et le blocage du test

Voyons comment ce mécanisme empêche un changement de prompt non documenté de partir en production. Ouvrez `src/ops_assist/prompts/investigator.md` dans votre éditeur de texte. Ajoutez une ligne à la fin du fichier (par exemple `Always stay concise.`), puis enregistrez.

Relancez l'affichage du profil puis le test :

```bash
uv run ops-assist profile
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_fingerprint.py
```

**Ce que vous devez voir** :

- `uv run ops-assist profile` affiche une nouvelle valeur `Fingerprint:` différente de `086fcc619aca2524`.
- `pytest` échoue (`1 failed, 3 passed`) sur `test_latest_changelog_matches_default_fingerprint`, parce que la première entrée de `BEHAVIOR_CHANGELOG.md` mentionne toujours l'ancien fingerprint `086fcc619aca2524`.

Dans un vrai projet, pour faire passer ce changement (ou après une modification du scorer où l'on aurait aussi augmenté `SCORER_VERSION` de `"1"` à `"2"` dans `src/ops_assist/fingerprint.py`), vous ajouteriez en tête de `BEHAVIOR_CHANGELOG.md` une nouvelle section :

```markdown
## AAAA-MM-JJ — fingerprint <nouvelle_valeur>

Change: <description du changement de prompt ou de scorer>. Why: <raison>. Evaluation: <résultat de l'évaluation hors ligne ou sur modèle>.
```

Ici, remettez `src/ops_assist/prompts/investigator.md` dans son état d'origine :

```bash
git restore src/ops_assist/prompts/investigator.md
```

Relancez `uv run ops-assist profile` et `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_fingerprint.py` : le fingerprint revient à `086fcc619aca2524` et les 4 tests passent.

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist profile` affiche `Fingerprint: 086fcc619aca2524`, identique à la première entrée de `BEHAVIOR_CHANGELOG.md`.
- [ ] Vous avez vu le fingerprint changer avec `OPS_ASSIST_MODELS=...` et après une modification de `investigator.md`.
- [ ] Vous savez expliquer pourquoi une clé d'API ne doit jamais entrer dans le calcul du fingerprint, et quand incrémenter `SCORER_VERSION`.
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 .venv/bin/pytest -q tests/test_fingerprint.py` affiche `4 passed`.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `Fingerprint:` différent de `086fcc619aca2524` à l'étape 1 | Vérifiez avec `git status` qu'aucun prompt ou skill n'a été modifié, et que vous n'avez pas passé `--env-file .env` |
| `test_latest_changelog_matches_default_fingerprint` échoue | Restaurez le prompt avec `git restore src/ops_assist/prompts/investigator.md` |
| `No such file or directory: .venv/bin/pytest` | Lancez `uv sync` ou utilisez `uv run pytest -q tests/test_fingerprint.py` |

## Pour aller plus loin : comparer deux campagnes d'évaluation (facultatif)

Lorsque vous comparez deux fichiers de résultats d'évaluation sauvegardés par `ops-assist eval run`, commencez toujours par comparer leurs champs `fingerprint` et `dataset_version` :

- si `dataset_version` a changé, les deux scores ne portent pas sur les mêmes cas de test ;
- si `fingerprint` a changé, consultez `BEHAVIOR_CHANGELOG.md` pour savoir quel prompt, skill, modèle ou `SCORER_VERSION` explique l'écart.

Gardez enfin à l'esprit que les tests automatisés et les scores d'évaluation ne remplacent jamais une revue humaine des réponses produites par l'assistant.

## À retenir

- **En AIDLC, tout ce qui oriente le modèle se versionne** : code, prompts, skills, topologie, liste ordonnée des modèles, schéma de sortie, `SCORER_VERSION` et jeu d'évaluation sont condensés dans le `Fingerprint`.
- **Les secrets et adresses restent hors du fingerprint** : changer de clé d'API ne modifie pas l'identifiant du comportement et ne risque pas d'exposer un secret dans `BEHAVIOR_CHANGELOG.md`.
- **Traçabilité obligatoire à chaque changement** : toute modification qui change le fingerprint du profil par défaut fait échouer les tests tant qu'elle n'est pas documentée avec sa raison et son évaluation en tête de `BEHAVIOR_CHANGELOG.md`.
