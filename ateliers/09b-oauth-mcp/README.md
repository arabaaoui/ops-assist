# Atelier 09b — Protéger un serveur MCP avec OAuth 2.1

> **Cours** : chapitre 23, « Autoriser l'accès à un serveur MCP ».
> **Durée** : 30 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais.

## Ce que vous allez faire

Au chapitre 23, on a vu que lorsqu'un serveur MCP est accessible en HTTP, il ne doit pas laisser n'importe qui appeler ses outils, ni donner les mêmes droits pour lire une simple alerte ou fouiller dans tous les logs. Dans cet atelier, vous allez dérouler un parcours complet d'autorisation **OAuth 2.1** pour quatre outils MCP en lecture seule, puis modifier un test et une règle du serveur pour observer comment les garde-fous d'**audience** et de **PKCE** bloquent les abus.

Voici les notions utilisées dans cet atelier :

- **Serveur de ressources (le serveur MCP)** : le serveur qui héberge les outils (`get_alerts`, `get_metric`, `get_changes`, `get_logs`) et vérifie un jeton d'accès avant chaque appel.
- **Serveur d'autorisation** : le serveur qui délivre d'abord un **code d'autorisation** à usage unique, puis l'échange contre un **jeton d'accès** (au format JWT, signé).
- **PKCE (`S256`)** : une protection qui empêche un attaquant d'utiliser un code d'autorisation intercepté. Le client génère un secret temporaire (`code_verifier`), envoie uniquement son empreinte chiffrée (`code_challenge` calculé avec `S256`) pour obtenir le code, puis prouve qu'il possède le secret original au moment de demander le jeton.
- **Paramètre `resource` et audience (`aud`)** : l'identifiant du serveur MCP (`http://localhost/mcp`) demandé lors de l'autorisation et inscrit dans le jeton. Un jeton émis pour un autre service est refusé, et le serveur MCP ne réutilise jamais le jeton reçu pour appeler un autre service en aval.
- **Scope** : une permission précise inscrite dans le jeton. Ici, `observe:read` autorise les alertes, métriques et changements, tandis que `logs:read` est exigé pour lire les logs (`get_logs`).

Tout se déroule en mémoire : les adresses `http://localhost/...` servent uniquement d'identifiants et aucun port réseau n'est ouvert sur votre machine.

Vous travaillerez avec ces fichiers :

| Fichier | Rôle |
|---|---|
| `src/ops_assist/mcp_oauth.py` | La démonstration OAuth 2.1 hors ligne, le serveur MCP et le contrôle des scopes |
| `tests/test_mcp_oauth.py` | Les tests de sécurité sur la découverte, PKCE, l'audience et les scopes |

## Étape 1 — Suivre le parcours complet d'autorisation

Depuis la racine du projet, lancez la démonstration :

```bash
uv run ops-assist mcp-oauth-demo
```

Cette commande simule en mémoire les échanges entre le client, le serveur MCP et le serveur d'autorisation.

**Ce que vous devez voir** :

```text
1. No token: 401
2. Resource and authorization server metadata discovered
3. Authorization code obtained with PKCE S256 and resource
4. Token granted: observe:read
5. get_alerts: success
6. get_logs: 403 insufficient_scope
7. Token granted: observe:read logs:read
8. get_logs: success
StreamableHTTP session manager started
StreamableHTTP session manager shutting down
```

Voici comment lire ces 8 étapes :

```text
Client                      Serveur MCP (/mcp)          Serveur d'autorisation
  │                                 │                             │
  ├── 1. Appel sans jeton ─────────►│                             │
  │◄──── 401 + adresse metadata ────┤                             │
  ├── 2. Lit les métadonnées ──────►├────────────────────────────►│
  ├── 3. Demande un code (PKCE S256 + resource + observe:read) ──►│
  ├── 4. Échange le code contre un jeton (observe:read) ─────────►│
  ├── 5. get_alerts avec jeton ────►│ (200 OK)                    │
  ├── 6. get_logs avec jeton ──────►│ (403 insufficient_scope)    │
  ├── 7. Demande un nouveau jeton (observe:read + logs:read) ────►│
  └── 8. get_logs avec nouveau jeton►│ (200 OK)                    │
```

- **Ligne 1 (`401`)** : sans jeton, l'accès est refusé. L'en-tête `WWW-Authenticate` indique au client où lire la fiche descriptive du serveur MCP.
- **Ligne 2** : le client découvre l'adresse du serveur MCP (`http://localhost/mcp`) et celle du serveur d'autorisation (`http://localhost/`).
- **Lignes 3 à 5** : le client obtient un premier jeton limité au scope `observe:read` et appelle `get_alerts` avec succès.
- **Lignes 6 à 8** : avec ce même jeton, l'appel à `get_logs` est bloqué (`403 insufficient_scope`), car lire les logs demande un droit supplémentaire. Pour monter en droits, le client doit demander un nouveau jeton comportant les deux scopes `observe:read logs:read`.

## Étape 2 — Tester le contrôle d'audience d'un jeton

Un jeton valide pour un service A ne doit jamais être accepté par un service B : c'est la vérification de l'**audience** (`aud`). Lancez les tests qui vérifient ce contrôle :

```bash
uv run pytest -q tests/test_mcp_oauth.py -k audience
```

Cette commande exécute les 3 tests de `tests/test_mcp_oauth.py` dont le nom contient `audience`.

**Ce que vous devez voir** :

```text
...                                                                      [100%]
3 passed, 34 deselected in …s
```

Ouvrez maintenant le fichier `tests/test_mcp_oauth.py` dans un éditeur de texte. Repérez les lignes 162 et 163 dans la fonction `test_invalid_jwt` :

```python
        if changed == "audience":
            claims["aud"] = "http://localhost/other"
```

Ce test signe un jeton destiné à une autre ressource (`"http://localhost/other"`) et vérifie que le serveur MCP le rejette avec le code `401`.

Remplacez temporairement `"http://localhost/other"` par `oauth.RESOURCE` (qui vaut `"http://localhost/mcp"`, l'identifiant attendu par le serveur MCP), enregistrez le fichier, puis relancez :

```bash
uv run pytest -q tests/test_mcp_oauth.py -k audience
```

**Ce que vous devez voir** : le test `test_invalid_jwt[audience]` échoue (`1 failed, 2 passed`). Comme le jeton porte maintenant la bonne audience (`http://localhost/mcp`), le serveur MCP l'accepte (`200`) au lieu de renvoyer `401`.

Remettez le fichier de test dans son état d'origine :

```bash
git restore tests/test_mcp_oauth.py
```

Relancez `uv run pytest -q tests/test_mcp_oauth.py -k audience` : les 3 tests passent à nouveau.

## Étape 3 — Tester la protection PKCE

Lancez d'abord les tests consacrés à PKCE :

```bash
uv run pytest -q tests/test_mcp_oauth.py -k pkce
```

Ces 11 tests vérifient que le serveur refuse une méthode non chiffrée (`plain`), une empreinte trop courte ou un mauvais secret (`code_verifier`) lors de l'échange.

**Ce que vous devez voir** :

```text
...........                                                              [100%]
11 passed, 26 deselected in …s
```

Ouvrez maintenant le fichier du serveur `src/ops_assist/mcp_oauth.py` dans votre éditeur. Dans la méthode `authorize` (autour de la ligne 151), repérez la condition qui impose `S256` :

```python
            or p.get("resource") != RESOURCE
            or p.get("code_challenge_method") != "S256"
            or not re.fullmatch(r"[A-Za-z0-9_-]{43}", p.get("code_challenge", ""))
```

Supprimez ou mettez en commentaire (avec un `#` au début) la ligne `or p.get("code_challenge_method") != "S256"`, enregistrez le fichier, puis relancez :

```bash
uv run pytest -q tests/test_mcp_oauth.py -k pkce
```

**Ce que vous devez voir** : le test `test_authorize_guards_pkce[changes0]` échoue (`1 failed, 10 passed`). Sans cette ligne, le serveur accepte une demande avec `code_challenge_method=plain` (code `302`) au lieu de la rejeter avec `400`.

Rétablissez immédiatement la condition dans le serveur :

```bash
git restore src/ops_assist/mcp_oauth.py
```

Relancez `uv run pytest -q tests/test_mcp_oauth.py -k pkce` pour vérifier que les 11 tests réussissent à nouveau.

## Vérifier que vous avez réussi

- [ ] `uv run ops-assist mcp-oauth-demo` affiche les 8 étapes, de `1. No token: 401` à `8. get_logs: success`.
- [ ] Vous savez expliquer pourquoi `get_logs` renvoie `403 insufficient_scope` à l'étape 6 de la démo.
- [ ] Vous avez observé l'échec du test d'audience après modification de `tests/test_mcp_oauth.py`, puis rétabli le fichier.
- [ ] Vous avez observé l'échec du test PKCE après modification de `src/ops_assist/mcp_oauth.py`, puis rétabli le fichier.
- [ ] `git status` n'affiche plus aucun fichier modifié.

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `error: No pyproject.toml found` | Vous n'êtes pas à la racine du projet : tapez `cd ops-assist` |
| `SyntaxError` ou `IndentationError` en lançant Pytest | Vous avez décalé l'alignement des lignes en modifiant le fichier Python : lancez `git restore tests/test_mcp_oauth.py src/ops_assist/mcp_oauth.py` |
| Un test reste en échec à la fin de l'atelier | Lancez `git restore tests/test_mcp_oauth.py src/ops_assist/mcp_oauth.py`, puis vérifiez avec `git status` |

## Pour aller plus loin : ce que cette démo n'est pas

Le serveur d'autorisation contenu dans `src/ops_assist/mcp_oauth.py` est un **jouet pédagogique** conçu pour tenir dans un seul fichier hors ligne :

- il n'utilise pas HTTPS ;
- il accorde le consentement automatiquement sans authentifier d'utilisateur humain ;
- il partage une clé symétrique en mémoire (`HS256`) sans rotation de clés.

En production, ne déployez jamais ce serveur d'autorisation : déléguez l'émission des jetons à un serveur d'autorisation éprouvé (Keycloak, Microsoft Entra ID, Google, etc.) configuré en HTTPS avec des clés asymétriques et des contrôles d'accès adaptés.

## À retenir

- Le serveur MCP vérifie à chaque appel que le jeton est valide, qu'il lui est bien destiné (`resource` / `aud`), et qu'il ne sera jamais retransmis à un autre service en aval.
- **PKCE (`S256`)** garantit que seul le client qui a démarré la demande d'autorisation peut échanger le code contre un jeton.
- Les **scopes** découpent les permissions par outil (`observe:read` pour les alertes et métriques, `logs:read` pour les logs) : un outil plus sensible exige un jeton explicitement autorisé pour ce scope.
