# Atelier 00 — Préparer son poste

> **Durée** : 15 à 20 minutes, une seule fois pour toute la formation.
> **Il vous faut** : un ordinateur avec un accès à Internet, le temps de l'installation.
> **Ensuite** : tous les ateliers fonctionnent sans réseau, sans modèle d'IA et sans frais, sauf mention contraire.

## Ce que vous allez faire

Les ateliers se font dans un **terminal** : une fenêtre où l'on tape des commandes au lieu de cliquer. Vous allez installer deux outils, récupérer le projet `ops-assist`, l'agent fil rouge de la formation, puis vérifier que tout fonctionne.

- **Git** récupère le code du projet et permet de revenir en arrière si vous modifiez un fichier par erreur.
- **uv** installe la bonne version de Python et toutes les bibliothèques du projet, dans un dossier à part, sans toucher au reste de votre ordinateur.

## Étape 1 — Ouvrir un terminal

- **macOS** : ouvrez l'application *Terminal* (dans *Applications > Utilitaires*).
- **Linux** : ouvrez l'application *Terminal* de votre bureau.
- **Windows** : installez WSL, qui fait tourner un Linux dans Windows. Ouvrez *PowerShell* en tant qu'administrateur, tapez `wsl --install`, redémarrez, puis ouvrez l'application *Ubuntu*. Toutes les commandes des ateliers se tapent ensuite dans cette fenêtre Ubuntu.

Dans les ateliers, un bloc gris comme celui-ci contient une commande à taper, puis à valider avec la touche Entrée :

```bash
echo "bonjour"
```

**Ce que vous devez voir** : le terminal répond `bonjour` sur la ligne suivante.

## Étape 2 — Installer Git et uv

Vérifiez d'abord si Git est déjà là :

```bash
git --version
```

**Ce que vous devez voir** : une ligne comme `git version 2.43.0`. Si le terminal répond `command not found`, installez Git : sous Ubuntu ou WSL, `sudo apt install git` ; sous macOS, la commande `git --version` propose elle-même de l'installer.

Installez ensuite uv :

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Fermez le terminal, rouvrez-le, puis vérifiez :

```bash
uv --version
```

**Ce que vous devez voir** : une ligne comme `uv 0.9.24`. Le numéro peut être plus récent.

## Étape 3 — Récupérer le projet

```bash
git clone https://github.com/arabaaoui/ops-assist.git
cd ops-assist
```

La première commande copie le projet dans un dossier `ops-assist`. La seconde vous place dans ce dossier. **Toutes les commandes des ateliers se tapent depuis ce dossier**, qu'on appelle la racine du projet. Si vous rouvrez un terminal plus tard, retournez-y avec `cd ops-assist`.

## Étape 4 — Installer les dépendances

```bash
uv sync
```

Cette commande télécharge Python 3.12 si besoin, puis les bibliothèques du projet. Elle prend une à trois minutes la première fois, et quelques secondes ensuite.

**Ce que vous devez voir** : des lignes qui défilent, dont une qui commence par `Installed`, suivie du nombre de bibliothèques installées, puis la liste de ces bibliothèques, chacune précédée d'un `+`.

## Vérifier que vous avez réussi

```bash
uv run ops-assist --help
```

`uv run` lance une commande avec le Python et les bibliothèques du projet. **Ce que vous devez voir** : le début de l'aide, qui liste les commandes disponibles :

```text
usage: ops-assist [-h]
                  {new-agent,redteam,injection-defense-demo,...,triage,memory,feedback,knowledge,investigate}
```

Si vous voyez cette liste, votre poste est prêt. Vous pouvez passer à l'[atelier 01](../01-premier-appel/README.md).

## Si ça ne marche pas

| Ce que vous voyez | Ce que cela veut dire | Que faire |
|---|---|---|
| `uv: command not found` juste après l'installation | Le terminal n'a pas encore pris en compte le nouvel outil | Fermez et rouvrez le terminal |
| `fatal: destination path 'ops-assist' already exists` | Le projet est déjà récupéré | Tapez simplement `cd ops-assist` |
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet | Tapez `cd ops-assist`, puis relancez |
| Une erreur de réseau pendant `uv sync` | Le téléchargement a été coupé | Relancez `uv sync` : il reprend où il s'était arrêté |

## Si vous modifiez un fichier par erreur

Les ateliers vous font parfois modifier un fichier. Pour revenir à la version d'origine d'un fichier :

```bash
git restore chemin/du/fichier
```

Et pour voir la liste des fichiers que vous avez modifiés : `git status`.
