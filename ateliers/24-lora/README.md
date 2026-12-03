# Atelier 24 — Préparer un jeu de données et évaluer une adaptation LoRA

> **Cours** : chapitre 40, « LoRA ».
> **Durée** : 35 à 45 minutes, plus 20 minutes pour le carnet GPU facultatif.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais pour le parcours principal ; un environnement GPU en ligne (comme Google Colab) est proposé en option à la fin.

## Ce que vous allez faire

Au chapitre 40, on a vu comment adapter un modèle préentraîné (qui contient des poids appris sur un très grand corpus) à une tâche spécialisée grâce au **fine-tuning** (réentraînement ciblé sur des exemples étiquetés), sans avoir à modifier des milliards de paramètres :

- **LoRA** (*Low-Rank Adaptation*) gèle les poids du modèle de base et apprend uniquement de petites matrices de **faible rang** (*rank*) dont le produit forme une correction ajoutée à certaines couches.
- **Le rang (*rank*)** règle la taille de ces matrices : un rang plus élevé entraîne davantage de paramètres, coûte plus cher en mémoire et en calcul et peut capter plus de détails, sans garantir de meilleurs résultats (surtout si le jeu d'exemples est petit). Les adaptateurs LoRA obtenus restent beaucoup plus légers que le modèle complet.
- **QLoRA et la quantification** : la **quantification** compresse les poids du modèle de base sur moins de bits (par exemple 4 bits au lieu de 16), ce qui réduit fortement la mémoire nécessaire mais peut modifier légèrement la précision numérique. **QLoRA** garde ce modèle de base quantifié en mémoire et entraîne des adaptateurs LoRA par-dessus.
- **Le *merge* (fusion)** : une fois l'entraînement terminé, on peut fusionner la correction LoRA directement dans les poids du modèle de base. Cela simplifie le déploiement, mais produit un nouvel artefact aussi volumineux que le modèle entier : conservez toujours le modèle original et vérifiez les effets numériques de la fusion, en particulier après quantification.
- **Les licences** : un modèle dont les poids sont téléchargeables (*open weights*) n'est pas forcément libre de tout usage. Avant toute diffusion ou usage commercial, vérifiez les licences du modèle de base, des données d'entraînement et des bibliothèques.

```mermaid
flowchart TD
    B["Modèle de base<br/>poids gelés, éventuellement quantifiés (QLoRA)"] --> L["+ adaptateur LoRA<br/>matrices de faible rang r, léger"]
    L -.->|"facultatif : merge"| N["Nouveau modèle complet<br/>volumineux"]
```

Dans cet atelier, vous n'allez pas lancer d'entraînement sur votre poste : vous allez générer hors ligne un jeu fictif de classification d'alertes, vérifier sa structure, modifier son générateur, puis repérer un piège classique d'évaluation — la **fuite entre entraînement et test** — avant de concevoir un protocole rigoureux.

| Fichier | Rôle |
|---|---|
| `ateliers/24-lora/alerts.json` | Les 7 alertes fictives dédiées à cet atelier |
| `ateliers/24-lora/make_dataset.py` | Le script qui génère les partitions `train` et `test` |
| `tests/test_lora_dataset.py` | Les tests hors ligne de déterminisme et de séparation du jeu |
| `ateliers/24-lora/lora_alert_classifier.ipynb` | Le carnet Jupyter facultatif pour tester LoRA sur un GPU en ligne |

## Étape 1 — Générer et inspecter le jeu de classification

Depuis la racine du projet, générez le fichier JSON du jeu de données dans `/tmp/ops-assist-alerts.json`, puis affichez ses 40 premières lignes :

```bash
python3 ateliers/24-lora/make_dataset.py > /tmp/ops-assist-alerts.json
python3 -m json.tool /tmp/ops-assist-alerts.json | head -40
```

La première commande exécute le générateur hors ligne et enregistre sa sortie dans `/tmp/ops-assist-alerts.json`. La seconde met en forme le JSON et affiche le début du fichier.

**Ce que vous devez voir** :

```text
{
    "train": [
        {
            "text": "Alert HttpErrorsHigh on atlas-gateway: Request failures exceed the normal threshold.",
            "label": "http_errors"
        },
        {
            "text": "Service atlas-gateway reports HttpErrorsHigh. Details: Request failures exceed the normal threshold.",
            "label": "http_errors"
        },
        {
            "text": "Observation for atlas-gateway: HttpErrorsHigh; Request failures exceed the normal threshold.",
            "label": "http_errors"
        },
        {
            "text": "Alert ErrorRateElevated on beacon-worker: Job responses show an elevated error rate.",
            "label": "http_errors"
        },
        {
            "text": "Service beacon-worker reports ErrorRateElevated. Details: Job responses show an elevated error rate.",
            "label": "http_errors"
        },
        {
            "text": "Observation for beacon-worker: ErrorRateElevated; Job responses show an elevated error rate.",
            "label": "http_errors"
        },
        {
            "text": "Alert MemoryLookupMissHigh on comet-memory: Lookup misses increased during the morning window.",
            "label": "cache_misses"
        },
        {
            "text": "Service comet-memory reports MemoryLookupMissHigh. Details: Lookup misses increased during the morning window.",
            "label": "cache_misses"
        },
        {
            "text": "Observation for comet-memory: MemoryLookupMissHigh; Lookup misses increased during the morning window.",
            "label": "cache_misses"
        },
        {
            "text": "Alert TLSHandshakeFailuresHigh on delta-edge: Secure connection handshakes are failing repeatedly.",
```

Chaque exemple contient deux champs : `text` (la phrase décrivant l'alerte) et `label` (la catégorie à prédire, comme `http_errors` ou `cache_misses`).

## Étape 2 — Compter les exemples et les classes

Comptez combien d'exemples contiennent les partitions d'entraînement (`train`) et de test (`test`), et listez les classes présentes :

```bash
python3 -c 'import json; d=json.load(open("/tmp/ops-assist-alerts.json")); print({k: len(v) for k,v in d.items()}); print(sorted({x["label"] for x in d["test"]}))'
```

**Ce que vous devez voir** :

```text
{'train': 21, 'test': 7}
['cache_misses', 'disk_usage', 'http_errors', 'latency', 'tls_failures']
```

Il y a **21 exemples d'entraînement**, **7 exemples de test** et **5 classes**. Pour comprendre d'où viennent ces chiffres, affichez le script générateur et le fichier source :

```bash
cat ateliers/24-lora/alerts.json
cat ateliers/24-lora/make_dataset.py
```

**Ce que vous devez voir** : les 7 alertes fictives de `alerts.json` (totalement séparées des incidents d'évaluation d'`ops-assist`), et dans `make_dataset.py`, les 3 gabarits de phrases `TRAIN_TEMPLATES` ($7 \times 3 = 21$ exemples dans `train`) et l'unique gabarit `TEST_TEMPLATE` ($7 \times 1 = 7$ exemples dans `test`).

## Étape 3 — Vérifier le jeu et repérer la fuite entre partitions

Lancez les tests unitaires du jeu de données :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_lora_dataset.py
```

**Ce que vous devez voir** :

```text
...                                                                      [100%]
3 passed in …s
```

Ces trois tests vérifient que la génération est déterministe, qu'aucun service des incidents d'évaluation d'`ops-assist` n'y apparaît, et qu'aucune phrase exacte de `train` ne se retrouve dans `test`.

Mais regardez de plus près `make_dataset.py` : **pourquoi ce découpage contient-il quand même une fuite d'information (*data leakage*) ?**

- Pour chacune des 7 alertes de `alerts.json`, le même nom d'alerte (`HttpErrorsHigh`), le même service (`atlas-gateway`) et le même résumé (`Request failures exceed the normal threshold.`) sont utilisés à la fois dans `train` et dans `test`, simplement habillés avec un gabarit de phrase différent.
- Un modèle évalué sur ce jeu `test` prouve seulement qu'il reconnaît une **reformulation** des mêmes alertes, pas qu'il sait généraliser à un nouvel incident ou à un nouveau service inconnu.

## Étape 4 — Modifier un gabarit dans `make_dataset.py` et observer l'effet

Vérifions comment `make_dataset.py` construit la partition d'entraînement. Ouvrez `ateliers/24-lora/make_dataset.py` dans votre éditeur de texte. Dans `TRAIN_TEMPLATES` (lignes 15 à 19), ajoutez un quatrième gabarit de phrase :

```python
TRAIN_TEMPLATES = (
    "Alert {name} on {service}: {summary}",
    "Service {service} reports {name}. Details: {summary}",
    "Observation for {service}: {name}; {summary}",
    "[{service}] {name} - {summary}",
)
```

Enregistrez le fichier, régénérez `/tmp/ops-assist-alerts.json`, puis recomptez les exemples :

```bash
python3 ateliers/24-lora/make_dataset.py > /tmp/ops-assist-alerts.json
python3 -c 'import json; d=json.load(open("/tmp/ops-assist-alerts.json")); print({k: len(v) for k,v in d.items()}); print(sorted({x["label"] for x in d["test"]}))'
```

**Ce que vous devez voir** : le compteur `'train'` passe de `21` à `28` ($7 \times 4$), tandis que `'test'` reste à `7`.

Remettez `ateliers/24-lora/make_dataset.py` dans son état d'origine et régénérez le fichier de départ :

```bash
git restore ateliers/24-lora/make_dataset.py
python3 ateliers/24-lora/make_dataset.py > /tmp/ops-assist-alerts.json
```

Relancez `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_lora_dataset.py` : les 3 tests passent à nouveau.

## Étape 5 — Concevoir un protocole d'évaluation sans fuite

Avant d'entraîner un adaptateur LoRA en vrai, posez par écrit les quatre règles d'une expérience honnête :

1. **Découper par incident ou par service entier** : réservez des incidents et des services complets au jeu de test, pour qu'aucun résumé ni nom de service du test n'ait été vu pendant l'entraînement.
2. **Choisir une métrique par classe** : sur 5 classes qui peuvent être déséquilibrées, la précision globale (*accuracy*) ne suffit pas ; mesurez la précision, le rappel ou le score F1 classe par classe, et examinez la matrice des erreurs.
3. **Comparer sur le même jeu de test à un modèle sans entraînement (*zéro-shot*)** : interrogez d'abord un modèle généraliste sans fine-tuning (en passant par LiteLLM pour garder le fournisseur configurable) sur exactement le même jeu de test avant de conclure qu'un entraînement LoRA vaut son coût de maintenance.
4. **Documenter la décision** : lisez la [décision sur le fine-tuning](../../docs/decisions/0002-no-fine-tuning.md) du projet `ops-assist`, qui explique pourquoi l'agent privilégie prompts, outils et RAG tant qu'un besoin mesuré ne justifie pas d'entraîner et maintenir un modèle.

## Vérifier que vous avez réussi

- [ ] `/tmp/ops-assist-alerts.json` contient 21 exemples dans `train`, 7 dans `test`, et 5 classes.
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_lora_dataset.py` affiche `3 passed`.
- [ ] Vous savez expliquer le rôle du rang dans LoRA, l'intérêt mémoire de la quantification dans QLoRA, et pourquoi ce petit jeu mesure la reformulation plutôt que la généralisation.
- [ ] Vous avez modifié `make_dataset.py`, observé le passage à 28 exemples d'entraînement, puis restauré le fichier.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `FileNotFoundError: ... /tmp/ops-assist-alerts.json` | Lancez d'abord la première commande de l'étape 1 pour générer le fichier |
| `AssertionError: assert 28 == 21` dans `test_lora_dataset.py` | Restaurez `make_dataset.py` avec `git restore ateliers/24-lora/make_dataset.py` |
| `SyntaxError` dans `make_dataset.py` | Vérifiez les virgules et guillemets, ou lancez `git restore ateliers/24-lora/make_dataset.py` |

## Pour aller plus loin : parcours sur GPU avec le carnet Jupyter (facultatif)

Le carnet `ateliers/24-lora/lora_alert_classifier.ipynb` permet d'exécuter un vrai entraînement LoRA dans un environnement GPU gratuit en ligne, par exemple Google Colab avec un GPU T4 (ce carnet télécharge des paquets et un modèle, il nécessite donc le réseau) :

1. Ouvrez `ateliers/24-lora/lora_alert_classifier.ipynb` dans Google Colab et activez l'exécution sur GPU T4.
2. Les premières cellules installent des versions épinglées de `transformers`, `peft`, `datasets` et `accelerate`, récupèrent ce dépôt pour appeler `make_dataset.py`, puis affinent le modèle `distilbert-base-uncased` avec LoRA (rang `8`, appliqué aux couches d'attention `q_lin` et `v_lin`).
3. Observez la très faible proportion de paramètres entraînables affichée par `peft` et notez la précision obtenue sur le jeu de test.
4. Une dernière cellule facultative compare ce score à un modèle généraliste interrogé en zéro-shot via LiteLLM : elle lit votre clé d'API dans les secrets de l'environnement Colab, sans jamais l'écrire dans le carnet.

Gardez un œil critique sur les deux scores obtenus : comme le jeu de test reformule les mêmes alertes que l'entraînement, ces chiffres illustrent la mécanique de LoRA mais ne mesurent pas la généralisation à des incidents inconnus. Hors ligne, les tests du dépôt (`uv run pytest -q tests/test_lora_notebook.py`) vérifient que le carnet est valide, que ses sorties sont vides, que ses versions sont épinglées et qu'il ne contient aucun secret.

## À retenir

- **LoRA et QLoRA réduisent le coût d'adaptation** : LoRA n'entraîne que des matrices de faible rang sans modifier les poids de base, et QLoRA y ajoute la quantification du modèle de base pour économiser la mémoire GPU.
- **Attention aux fuites d'évaluation** : si les mêmes alertes ou incidents apparaissent sous des formulations différentes dans `train` et `test`, le score mesure la mémorisation et non la généralisation ; découpez toujours par incident entier.
- **Comparer et vérifier avant de diffuser** : comparez toujours LoRA à une approche zéro-shot configurable sur le même test, vérifiez les effets d'un éventuel *merge*, et contrôlez les licences du modèle et des données.
