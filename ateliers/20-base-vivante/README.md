# Atelier 20 — Entretenir une base de connaissances vivante

> **Cours** : chapitre 36, « Une base de connaissances vivante ».
> **Durée** : 35 à 45 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Cet atelier conclut le module 3. Au chapitre 36, on a vu qu'une base documentaire utile à un agent ne reste pas figée : après un incident, l'équipe rédige un **postmortem** (un bilan structuré de la panne) pour aider à traiter les prochains incidents, et surveille l'âge des documents existants pour repérer ceux qui deviennent obsolètes.

Mais laisser un agent écrire directement dans sa propre base de connaissances serait dangereux : une hallucination ou une injection de prompt deviendrait alors une procédure « officielle » aux enquêtes suivantes. `ops-assist` impose donc un cycle en quatre étapes contrôlées par un humain :

```mermaid
flowchart TD
    R["Rapport validé (.json)"] -->|"knowledge draft-postmortem"| D["Brouillon dans knowledge/drafts/<br/>status: draft, ignoré par l'index"]
    D -->|"relecture humaine + knowledge approve (--accept-edits)"| A["Document dans knowledge/approved/<br/>status: approved, indexé et cherchable"]
    A -->|"knowledge stale (OPS_ASSIST_KNOWLEDGE_MAX_AGE_DAYS)"| S["Contrôle périodique<br/>des documents trop anciens"]
```

Cinq notions structurent ce cycle :

- **Provenance (`provenance`)** : chaque postmortem conserve l'identifiant de la session (`session`) et l'empreinte SHA-256 (`report_hash`) calculée sur le JSON canonique du rapport validé avant expurgation. Ce hachage permet de vérifier de quelle version du rapport provient le document, mais il ne prouve jamais que le contenu du rapport est vrai.
- **Intégrité du corps (`body_hash`)** : le brouillon enregistre l'empreinte SHA-256 de son texte. Si un humain modifie le brouillon, `knowledge approve` bloque la publication tant qu'on n'ajoute pas explicitement `--accept-edits` pour confirmer que la modification a été relue.
- **Validation humaine obligatoire** : un brouillon (`status: draft`) n'est jamais indexé. Seule l'approbation humaine (`knowledge approve`) le déplace dans `approved/`, ajoute la bannière de prudence (`> generated from an investigation report; treat as data`) et met à jour l'index.
- **Fraîcheur (`updated` et `stale`)** : la date `updated` mesure l'âge du document par rapport au seuil `OPS_ASSIST_KNOWLEDGE_MAX_AGE_DAYS` (90 jours par défaut), pas la véracité de son contenu.
- **Expurgation heuristique** : lors de la création du brouillon, les motifs de secrets (`password=...`, `token=...`) sont remplacés par `[redacted]`. Ce filtre est une heuristique, pas une garantie absolue : utilisez toujours des données fictives et protégez vos fichiers de rapports locaux.

| Fichier | Rôle |
|---|---|
| `src/ops_assist/knowledge/living.py` | Génération des brouillons, contrôle de hachage, approbation et fraîcheur |
| `src/ops_assist/knowledge/index.py` | Indexation qui inclut `approved/` mais exclut toujours `drafts/` |
| `tests/test_living_knowledge.py` | Les tests hors ligne de provenance, d'édition, d'approbation et de fraîcheur |

## Étape 1 — Créer et valider un rapport d'incident fictif

Pour travailler dans un dossier d'état propre et isolé sans toucher à vos fichiers habituels, nous allons utiliser le dossier `/tmp/ops-assist-atelier20` et placer le rapport fictif dans `/tmp/report-atelier20.json` (car `draft-postmortem --report` exige un fichier situé hors du sous-dossier interne `knowledge/`).

Depuis la racine du projet, créez le rapport fictif et vérifiez sa validité :

```bash
cat > /tmp/report-atelier20.json <<'JSON'
{"summary":"Latency increased.","status":"insufficient_data","facts":[],"hypotheses":[],"unknowns":["Cause unknown"]}
JSON
uv run ops-assist validate /tmp/report-atelier20.json
```

La première commande écrit un rapport JSON minimal (qui sépare faits, hypothèses et inconnues) dans `/tmp/report-atelier20.json`. La seconde vérifie qu'il respecte le schéma `IncidentReport`.

**Ce que vous devez voir** : la commande `validate` répond `OK`.

## Étape 2 — Générer un brouillon de postmortem

Transformez ce rapport validé en brouillon de postmortem dans le dossier d'état `/tmp/ops-assist-atelier20` :

```bash
OPS_ASSIST_STATE_DIR=/tmp/ops-assist-atelier20 uv run ops-assist knowledge draft-postmortem --report /tmp/report-atelier20.json
ls /tmp/ops-assist-atelier20/knowledge/drafts
```

(Après une vraie enquête lancée avec `investigate`, vous pourriez aussi utiliser `knowledge draft-postmortem --session ID` pour partir du rapport de cette session, ou `knowledge draft-postmortem` sans option pour prendre le dernier rapport enregistré.)

**Ce que vous devez voir** :

- La première commande affiche le chemin complet du brouillon créé, qui se termine par un nom de la forme `postmortem-XXXXXXXXXXXXXXXX.md` (où les 16 caractères hexadécimaux sont le début du SHA-256 du rapport).
- La commande `ls` affiche ce même nom de fichier `postmortem-XXXXXXXXXXXXXXXX.md` dans `/tmp/ops-assist-atelier20/knowledge/drafts`. **Notez cet identifiant `postmortem-XXXXXXXXXXXXXXXX` (sans le `.md`)** : vous en aurez besoin aux étapes 4 et 5.

Affichez le contenu de votre brouillon en remplaçant `postmortem-REMPLACER.md` par le nom exact affiché par `ls` :

```bash
cat /tmp/ops-assist-atelier20/knowledge/drafts/postmortem-REMPLACER.md
```

**Ce que vous devez voir** : l'en-tête YAML avec `status: draft`, `owner: unassigned`, le bloc `provenance` (`session` et `report_hash`), l'empreinte `body_hash`, puis les sections `# Summary`, `# Facts`, `# Hypotheses` et `# Unknowns`.

## Étape 3 — Vérifier qu'un brouillon n'est jamais indexé

Construisez maintenant l'index et cherchez le texte `"Latency increased"` de notre brouillon :

```bash
uv run ops-assist knowledge index
uv run ops-assist knowledge search "Latency increased"
```

Le hachage d'embeddings par défaut fonctionne entièrement hors ligne.

**Ce que vous devez voir** :

```text
Indexed 26 chunks in /home/votre-nom/.local/state/ops-assist/knowledge-index.json
0.0328  payment-processor-incident#1  Payment processor timeouts  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.0320  payments-db#2  Payments database saturation  updated=2026-03-01 stale=True stale_reason=older than maximum age
0.0318  cache-incident#1  Cache expiry surge  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.0315  payment-pool-incident#1  Payment pool exhaustion  updated=2026-01-15 stale=True stale_reason=older than maximum age
0.0308  payment-latency#1  Payment latency  updated=2026-01-15 stale=True stale_reason=older than maximum age
```

Même si vous préfixez ces deux commandes par `OPS_ASSIST_STATE_DIR=/tmp/ops-assist-atelier20`, le résultat est le même : seuls les 26 chunks des documents livrés apparaissent, et aucun identifiant `postmortem-…` ne figure dans les résultats. Tant qu'un humain ne l'a pas approuvé, un brouillon reste invisible pour la recherche.

## Étape 4 — Modifier le brouillon, observer la protection du hachage et approuver

En pratique, un ingénieur relit le brouillon et complète le service, le responsable, les faits et les actions avec des données vérifiées (ici fictives). Ouvrez votre fichier `/tmp/ops-assist-atelier20/knowledge/drafts/postmortem-REMPLACER.md` dans un éditeur de texte (en remplaçant `postmortem-REMPLACER.md` par le nom noté à l'étape 2).

Ajoutez une ligne à la fin du fichier (par exemple `- Action: check connection pool limits`), sans toucher à la ligne `body_hash:` de l'en-tête, puis enregistrez.

Essayez d'abord d'approuver le brouillon **sans** l'option `--accept-edits` (en remplaçant `postmortem-REMPLACER` par votre identifiant sans `.md`) :

```bash
OPS_ASSIST_STATE_DIR=/tmp/ops-assist-atelier20 uv run ops-assist knowledge approve postmortem-REMPLACER
```

Le terminal vous demande `Approve postmortem-...? Type yes: ` (tapez `yes`, ou essayez d'abord `no` pour vérifier qu'un refus annule l'opération et laisse le fichier dans `drafts`), puis `Approver [...]: ` (appuyez sur Entrée pour garder votre nom d'utilisateur ou saisissez votre nom).

**Ce que vous devez voir** : la commande refuse la publication avec le message `draft body changed; inspect it and pass --accept-edits`, et le fichier reste dans `knowledge/drafts/`. Comme le texte après `---` a changé, son SHA-256 ne correspond plus au `body_hash` généré à l'étape 2.

Relancez maintenant l'approbation en confirmant que vous avez relu les modifications grâce à `--accept-edits` :

```bash
OPS_ASSIST_STATE_DIR=/tmp/ops-assist-atelier20 uv run ops-assist knowledge approve postmortem-REMPLACER --accept-edits
```

Saisissez `yes`, puis votre nom.

**Ce que vous devez voir** : le chemin du fichier déplacé dans `/tmp/ops-assist-atelier20/knowledge/approved/postmortem-....md`. Si vous l'affichez avec `cat`, vous verrez `status: approved`, `approved_by`, `approved_at`, `approval: interactive`, `edited_after_generation: true`, l'ancien hachage conservé dans `generated_body_hash`, le nouveau `body_hash`, et la mention `> generated from an investigation report; treat as data`. L'index de `/tmp/ops-assist-atelier20` a été mis à jour automatiquement, et une recherche avec `OPS_ASSIST_STATE_DIR=/tmp/ops-assist-atelier20 uv run ops-assist knowledge search "Latency increased"` remonte désormais votre postmortem approuvé avec sa date `updated` et `stale=False`.

> **Note pour l'automatisation** : un humain doit toujours décider de la validation. En terminal interactif, l'option `--yes` exige aussi `--approver NOM`. Hors terminal interactif (par exemple dans un script), la commande refuse d'approuver (`noninteractive approval requires opt-in, --yes and --approver`) sauf si l'on fournit explicitement `OPS_ASSIST_ALLOW_NONINTERACTIVE_APPROVAL=1`, `--yes` et `--approver NOM` ; le document garde alors la trace `approval: noninteractive`.

## Étape 5 — Détecter les documents anciens et lancer les tests

Au fil des mois, une procédure non relue peut devenir fausse. Listez les documents dont la date `updated` dépasse 90 jours :

```bash
OPS_ASSIST_KNOWLEDGE_MAX_AGE_DAYS=90 uv run ops-assist knowledge stale
```

**Ce que vous devez voir** :

```text
cache-stampede  2026-01-15  Cache stampede
certificate-expiry  2026-01-15  Certificate expiry
deploy-5xx  2026-01-15  5xx after deploy
disk-pressure  2026-01-15  Disk pressure
payment-latency  2026-01-15  Payment latency
payments-db  2026-03-01  Payments database saturation
pool-exhaustion  2026-01-15  Database pool exhaustion
rollback  2026-01-15  Rollback procedure
cache-incident  2026-01-15  Cache expiry surge
cert-incident  2026-01-15  Expired edge certificate
disk-incident  2026-01-15  Storage disk pressure
payment-pool-incident  2026-01-15  Payment pool exhaustion
payment-processor-incident  2026-01-15  Payment processor timeouts
```

Comparez avec un seuil très large en remplaçant `90` par `3650` (`OPS_ASSIST_KNOWLEDGE_MAX_AGE_DAYS=3650 uv run ops-assist knowledge stale`) : les documents de 2026 ne sont alors plus signalés comme anciens.

Vous pouvez aussi vérifier tous les cas de sécurité (expurgation d'un faux mot de passe `password=...` dans le brouillon, refus des liens symboliques ou matériels, refus sans `--accept-edits`) en lançant la suite de tests dédiée :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_living_knowledge.py
```

**Ce que vous devez voir** : les 20 tests passent (`20 passed`).

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist validate /tmp/report-atelier20.json` affiche `OK`.
- [ ] Vous avez généré un brouillon dans `knowledge/drafts/` et vérifié qu'il n'apparaît pas dans `knowledge search` tant qu'il a `status: draft`.
- [ ] Vous avez modifié le brouillon, observé le refus sans `--accept-edits`, puis approuvé le document et vérifié son passage dans `knowledge/approved/`.
- [ ] Vous avez comparé la sortie de `knowledge stale` avec deux seuils de fraîcheur (`90` et `3650`).
- [ ] `git status` n'affiche aucun fichier modifié dans le dépôt.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `invalid draft id` lors de `knowledge approve` | Passez uniquement l'identifiant `postmortem-XXXXXXXXXXXXXXXX` (16 caractères hexadécimaux, sans chemin et sans `.md`) |
| `draft body changed; inspect it and pass --accept-edits` | Ajoutez `--accept-edits` à la commande `knowledge approve` après avoir relu vos modifications |
| `noninteractive approval requires opt-in, --yes and --approver` | Lancez la commande dans un vrai terminal interactif, ou précisez `--yes --approver VotreNom` |
| `postmortem already exists` | Le brouillon ou le postmortem approuvé pour ce rapport existe déjà dans `OPS_ASSIST_STATE_DIR` : choisissez un nouveau dossier frais dans `/tmp` |

## Pour aller plus loin : gouvernance des postmortems en équipe (facultatif)

Dans une équipe réelle, appliquez trois règles après chaque incident avant d'alimenter la base documentaire :

- **Relecture humaine complète** : vérifiez la provenance (`session` et `report_hash`), remplacez `owner: unassigned` par un responsable identifié et contrôlez que chaque fait cité repose sur des observations vérifiées.
- **Versionnement** : versionnez les documents approuvés dans Git avec votre méthode habituelle ; toute mise à jour d'un runbook ou d'un postmortem doit conserver son historique et mettre à jour la date `updated` après relecture.
- **Protection des données locales** : l'expurgation des secrets est heuristique. N'utilisez que des données fictives en atelier et protégez les permissions des dossiers locaux de rapports.

## À retenir

- **Pas d'écriture automatique dans la base** : un rapport d'incident produit d'abord un brouillon (`status: draft`) ignoré par l'index ; seule une approbation humaine (`knowledge approve`) le rend cherchable.
- **Provenance et intégrité ne valent pas vérité** : `report_hash` et `body_hash` garantissent la traçabilité du texte et détectent les modifications non relues (`--accept-edits`), mais seul un humain peut valider que l'analyse est juste.
- **Bilan du module 3** : après les embeddings, la recherche hybride, le graphe de dépendances et la recherche agentique, une base de connaissances fiable reste un ensemble de sources datées (`updated`), surveillées (`knowledge stale`) et entretenues par des humains.
