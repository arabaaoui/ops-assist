# Atelier 39 — Gouverner un agent à l'échelle de l'entreprise avec un catalogue

> **Cours** : chapitre 61, « Passer à l'échelle de l'entreprise ».
> **Durée** : 30 à 40 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 61, on a vu que lorsqu'une entreprise déploie plusieurs agents d'IA, le principal risque n'est plus seulement technique : c'est de ne plus savoir qui est responsable d'un agent, quels outils d'écriture il peut appeler, quels modèles il utilise et combien il coûte. Dans cet atelier, vous allez inspecter la fiche d'`ops-assist` dans un **registre d'agents** (`catalog-info.yaml`), vérifier qu'elle correspond exactement au code de sécurité et de construction de l'agent, puis modifier le catalogue pour voir comment un test automatisé empêche la documentation de dériver par rapport au code réel.

Voici les notions que vous allez manipuler :

- **Un registre d'agents (au format `Component` de Backstage)** recense chaque agent dans un fichier standardisé (`catalog-info.yaml`) : son identité, son cycle de vie (`experimental`, `production`…), son **propriétaire (`owner`)** chargé des décisions, des incidents et des revues, ainsi qu'une section `spec.agent` détaillant sa finalité, ses outils, ses droits, ses profils de modèles et son budget.
- **Droits déclarés vs politique d'exécution** : ce qui est écrit dans `catalog-info.yaml` décrit le périmètre prévu pour les humains et les auditeurs, mais c'est la **politique de sécurité dans le code (`SecurityBoundary`)** qui autorise ou refuse chaque appel à l'exécution. De même, un **budget mensuel déclaré** (`100 USD`, `informational; not enforced`) aide au suivi financier, mais ne bloque aucun appel par lui-même.
- **Classification par défaut en écriture (`write`)** : dans `src/ops_assist/security.py`, tout outil inconnu de la table explicite `TOOL_ACCESS` est classé **en écriture par défaut** et soumis aux contrôles les plus stricts.
- **Alias de modèles et historique de comportement (`BEHAVIOR_CHANGELOG.md`)** : un identifiant de modèle inscrit au catalogue (comme `mistral/mistral-small-latest`) peut être un alias modifiable chez son fournisseur, et le registre documente les profils fournis sans figer les surcharges locales (`OPS_ASSIST_MODELS`). De plus, une évaluation passée ne mesure que des cas définis à un instant donné : elle ne prouve pas la sûreté générale et ne fige pas le comportement futur.

```text
[catalog-info.yaml : déclaration de gouvernance]
        ^
        |  (vérifié automatiquement par tests/test_catalog.py)
        v
[Code réel : agent.py + security.py + profiles.yaml + threshold.yaml + BEHAVIOR_CHANGELOG.md]
```

| Fichier | Contenu |
|---|---|
| `catalog-info.yaml` | La fiche Backstage de l'agent : propriétaire, outils (`read`/`write`), droits, profils et budget |
| `src/ops_assist/security.py` | La table `TOOL_ACCESS` et la barrière d'exécution `SecurityBoundary` |
| `src/ops_assist/agent.py` | L'assemblage réel des outils, des *skills* et des sous-agents |
| `tests/test_catalog.py` | Le test hors ligne qui vérifie que `catalog-info.yaml` correspond exactement au code |
| `BEHAVIOR_CHANGELOG.md` | L'historique versionné des changements de comportement et d'empreinte (`Fingerprint`) |

## Étape 1 — Inspecter la fiche de registre de l'agent

Depuis la racine du projet, affichez le fichier `catalog-info.yaml` :

```bash
cat catalog-info.yaml
```

**Ce que vous devez voir** :

```text
apiVersion: backstage.io/v1alpha1
kind: Component
metadata:
  name: ops-assist
  description: Fictional incident investigation agent
spec:
  type: service
  lifecycle: experimental
  owner: group:default/owner-to-be-assigned
  agent:
    purpose: Investigate fictional incidents and produce evidence-based reports.
    tools:
    - name: get_alerts
      access: read
    - name: get_metric
      access: read
    - name: get_logs
      access: read
    - name: get_changes
      access: read
    - name: recall_past_incidents
      access: read
    - name: search_knowledge
      access: read
    - name: get_dependencies
      access: read
    - name: list_skills
      access: read
    - name: load_skill
      access: read
    - name: load_skill_resource
      access: read
    - name: run_skill_script
      access: write
    - name: metrics_expert
      access: read
    - name: logs_expert
      access: read
    - name: rollback_deployment
      access: write
    rights:
    - Read fictional observations, knowledge and skills.
    - Delegate observations to experts.
    - Rollback requires explicit enablement and human confirmation; live sources refuse.
    - Unknown tools are treated as writes; skill scripts have no bundled scripts.
…
    monthly_budget:
      amount: 100
      currency: USD
      enforcement: informational; not enforced
    evaluations: src/ops_assist/evals/threshold.yaml
    behavior_changelog: BEHAVIOR_CHANGELOG.md
```

Comment lire cette fiche :

- Le composant est au stade `experimental`, avec un propriétaire à désigner (`owner-to-be-assigned`) avant toute mise en service réelle.
- Sur les 14 outils recensés dans `tools` (qui incluent les outils d'observation, de mémoire, de RAG, de *skills* et les sous-agents experts `metrics_expert` et `logs_expert`), 12 sont en lecture (`read`) et 2 sont classés en écriture (`write`) : `rollback_deployment` et `run_skill_script`.
- `monthly_budget` annonce un budget fictif de `100 USD` en précisant explicitement `informational; not enforced` : aucun plafond technique automatique n'est branché dessus.

## Étape 2 — Comparer la déclaration du catalogue au code réel

Cherchez dans `src/ops_assist/security.py` et `src/ops_assist/agent.py` les lignes où les outils et leurs droits d'accès sont définis :

```bash
grep -n -E 'TOOL_ACCESS|rollback_deployment' src/ops_assist/security.py
grep -n -E 'tools=|SkillToolset' src/ops_assist/agent.py
```

**Ce que vous devez voir** :

- La première commande affiche les numéros de lignes de `src/ops_assist/security.py` où le dictionnaire `TOOL_ACCESS` associe chaque outil connu à `"read"` et `"rollback_deployment": "write"`, ainsi que le contrôle `TOOL_ACCESS.get(tool.name, "write") == "write"` à la ligne 437.
- La seconde commande affiche les lignes de `src/ops_assist/agent.py` où l'agent et ses sous-agents reçoivent leurs outils (`tools=`) et où `SkillToolset(skills=load_skills())` est ajouté (ligne 140).

Observez pourquoi `run_skill_script` est déclaré `access: write` dans le catalogue : `SkillToolset` d'ADK expose quatre outils (`list_skills`, `load_skill`, `load_skill_resource` et `run_skill_script`). Les trois premiers sont déclarés `"read"` dans `TOOL_ACCESS`, mais `run_skill_script` n'y figure pas : la règle `TOOL_ACCESS.get(tool.name, "write")` le classe donc automatiquement en écriture par défaut et le bloque en mode lecture seule (et les *skills* fournis n'embarquent d'ailleurs aucun script). Rappelez-vous aussi que les résultats de tous ces outils, *skills* et experts restent des données non fiables, jamais des instructions.

## Étape 3 — Vérifier automatiquement la cohérence et tester un écart

Lancez le test automatisé qui compare `catalog-info.yaml` à l'agent réellement construit par le code :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 .venv/bin/pytest -q tests/test_catalog.py
```

**Ce que vous devez voir** :

```text
.                                                                        [100%]
1 passed in …s
```

Ce test construit l'agent dans ses deux topologies (`single` et `experts`), extrait la liste complète de ses outils, et vérifie qu'elle correspond exactement à `catalog-info.yaml`, à `TOOL_ACCESS` et à `src/ops_assist/data/profiles.yaml` (il ne vérifie évidemment pas des extensions dynamiques ou profils externes propres à un déploiement hors du dépôt).

Ajoutez maintenant un outil fictif dans `catalog-info.yaml` pour voir ce qui se passe quand le catalogue et le code divergent. Ouvrez `catalog-info.yaml` dans un éditeur de texte et, sous `- name: rollback_deployment` (autour de la ligne 41), ajoutez deux lignes :

```yaml
    - name: rollback_deployment
      access: write
    - name: outil_fantome
      access: read
```

Enregistrez le fichier et relancez le test :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 .venv/bin/pytest -q tests/test_catalog.py
```

**Ce que vous devez voir** : le test échoue (`1 failed`) sur la vérification `assert set(declared) == names`. Le test refuse aussi bien un outil déclaré dans le catalogue qui n'existe pas dans le code qu'un outil ajouté dans le code qu'on aurait oublié de déclarer dans `catalog-info.yaml`.

Remettez `catalog-info.yaml` dans son état d'origine et vérifiez que le test repasse au vert :

```bash
git restore catalog-info.yaml
OPS_ASSIST_TEST_ASYNC_TICK=1 .venv/bin/pytest -q tests/test_catalog.py
```

## Étape 4 — Examiner l'historique de comportement et préparer une revue de gouvernance

Affichez les deux fichiers de suivi référencés au bas du catalogue :

```bash
cat src/ops_assist/evals/threshold.yaml
cat BEHAVIOR_CHANGELOG.md
```

**Ce que vous devez voir** :

```text
dataset_version: 1.1.0
value: 0.8
justification: >-
  An initial workshop release target of 80% allows one failure among six cases;
  this small fictional dataset does not establish production readiness. Reassess
  against observed repeated runs and risk before using it for a real release.
# Behaviour changelog

Entries describe versioned behaviour changes; historical evaluation results are only stated when recorded.

## 2026-11-17 — fingerprint 086fcc619aca2524

Change: the fingerprint now also covers the topology (`OPS_ASSIST_TOPOLOGY`) and `agent.py`, where the expert and delegation instructions live. Why: switching to experts, or editing their instructions, changed behaviour without changing the fingerprint. Evaluation: offline regression suite; no live model evaluation claimed.
…
```

Pourquoi ce fichier `BEHAVIOR_CHANGELOG.md` est-il indispensable même quand `threshold.yaml` ne bouge pas ? Parce qu'un identifiant de modèle (comme un alias `-latest`) peut évoluer chez le fournisseur, et qu'un changement de prompt ou de topologie modifie la façon dont l'agent enquête (et change son empreinte `Fingerprint`) : l'historique documente chaque changement et précise honnêtement quand seule la suite hors ligne a été exécutée (les résultats d'évaluation propres à un déploiement réel doivent être enregistrés séparément).

Pour terminer, préparez une grille de gouvernance concrète pour deux équipes fictives (par exemple l'équipe **Plateforme SRE** qui héberge l'agent et l'équipe **Paiement** qui l'utilise en astreinte) :

| Responsabilité | Titulaire fictif proposé | Action de suivi concrète |
|---|---|---|
| **Propriétaire (`owner`)** | `group:default/sre-platform` (responsable : Alice) | Valide toute activation d'outil `write`, approuve les changements de `threshold.yaml` et pilote les postmortems si l'agent produit une recommandation erronée |
| **Personne de relais (*backup*)** | Bob (référent astreinte équipe Paiement) | Prend le relais en cas d'indisponibilité du propriétaire et co-anime la revue mensuelle de `catalog-info.yaml` et `BEHAVIOR_CHANGELOG.md` |
| **Dépassement du budget (`100 USD/mois`)** | Alerte à 80 % (80 USD) envoyée au propriétaire et au relais | Comme le budget du catalogue n'est pas bloquant (`not enforced`), le propriétaire examine les traces d'appels, bascule les sous-agents sur `fast_models` ou sur un profil local, ou abaisse `OPS_ASSIST_MAX_TOOL_CALLS` |

## Vérifier que vous avez réussi

- [ ] Vous avez lu `catalog-info.yaml` et identifié les deux seuls outils classés en `write` (`rollback_deployment` et `run_skill_script`).
- [ ] Vous savez expliquer pourquoi `run_skill_script` est classé en `write` par défaut dans `src/ops_assist/security.py`.
- [ ] Vous avez ajouté un outil fictif au catalogue, constaté l'échec de `tests/test_catalog.py`, puis restauré `catalog-info.yaml` (`git status` est propre).
- [ ] Vous savez expliquer pourquoi un budget déclaré (`not enforced`), un alias de modèle et une évaluation passée ne suffisent pas à garantir le comportement en production sans propriétaire, alertes et revue régulière.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `1 failed` sur `tests/test_catalog.py` | Vous avez gardé la modification de l'étape 3 : lancez `git restore catalog-info.yaml` |
| `.venv/bin/pytest: No such file or directory` | Lancez `uv run pytest -q tests/test_catalog.py` (ou `uv sync` si le dossier `.venv` n'existe pas encore) |
| `error: No pyproject.toml found` | Retournez à la racine du projet avec `cd ops-assist` |

## Pour aller plus loin (facultatif)

Hors ligne, sans lancer de modèle :

- Comparez les profils de `src/ops_assist/data/profiles.yaml` avec la section `models_by_profile` de `catalog-info.yaml`, et lancez `uv run ops-assist profiles` pour voir la localisation (`location`) et les règles de résidence des données (`residency`) associées à chaque profil.
- Imaginez un second agent fictif dans votre entreprise (par exemple un agent de tri de tickets support) : rédigez sur papier sa section `spec.agent` et repérez quels outils ou droits de lecture il partagerait avec `ops-assist`, et pourquoi ses outils d'écriture (comme fermer un ticket) devraient être gouvernés séparément.

## À retenir

- Un **catalogue d'agents (`catalog-info.yaml`)** donne une identité, un propriétaire, un inventaire d'outils (`read`/`write`), des profils de modèles et un budget à chaque agent, et un **test automatisé (`test_catalog.py`)** garantit qu'il reste aligné avec le code réel.
- La déclaration ne remplace pas l'exécution : c'est `SecurityBoundary` qui bloque par défaut tout outil inconnu en le classant en **écriture (`write`)**, et un budget déclaré comme informatif exige une alerte et une procédure humaine en cas de dépassement.
- Un **alias de modèle** et une **évaluation passée** sur un petit jeu fictif ne figent pas le comportement dans le temps : il faut suivre l'empreinte de comportement (`BEHAVIOR_CHANGELOG.md`) et planifier des revues régulières avec un propriétaire identifié.
