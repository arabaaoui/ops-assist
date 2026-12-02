# Atelier 11b — Suivre le cycle de vie d'une tâche A2A

## Objectif

Observer une enquête interrompue puis reprise, son rapport, son raffinement et une annulation, sans modèle ni réseau.

## Notions

Un **Message** transmet une demande ou une réponse ; ses **Part** contiennent du texte ou des données structurées. Une **Task** représente le travail suivi par le serveur. Un **Artifact** est un résultat produit par cette tâche : ici, `report` contient du texte et les alertes lues. Le `contextId` relie les échanges d'une même conversation ; le `taskId` identifie une tâche particulière.

Les états se répartissent en trois familles :

- En cours : `SUBMITTED` et `WORKING`.
- Interrompus : `INPUT_REQUIRED` attend une réponse ; `AUTH_REQUIRED` attend une authentification.
- Terminaux : `COMPLETED`, `FAILED`, `CANCELED` et `REJECTED`.

Avec `SendStreamingMessage`, le serveur envoie un flux SSE : une Task ou un Message arrive d'abord, puis des événements d'état et d'artefact. Le flux se ferme sur un état terminal ou interrompu. Dans cette démo, le SDK commence toutefois le flux de reprise par une mise à jour `WORKING`, sans renvoyer de Task initiale : c’est une limite observable par rapport à cet ordre. `SubscribeToTask` permet de suivre une tâche existante. `SendMessage` attend par défaut la fin ou l'interruption ; `configuration.returnImmediately=true` permet de rendre la main plus tôt. Les noms de méthodes 1.0 sont `SendMessage`, `SendStreamingMessage`, `GetTask`, `CancelTask` et `SubscribeToTask` ; `message/send` et `tasks/get` appartiennent à la version 0.x.

La spécification indique « Cancel Task operations are idempotent ». Ici, cette idempotence vient de la surcharge du gestionnaire de la démo : le SDK 1.3.0 refuse une seconde annulation.

Une tâche terminée est immuable. Pour raffiner son résultat, on crée une nouvelle tâche avec le même `contextId` et `referenceTaskIds` pointant vers la première. Une tâche en cours peut être annulée ; répéter son annulation reste sans effet. Annuler une tâche déjà terminée autrement renvoie `TaskNotCancelableError` (`-32002`).

Les notifications push permettent au serveur d'avertir un client par webhook sans maintenir un flux ouvert. Elles demandent de valider l'URL contre le SSRF, d'authentifier les notifications et de prévenir leur rejeu. Elles ne sont pas utilisées ici.

## Étapes hors ligne

### 1. Lancer et lire le parcours

Depuis la racine du projet :

```bash
uv run --frozen ops-assist a2a-lifecycle-demo
```

Lisez les lignes dans l'ordre : `SUBMITTED`, `WORKING`, puis `INPUT_REQUIRED` et la question sur la fenêtre de temps. Le flux se ferme. La réponse « last 30 minutes » reprend la même tâche, qui revient à `WORKING`, émet l'artefact `report` et finit en `COMPLETED`. `GetTask` confirme cet état ; `CancelTask` refuse son annulation. Le raffinement crée une nouvelle tâche dans le même contexte. Enfin, une enquête longue passe à `WORKING` puis à `CANCELED` ; une seconde annulation renvoie le même état. Le transport ASGI met les flux en tampon : pour cette dernière enquête, le client utilise `SendMessage` non bloquant avant d'annuler.

### 2. Expérience : interruption et raffinement

```bash
uv run --frozen pytest -q tests/test_a2a_lifecycle.py::test_lifecycle_offline
```

Lisez le test : repérez la fermeture du premier flux, les identifiants transmis à la reprise, les deux parties de l'artefact et la référence vers la tâche initiale. Le test tente aussi de modifier la tâche terminée et vérifie son refus.

### 3. Expérience : annulation

```bash
uv run --frozen pytest -q tests/test_a2a_lifecycle.py::test_cancel_and_repeat
```

Repérez l'attente de `WORKING`, les deux appels `CancelTask`, puis `GetTask`. Que se passerait-il si le serveur perdait son stockage en mémoire ?

## Ce que cette démo n'est pas

L'agent est scénarisé, sans modèle. Le stockage est en mémoire et disparaît à l'arrêt. Il n'y a ni notifications push ni authentification ; pour la protection Bearer et l'enquêteur ADK, voir l'[atelier 11](../11-a2a/README.md).
