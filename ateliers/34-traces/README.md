# Atelier 34 — Tracer chaque requête sans exposer son contenu

> **Cours** : chapitre 51, « Tracer chaque requête ».
> **Durée** : 30 minutes, plus 20 minutes pour l'exploration visuelle facultative avec Jaeger.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais pour le parcours principal.

## Ce que vous allez faire

Au chapitre 51, on a vu comment suivre ce que fait un agent lorsqu'il traite une demande complexe. En observabilité, on distingue trois signaux complémentaires :

- Un **log** décrit un événement précis à un instant donné (par exemple : une erreur lors de l'ouverture d'un fichier à 09h02).
- Une **métrique** agrège des mesures chiffrées dans le temps (par exemple : un compteur du nombre total d'erreurs survenues en une minute).
- Une **trace** relie entre elles toutes les opérations qui participent au traitement d'**une même demande**, du début à la fin. Contrairement à un simple compteur d'erreurs, une trace montre l'enchaînement exact des appels de modèle et d'outils pour une enquête donnée, l'étape qui a pris le plus de temps, et celle qui a échoué.

Une trace est composée de **spans** (des segments temporels) organisés comme un arbre :

- Un **span** représente une opération unique, avec son nom, son horodatage de début (`start_time`), son horodatage de fin (`end_time`) et ses attributs (des paires clé-valeur). La **durée** de l'opération se lit entre le début et la fin du span.
- Le **span parent** (`investigation`) englobe toute l'enquête et relie entre eux les **spans enfants** (`model_call` pour chaque appel au modèle, `tool_call` pour chaque appel d'outil).

```text
[Span parent : investigation (outcome="ok")] ─────────────────────────────────────────►
  │
  ├── [Span enfant : model_call (agent="ops_assist", model="...", input_tokens=3, output_tokens=2)]
  │
  ├── [Span enfant : tool_call  (tool="get_logs", outcome="ok")]
  │
  └── [Span enfant : model_call (agent="ops_assist", model="...", input_tokens=3, output_tokens=2)]
```

**Règle d'or de confidentialité dans `ops-assist` : des traces sans contenu.**
Les traces sont souvent envoyées vers un serveur de collecte partagé. Pour éviter toute fuite de secret ou de donnée personnelle :

- **Ne placez jamais la question, les logs, les arguments d'outils ou la réponse dans les spans.**
- **N'enregistrez pas les exceptions brutes** (`record_exception=False`) : un message d'exception Python contient souvent la ligne de donnée ou le jeton qui a provoqué l'erreur.
- **Limitez les attributs aux métadonnées techniques** : le statut d'un outil (`outcome` : `ok`, `failed` ou `denied`) et les tokens consommés (`input_tokens`, `output_tokens`) fournis par les métadonnées du modèle (si un fournisseur ne renvoie pas le compte de tokens, l'attribut reste simplement absent).
- **Protégez aussi les métadonnées** : même sans texte de prompt, un nom de service interne, un nom d'outil ou un identifiant de modèle renseigne sur votre infrastructure et doit rester protégé.
- **Méfiez-vous des instrumentations par défaut** : ADK peut capturer par défaut le contenu des messages dans ses propres spans historiques. `ops-assist` désactive ce comportement (`ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS=false`) et utilise un exporteur isolé qui ne collecte **que** les spans créés par `src/ops_assist/tracing.py`. Toute instrumentation externe ajoutée à un projet a sa propre configuration et son propre risque.

| Fichier | Rôle |
|---|---|
| `src/ops_assist/tracing.py` | La création des spans `investigation`, `model_call` et `tool_call` sans contenu |
| `src/ops_assist/run.py` | L'instrumentation de la boucle d'enquête et la désactivation de la capture ADK |
| `tests/test_tracing.py` | Les tests hors ligne avec un exporteur de spans en mémoire |
| `docker-compose.otel.yaml` | La configuration Docker facultative pour visualiser les traces dans Jaeger |

## Étape 1 — Exécuter les tests de traçage hors ligne

Depuis la racine du projet, lancez la suite de tests dédiée aux traces :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_tracing.py
```

Cette commande exécute 3 tests complets en utilisant un exporteur OpenTelemetry en mémoire (`InMemorySpanExporter`), sans serveur externe, sans modèle réel et sans accès réseau.

**Ce que vous devez voir** :

```text
...                                                                      [100%]
3 passed in …s
```

Les trois points `.` correspondent aux trois vérifications de `tests/test_tracing.py` :

1. `test_investigation_spans_are_content_free` : vérifie la hiérarchie des spans et l'absence totale d'un secret fictif placé à la fois dans la question et dans les logs.
2. `test_disabled_and_missing_extra` : vérifie que le traçage est inactif tant que `OPS_ASSIST_OTEL=1` n'est pas défini, et que `ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS` est forcé à `"false"`.
3. `test_failed_investigation_ends_without_recording_exception` : vérifie qu'une enquête qui échoue avec une exception marque le span en `outcome="error"` sans copier le message privé de l'exception.

## Étape 2 — Lire la structure d'une trace dans le code de test

Ouvrez `tests/test_tracing.py` dans votre éditeur de texte et examinez les lignes 48 à 77 (`test_investigation_spans_are_content_free`). Repérez comment la trace raconte l'enquête :

- **Le span racine (`root`)** s'appelle `"investigation"` et porte l'attribut `outcome="ok"`.
- **Combien y a-t-il de spans `model_call` et de spans `tool_call` ?** On compte **2 spans `model_call`** pour **1 seul span `tool_call`** (`line 68` : `assert len(models) == 2`). Pourquoi ? Parce que dans une boucle d'agent :
  1. Le premier `model_call` reçoit la question et décide d'appeler l'outil `get_logs`.
  2. Le span `tool_call` exécute `get_logs` (avec les attributs `tool="get_logs"` et `outcome="ok"`).
  3. Le second `model_call` reçoit le résultat de `get_logs` et rédige le rapport final.
- **Le lien parent-enfant** (`line 74`) : les deux `model_call` et le `tool_call` ont tous pour `parent.span_id` l'identifiant du span racine `investigation`.
- **Quelles métadonnées restent présentes dans ces spans ?** On y voit `agent="ops_assist"`, `model="scripted"`, `input_tokens=3`, `output_tokens=2`, `tool="get_logs"` et `outcome="ok"`. Dans un environnement réel, la liste des outils appelés, la fréquence des erreurs et le nom des modèles utilisés peuvent révéler la structure interne de vos systèmes ou un incident en cours : l'accès au collecteur de traces doit donc être restreint.

## Étape 3 — Modifier le secret fictif et tester la détection de fuite

Vérifions par l'expérience que le test bloque toute fuite de donnée dans un span :

1. **Changer le secret fictif dans le test** : ouvrez `tests/test_tracing.py`. À la ligne 49, remplacez :

   ```python
   secret = "fictional-unguessable-secret-3497"
   ```

   par :

   ```python
   secret = "jeton-confidentiel-test-8888"
   ```

   Enregistrez et relancez `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_tracing.py`.
   **Ce que vous devez observer** : les 3 tests passent toujours (`3 passed`), bien que ce secret ait été injecté à la fois dans la question posée à l'agent (`f"Investigate {secret}"`) et dans chaque ligne de log renvoyée par `get_logs`.

2. **Simuler une fuite d'exception dans un span** : ouvrez maintenant `src/ops_assist/tracing.py`. À la ligne 35, dans `tracer.start_as_current_span`, remplacez temporairement `record_exception=False` par `record_exception=True` (ce qui est le comportement par défaut d'OpenTelemetry lorsqu'on ne le désactive pas), enregistrez et relancez :

   ```bash
   OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_tracing.py
   ```

   **Ce que vous devez observer** : le troisième test (`test_failed_investigation_ends_without_recording_exception`) échoue immédiatement (`1 failed, 2 passed`) ! En effet, avec `record_exception=True`, OpenTelemetry attache un événement d'exception contenant `"fictional-private-message"` au span avant de l'exporter.

Remettez les deux fichiers dans leur état d'origine :

```bash
git restore src/ops_assist/tracing.py tests/test_tracing.py
```

Relancez `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_tracing.py` pour vérifier que les 3 tests repassent au vert.

## Vérifier que vous avez réussi

- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_tracing.py` affiche `3 passed`.
- [ ] Vous savez expliquer ce qu'une trace montre (l'enchaînement et la durée des opérations d'une requête) qu'un compteur d'erreurs global ne montre pas.
- [ ] Vous savez expliquer pourquoi une enquête à 1 appel d'outil produit 2 spans `model_call` et 1 span `tool_call`.
- [ ] Vous avez observé l'échec du test en activant `record_exception=True`, puis restauré les fichiers (`git status` est propre).

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `1 failed` dans `test_failed_investigation_ends_without_recording_exception` | Restaurez `src/ops_assist/tracing.py` avec `git restore src/ops_assist/tracing.py` |
| `ValueError: Tracing requires the optional otel extra` | Vous avez lancé une enquête avec `OPS_ASSIST_OTEL=1` sans installer l'extra optionnel : voir la partie facultative ci-dessous |
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |

## Pour aller plus loin : explorer une trace visuelle dans Jaeger (facultatif)

Si vous disposez de **Docker**, d'un accès réseau (ou des paquets et de l'image déjà en cache) et d'un modèle local (Ollama) ou distant configuré dans `.env`, vous pouvez visualiser les spans dans l'interface graphique **Jaeger** :

1. **Installer l'extra OpenTelemetry et démarrer Jaeger** :

   ```bash
   uv sync --extra otel
   docker compose -f docker-compose.otel.yaml up -d
   ```

   **Ce que vous devez observer** : le conteneur Jaeger démarre et son interface web répond à l'adresse `http://127.0.0.1:16686`.

2. **Lancer une enquête tracée** (sans `OPS_ASSIST_OTEL=1`, aucun exporteur n'est créé par `ops-assist` ; les observations restent celles du rejeu fictif par défaut) :

   ```bash
   OPS_ASSIST_OTEL=1 OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 \
     uv run --env-file .env --extra otel ops-assist investigate "Pourquoi le service est-il lent ?"
   ```

   **Ce que vous devez observer** : le rapport d'enquête s'affiche dans le terminal, et les spans sont envoyés en HTTP (OTLP) sur le port local `4318` de Jaeger.

3. **Inspecter la frise chronologique dans Jaeger** :
   - Ouvrez `http://127.0.0.1:16686` dans votre navigateur, sélectionnez le service `ops-assist` et cliquez sur *Find Traces*.
   - Ouvrez la trace `investigation` et dépliez les spans enfants `model_call` et `tool_call`.
   - Vérifiez que chaque `tool_call` affiche uniquement le nom de l'outil (`tool`) et son statut (`outcome`), et que chaque `model_call` affiche `agent`, `model` et les tokens disponibles, sans aucun texte de prompt ni de log.
   - Comparez la durée totale du span `investigation` à la somme des durées de ses spans enfants : vous verrez qu'elles ne sont pas strictement égales (du travail local s'exécute entre deux spans et, dans une architecture multi-outils ou multi-agents, plusieurs opérations peuvent se chevaucher en parallèle).

4. **Arrêter le serveur Jaeger local quand vous avez terminé** :

   ```bash
   docker compose -f docker-compose.otel.yaml down
   ```

   Avant d'exporter des traces en production, étudiez toujours les règles de conservation (durée de rétention) et de contrôle d'accès de votre collecteur.

## À retenir

- Une **trace** relie les opérations (**spans**) d'une même enquête sous un span parent `investigation`, ce qui permet d'isoler la durée et le statut de chaque appel de modèle (`model_call`) et d'outil (`tool_call`).
- **Zéro contenu dans les spans** : les questions, les arguments, les logs, les réponses et les messages d'exception ne doivent jamais être copiés dans les attributs ou événements de trace.
- Même réduites aux métadonnées (noms d'outils, modèles, volumes de tokens, durées), les traces révèlent le fonctionnement du système : leur export doit être explicite (`OPS_ASSIST_OTEL=1`) et leur stockage protégé.
