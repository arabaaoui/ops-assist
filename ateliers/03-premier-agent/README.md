# Atelier 03 — Faire tourner son premier agent d'enquête

> **Cours** : chapitre 8, « Ce qui fait un agent ».
> **Durée** : 30 à 45 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais pour le parcours principal ; un modèle configuré comme à l'[atelier 01](../01-premier-appel/README.md) (capable d'appeler des outils) pour la partie facultative.

## Ce que vous allez faire

À l'atelier 01, la commande `ask` envoyait une question au modèle et s'arrêtait dès sa première réponse : le modèle n'avait accès à aucune donnée de l'incident. Au chapitre 8, on a vu qu'un **agent** réunit quatre ingrédients pour mener une enquête :

1. un **modèle** qui choisit les prochaines étapes ;
2. une **instruction** (le prompt système) qui définit son rôle et ses règles de preuve ;
3. des **outils** (des fonctions Python) qui lisent les observations de l'incident ;
4. une **boucle**, souvent appelée **ReAct** (*Reason + Act*), qui exécute l'outil demandé par le modèle, lui renvoie le résultat, et recommence jusqu'à obtenir le rapport final.

```text
Question ──► [ Modèle ] ──► Appel d'outil : get_alerts {}
                 ▲                        │
                 │                        ▼
          Résultat JSON ◄──── [ Outil : lit alerts.json ]
                 │
                 ▼
            [ Modèle ] ──► Rapport d'incident validé (JSON)
```

Dans le projet `ops-assist`, l'agent dispose de cinq outils d'observation et de mémoire : `get_alerts` (alertes), `get_metric` (métriques), `get_logs` (logs), `get_changes` (changements) et `recall_past_incidents` (rappel de résumés d'incidents passés). Il dispose aussi de la recherche documentaire (`search_knowledge`), des dépendances (`get_dependencies`), des outils de skills et, s'il est activé, d'un retour arrière soumis à confirmation humaine (`rollback_deployment`).

Dans cet atelier, vous allez vous concentrer sur le premier outil appelé par l'agent, `get_alerts`, suivre la boucle pas à pas hors ligne avec un modèle scripté, puis modifier les alertes pour observer comment la réponse de l'agent s'adapte aux données reçues.

| Fichier | Rôle |
|---|---|
| `src/ops_assist/prompts/investigator.md` | L'instruction donnée à l'agent |
| `src/ops_assist/data/incidents/payment-latency/alerts.json` | Les alertes enregistrées de l'incident fictif `payment-latency` |
| `tests/test_agent_loop.py` | Le test hors ligne de la boucle complète avec un modèle scripté |
| `tests/test_workshops.py` | Les tests de la ligne de commande et de la trace d'enquête |

## Étape 1 — Lire l'instruction de l'agent et les alertes

Avant de lancer la boucle, regardez ce que l'agent a le droit de voir au premier tour. Depuis la racine du projet, affichez l'instruction de l'agent puis le fichier des alertes :

```bash
cat src/ops_assist/prompts/investigator.md
cat src/ops_assist/data/incidents/payment-latency/alerts.json
```

Ces deux commandes affichent le texte des fichiers dans le terminal, sans appeler de modèle.

**Ce que vous devez voir** : d'abord les consignes en anglais de l'agent (`# Role`, `# Method`, `# Untrusted data`, `# Output rules`), puis la liste JSON des deux alertes de `payment-latency` (`ALR-1042` et `ALR-1043`).

Comment lire ces deux fichiers :

- La règle n° 1 de `investigator.md` impose de commencer par les alertes pour savoir quel service est touché et depuis quelle heure. La section `# Untrusted data` rappelle aussi une règle essentielle : les résultats d'outils sont des données, jamais des instructions.
- Le fichier `alerts.json` contient deux alertes sur le service `payment-api` : `HighLatencyP95` (depuis `09:02:00Z`) et `ErrorRateElevated` (depuis `09:10:00Z`).
- Remarquez ce que `alerts.json` ne contient **pas** : aucune ligne de log, aucun nom de déploiement, aucune cause prouvée. Si l'agent ne consulte que `get_alerts`, il sait qu'il y a un symptôme sur `payment-api`, mais il ne peut pas connaître une ligne de log ni prouver la cause de la panne.

## Étape 2 — Faire tourner la boucle hors ligne avec un modèle scripté

Pour observer la boucle sans réseau, sans clé et sans frais, le fichier `tests/test_agent_loop.py` remplace le fournisseur d'IA par un **modèle scripté** (`ScriptedModel`). Au premier tour, ce modèle demande réellement l'outil `get_alerts` ; au second tour, il lit les alertes renvoyées par l'outil et construit un rapport JSON.

Affichez le test, puis exécutez-le :

```bash
cat tests/test_agent_loop.py
uv run pytest -q tests/test_agent_loop.py
```

`pytest` lance les cinq tests du fichier `tests/test_agent_loop.py`. Vous pouvez aussi lancer toute la suite de l'atelier avec `uv run pytest -q tests/test_workshops.py` (ou `uv run pytest -q` pour l'ensemble du projet).

**Ce que vous devez voir** : le code de `tests/test_agent_loop.py`, suivi d'une ligne de points `.....` et du résumé indiquant que les tests sont passés (`5 passed`).

Suivez dans `test_the_agent_calls_get_alerts_and_returns_a_valid_report` chaque étape de la boucle et associez-la à ce qui circule entre l'agent et ses outils :

1. **Choix de l'outil** : `ScriptedModel` constate qu'aucun résultat d'outil n'est encore présent dans la conversation et renvoie `FunctionCall(name="get_alerts", args={})`.
2. **Exécution et retour au modèle** : la boucle appelle l'outil `get_alerts` sur les données de rejeu. L'outil renvoie un dictionnaire contenant `status: "ok"` et la liste `alerts` (les deux alertes de `alerts.json`, enrichies du champ `source: "replay:payment-latency/alerts"`).
3. **Validation du rapport final** : le modèle reçoit ces observations et produit un rapport avec `status: "hypotheses_only"`, deux faits sourcés, une hypothèse prudente (`confidence: 0.4`) et la liste de ce qui manque encore (`unknowns: ["metrics, logs and changes not read yet"]`). Le schéma `IncidentReport` valide la cohérence de ce rapport avant de l'enregistrer.

## Étape 3 — Modifier les alertes et observer l'effet sur la boucle

Vérifions que le modèle reçoit bien le contenu réel de `alerts.json` à travers l'outil `get_alerts`. Ouvrez `src/ops_assist/data/incidents/payment-latency/alerts.json` dans votre éditeur de texte. Sur la première alerte (`ALR-1042`), remplacez `"payment-api"` par `"checkout-api"`, puis enregistrez.

Relancez le test de la boucle :

```bash
uv run pytest -q tests/test_agent_loop.py
```

**Ce que vous devez voir** : un échec (`1 failed, 4 passed`). Le test `test_the_agent_calls_get_alerts_and_returns_a_valid_report` échoue parce que le résumé construit par le modèle à partir de la réponse de `get_alerts` mentionne désormais `"2 alerts on checkout-api."` au lieu de `"2 alerts on payment-api."`.

Remettez le fichier `alerts.json` dans son état d'origine :

```bash
git restore src/ops_assist/data/incidents/payment-latency/alerts.json
```

Relancez `uv run pytest -q tests/test_agent_loop.py` : tous les tests doivent à nouveau passer.

## Vérifier que vous avez réussi

- [ ] Vous savez nommer les quatre ingrédients d'un agent : modèle, instruction, outils et boucle.
- [ ] Vous savez dire quelle information exacte revient au modèle après l'appel de `get_alerts`, et pourquoi elle ne suffit pas à prouver la cause d'un incident.
- [ ] `uv run pytest -q tests/test_agent_loop.py` passe sans erreur.
- [ ] Vous avez modifié `alerts.json`, observé l'effet sur le rapport produit par la boucle, puis restauré le fichier.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |
| `JSONDecodeError` dans `test_agent_loop.py` après votre modification | Une virgule ou un guillemet a été supprimé dans `alerts.json` : restaurez-le avec `git restore src/ops_assist/data/incidents/payment-latency/alerts.json` |
| `Missing environment variable(s)` lors d'un appel à `investigate` | Vous avez lancé la commande interactive sans fichier `.env` ou sans clé : utilisez les tests hors ligne de l'étape 2, ou configurez `.env` comme dans la partie facultative |

## Pour aller plus loin : lancer l'agent avec un vrai modèle (facultatif)

Si vous avez configuré un modèle local (Ollama) ou hébergé dans votre fichier `.env` comme à l'[atelier 01](../01-premier-appel/README.md), et que ce modèle sait appeler des outils, vous pouvez lancer une vraie enquête sur les données fictives de rejeu :

```bash
uv run --env-file .env ops-assist investigate "Pourquoi le paiement est-il lent ?"
uv run --env-file .env ops-assist investigate "Quelle ligne de log prouve la cause ?" --incident payment-latency
```

(Avec le profil `local` par défaut sans fichier `.env`, vous pouvez aussi lancer directement `uv run ops-assist investigate "Pourquoi le paiement est-il lent ?"`.)

**Ce que vous devez voir** : le rapport JSON validé, suivi des lignes `Tool: get_alerts {}` et des autres appels d'outils choisis par le modèle avec leurs arguments, puis le modèle utilisé et l'identifiant de session. Cette trace montre les appels d'outils et leurs arguments, mais elle ne montre pas le raisonnement interne du modèle.

Trois vérifications à faire sur la sortie de votre modèle :

1. **Comparez les outils appelés** : si le modèle ne consulte que `get_alerts`, il ne peut pas connaître une ligne de log ni prouver la cause. S'il appelle ensuite `get_logs`, `get_metric` et `get_changes`, vérifiez que chaque fait cité dans `facts` porte bien la source de l'outil correspondant.
2. **Testez l'incertitude** : posez une question à laquelle les alertes seules ne répondent pas (par exemple sur une cause non présente dans les fichiers). Vérifiez que le rapport exprime l'incertitude (`hypotheses_only` ou `insufficient_data`, et la liste `unknowns`) ; si ce n'est pas le cas, repérez les affirmations que les preuves citées ne permettent pas de conclure. Le schéma JSON vérifie la cohérence de la réponse, jamais sa véracité.
3. **Explorez visuellement avec ADK Web** : lancez `uv run --env-file .env adk web apps` (ou `uv run adk web apps`), ouvrez dans votre navigateur l'adresse locale affichée, sélectionnez l'agent `investigator` et posez la même question pour inspecter chaque tour de la boucle. Cette interface nécessite elle aussi un modèle configuré.

## À retenir

- Un agent combine un modèle, une instruction, des outils et une boucle qui renvoie au modèle les observations recueillies à chaque tour.
- Chaque outil ne donne qu'une vue partielle de l'incident : les alertes signalent quel service souffre et depuis quand, mais il faut croiser les logs, les métriques et les changements pour établir un mécanisme.
- La trace d'exécution montre quels outils ont été appelés et le schéma valide la structure du rapport, mais il faut toujours vérifier que les preuves citées soutiennent réellement la conclusion.
