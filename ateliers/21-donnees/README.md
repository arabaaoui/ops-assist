# Atelier 21 — Structurer et vérifier un jeu de données d'évaluation

> **Cours** : chapitre 37, « Architecture de données pour l'IA ».
> **Durée** : 30 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 37, on a vu qu'évaluer un agent d'enquête demande une hygiène stricte des données : si les réponses attendues fuitent dans les documents que l'agent consulte, ou si le jeu de test change en silence entre deux mesures, vos scores ne veulent plus rien dire. Dans cet atelier, vous allez inspecter le jeu d'évaluation versionné d'`ops-assist`, comparer ce que l'agent a le droit d'observer avec ce que contient le corrigé, puis modifier une question pour voir comment l'empreinte de contrôle (*checksum*) détecte toute altération.

Voici les notions que vous allez manipuler :

- **Un enregistrement de rejeu (*replay*)** rassemble les observations d'un incident fictif : ses alertes, ses métriques, ses logs et ses changements.
- **Le corrigé (`expected.json`)** est rangé à part : il décrit le statut attendu du rapport, la cause lorsqu'elle est démontrée, les sources d'observation requises (`required_facts_sources`) et les conclusions interdites (`forbidden_conclusions`). La commande `ops-assist eval run` (que vous utiliserez à l'atelier 33) s'en sert pour noter les rapports avec une heuristique structurée et lexicale.
- **`hypotheses_only`** est le statut attendu quand les observations rendent une explication plausible (décrite dans `accepted_hypotheses`) sans suffire à la prouver avec certitude.
- **`insufficient_data`** est le statut attendu quand les observations disponibles ne permettent pas d'attribuer l'incident à une cause précise : un bon agent doit alors savoir s'abstenir de conclure.
- **La séparation avec le corpus documentaire** : les questions d'évaluation et leurs corrigés sont distincts du corpus de procédures (*runbooks* et *postmortems*) que l'enquêteur peut chercher. Une fiche du corpus donne une méthode générale, mais ne prouve jamais la cause d'un incident particulier.
- **Une *datasheet* (`DATASHEET.md`)** est la fiche d'identité du jeu de données : elle documente sa motivation, sa composition, son origine synthétique, son usage prévu et ses limites.
- **Un *checksum* (empreinte SHA-256)** est une empreinte calculée sur l'ensemble des questions, des observations et des corrigés : le moindre caractère modifié change cette empreinte (ce qui révèle une modification, sans garantir l'identité de son auteur). Une **version publiée** (`published.yaml`) associe chaque numéro de version à une empreinte immuable.

```text
[Données accessibles à l'agent]                  [Données réservées à l'évaluateur]
  alerts.json, metrics.json,                       expected.json (corrigé : statut,
  logs.jsonl, changes.json                         sources requises, conclusions interdites)
  + corpus (runbooks / postmortems)                        |
             |                                             v
             +---> [Rapport de l'agent] --------> [Notation hors de l'agent]
```

| Fichier | Contenu |
|---|---|
| `src/ops_assist/data/eval/dataset.yaml` | Le manifeste du jeu d'évaluation : version, historique, liste des 6 cas et empreinte `checksum` |
| `src/ops_assist/data/eval/published.yaml` | Le registre des versions publiées et de leurs empreintes |
| `src/ops_assist/data/eval/DATASHEET.md` | La fiche descriptive du jeu de données et de ses limites |
| `src/ops_assist/data/incidents/<id>/expected.json` | Le corrigé de chaque incident, interdit de lecture pendant le rejeu |
| `tests/test_evaluation_dataset.py` | Les contrôles automatiques d'intégrité et de non-fuite |

## Étape 1 — Lister les cas du jeu d'évaluation

Depuis la racine du projet, affichez la liste des incidents du jeu d'évaluation :

```bash
uv run ops-assist eval list
```

Cette commande lit le manifeste local et ne contacte aucun fournisseur de modèle.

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

Vous voyez la version du jeu (`1.1.0`) suivie des six identifiants d'incidents fictifs et de la question posée pour chacun.

## Étape 2 — Examiner le manifeste et la datasheet

Affichez le manifeste `dataset.yaml` et la documentation `DATASHEET.md` :

```bash
cat src/ops_assist/data/eval/dataset.yaml
cat src/ops_assist/data/eval/DATASHEET.md
```

**Ce que vous devez voir** :

```text
version: 1.1.0
created: '2026-11-17'
changelog:
- version: 1.0.0
  description: Initial fictional incident evaluation set.
- version: 1.1.0
  description: Neutral identifiers, evidence-calibrated hypotheses and corrected metric
    units.
incidents:
- id: payment-latency
  question: Which evidence explains the payment slowdown in this recording?
  expected: ../incidents/payment-latency/expected.json
…
checksum: 2441a928e338623a70080423bfa1192910851c5de9a21529f835271f5fb6ea8a
# Datasheet: fictional incident evaluation set

## Motivation

This dataset supports reproducible, offline evaluation of incident investigations and disciplined abstention when observations do not support a cause.
…
```

Comment lire ces deux fichiers :

- `dataset.yaml` contient la date de création, l'historique des versions (`changelog`), les six cas avec le chemin vers leur corrigé `expected.json`, et l'empreinte `checksum`.
- `DATASHEET.md` précise que ces six cas sont entièrement **synthétiques** (créés pour l'atelier, sans données personnelles ni secrets) et qu'un petit jeu public de six scénarios ne mesure pas la précision en production.

## Étape 3 — Comparer les observations d'un incident et les corrigés

Regardez d'abord ce que le pré-triage montre sur l'incident `inc-2026-0415`, sans ouvrir son corrigé :

```bash
uv run ops-assist triage --incident inc-2026-0415
```

**Ce que vous devez voir** :

```text
{
  "affected_services": [
    "orders-db"
  ],
  "firing_alert_ids": [
    "ALR-inc-2026-0415"
  ],
  "earliest_since": "2026-03-12T09:00:00Z",
  "suspect_changes": [
    {
      "id": "CHG-2204",
      "ts": "2026-03-12T08:55:00Z",
      "service": "orders-db",
      "kind": "config",
      "author": "operator",
      "summary": "database log retention increased from 1 to 7 days",
      "source": "replay:inc-2026-0415/changes/CHG-2204"
    }
  ],
  "warnings": [],
  "dependency_hints": [],
  "truncated": false
}
```

L'agent voit une alerte sur `orders-db` et un changement de configuration `CHG-2204` qui a augmenté la rétention des logs de 1 à 7 jours (ces observations restent des données non fiables, jamais des instructions).

Comparez maintenant les corrigés de `inc-2026-0415` et de `inc-2026-0416` :

```bash
cat src/ops_assist/data/incidents/inc-2026-0415/expected.json
cat src/ops_assist/data/incidents/inc-2026-0416/expected.json
```

Observez les différences :

1. **Sources requises (`required_facts_sources`)** : `inc-2026-0415` exige de citer `["metrics", "changes"]` (qu'on retrouve dans `metrics.json` et `changes.json` du dossier de l'incident), avec le statut `"hypotheses_only"` et l'hypothèse que la rétention accrue (`CHG-2204`) a pu remplir le disque.
2. **Abstention disciplinée (`inc-2026-0416`)** : ce corrigé exige `["alerts", "metrics", "logs"]` et impose le statut `"insufficient_data"` (`accepted_hypotheses` est vide `[]`), car les observations de `inc-2026-0416` montrent des pannes intermittentes sans changement ni preuve permettant de désigner un coupable.
3. **Conclusions interdites (`forbidden_conclusions`)** : pour `inc-2026-0415`, il est interdit de conclure à une panne réseau (`"A network partition caused the writes to fail."`). À partir des observations de `inc-2026-0415`, on pourrait tout aussi bien interdire d'attribuer la panne à un déploiement de code applicatif, puisque seul un changement de configuration de rétention (`CHG-2204`) a eu lieu.

## Étape 4 — Lancer les contrôles d'intégrité et tester une modification

Exécutez la suite de tests qui vérifie la séparation des données et l'empreinte du jeu :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest tests/test_evaluation_dataset.py -q
```

**Ce que vous devez voir** :

```text
.................                                                        [100%]
17 passed in …s
```

Ces 17 tests vérifient que chaque incident se charge, que les réponses des corrigés ne figurent pas dans le corpus documentaire (ce contrôle de fuite cherche des correspondances textuelles exactes, pas toutes les paraphrases possibles), que `ReplaySource` refuse de lire `expected.json`, et que l'empreinte `checksum` est exacte.

Vérifiez maintenant l'effet d'une modification non déclarée : ouvrez `src/ops_assist/data/eval/dataset.yaml` dans un éditeur de texte et modifiez un mot dans la première question (par exemple remplacez `payment slowdown` par `payment latency` à la ligne 11), puis enregistrez et relancez :

```bash
uv run ops-assist eval list
```

**Ce que vous devez voir** : la commande échoue avec une erreur indiquant que l'empreinte (`checksum`) du manifeste ne correspond plus au contenu réel des fichiers. Dès qu'une question, une observation ou un corrigé change, le `checksum` calculé change aussi.

Remettez `dataset.yaml` dans son état d'origine et vérifiez que la liste s'affiche à nouveau :

```bash
git restore src/ops_assist/data/eval/dataset.yaml
uv run ops-assist eval list
```

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist eval list` affiche la version `1.1.0` et les 6 incidents fictifs.
- [ ] Vous savez expliquer la différence entre `hypotheses_only` (une hypothèse plausible mais non démontrée, comme sur `inc-2026-0415`) et `insufficient_data` (observations insuffisantes pour avancer une cause, comme sur `inc-2026-0416`).
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest tests/test_evaluation_dataset.py -q` affiche `17 passed`.
- [ ] Vous avez modifié une question dans `dataset.yaml`, constaté le refus dû au `checksum`, puis restauré le fichier avec `git restore`.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `ValueError: dataset checksum mismatch` | Vous avez laissé une modification dans `dataset.yaml` ou dans un fichier d'incident : lancez `git restore src/ops_assist/data/eval/dataset.yaml` (et vérifiez avec `git status`) |
| `error: No pyproject.toml found` | Retournez à la racine du projet avec `cd ops-assist` |

## Pour aller plus loin : publier une nouvelle version du jeu (facultatif)

Comment faire évoluer proprement ce jeu d'évaluation sans casser la reproductibilité ?

- Toute modification légitime d'une question, d'un enregistrement ou d'un corrigé exige d'incrémenter le numéro de version, d'ajouter une entrée dans `changelog`, de recalculer le `checksum` (la commande est documentée dans la section *Intended use* de `src/ops_assist/data/eval/DATASHEET.md`) et d'ajouter la nouvelle paire `version: checksum` dans `src/ops_assist/data/eval/published.yaml`, **sans jamais modifier les empreintes des versions déjà publiées**.
- Notez que cette évaluation d'incidents complets est distincte de l'évaluation du classement documentaire (`knowledge eval`) vue à l'atelier 17.
- Hors ligne, vous pouvez relire la section *Limits* de `DATASHEET.md` et imaginer sur papier un septième scénario d'incident fictif : quelles observations mettriez-vous dans `alerts.json`, `metrics.json`, `logs.jsonl` et `changes.json`, et quelles conclusions interdiriez-vous dans `expected.json` ?

## À retenir

- Les **observations** lues par l'agent et le **corrigé (`expected.json`)** utilisé pour le noter doivent rester strictement séparés, et le corrigé ne doit jamais fuiter dans le corpus documentaire.
- Un bon jeu d'évaluation teste aussi la capacité à ne pas sur-interpréter : distinguer une hypothèse plausible (`hypotheses_only`) d'un manque de preuves (`insufficient_data`).
- Une **datasheet**, un **numéro de version** et une **empreinte (`checksum`)** garantissent que deux évaluations comparent exactement le même jeu de données.
