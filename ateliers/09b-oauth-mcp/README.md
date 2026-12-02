# Atelier 09b — OAuth 2.1 pour MCP HTTP

## Objectif

Vous suivez une autorisation pour quatre outils d’observation MCP en lecture seule, sans modèle, réseau ni socket.

## Notions

Le serveur MCP est un serveur de ressources : il vérifie un jeton avant de traiter les appels. Le client découvre son document de métadonnées, puis celui du serveur d'autorisation. Ce dernier émet le jeton après un code d'autorisation.

PKCE lie ce code à un secret temporaire du client : `S256` transmet seulement son empreinte et le serveur vérifie ensuite le secret. Le paramètre `resource` désigne le serveur MCP à l'autorisation et à l'échange ; l'audience du jeton doit correspondre à cette URI.

Un scope limite les droits : `observe:read` couvre les alertes, métriques et changements, tandis que `logs:read` autorise les journaux. La montée en droits demande un nouveau jeton avec les deux scopes. Le serveur ne transmet jamais le jeton reçu à une source en aval.

## Étapes hors ligne

### 1. Suivre le parcours

```bash
uv run ops-assist mcp-oauth-demo
```

Lisez chaque ligne : refus sans jeton, découverte, code PKCE et jeton, lecture des alertes, refus des journaux, puis nouveau jeton et lecture des journaux. Les URI servent uniquement d'identifiants locaux ; aucun serveur réseau n'est démarré.

### 2. Expérimenter l'audience

```bash
uv run pytest -q tests/test_mcp_oauth.py -k audience
```

Le test signe un jeton destiné à une autre ressource et attend `401`. Changez temporairement son audience pour l'URI MCP : le test doit échouer, car le jeton est maintenant accepté. Rétablissez le test.

### 3. Expérimenter PKCE

```bash
uv run pytest -q tests/test_mcp_oauth.py -k pkce
```

Le test vérifie le refus de `plain` et d'un mauvais vérificateur. Dans le module de démo, retirez temporairement la condition sur `code_challenge_method` : le test doit échouer. Rétablissez ensuite la condition.

## Ce que cette démo n'est pas

Le serveur d'autorisation est un jouet : aucun HTTPS, consentement automatique et clés en mémoire sans rotation. En production, utilisez un vrai serveur d'autorisation tel que Keycloak, Entra ID ou Google, avec une configuration et des contrôles adaptés.
