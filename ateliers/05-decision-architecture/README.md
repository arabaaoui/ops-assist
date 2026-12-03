# Atelier 05 — Choisir entre un workflow et un agent

> **Cours** : chapitre 11, « Un agent ou plusieurs : les architectures agentiques ».
> **Durée** : 30 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 11, on a vu qu'il ne faut pas mettre un agent autonome partout. Avant d'appeler un modèle d'IA, une partie du travail peut souvent être faite par du code classique :

- Un **workflow** (flux de travail) applique des règles fixées à l'avance, dans un ordre fixe. Pour les mêmes données en entrée, il produit toujours exactement la même sortie : on dit qu'il est **déterministe**. Il ne coûte aucun appel de modèle.
- Un **agent** utilise un modèle d'IA pour choisir lui-même quels outils appeler selon ce qu'il découvre en chemin. Cette autonomie permet d'explorer l'imprévu, mais elle coûte des tokens, ajoute de la variabilité d'un appel à l'autre et demande des garde-fous.
- Une **coïncidence temporelle** (par exemple un déploiement qui a eu lieu quelques minutes avant une alerte) désigne un **candidat suspect**, jamais une cause démontrée.

Dans `ops-assist`, l'architecture combine les deux : un pré-triage déterministe filtre d'abord les alertes et les changements récents sans modèle, puis passe son résultat à l'agent d'enquête qui ira vérifier les preuves dans les logs et les métriques.

```text
Alertes + Changements
         │
         ▼
┌────────────────────────────────────────────────────────┐
│ 1. Workflow de pré-triage (sans modèle, déterministe)  │
│    Trie les services par gravité et retient les        │
│    changements des 60 minutes précédant l'alerte.      │
└────────────────────────────────────────────────────────┘
         │
         ▼  (candidats suspects, non prouvés)
┌────────────────────────────────────────────────────────┐
│ 2. Agent d'enquête (avec modèle et outils bornés)      │
│    Consulte les métriques et les logs pour vérifier    │
│    si le candidat explique réellement l'incident.      │
└────────────────────────────────────────────────────────┘
```

Vous allez exécuter ce pré-triage sur l'incident `payment-latency`, comparer sa sélection aux données brutes, modifier l'heure d'un changement pour observer la limite d'une règle fixe, puis lire l'**ADR** (*Architecture Decision Record*, la fiche où l'équipe documente une décision d'architecture, les options écartées et leurs conséquences).

| Fichier | Rôle |
|---|---|
| `src/ops_assist/data/incidents/payment-latency/alerts.json` | Les alertes déclenchées pendant l'incident |
| `src/ops_assist/data/incidents/payment-latency/changes.json` | Tous les changements récents (configurations et déploiements) |
| `src/ops_assist/triage.py` | Le code du workflow de pré-triage déterministe |
| `docs/decisions/0001-pretriage-workflow-then-agent.md` | L'ADR qui justifie le choix « workflow puis agent » |

## Étape 1 — Lancer le pré-triage déterministe

Depuis la racine du projet, lancez la commande de pré-triage sur l'incident `payment-latency` :

```bash
uv run ops-assist triage --incident payment-latency
```

Cette commande exécute la fonction `pretriage` de `src/ops_assist/triage.py`. Elle lit les alertes et les changements de l'incident, sans appeler aucun modèle, et affiche son tri au format JSON.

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

- **`affected_services`** : les services touchés par au moins une alerte, classés du plus grave au moins grave. Ici, seul `payment-api` est en alerte.
- **`firing_alert_ids`** : les identifiants des deux alertes actives (`ALR-1042` et `ALR-1043`).
- **`earliest_since`** : l'heure de la toute première alerte (`2026-03-12T09:02:00Z`, soit 09h02).
- **`suspect_changes`** : les changements survenus sur `payment-api` dans les 60 minutes précédant 09h02. Le déploiement `DEP-2140` a eu lieu à `08:55:00Z` (08h55), soit **7 minutes avant** la première alerte : il est donc retenu comme candidat suspect.

Si votre seul objectif était d'envoyer une notification automatique dans un salon de discussion (« Alerte sur `payment-api`, changement récent `DEP-2140` à vérifier »), cette règle déterministe suffirait à elle seule : ses entrées sont les fichiers d'alertes et de changements, et sa sortie est ce résumé JSON. En revanche, pour savoir si `DEP-2140` est vraiment la cause du ralentissement, ce bloc ne suffit pas : il sert de point de départ à l'agent, qui devra encore consulter les logs et les métriques avant de conclure.

## Étape 2 — Comparer avec la liste complète des changements

Voyons maintenant quels changements ont été écartés par la règle de pré-triage. Affichez le fichier complet des changements de l'incident :

```bash
cat src/ops_assist/data/incidents/payment-latency/changes.json
```

Cette commande affiche les trois changements enregistrés dans le dossier de l'incident.

**Ce que vous devez voir** :

```text
[
 {
  "id": "CHG-311",
  "ts": "2026-03-11T16:20:00Z",
  "service": "payment-api",
  "kind": "config",
  "author": "alice",
  "summary": "raise HTTP client timeout to 10 s"
 },
 {
  "id": "DEP-2140",
  "ts": "2026-03-12T08:55:00Z",
  "service": "payment-api",
  "kind": "deployment",
  "author": "ci-bot",
  "version": "v2.14",
  "previous_version": "v2.13",
  "summary": "new fraud check performs one extra query per payment"
 },
 {
  "id": "DEP-0870",
  "ts": "2026-03-10T10:00:00Z",
  "service": "orders-db",
  "kind": "deployment",
  "author": "ci-bot",
  "version": "15.6",
  "previous_version": "15.5",
  "summary": "minor database engine upgrade"
 }
]
```

Comparez ces trois entrées avec la sortie de l'étape 1 :

- **`CHG-311`** touche bien `payment-api`, mais il date de la veille (`2026-03-11T16:20:00Z`), bien avant la fenêtre de 60 minutes : il est exclu.
- **`DEP-2140`** touche `payment-api` le 12 mars à 08h55, soit 7 minutes avant l'alerte de 09h02 : il est retenu.
- **`DEP-0870`** concerne un autre service (`orders-db`) et date du 10 mars (`2026-03-10T10:00:00Z`) : il est exclu pour ces deux raisons.

Réfléchissez à une limite de cette règle locale : imaginez un incident où `payment-api` ralentit parce que la base de données `orders-db`, dont il dépend, vient de subir un changement mais n'a pas déclenché d'alerte elle-même. Une règle qui ne regarde que les services en alerte passerait à côté du changement sur la dépendance. C'est pourquoi l'agent conserve des outils pour élargir la recherche si la première piste ne donne rien.

## Étape 3 — Déplacer un changement hors de la fenêtre de 60 minutes

La règle de pré-triage retient uniquement les changements survenus entre 60 minutes avant la première alerte (`08:02:00Z`) et l'alerte elle-même (`09:02:00Z`). Que se passe-t-il si un déploiement fautif a eu lieu 61 minutes avant l'alerte, par exemple pendant une heure creuse où le trafic était trop faible pour déclencher l'alerte tout de suite ?

Ouvrez `src/ops_assist/data/incidents/payment-latency/changes.json` dans votre éditeur de texte. À la ligne 12, dans le bloc de `DEP-2140`, remplacez `08:55:00Z` par `08:01:00Z` (soit 61 minutes avant 09h02) :

```text
  "id": "DEP-2140",
  "ts": "2026-03-12T08:01:00Z",
```

Enregistrez le fichier, puis relancez le pré-triage :

```bash
uv run ops-assist triage --incident payment-latency
```

**Ce que vous devez voir** : dans le JSON affiché, la liste `"suspect_changes"` est maintenant vide (`[]`). Pour une seule minute d'écart, la règle fixe ignore complètement `DEP-2140`, alors que le déploiement est tout aussi pertinent.

Inversement, si un changement anodin avait eu lieu à 08h50 par pur hasard, la règle l'aurait retenu comme suspect. Une règle temporelle fixe est un bon filtre de départ, mais elle ne remplace pas l'examen des preuves par l'agent.

Remettez le fichier dans son état d'origine :

```bash
git restore src/ops_assist/data/incidents/payment-latency/changes.json
```

Relancez `uv run ops-assist triage --incident payment-latency` pour vérifier que `DEP-2140` est bien revenu dans `"suspect_changes"`.

## Étape 4 — Lire la fiche de décision d'architecture (ADR)

Affichez la fiche qui explique pourquoi `ops-assist` a choisi cette architecture :

```bash
cat docs/decisions/0001-pretriage-workflow-then-agent.md
```

Cette commande affiche le document d'architecture enregistré dans le dépôt.

**Ce que vous devez voir** :

```text
# ADR 0001: deterministic pre-triage before investigation

## Context

A fictional incident contains alerts and changes. Operators need a reproducible initial selection while retaining the ability to investigate evidence beyond fixed rules.

## Options

- A single prompt is simple but depends on a model even for mechanical filtering.
- A deterministic workflow is reproducible and inexpensive but cannot explore an unexpected cause.
- An agent can explore evidence but adds model cost and variable decisions.
- Multiple agents add coordination and context overhead without a demonstrated need here.

## Decision

Run a model-free pre-triage first, then pass its result as untrusted data to the investigation agent. Sort services by maximum alert severity and select changes of affected services in the 60 minutes before each service's earliest alert. A candidate is not proof of causation.

## Consequences

The first selection is testable and available offline. The agent can inspect metrics, logs and changes, at the cost of model calls. A fixed time window can miss relevant changes or include unrelated ones; the report must cite evidence and acknowledge uncertainty. Revisit the rule when real observations and evaluations justify it.
```

Cet ADR résume le compromis entre les quatre architectures étudiées au chapitre 11 :

| Option | Coût en appels de modèle | Répétabilité | Flexibilité face à l'imprévu |
|---|---|---|---|
| **Un prompt unique** | Moyen (1 appel même pour un tri mécanique) | Variable selon le modèle | Faible (ne peut pas demander d'autres preuves) |
| **Un workflow déterministe seul** | Nul (0 appel, fonctionne hors ligne) | Totale (100 % reproductible) | Nulle (aveugle hors de ses règles fixes) |
| **Workflow puis un agent** *(choix retenu)* | Maîtrisé (tri gratuit, puis appels d'outils ciblés) | Tri initial reproductible, enquête guidée | Bonne (l'agent explore logs, métriques et changements) |
| **Plusieurs agents** | Élevé (coordination et contexte dupliqué) | Plus difficile à stabiliser | Utile seulement si les sous-tâches sont vraiment distinctes |

Notez un détail important dans la section *Decision* : le résultat du pré-triage est transmis à l'agent comme une **donnée non fiable** (*untrusted data*), à la fois parce qu'un texte de changement peut contenir du texte trompeur et parce qu'un candidat temporel n'est jamais une preuve.

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist triage --incident payment-latency` affiche `DEP-2140` dans `suspect_changes` et les deux alertes `ALR-1042` et `ALR-1043`.
- [ ] Vous savez expliquer pourquoi `CHG-311` (trop ancien) et `DEP-0870` (autre service et trop ancien) sont exclus du pré-triage.
- [ ] Vous avez vu `suspect_changes` devenir vide (`[]`) en déplaçant `DEP-2140` à `08:01:00Z` (61 minutes avant l'alerte), puis vous avez restauré le fichier.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |
| `JSONDecodeError` en relançant `triage` à l'étape 3 | Vérifiez que vous n'avez pas supprimé un guillemet ou une virgule dans `changes.json`, ou restaurez-le avec `git restore src/ops_assist/data/incidents/payment-latency/changes.json` |
| `DEP-2140` n'apparaît plus à la fin de l'atelier | Lancez `git restore src/ops_assist/data/incidents/payment-latency/changes.json` |

## Pour aller plus loin

Avant d'élargir la fenêtre de 60 minutes (par exemple à 120 ou 240 minutes) dans un vrai système, quelle mesure de qualité proposeriez-vous ?

Sur un jeu d'incidents passés dont la cause réelle est connue, on mesure deux chiffres avant de toucher au paramètre :

1. **Le rappel** : quelle proportion des vrais changements fautifs tombe dans la fenêtre ? (Si la fenêtre est trop courte, on manque des vrais coupables, comme à l'étape 3.)
2. **La précision** : parmi les changements retenus dans la fenêtre, quelle proportion a réellement causé l'incident ? (Si la fenêtre est trop large, on noie l'agent sous des dizaines de changements sans rapport.)

Rappelez-vous enfin que les exemples de cet atelier sont pédagogiques : ni un format JSON valide ni une coïncidence dans le temps ne prouvent une cause. Un rapport d'enquête doit toujours citer ses observations et expliciter ses incertitudes. Prenez quelques minutes pour noter une limite de cette règle de pré-triage et une question que vous aimeriez explorer dans la suite du cours.

## À retenir

- Tout ce qui relève d'un tri mécanique et fixe doit être confié à un **workflow déterministe** gratuit et testable hors ligne, plutôt qu'à un modèle.
- Un **agent** prend le relais quand il faut explorer des preuves (logs, métriques, changements hors fenêtre) que des règles fixes ne peuvent pas prévoir.
- Un changement proche d'une alerte n'est qu'un **candidat suspect** : la règle de 60 minutes peut manquer une vraie cause (à 61 minutes) ou retenir une coïncidence.
