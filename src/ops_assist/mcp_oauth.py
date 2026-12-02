"""Offline OAuth demonstration; this toy authorization server is not for deployment."""

import asyncio
import base64
import hashlib
import json
import logging
import re
import secrets
import time
from contextlib import asynccontextmanager
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
import jwt
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.routes import build_resource_metadata_url, create_protected_resource_routes
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from starlette._utils import get_route_path
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse
from starlette.routing import Mount, Route

from .observability import ReplaySource
from .tools import MCP_EXPOSED_TOOLS, make_tools

ISSUER = "http://localhost/"
RESOURCE = "http://localhost/mcp"
REDIRECT = "http://localhost/callback"
CLIENT = "demo-client"
SCOPES = ("observe:read", "logs:read")
TOOL_SCOPES = {
    "get_alerts": "observe:read",
    "get_metric": "observe:read",
    "get_changes": "observe:read",
    "get_logs": "logs:read",
}
METADATA = str(build_resource_metadata_url(AnyHttpUrl(RESOURCE)))


def check(condition, message):
    """Enforce a demonstration invariant even under optimization."""
    if not condition:
        raise RuntimeError(message)


def challenge(verifier: str) -> str:
    """Compute a PKCE S256 challenge."""
    return (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )


class Demo:
    """Own an ephemeral authorization server and its resource server."""

    def __init__(self):
        """Create isolated keys, codes and ASGI applications."""
        # HS256 keeps this single-process exercise simple; both components share an ephemeral key.
        self.key = secrets.token_bytes(32)
        self.codes = {}
        auth = AuthSettings(
            issuer_url=ISSUER,
            resource_server_url=RESOURCE,
            required_scopes=[],
            validate_token_resource=True,
        )
        server = MCPServer("ops-assist-oauth", token_verifier=self, auth=auth)
        available = {tool.__name__: tool for tool in make_tools(ReplaySource("payment-latency"))}
        for name in MCP_EXPOSED_TOOLS:
            server.add_tool(available[name])
        self.mcp = server.streamable_http_app(
            stateless_http=True,
            json_response=True,
            transport_security=TransportSecuritySettings(
                allowed_hosts=["localhost"], allowed_origins=[ISSUER.rstrip("/")]
            ),
        )

        @asynccontextmanager
        async def lifespan(_app):
            async with self.mcp.router.lifespan_context(self.mcp):
                yield

        routes = [
            Route("/.well-known/oauth-authorization-server", self.metadata),
            Route("/authorize", self.authorize),
            Route("/token", self.token, methods=["POST"]),
        ]
        routes += create_protected_resource_routes(
            AnyHttpUrl(RESOURCE), [AnyHttpUrl(ISSUER)], list(SCOPES)
        )
        routes.append(Mount("/", app=self.mcp))
        self.app = Starlette(routes=routes, lifespan=lifespan)
        self.app.add_middleware(ToolScopeMiddleware, verifier=self)

    async def verify_token(self, token: str) -> AccessToken | None:
        """Verify JWT claims for the SDK and scope middleware."""
        try:
            claims = jwt.decode(
                token,
                self.key,
                algorithms=["HS256"],
                audience=RESOURCE,
                issuer=ISSUER,
                options={"require": ["iss", "aud", "sub", "scope", "exp", "iat", "jti"]},
            )
            if not isinstance(claims["scope"], str) or claims["aud"] != RESOURCE:
                raise ValueError("invalid claim type or audience")
            return AccessToken(
                token=token,
                client_id=CLIENT,
                scopes=claims["scope"].split(),
                expires_at=claims["exp"],
                resource=claims["aud"],
                subject=claims["sub"],
                claims={"iss": ISSUER},
            )
        except (jwt.InvalidTokenError, TypeError, ValueError) as exc:
            logging.debug("Token verification refused: %s", type(exc).__name__)
            return None

    async def metadata(self, request):
        """Publish authorization server metadata."""
        return JSONResponse(
            {
                "issuer": ISSUER,
                "authorization_endpoint": ISSUER + "authorize",
                "token_endpoint": ISSUER + "token",
                "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code"],
                "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["none"],
                "scopes_supported": list(SCOPES),
            }
        )

    async def authorize(self, request):
        """Issue a single-use authorization code after automatic consent."""
        p = request.query_params
        scopes = p.get("scope", "").split()
        if (
            p.get("client_id") != CLIENT
            or p.get("redirect_uri") != REDIRECT
            or p.get("response_type") != "code"
            or p.get("resource") != RESOURCE
            or p.get("code_challenge_method") != "S256"
            or not re.fullmatch(r"[A-Za-z0-9_-]{43}", p.get("code_challenge", ""))
            or not p.get("state")
            or not scopes
            or not set(scopes) <= set(SCOPES)
        ):
            return JSONResponse({"error": "invalid_request"}, status_code=400)
        code = secrets.token_urlsafe(32)
        self.codes[code] = (
            p["code_challenge"],
            p["resource"],
            p["redirect_uri"],
            scopes,
            time.time() + 60,
        )
        # Deliberately automatic consent: no user authentication in this local exercise.
        return RedirectResponse(
            REDIRECT + "?" + urlencode({"code": code, "state": p["state"]}), status_code=302
        )

    async def token(self, request):
        """Exchange a bound authorization code for a short-lived token."""
        p = await request.form()
        code = self.codes.pop(p.get("code", ""), None)
        verifier = p.get("code_verifier", "")
        if (
            not code
            or p.get("grant_type") != "authorization_code"
            or p.get("client_id") != CLIENT
            or p.get("redirect_uri") != code[2]
            or p.get("resource") != code[1]
            or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier)
            or not secrets.compare_digest(challenge(verifier), code[0])
            or time.time() >= code[4]
        ):
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        now = int(time.time())
        encoded = jwt.encode(
            {
                "iss": ISSUER,
                "aud": RESOURCE,
                "sub": "demo-user",
                "scope": " ".join(code[3]),
                "iat": now,
                "exp": now + 300,
                "jti": secrets.token_urlsafe(16),
            },
            self.key,
            algorithm="HS256",
        )
        return JSONResponse(
            {
                "access_token": encoded,
                "token_type": "Bearer",
                "expires_in": 300,
                "scope": " ".join(code[3]),
            },
            headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
        )


class ToolScopeMiddleware:
    """Check each tool call before the SDK receives it."""

    def __init__(self, app, verifier):
        """Wrap the MCP application with the verifier."""
        self.app, self.verifier = app, verifier

    async def __call__(self, scope, receive, send):
        """Enforce Origin, bearer authentication and per-tool scopes."""
        if scope["type"] != "http" or get_route_path(scope).rstrip("/") != "/mcp":
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        origin = request.headers.get("origin")
        if origin is not None and origin != ISSUER.rstrip("/"):
            await JSONResponse({"error": "invalid_origin"}, 403)(scope, receive, send)
            return
        auth = request.headers.get("authorization", "")
        token = (
            await self.verifier.verify_token(auth[7:])
            if auth.lower().startswith("bearer ")
            else None
        )
        if token is None:
            await JSONResponse(
                {"error": "invalid_token"},
                401,
                headers={
                    "WWW-Authenticate": (
                        f'Bearer resource_metadata="{METADATA}", scope="observe:read logs:read"'
                    )
                },
            )(scope, receive, send)
            return
        body = await request.body()
        try:
            message = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            message = None
        # Fail closed: a body this gate cannot read (a batch, a bare value) is refused here
        # rather than handed to the SDK without its per-tool scope check.
        if not isinstance(message, dict) or not isinstance(message.get("params", {}), dict):
            await JSONResponse({"error": "invalid_request"}, 400)(scope, receive, send)
            return
        name = (
            message.get("params", {}).get("name") if message.get("method") == "tools/call" else None
        )
        if message.get("method") == "tools/call" and not isinstance(name, str):
            # An untrusted tool name that is not a string is refused, not looked up.
            await JSONResponse({"error": "invalid_request"}, 400)(scope, receive, send)
            return
        needed = TOOL_SCOPES.get(name)
        if message.get("method") == "tools/call" and needed is None:
            await JSONResponse({"error": "insufficient_scope"}, 403)(scope, receive, send)
            return
        if needed and needed not in token.scopes:
            await JSONResponse(
                {"error": "insufficient_scope"},
                403,
                headers={
                    "WWW-Authenticate": f'Bearer error="insufficient_scope", scope="{needed}"'
                },
            )(scope, receive, send)
            return
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)


async def obtain_token(client, scopes):
    """Complete the authorization-code exchange with PKCE."""
    verifier = secrets.token_urlsafe(48)
    state = secrets.token_urlsafe(16)
    response = await client.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": CLIENT,
            "redirect_uri": REDIRECT,
            "code_challenge": challenge(verifier),
            "code_challenge_method": "S256",
            "resource": RESOURCE,
            "scope": scopes,
            "state": state,
        },
    )
    check(response.status_code == 302, "authorization failed")
    values = parse_qs(urlparse(response.headers["location"]).query)
    check(values.get("state") == [state], "authorization state mismatch")
    response = await client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "client_id": CLIENT,
            "redirect_uri": REDIRECT,
            "code": values["code"][0],
            "code_verifier": verifier,
            "resource": RESOURCE,
        },
    )
    check(response.status_code == 200, "token exchange failed")
    granted = response.json()
    # Show what the authorization server actually granted, not what was asked for.
    check(set(granted.get("scope", "").split()) == set(scopes.split()), "unexpected granted scopes")
    return granted["access_token"]


def mcp_request(name, arguments=None):
    """Build a modern MCP tool call."""
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": name,
            "arguments": arguments or {},
            "_meta": {
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientCapabilities": {},
            },
        },
    }


async def demo():
    """Run and verify the complete offline flow."""
    instance = Demo()
    async with instance.app.router.lifespan_context(instance.app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=instance.app),
            base_url=ISSUER,
            headers={
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": "2026-07-28",
                "MCP-Method": "tools/call",
            },
        ) as client:
            response = await client.post("/mcp", json=mcp_request("get_alerts"))
            check(response.status_code == 401, "missing token was not rejected")
            print("1. No token: 401")
            metadata_url = re.search(
                r'resource_metadata="([^"]+)"', response.headers["www-authenticate"]
            ).group(1)
            resource = (await client.get(metadata_url)).json()
            metadata = (
                await client.get(
                    resource["authorization_servers"][0].rstrip("/")
                    + "/.well-known/oauth-authorization-server"
                )
            ).json()
            check(
                resource["resource"] == RESOURCE and metadata["issuer"] == ISSUER,
                "metadata mismatch",
            )
            print("2. Resource and authorization server metadata discovered")
            token = await obtain_token(client, "observe:read")
            print("3. Authorization code obtained with PKCE S256 and resource")
            print("4. Token granted: observe:read")
            headers = {"Authorization": "Bearer " + token, "MCP-Name": "get_alerts"}
            response = await client.post("/mcp", headers=headers, json=mcp_request("get_alerts"))
            check(
                response.status_code == 200
                and response.json()["result"]["structuredContent"]["status"] == "ok",
                "tool call failed",
            )
            print("5. get_alerts: success")
            response = await client.post(
                "/mcp",
                headers={**headers, "MCP-Name": "get_logs"},
                json=mcp_request("get_logs", {"service": "payment-api"}),
            )
            check(
                response.status_code == 403
                and "insufficient_scope" in response.headers["www-authenticate"],
                "missing scope was not rejected",
            )
            print("6. get_logs: 403 insufficient_scope")
            token = await obtain_token(client, "observe:read logs:read")
            print("7. Token granted: observe:read logs:read")
            response = await client.post(
                "/mcp",
                headers={"Authorization": "Bearer " + token, "MCP-Name": "get_logs"},
                json=mcp_request("get_logs", {"service": "payment-api"}),
            )
            check(
                response.status_code == 200
                and response.json()["result"]["structuredContent"]["status"] == "ok",
                "tool call failed",
            )
            print("8. get_logs: success")


def run_demo():
    """Run the demonstration from the command line."""
    asyncio.run(demo())
