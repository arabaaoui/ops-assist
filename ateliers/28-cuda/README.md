# Atelier 28 — Inspecter le matériel et la pile d'accélération GPU

> **Cours** : chapitre 44, « Ce que fait CUDA ».
> **Durée** : 30 à 40 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais pour le parcours principal ; un serveur Ollama local est proposé en option.

## Ce que vous allez faire

Au chapitre 44, on a vu qu'un **GPU** (processeur graphique) accélère l'entraînement et l'inférence des modèles parce qu'il exécute en parallèle un très grand nombre de multiplications de matrices. Mais posséder une carte graphique ne suffit pas : toute une pile logicielle doit relier votre programme Python au matériel :

```text
[ Application : ops-assist / serveur de modèle ]
                       │
[ Framework : exécute les tenseurs et leurs opérations ]
                       │
[ Bibliothèques de kernels optimisés : cuBLAS (algèbre linéaire), cuDNN (réseaux de neurones) ]
                       │
[ Runtime (ex. CUDA Runtime) : lance les calculs et gère la mémoire ]
                       │
[ Pilote (Driver) : fait communiquer le système d'exploitation avec la carte ]
                       │
[ Matériel : GPU / accélérateur et sa mémoire VRAM ]
```

Quelques repères essentiels avant de lancer le diagnostic :

- Un **kernel** est une fonction exécutée directement sur l'accélérateur pour traiter les données en parallèle.
- **CUDA** réunit les outils et le runtime pour programmer les GPU NVIDIA, complétés par **cuBLAS** (multiplications de matrices et algèbre linéaire) et **cuDNN** (primitives pour réseaux de neurones).
- **Les autres piles** : **ROCm** cible les GPU AMD, **Metal** cible les puces Apple Silicon (à mémoire unifiée entre CPU et GPU), et **oneAPI** cible le matériel Intel. **XLA** est un compilateur de calculs qui cible différentes architectures (notamment les **TPU**), et **Triton** aide à écrire des kernels optimisés pour les accélérateurs pris en charge. Ces solutions ne sont pas interchangeables sans vérifier la compatibilité du matériel et des versions logicielles.
- **Ce qui limite la vitesse** : outre la puissance de calcul, la taille de la mémoire disponible, le transfert des données entre la mémoire centrale (RAM) et la carte (VRAM), ainsi que le type numérique (16 bits, 8 bits, 4 bits) influencent directement le débit.

Dans cet atelier, vous allez inspecter votre machine hors ligne avec `ops-assist doctor`, lire sa sortie JSON, vérifier les différents cas matériels par les tests simulés, puis modifier le seuil mémoire du diagnostic pour observer son effet.

| Fichier | Rôle |
|---|---|
| `src/ops_assist/doctor.py` | Les sondes matérielles hors ligne et le calcul du profil recommandé |
| `tests/test_doctor.py` | Les 15 tests simulés (CUDA, ROCm, Metal, pannes de sonde et placement Ollama) |

## Étape 1 — Lancer le diagnostic matériel hors ligne

Depuis la racine du projet, inspectez le processeur, la mémoire et l'accélérateur de votre poste sans ouvrir aucune connexion réseau :

```bash
uv run ops-assist doctor
```

**Ce que vous devez voir** :

```text
CPU: 6 logical CPUs; Intel(R) Core(TM) i7-8550U CPU @ 1.80GHz
RAM total bytes: 16773124096; available bytes: 10477527040
GPU: none; total bytes: None; free bytes: None
Accelerator: none; driver: unknown
Recommended profile: local — 4-bit weights need about 0.5–0.6 GB per billion parameters; a 7B model needs about 4.2 GB plus 2 GB runtime/context overhead (6.2 GB total). Measured free RAM: 10.48 GB. This may fit; speed and actual memory use vary.
```

(Les chiffres exacts de CPU, de RAM et de GPU dépendent de votre ordinateur.)

Comment interpréter chaque ligne et ses limites :

- **Accelerator: `CUDA`, `ROCm`, `Metal`, `none` ou `unknown`** :
  - `CUDA` indique ici que l'outil `nvidia-smi` est présent et renvoie une version de pilote valide. **Attention** : la présence du pilote ne prouve pas que le runtime CUDA, `cuBLAS` ou `cuDNN` sont installés et compatibles avec votre framework.
  - `Metal` est détecté sur macOS avec puce Apple Silicon (`arm64`) ; d'autres configurations peuvent ne pas être reconnues.
  - `ROCm` est détecté via la commande `rocm-smi` : l'absence de cet outil ne prouve pas qu'aucune carte AMD n'est présente dans la machine.
  - Toute erreur ou dépassement du délai de 2 secondes devient `unknown`.
- **Recommended profile** : `doctor` estime qu'un modèle de 7 milliards de paramètres quantifié en 4 bits demande environ 0,5 à 0,6 Go par milliard de paramètres (soit 4,2 Go) plus 2 Go pour le runtime et le contexte (**6,2 Go au total**). Il compare ce besoin à la mémoire libre mesurée, mais ce conseil reste une simple estimation.

## Étape 2 — Inspecter la sortie structurée en JSON

Affichez les mêmes informations au format JSON, toujours sans modèle ni connexion réseau :

```bash
uv run ops-assist doctor --json
```

**Ce que vous devez voir** (les chiffres dépendent de votre machine) :

```text
{
  "cpu": {
    "count": 6,
    "model": "Intel(R) Core(TM) i7-8550U CPU @ 1.80GHz"
  },
  "ram": {
    "total_bytes": 16773124096,
    "available_bytes": 10462564352
  },
  "gpu": {
    "status": "none",
    "name": "none",
    "total_bytes": null,
    "free_bytes": null
  },
  "accelerator": {
    "backend": "none",
    "version": "unknown"
  },
  "ollama": "disabled",
  "advice": {
    "profile": "local",
    "reason": "4-bit weights need about 0.5–0.6 GB per billion parameters; a 7B model needs about 4.2 GB plus 2 GB runtime/context overhead (6.2 GB total). Measured free RAM: 10.46 GB. This may fit; speed and actual memory use vary."
  }
}
```

Observez les champs `accelerator` (`backend` et `version`) et `"ollama": "disabled"` : par défaut, `doctor` n'ouvre aucun socket réseau, même vers votre propre machine.

## Étape 3 — Vérifier les cas GPU et le placement mémoire par les tests simulés

Même si votre ordinateur n'a pas de GPU NVIDIA, AMD ou Apple Silicon, les tests unitaires de `tests/test_doctor.py` simulent toutes ces configurations sans lancer de processus externe ni ouvrir de socket :

```bash
OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest tests/test_doctor.py -q
```

**Ce que vous devez voir** :

```text
...............                                                          [100%]
15 passed in …s
```

Ouvrez ou affichez la fonction `_ollama_models` dans `src/ops_assist/doctor.py` (lignes 143 à 162) :

```bash
grep -n -E -A 20 "def _ollama_models" src/ops_assist/doctor.py
```

**Ce que vous devez voir** : le calcul du placement `device` à partir de la taille totale du modèle en mémoire (`size`) et de la part placée en mémoire vidéo (`size_vram`) :

- si `size_vram == 0`, le modèle tourne entièrement sur `CPU` ;
- si `size_vram == size`, le modèle tient entièrement sur `GPU` ;
- si `0 < size_vram < size` — par exemple pour un modèle de taille `100` dont `size_vram` vaut `25` — seule une fraction des couches tient en VRAM et le reste déborde en RAM centrale : le placement affiché est alors **`CPU/GPU`**, ce qui ralentit fortement l'inférence à cause des transferts constants entre CPU et GPU.

## Étape 4 — Modifier le seuil mémoire dans `doctor.py` et observer le changement de conseil

Par défaut, `src/ops_assist/doctor.py` évalue si votre machine peut accueillir un modèle 7B en 4 bits (`required = 6_200_000_000`, soit 6,2 Go à la ligne 192). Que recommanderait l'outil si vous vouliez faire tourner un grand modèle 70B demandant 62 Go de mémoire libre ?

Ouvrez `src/ops_assist/doctor.py` dans votre éditeur de texte. À la ligne 192, remplacez :

```python
required = 6_200_000_000
```

par :

```python
required = 62_000_000_000
```

Enregistrez le fichier, puis relancez le diagnostic :

```bash
uv run ops-assist doctor
```

**Ce que vous devez voir** : sur une machine disposant de moins de 62 Go de mémoire libre, la dernière ligne bascule de `Recommended profile: local` à `Recommended profile: api` et la phrase finale devient `The estimate does not establish a fit; use an API profile.`.

Remettez `src/ops_assist/doctor.py` dans son état d'origine :

```bash
git restore src/ops_assist/doctor.py
```

Relancez `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest tests/test_doctor.py -q` : les 15 tests doivent passer.

## Vérifier que vous avez réussi

- [ ] Vous savez replacer dans l'ordre : application, framework, bibliothèques (`cuBLAS`, `cuDNN`), runtime, pilote et matériel.
- [ ] Vous savez expliquer pourquoi la présence d'un pilote (`nvidia-smi`) ne garantit pas que les bibliothèques CUDA sont installées et compatibles.
- [ ] Vous savez déduire que `size = 100` et `size_vram = 25` donnent un placement partagé `CPU/GPU`.
- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest tests/test_doctor.py -q` affiche `15 passed`.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `1 failed` ou plus dans `test_doctor.py` | Restaurez le fichier modifié à l'étape 4 avec `git restore src/ops_assist/doctor.py` |
| `Ollama: unknown (ConnectionRefusedError...)` avec `--ollama` | Le serveur Ollama local n'est pas démarré : utilisez `uv run ops-assist doctor` sans `--ollama` |
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |

## Pour aller plus loin : inspecter un modèle chargé dans Ollama (facultatif)

Si un serveur Ollama local est déjà installé et démarré sur votre poste avec un modèle chargé en mémoire, vous pouvez comparer la sortie d'Ollama et celle de la sonde `--ollama` :

```bash
ollama ps
uv run ops-assist doctor --ollama
```

**Ce que vous devez voir** : `ollama ps` affiche les modèles actuellement chargés et leur répartition mémoire. `uv run ops-assist doctor --ollama` ajoute une ligne `Ollama:` contenant, pour chaque modèle chargé, son `name`, son `device` (`CPU`, `GPU` ou `CPU/GPU`), `size` et `size_vram`. Si aucun modèle n'est chargé, la liste est vide (`[]`) ; si Ollama est arrêté, la ligne indique `unknown`. Cette sonde interroge uniquement `127.0.0.1:11434` avec un délai de 2 secondes, sans redirection, sans téléchargement et sans lancer d'inférence.

## À retenir

- **Une pile complète du matériel à l'application** : un GPU ne sert à rien sans son pilote, son runtime (comme CUDA, ROCm ou Metal) et ses bibliothèques de kernels optimisés (`cuBLAS`, `cuDNN`), qui ne sont pas interchangeables d'un matériel à l'autre.
- **Un pilote détecté n'est pas une pile complète** : `nvidia-smi` ou `rocm-smi` renseigne sur le pilote et la mémoire libre, mais ne prouve pas que le framework dispose des bibliothèques compatibles.
- **La mémoire libre dicte le placement** : selon la part du modèle qui tient en VRAM (`size_vram` comparé à `size`), l'exécution se fait sur `GPU`, sur `CPU` ou à cheval sur `CPU/GPU` avec un coût de transfert élevé.
