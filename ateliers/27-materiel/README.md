# Atelier 27 — Inspecter le matériel et estimer si un modèle local peut tourner

> **Cours** : chapitre 43, « CPU, GPU, TPU, NPU ».
> **Durée** : 25 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 43, on a vu pourquoi faire tourner un modèle d'IA demande à la fois assez de mémoire pour loger ses poids et assez de bande passante mémoire pour générer les tokens sans attendre. Dans cet atelier, vous allez inspecter les ressources de votre ordinateur avec `ops-assist doctor`, calculer la mémoire nécessaire pour des modèles de 3, 7 et 8 milliards de paramètres, puis modifier le seuil de mémoire dans le code pour observer comment le conseil de profil bascule entre `local` et `api`.

Voici les notions utilisées dans cet atelier :

- **Calcul séquentiel vs calcul parallèle** : un calcul **séquentiel** exécute des étapes qui dépendent chacune de la précédente (comme produire les tokens d'une réponse un par un). Un calcul **parallèle** découpe une opération en milliers de calculs indépendants exécutés simultanément (comme lire tout un prompt d'un coup). Les coûts de coordination et les étapes séquentielles empêchent d'accélérer tout un programme proportionnellement au nombre d'unités.
- **CPU, GPU, TPU, NPU** : quatre familles de puces dont les rôles se recouvrent en partie selon l'architecture et les pilotes logiciels :

| Puce | Rôle principal | Point fort |
|---|---|---|
| **CPU** | Processeur généraliste de l'ordinateur | Contrôle, branchements logiques (`if / else`) et tâches variées |
| **GPU** | Processeur graphique massivement parallèle | Calculs parallèles sur de grands tableaux de nombres (matrices) |
| **TPU** | Accélérateur spécialisé de centre de données | Opérations matricielles et tensorielles à très grand débit |
| **NPU** | Accélérateur neuronal intégré (portable, mobile) | Inférence locale à faible consommation électrique |

- **FLOPS vs bande passante mémoire** : les **FLOPS** mesurent le nombre théorique d'opérations à virgule flottante par seconde ; la **bande passante mémoire** mesure combien de gigaoctets par seconde peuvent circuler entre la mémoire et le processeur. Lorsqu'un modèle génère sa réponse token par token, il doit relire ses poids à chaque token : même un processeur très puissant en FLOPS passe son temps à attendre si la mémoire est lente.
- **Capacité mémoire vs vitesse** : la quantité de mémoire libre (RAM ou VRAM) indique si un modèle **tient** en mémoire, mais elle ne prédit jamais à quelle **vitesse** il répondra.

Vous travaillerez avec ce fichier :

| Fichier | Rôle |
|---|---|
| `src/ops_assist/doctor.py` | Les sondes matérielles hors ligne (`CPU`, `RAM`, `GPU`) et le calcul du profil recommandé |

## Étape 1 — Inspecter les ressources de votre poste

Depuis la racine du projet, lancez le diagnostic matériel :

```bash
uv run ops-assist doctor
```

Cette commande interroge votre système d'exploitation hors ligne, sans modifier votre configuration et sans télécharger de modèle.

**Ce que vous devez voir** (les chiffres et les noms dépendent de votre machine) :

```text
CPU: 6 logical CPUs; Intel(R) Core(TM) i7-8550U CPU @ 1.80GHz
RAM total bytes: 16773124096; available bytes: 10447319040
GPU: none; total bytes: None; free bytes: None
Accelerator: none; driver: unknown
Recommended profile: local — 4-bit weights need about 0.5–0.6 GB per billion parameters; a 7B model needs about 4.2 GB plus 2 GB runtime/context overhead (6.2 GB total). Measured free RAM: 10.45 GB. This may fit; speed and actual memory use vary.
```

Comment lire ces 5 lignes :

1. **CPU** : le nombre de processeurs logiques et le modèle détecté.
2. **RAM** : la mémoire vive totale et disponible, exprimée en octets (ici `16 773 124 096` octets, soit `16,77 Go` au total, et `10,45 Go` disponibles). Sur Linux, ces chiffres viennent de `/proc/meminfo`. Sur macOS, la RAM totale vient de `sysctl`, mais la RAM disponible n'est pas mesurée et affiche `unknown`.
3. **GPU et Accelerator** : si l'outil `nvidia-smi` est présent, la mémoire GPU libre est mesurée avec un délai maximum de 2 secondes. Sur un Mac Apple Silicon, le GPU partage une **mémoire unifiée** avec le CPU. Si `GPU: none` s'affiche, cela veut seulement dire qu'aucun outil `nvidia-smi` ou `rocm-smi` n'a été détecté : cela ne prouve pas l'absence d'une puce graphique intégrée.
4. **Recommended profile** : le conseil (`local` ou `api`) et son explication. Tout champ non mesurable affiche `unknown` avec sa raison.

## Étape 2 — Obtenir le diagnostic en JSON et vérifier le calcul de mémoire

Pour qu'un script ou un outil puisse lire ces mesures, relancez la commande avec `--json` :

```bash
uv run ops-assist doctor --json
```

Cette commande renvoie exactement les mêmes observations sous forme d'objet JSON structuré.

**Ce que vous devez voir** :

```text
{
  "cpu": {
    "count": 6,
    "model": "Intel(R) Core(TM) i7-8550U CPU @ 1.80GHz"
  },
  "ram": {
    "total_bytes": 16773124096,
    "available_bytes": 10633519104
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
    "reason": "4-bit weights need about 0.5–0.6 GB per billion parameters; a 7B model needs about 4.2 GB plus 2 GB runtime/context overhead (6.2 GB total). Measured free RAM: 10.63 GB. This may fit; speed and actual memory use vary."
  }
}
```

Voici la règle de calcul utilisée par `doctor` pour estimer la mémoire d'un modèle quantifié en **4 bits** :

$$\text{Mémoire estimée} \approx (\text{Milliards de paramètres} \times 0{,}5 \text{ à } 0{,}6\text{ Go}) + 2\text{ Go (moteur et contexte)}$$

Comparez trois tailles de modèles courantes avec cette formule :

| Taille du modèle | Poids en 4 bits (`0,5` à `0,6 Go / B`) | Marge moteur + contexte | Total à prévoir | Tient dans `10,45 Go` de RAM libre ? |
|---|---|---|---|---|
| **3 milliards (3B)** | `1,5` à `1,8 Go` | `+ 2,0 Go` | **`3,5` à `3,8 Go`** | Oui, avec une marge confortable |
| **7 milliards (7B)** *(seuil de `doctor`)* | `3,5` à `4,2 Go` | `+ 2,0 Go` | **`5,5` à `6,2 Go`** | Oui (`6,2 Go <= 10,45 Go`), mais sur CPU la génération sera lente |
| **8 milliards (8B)** *(ex. `qwen3:8b`)* | `4,0` à `4,8 Go` | `+ 2,0 Go` | **`6,0` à `6,8 Go`** | Oui de justesse, à condition de ne pas ouvrir une immense fenêtre de contexte |

Attention aux limites de cette règle :

- `doctor` compare son seuil de `6,2 Go` à la mémoire GPU libre (s'il détecte un GPU dédié) ou, à défaut, à la RAM disponible. Si la mémoire est inconnue (comme sur macOS) ou inférieure à `6,2 Go`, il recommande prudemment `api`.
- Cette estimation ne garantit ni une vitesse utilisable, ni la compatibilité logicielle, ni que le modèle configuré dans votre profil aura exactement cette taille.

## Étape 3 — Modifier le seuil de mémoire et observer le changement de conseil

Ouvrez `src/ops_assist/doctor.py` dans un éditeur de texte et repérez la ligne 192 :

```python
    # 7B at 0.6 GB/B plus 2 GB for runtime and context, in decimal bytes.
    required = 6_200_000_000
```

Simulons l'exigence d'un grand modèle de 70 milliards de paramètres en 4 bits (environ `44 Go` au total). Remplacez `6_200_000_000` par `44_000_000_000`, enregistrez le fichier, puis relancez :

```bash
uv run ops-assist doctor
```

**Ce que vous devez voir** : si votre machine a moins de 44 Go de RAM ou de VRAM libre, la dernière ligne change et recommande désormais `Recommended profile: api`, suivie de la phrase `The estimate does not establish a fit; use an API profile.`.

Remettez le fichier dans son état d'origine :

```bash
git restore src/ops_assist/doctor.py
```

Puis affichez la liste des profils disponibles pour voir comment `local` et `api` sont définis :

```bash
uv run ops-assist profile --list
```

**Ce que vous devez voir** :

```text
local: Ollama running locally with a tool-capable model. (location: local; residency: Data stays on the configured local host.; requires: none; missing: none)
gemini: Gemini hosted models with a fallback. (location: managed API; residency: Depends on provider and account settings.; requires: GEMINI_API_KEY; missing: GEMINI_API_KEY)
api: Alias of the gemini profile, retained for existing workshops. (location: managed API; residency: Depends on provider and account settings.; requires: GEMINI_API_KEY; missing: GEMINI_API_KEY)
…
```

## Vérifier que vous avez réussi

- [ ] Vous avez exécuté `uv run ops-assist doctor` et `uv run ops-assist doctor --json` et identifié votre CPU, votre RAM et l'état du GPU.
- [ ] Vous savez estimer la mémoire requise en 4 bits pour un modèle de 3B, 7B ou 8B avec `2 Go` de marge.
- [ ] Vous avez modifié `required` dans `src/ops_assist/doctor.py`, observé le basculement du conseil vers `api`, puis rétabli le fichier.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |
| `available_bytes: "unknown ..."` sur macOS | C'est normal : macOS ne fournit pas un compteur simple de mémoire disponible comparable à `MemAvailable` sous Linux ; `doctor` recommande alors `api` par prudence |
| Le conseil reste sur `api` à la fin de l'atelier | Lancez `git restore src/ops_assist/doctor.py` pour rétablir le seuil de `6_200_000_000` octets |

## Pour aller plus loin (facultatif)

- **Inspecter un serveur Ollama actif** : si Ollama tourne sur votre poste, vous pouvez lancer `uv run ops-assist doctor --ollama`. Le champ `ollama` indiquera quels modèles sont actuellement chargés en mémoire et s'ils résident sur `CPU`, `GPU` ou `CPU/GPU`.
- **Lecture classique sur les accélérateurs** : consultez l'article de Norman P. Jouppi et al., *« In-Datacenter Performance Analysis of a Tensor Processing Unit »* (2017, `https://arxiv.org/abs/1704.04760`), qui montre comment la bande passante mémoire et l'intensité arithmétique déterminent si un modèle est limité par la mémoire ou par le calcul.

## À retenir

- Un **CPU** gère le contrôle et les tâches séquentielles, tandis qu'un **GPU**, **TPU** ou **NPU** accélère les calculs matriciels parallèles — mais la génération token par token reste souvent limitée par la **bande passante mémoire**.
- En quantification **4 bits**, comptez environ **0,5 à 0,6 Go par milliard de paramètres**, plus **2 Go** pour le moteur et le contexte (soit environ `6,2 Go` pour un modèle 7B).
- Avoir assez de RAM ou de VRAM permet au modèle de **tenir en mémoire**, mais ne garantit jamais sa **vitesse** d'exécution.
