# Atelier 40 — Examiner si un système est prêt pour la production

> **Cours** : chapitre 62, « Anatomie d'un système prêt pour la production ».
> **Durée** : 40 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 62, on a vu qu'un agent qui fonctionne sur votre poste de développement n'est pas encore un système prêt pour la production. Avant de confier de vrais incidents à un agent, une équipe d'ingénierie mène une **revue de mise en production** (*production readiness review*) structurée autour de **quatre questions opérationnelles** :

1. **Que peut-il faire, et sur quoi ?** On dresse la carte de l'architecture, des outils accessibles (lecture ou écriture) et des **frontières de confiance** (ce qui sépare les instructions fiables des données externes non fiables).
2. **Comment sait-on qu'il fonctionne ?** On rassemble les preuves de test et d'évaluation, tout en documentant leurs limites : un test ne prouve que les cas exécutés, jamais tous les comportements possibles en conditions réelles.
3. **Comment voit-on ce qu'il a fait ?** On vérifie le **journal d'audit** et les **traces**, ainsi que les limites de leur collecte, de leur expurgation heuristique et de leur conservation.
4. **Comment l'arrête-t-on ou revient-on en arrière ?** On prépare un **arrêt d'urgence** (*kill switch*) et une procédure de **retour arrière** (*rollback*) testée, en distinguant bien deux opérations qui n'ont rien à voir : revenir à une version antérieure de l'**agent lui-même**, et annuler un déploiement sur un **service enquêté**.

```text
                       ┌───────────────────────────────────────────┐
                       │   Revue de mise en production (4 volets)  │
                       └─────────────────────┬─────────────────────┘
         ┌───────────────────────┬───────────┴───────────┬───────────────────────┐
         ▼                       ▼                       ▼                       ▼
1. Périmètre & droits   2. Preuves & limites    3. Audit & traces       4. Arrêt & retour arrière
   (TOOL_ACCESS,           (tests scriptés,        (audit.jsonl,           (couper les accès,
    lecture seule,          seuil 80 % sur          expurgation _redact,    redéployer l'agent
    confirmation)           6 cas fictifs)          spans sans contenu)     ≠ rollback simulé)
```

Dans cet atelier, vous allez inspecter la revue de production de `ops-assist`, vérifier directement dans le code les preuves qu'elle cite, tester le contrôle automatique du document, puis rédiger la grille de revue de votre propre agent.

| Fichier | Rôle |
|---|---|
| `docs/production-review.md` | La revue de mise en production de `ops-assist` et la liste de ses lacunes |
| `src/ops_assist/security.py` | La politique d'accès aux outils, les budgets, la confirmation et le journal d'audit |
| `src/ops_assist/evals/threshold.yaml` | Le seuil de réussite pédagogique (80 %) et sa justification |
| `tests/test_production_review.py` | Le test qui vérifie que chaque lien de la revue pointe vers un fichier réel |

## Étape 1 — Lire la revue de mise en production du projet

Depuis la racine du projet, affichez le document de revue :

```bash
cat docs/production-review.md
```

Cette commande affiche l'état des lieux de `ops-assist` face aux quatre questions opérationnelles.

**Ce que vous devez voir** :

```text
# Production readiness review

This review maps repository evidence to four operational questions. It describes an experimental incident assistant using fictional data; passing the checks is not proof of production readiness. A deployment owner must verify the actual configuration and infrastructure.
…
## What can it do and to what?
…
## How do we know it works?
…
## How do we see what it did?
…
## How do we stop or roll it back?
…
## Missing before real production

- A named owner, on-call process, access controls, threat model and independent security review for the deployment.
- Representative data, acceptance targets, real-model evaluation and regression monitoring under an approved budget.
- Centralized emergency stop, tested incident response, deployment rollback and state recovery procedures.
- Enforced cost limits, operational alerts, protected audit and trace retention, privacy review and credential lifecycle.
- Validation of live source permissions, freshness, reliability and all external integrations in the target environment.

## Recommendations and roadmap
…
```

Remarquez l'honnêteté de ce document :

- Chaque affirmation renvoie par un lien vers le fichier exact du dépôt qui sert de preuve (`src/ops_assist/security.py`, `tests/test_security.py`, `src/ops_assist/evals/threshold.yaml`, etc.).
- La revue **ne déclare pas** le système prêt pour un environnement réel : la section *Missing before real production* liste clairement tout ce qui manque encore (un responsable nommé, une astreinte, un jeu de données représentatif, un arrêt d'urgence centralisé, des plafonds de coûts appliqués de bout en bout).

## Étape 2 — Vérifier les droits des outils et les frontières de confiance

Vérifions dans le code les preuves citées par la première question (*What can it do and to what?*). Cherchez avec `grep` comment `src/ops_assist/security.py` classe les outils et encadre les écritures :

```bash
grep -n -E 'TOOL_ACCESS|ALLOW_WRITES|confirmation' src/ops_assist/security.py
```

Cette commande affiche, avec leur numéro de ligne (`-n`), toutes les lignes de `src/ops_assist/security.py` qui contiennent `TOOL_ACCESS`, `ALLOW_WRITES` ou `confirmation`.

**Ce que vous devez observer** :

- **Autour de la ligne 20 (`TOOL_ACCESS = {`)** : tous les outils connus sont explicitement classés en `"read"` (lecture) ou `"write"` (écriture, uniquement pour `rollback_deployment`). À la ligne 437 (`TOOL_ACCESS.get(tool.name, "write")`), tout outil dont le nom ne figure pas dans cette liste est traité par défaut comme une écriture et bloqué !
- **À la ligne 390 (`OPS_ASSIST_ALLOW_WRITES`)** : la lecture seule est le comportement par défaut. Sans `OPS_ASSIST_ALLOW_WRITES=1`, toute écriture est refusée avec `"reason": "read_only"`.
- **Aux lignes 444 et 504 (`tool_confirmation` et `require_confirmation=True`)** : même lorsque les écritures sont activées, l'outil `rollback_deployment` exige une confirmation humaine explicite. En mode rejeu (`replay`), il ne modifie qu'un fichier d'état simulé (`incident-state.json`) ; en mode `live` (ligne 502), il est toujours refusé (`"live rollback is forbidden even when confirmed"`).

Repérez ici la **frontière de confiance** fondamentale du système : les données lues par les outils (alertes, logs, métriques, changements, extraits documentaires) sont des **données non fiables**. Deux barrières les séparent des instructions :

1. Le prompt de l'enquêteur (`src/ops_assist/prompts/investigator.md`) instruit le modèle de traiter les sorties d'outils comme des données à analyser et non comme des ordres.
2. Comme un prompt ne suffit jamais à garantir la sécurité, `SecurityBoundary` (`src/ops_assist/security.py`) applique les plafonds d'appels, l'interdiction d'écriture par défaut et la confirmation humaine dans du code Python déterministe, hors de portée du modèle.

## Étape 3 — Consulter le seuil d'évaluation et le journal d'audit

Vérifions maintenant les preuves des questions 2 (*How do we know it works?*) et 3 (*How do we see what it did?*). Affichez d'abord le fichier du seuil d'évaluation :

```bash
cat src/ops_assist/evals/threshold.yaml
```

**Ce que vous devez voir** :

```text
dataset_version: 1.1.0
value: 0.8
justification: >-
  An initial workshop release target of 80% allows one failure among six cases;
  this small fictional dataset does not establish production readiness. Reassess
  against observed repeated runs and risk before using it for a real release.
```

Lisez bien la justification : un score de 80 % (5 cas réussis sur 6 incidents fictifs) est un seuil d'apprentissage utile pour détecter une régression grossière en intégration continue, mais **qu'est-ce que ce test ne démontre pas ?**

- Il ne démontre pas que l'agent réussira sur de vrais incidents de production plus bruyants ou inédits.
- Les tests avec modèle scripté (`tests/test_agent_loop.py`) vérifient le câblage du code, mais ne démontrent pas le comportement d'un vrai LLM face à une mise à jour du fournisseur ou à une attaque par injection nouvelle.

Cherchez maintenant dans `src/ops_assist/security.py` comment fonctionnent le journal d'audit et l'expurgation des secrets :

```bash
grep -n -E 'audit|redact' src/ops_assist/security.py
```

**Ce que vous devez observer** :

- **Aux lignes 48 à 56 (`def _redact`)** : avant d'écrire dans le journal d'audit, les arguments des outils passent par `_redact`, qui masque les clés sensibles (`token`, `password`, `secret`, `api_key`, `authorization`) et les motifs de secrets. Rappelez-vous toutefois que cette expurgation est **heuristique** : un secret au format inhabituel peut lui échapper.
- **Aux lignes 403 à 423 (`def audit` et `self._open_audit()`)** : chaque appel d'outil est enregistré dans `audit.jsonl` avec sa durée et son issue (`ok`, `denied`, `failed`, ou `pending` synchronisé sur disque avec `os.fsync` juste avant une écriture confirmée). Si le fichier d'audit ne peut pas être ouvert à la ligne 422, l'exécution de l'outil est bloquée avant même de commencer !

## Étape 4 — Tester automatiquement la revue et déclencher son garde-fou

Pour éviter qu'une revue de production ne devienne obsolète lorsque des fichiers sont renommés ou déplacés, un test vérifie tous les liens relatifs de `docs/production-review.md` :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 .venv/bin/pytest -q tests/test_production_review.py
```

**Ce que vous devez voir** :

```text
.                                                                        [100%]
1 passed in …s
```

Ce test vérifie que chaque lien relatif du document pointe vers un fichier existant du dépôt et que le bloc de schéma a un type reconnu. *(Bien sûr, ce contrôle automatique de forme ne remplace ni la vérification visuelle du rendu ni une relecture critique du fond par un ingénieur.)*

Vérifions que ce test attrape bien une preuve cassée :

1. Ouvrez `docs/production-review.md` dans votre éditeur de texte.
2. À la ligne 18, remplacez `(../src/ops_assist/agent.py#L1)` par `(../src/ops_assist/fichier-introuvable.py#L1)`, et enregistrez.
3. Relancez le test :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 .venv/bin/pytest -q tests/test_production_review.py
```

**Ce que vous devez observer** : le test échoue immédiatement (`1 failed`) avec une `AssertionError` qui affiche le lien cassé `../src/ops_assist/fichier-introuvable.py#L1`.

Remettez le document dans son état d'origine :

```bash
git restore docs/production-review.md
```

Relancez `OPS_ASSIST_TEST_ASYNC_TICK=1 .venv/bin/pytest -q tests/test_production_review.py` pour vérifier que `1 passed` s'affiche à nouveau.

## Étape 5 — Appliquer les quatre questions à votre propre agent

Pour synthétiser ce que vous avez appris dans ce module, appliquez cette grille de revue à votre propre projet d'agent (ou, si vous n'en avez pas encore, à un agent créé avec le squelette du projet) dans un fichier de notes personnel hors du dépôt (par exemple `/tmp/ma-revue-production.md`).

Voici la structure complète à remplir :

1. **Répondre aux quatre questions avec une preuve, sa limite et un responsable fictif** :

   | Question opérationnelle | Preuve dans le dépôt | Limite de cette preuve | Responsable fictif |
   |---|---|---|---|
   | **1. Que peut-il faire, et sur quoi ?** | `src/ops_assist/security.py` (`TOOL_ACCESS`, lecture seule par défaut) | Ne configure pas les droits IAM réseau ou cloud du serveur hôte | `@alice-sec` |
   | **2. Comment sait-on qu'il fonctionne ?** | `src/ops_assist/evals/threshold.yaml` et `tests/test_evaluation.py` | 6 cas fictifs seulement ; ne mesure pas la dérive sur de vrais incidents | `@claire-ml` |
   | **3. Comment voit-on ce qu'il a fait ?** | `audit.jsonl` (`security.py`) et spans OTel (`tracing.py`) | Expurgation heuristique ; pas d'archivage centralisé immuable | `@bob-sre` |
   | **4. Comment l'arrête-t-on ou revient-on en arrière ?** | Désactivation de `OPS_ASSIST_ALLOW_WRITES` et arrêt du processus | Pas de bouton d'arrêt d'urgence centralisé ni de script de rollback de déploiement | `@david-ops` |

2. **Rédiger la procédure d'arrêt d'urgence et de restauration (en distinguant l'agent et le service enquêté)** :
   - **Arrêter l'agent en urgence** : 1) révoquer ou suspendre sa clé virtuelle sur la passerelle LiteLLM (atelier 14) pour couper immédiatement tout appel aux modèles ; 2) forcer `OPS_ASSIST_ALLOW_WRITES=0` ; 3) arrêter le conteneur ou le service `ops-assist`.
   - **Revenir à une version connue de l'agent** : redéployer l'image Docker de la version précédente validée par la CI (identifiée par son empreinte SHA-256) et restaurer une sauvegarde compatible du dossier d'état (`OPS_ASSIST_STATE_DIR`). Ne confondez jamais cette opération avec l'outil `rollback_deployment`, qui simule le retour arrière d'un service métier analysé par l'agent !

3. **Classer les lacunes par criticité et délai (feuille de route)** :

   | Priorité et délai | Lacune à combler | Action corrective | Responsable fictif |
   |---|---|---|---|
   | **Critique — Avant déploiement** | Absence d'arrêt d'urgence centralisé et de plafond financier dur | Brancher l'agent exclusivement via la passerelle avec une clé virtuelle plafonnée et révocable en 1 commande | `@david-ops` |
   | **Haute — Avant déploiement** | Jeu d'évaluation limité à 6 incidents fictifs | Construire un jeu de 30 incidents réels anonymisés avec revue humaine et seuil par catégorie | `@claire-ml` |
   | **Moyenne — Après lancement** | Conservation locale du journal `audit.jsonl` et expurgation heuristique | Exporter le journal d'audit vers un stockage protégé en écriture seule avec alerte en cas d'indisponibilité | `@alice-sec` |

## Vérifier que vous avez réussi

- [ ] Vous avez lu `docs/production-review.md` et repéré les quatre questions opérationnelles ainsi que la section *Missing before real production*.
- [ ] Vous avez vérifié avec `grep -n -E` la politique `TOOL_ACCESS`, la confirmation d'écriture et l'expurgation `_redact` dans `src/ops_assist/security.py`.
- [ ] Vous avez vu `tests/test_production_review.py` détecter un lien cassé dans `docs/production-review.md`, puis vous avez restauré le fichier (`git status` est propre).
- [ ] Vous savez distinguer le retour arrière de l'agent lui-même du retour arrière d'un service enquêté, et classer des lacunes par criticité et délai.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `rg: command not found` | Utilisez `grep -n -E` comme indiqué à l'étape 2 et à l'étape 3 (l'outil `rg` n'est pas installé par défaut) |
| `AssertionError` dans `test_production_review.py` | Restaurez la revue avec `git restore docs/production-review.md` |
| `.venv/bin/pytest: No such file or directory` | Lancez `uv sync` depuis la racine du projet, ou utilisez `uv run pytest -q tests/test_production_review.py` |

## Pour aller plus loin

Une revue de mise en production n'est pas un document que l'on remplit une seule fois pour l'oublier :

- Comparez votre grille de revue au catalogue des modes de défaillance du projet pour vérifier qu'aucun risque majeur n'a été oublié sans propriétaire nommé.
- Réévaluez et mettez à jour cette revue **après chaque modification importante** de l'agent : changement de modèle, ajout d'un nouvel outil, ouverture d'un accès en écriture ou modification de la source de données.

## À retenir (et bilan du module 6)

- Quatre questions structurent toute revue de mise en production : **Que peut-il faire et sur quoi ? Comment sait-on qu'il fonctionne ? Comment voit-on ce qu'il a fait ? Comment l'arrête-t-on ou revient-on en arrière ?**
- Une preuve (test, seuil d'évaluation, expurgation `_redact`, trace) n'a de valeur que si l'on documente aussi **sa limite** (cas non couverts, expurgation heuristique, environnement simulé).
- **Bilan du module 6** : vous avez relié les évaluations, les traces, la sécurité, la livraison continue et la gouvernance à des preuves vérifiables dans le code — mais le passage en production réelle exige toujours un responsable humain nommé, des plafonds de coûts actifs et des procédures d'arrêt et de restauration testées.
