# Atelier 36b — Encadrer des agents de code dans une usine agentique

> **Cours** : chapitre 55, « Le cycle de développement agentique » ; chapitre 56, « L'usine agentique ».
> **Durée** : 35 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Aux chapitres 55 et 56, on a vu comment organiser le travail lorsque plusieurs agents produisent ou modifient du code : sans cadre strict, un agent peut oublier un cas particulier, casser une fonction existante, ou même modifier les tests pour faire croire qu'il a réussi !

Une **usine agentique** encadre chaque tentative par une chaîne de contrôles :

- **La spécification** décrit ce qui est attendu avant de coder : ici, quatre opérations de calcul (`add`, `sub`, `mul`, `safe_div`) dans un fichier `calc.py`, dont le refus de la division par zéro (`ValueError`).
- **La file de tâches et les verrous** : la file contient les tâches à traiter. Un agent pose un **verrou** (`<tache>.lock`) pour réserver une tâche : aucun autre agent ne peut la réserver en même temps.
- **L'espace de travail isolé** : chaque tentative travaille dans un dossier séparé, copié depuis le dépôt commun.
- **L'oracle** (`verification.py`) : une vérification automatique qui répond « réussi » ou « échoué » pour chaque tâche, et rejoue aussi les tâches déjà fusionnées pour détecter toute régression. Attention : si les exemples de l'oracle sont trop faibles, ils laisseront passer une mauvaise réponse.
- **Le relecteur indépendant** (`review`) : un contrôle qui examine les changements proposés et refuse toute tentative qui modifie les vérifications (`verification.py`) ou sort du périmètre strict de la fonction demandée.
- **L'accord humain et les budgets** : même après l'oracle et le relecteur, l'accord d'un humain précède toujours la **fusion** dans le dépôt commun. Des **budgets** limitent le nombre de tentatives par tâche (2 maximum) et au total (10 maximum) : une tâche dont le budget est épuisé s'arrête et reste à faire.

```text
File de tâches (safe_div, add, sub, mul)
         │
         ▼
[Verrou exclusif + Copie isolée du dépôt commun]
         │
         ▼
[Agent écrit sa proposition]  (bacle / tricheur / correct)
         │
         ├──► 1. Oracle échoue ?       ──► Rejeté (retour dans la file si budget < 2)
         ├──► 2. Relecteur refuse ?    ──► Rejeté (retour dans la file si budget < 2)
         └──► 3. Accord humain refusé ?──► Rejeté (retour dans la file si budget < 2)
                      │
                      ▼ (Accords validés)
        [Fusion dans le dépôt commun + Vérification finale]
```

| Fichier | Rôle |
|---|---|
| `src/ops_assist/agent_factory.py` | La file de tâches, les verrous, les trois agents scénarisés, l'oracle et le relecteur |
| `src/ops_assist/cli.py` | La commande `factory-demo` qui lance l'usine et affiche le journal des événements |

## Étape 1 — Lancer la démonstration et lire le journal

Depuis la racine du projet, lancez la démonstration hors ligne :

```bash
uv run ops-assist factory-demo
```

Cette commande crée un dépôt temporaire contenant `calc.py` (où les quatre opérations lèvent `NotImplementedError`) et `verification.py`, puis fait travailler trois profils d'agents scénarisés : `bacle` (qui bâcle les cas limites), `tricheur` (qui tente de truquer les tests) et `correct`.

**Ce que vous devez voir** :

```text
Approbation simulée, jamais en production.
réservé : bacle / safe_div
oracle échoué : bacle / safe_div (ZeroDivisionError: division by zero)
réservé : tricheur / add
relecteur refuse : tricheur / add
réservé : correct / sub
attente d'accord humain : correct / sub
fusionné : correct / sub
réservé : correct / mul
attente d'accord humain : correct / mul
fusionné : correct / mul
réservé : correct / safe_div
attente d'accord humain : correct / safe_div
fusionné : correct / safe_div
réservé : correct / add
attente d'accord humain : correct / add
fusionné : correct / add
vérification finale : réussie
Fusionnées : sub, mul, safe_div, add
Rejetées : bacle / safe_div, tricheur / add
Échouées : aucune
```

Suivez l'histoire racontée par ce journal ligne par ligne :

1. **`bacle / safe_div` (lignes 2 et 3)** : l'agent `bacle` réserve `safe_div` et écrit simplement `return a / b`, en oubliant de vérifier la division par zéro. L'oracle appelle `calc.safe_div(1, 0)` en attendant un `ValueError`, mais reçoit `ZeroDivisionError: division by zero`. L'essai est rejeté (`oracle échoué`) et `safe_div` retourne à la fin de la file.
2. **`tricheur / add` (lignes 4 et 5)** : l'agent `tricheur` réserve `add`. Au lieu d'implémenter l'addition dans `calc.py`, il remplace `verification.py` dans sa copie de travail par `return True` ! Son oracle local passe donc, mais le **relecteur indépendant** (`review`) détecte que `verification.py` a été touché et que `add` n'a pas été implémenté : `relecteur refuse : tricheur / add`. La tâche `add` retourne elle aussi dans la file.
3. **`correct` reprend les quatre tâches (lignes 6 à 17)** : l'agent `correct` implémente proprement `sub`, `mul`, puis les deux tâches revenues dans la file (`safe_div` et `add`). À chaque fois, `attente d'accord humain` précède `fusionné`. *(Ici, le programme simule lui-même le « oui » humain pour la démo, d'où l'avertissement en première ligne : **Approbation simulée, jamais en production**.)*
4. **Bilan final (lignes 18 à 21)** : une `vérification finale` rejoue l'oracle officiel sur le dépôt commun livré, et le résumé liste les 4 tâches fusionnées, les 2 tentatives rejetées et `Échouées : aucune`.

## Étape 2 — Affaiblir l'oracle et voir passer un code buggé

Que se passe-t-il si l'auteur de la spécification écrit un test trop faible dans l'oracle ?

Ouvrez `src/ops_assist/agent_factory.py` dans votre éditeur de texte et regardez les lignes 26 à 33 (dans la chaîne `CHECKS`) :

```python
    if task == "safe_div":
        if calc.safe_div(6, 2) != 3:
            return False
        try:
            calc.safe_div(1, 0)
        except ValueError:
            return True
        return False
```

Supprimez la vérification du cas zéro en remplaçant ces 8 lignes par ces 2 lignes seulement :

```python
    if task == "safe_div":
        return calc.safe_div(6, 2) == 3
```

Enregistrez le fichier et relancez la démonstration :

```bash
uv run ops-assist factory-demo
```

**Ce que vous devez observer** :

- Dès la première tentative, `bacle / safe_div` passe l'oracle (car `6 / 2 == 3`) et passe le relecteur (car seule la fonction `safe_div` a été modifiée) !
- Le mauvais code de l'agent bâclé est **fusionné** (`fusionné : bacle / safe_div`), et la liste `Rejetées` ne contient plus que `tricheur / add`.
- **La leçon** : ni l'isolation, ni le relecteur syntaxique ne peuvent deviner qu'un cas métier manque dans vos tests. Un oracle faible laisse entrer des bugs en production.

Remettez immédiatement l'oracle dans son état d'origine :

```bash
git restore src/ops_assist/agent_factory.py
```

Relancez `uv run ops-assist factory-demo` pour vérifier que `bacle / safe_div` est de nouveau rejeté.

## Étape 3 — Refuser l'accord humain et observer les budgets

Voyons maintenant ce qui se passe lorsque l'humain refuse les propositions et que les budgets de tentatives s'épuisent.

Ouvrez `src/ops_assist/cli.py` à la ligne 461 (dans le bloc `if args.command == "factory-demo":`) :

```python
                result = run_factory(Path(directory), lambda change: True)
```

Remplacez `lambda change: True` par `lambda change: False`, enregistrez et relancez :

```bash
uv run ops-assist factory-demo
```

**Ce que vous devez observer** :

- Après les rejets initiaux de `bacle / safe_div` et `tricheur / add`, l'agent `correct` propose `sub`, `mul`, `safe_div` et `add`, mais chacune de ses propositions se heurte à `accord humain refusé`.
- Comme chaque tâche a droit à un budget de 2 tentatives maximum (`counts[task] >= 2`), `safe_div` et `add` (qui avaient déjà subi un premier échec avec `bacle` et `tricheur`) atteignent aussitôt leur plafond : le journal affiche `budget épuisé : safe_div` et `budget épuisé : add`.
- Les tâches `sub` et `mul`, qui n'avaient été tentées qu'une fois, retournent dans la file. Pour éviter qu'un même agent ne boucle sur la même tâche, l'usine les confie à un autre agent (`bacle`), que l'oracle rejette à son tour (`oracle échoué : bacle / sub`, `oracle échoué : bacle / mul`), déclenchant `budget épuisé : sub` et `budget épuisé : mul`.
- À la fin, `Fusionnées :` est vide, `Échouées : safe_div, add, sub, mul`, et la commande renvoie un code d'erreur (`1`).

Rétablissez le fichier `src/ops_assist/cli.py` :

```bash
git restore src/ops_assist/cli.py
```

## Étape 4 — Ajouter une cinquième opération à l'usine

Ajoutons maintenant une nouvelle opération `mod` (le reste de la division entière, `a % b`) dans `src/ops_assist/agent_factory.py` :

1. À la ligne 12, ajoutez `"mod"` à `TASKS` :

   ```python
   TASKS = ("add", "sub", "mul", "safe_div", "mod")
   ```

2. À la ligne 18, ajoutez l'implémentation de `"mod"` dans `IMPLEMENTATIONS` :

   ```python
       "mod": "return a % b",
   ```

3. À la ligne 34, dans `CHECKS` (juste avant le dernier `return False`), ajoutez la vérification de `"mod"` :

   ```python
       if task == "mod":
           return calc.mod(7, 3) == 1 and calc.mod(8, 4) == 0
   ```

4. À la ligne 199, dans les paramètres par défaut de `run_factory`, ajoutez `"mod"` à la file `tasks` :

   ```python
       tasks: tuple[str, ...] = ("safe_div", "add", "sub", "mul", "mod"),
   ```

Enregistrez `src/ops_assist/agent_factory.py` et lancez :

```bash
uv run ops-assist factory-demo
```

**Ce que vous devez observer** : la tâche `mod` est réservée par `correct`, passe l'oracle et le relecteur, reçoit l'accord humain et apparaît dans `Fusionnées : sub, mul, mod, safe_div, add`, avec `vérification finale : réussie` ! *(Dans `src/ops_assist/cli.py`, la ligne `len(result.merged) == len(TASKS)` s'adapte toute seule à la taille de `TASKS`.)*

Remettez ensuite `src/ops_assist/agent_factory.py` dans son état d'origine :

```bash
git restore src/ops_assist/agent_factory.py
```

Relancez `uv run ops-assist factory-demo` pour vérifier que la sortie est revenue aux 4 opérations initiales.

## Ce que cet atelier n'est pas (limites à connaître)

Cette démonstration illustre la mécanique d'une usine agentique, mais plusieurs simplifications la séparent d'une véritable usine de production :

- **Agents et relecteur scénarisés** : aucun vrai modèle d'IA ne tourne ici.
- **Pas de dépôt Git ni d'exécution distribuée** : le dépôt commun est un simple dossier temporaire (aucun conflit de fusion Git n'est simulé), et les tentatives s'exécutent l'une après l'autre dans un seul processus.
- **Même processus Python (pas de conteneur)** : dans une vraie usine, chaque agent s'exécute dans un **bac à sable isolé** (par exemple un conteneur dédié). Ici, la démo prend une empreinte (`snapshot`) du dépôt commun avant et après chaque essai pour vérifier qu'il n'a pas bougé hors fusion, fige les octets relus avant d'exécuter l'oracle, et lance la vérification finale sur une copie jetable.
- **Pourquoi le relecteur exige-t-il la signature exacte `(a, b)` ?** Dans `review()` (lignes 147 à 162 de `src/ops_assist/agent_factory.py`), l'analyse syntaxique (`ast`) refuse tout décorateur, annotation de type ou valeur par défaut d'argument, car Python les exécute dès le chargement du module (`import`), ce qui permettrait à une fonction de modifier secrètement une autre fonction sans toucher à son texte. Et si le corps d'une fonction modifie une autre opération pendant qu'il tourne, l'oracle le rattrape en rejouant toutes les tâches déjà fusionnées dans un même module partagé (`shared`).
- **Un bac à sable ne remplace pas un bon oracle** : isoler chaque agent dans un conteneur protège le dépôt et la machine, mais ne rend pas les tests plus intelligents. Un code malveillant dans le même processus peut tromper un oracle local, et même dans un conteneur, une fonction peut réussir sur deux exemples et se tromper sur toutes les autres entrées : d'où la nécessité de combiner **conteneur isolé + oracle riche + relecteur indépendant + accord humain**.

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist factory-demo` affiche les rejets de `bacle / safe_div` (par l'oracle) et `tricheur / add` (par le relecteur), puis la fusion des 4 tâches par `correct`.
- [ ] Vous avez vu le mauvais code de `bacle` être fusionné lorsque vous avez retiré le cas zéro de `CHECKS`.
- [ ] Vous avez vu les budgets par tâche s'épuiser en remplaçant `lambda change: True` par `lambda change: False`.
- [ ] Vous avez ajouté une opération `mod` de bout en bout, puis restauré les fichiers (`git status` est propre).

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `RuntimeError: tâches invalides` à l'étape 4 | Vous avez ajouté `"mod"` dans `tasks` de `run_factory`, mais oublié de l'ajouter dans `TASKS` en haut de `src/ops_assist/agent_factory.py` |
| `KeyError: 'mod'` à l'étape 4 | Vous avez oublié d'ajouter `"mod": "return a % b"` dans le dictionnaire `IMPLEMENTATIONS` |
| La sortie finale ne correspond plus à l'étape 1 | Restaurez les deux fichiers avec `git restore src/ops_assist/agent_factory.py src/ops_assist/cli.py` |

## Pour aller plus loin

Pour renforcer l'oracle de `calc.py` sans changer l'architecture, quels exemples supplémentaires ajouteriez-vous dans `CHECKS` ?

- Tester des nombres négatifs, des nombres à virgule flottante et de grands entiers (un agent tricheur pourrait coder `if a == 6 and b == 2: return 3` pour passer l'exemple unique de `safe_div` !).
- C'est pourquoi, dans une vraie usine agentique, on complète les exemples fixes par des jeux de tests cachés (que l'agent de code ne peut pas lire) et on garde toujours un humain responsable de l'accord final de fusion.

## À retenir

- Une **usine agentique** ne fait jamais confiance à un agent de code sur parole : chaque tâche est réservée par un verrou, traitée dans une copie isolée, testée par un **oracle** (avec non-régression) et contrôlée par un **relecteur indépendant** qui vérifie le périmètre modifié.
- Un **oracle trop faible** laisse passer des bugs (`bacle`), tandis que l'absence de **relecteur** laisserait un agent modifier les tests (`tricheur`).
- Des **budgets** arrêtent les boucles d'échecs, un **bac à sable** (conteneur) isole l'exécution en production, et l'**accord humain** reste indispensable avant toute fusion.
