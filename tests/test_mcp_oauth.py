"""Exercise OAuth guards over the real offline ASGI transport."""

import asyncio
import time
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest

from ops_assist import mcp_oauth as oauth


def run(coro):
    return asyncio.run(coro)


def scenario(fn):
    async def go():
        demo = oauth.Demo()
        async with demo.app.router.lifespan_context(demo.app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=demo.app),
                base_url=oauth.ISSUER,
                headers={
                    "Accept": "application/json, text/event-stream",
                    "MCP-Protocol-Version": "2026-07-28",
                    "MCP-Method": "tools/call",
                },
            ) as client:
                await fn(demo, client)

    run(go())


def params(**changes):
    result = {
        "response_type": "code",
        "client_id": oauth.CLIENT,
        "redirect_uri": oauth.REDIRECT,
        "code_challenge": oauth.challenge("x" * 43),
        "code_challenge_method": "S256",
        "resource": oauth.RESOURCE,
        "scope": "observe:read",
        "state": "state",
    }
    result.update(changes)
    return {k: v for k, v in result.items() if v is not None}


async def code(client):
    r = await client.get("/authorize", params=params())
    assert r.status_code == 302
    assert parse_qs(urlparse(r.headers["location"]).query)["state"] == ["state"]
    return parse_qs(urlparse(r.headers["location"]).query)["code"][0]


def exchange(code_value, **changes):
    result = {
        "grant_type": "authorization_code",
        "client_id": oauth.CLIENT,
        "redirect_uri": oauth.REDIRECT,
        "code": code_value,
        "code_verifier": "x" * 43,
        "resource": oauth.RESOURCE,
    }
    result.update(changes)
    return {k: v for k, v in result.items() if v is not None}


def test_discovery_and_missing_token():
    async def check(demo, client):
        r = await client.post("/mcp", json=oauth.mcp_request("get_alerts"))
        assert (
            r.status_code == 401
            and f'resource_metadata="{oauth.METADATA}"' in r.headers["www-authenticate"]
        )
        assert 'scope="observe:read logs:read"' in r.headers["www-authenticate"]
        r = await client.get(oauth.METADATA)
        assert r.json()["resource"] == oauth.RESOURCE
        assert r.json()["authorization_servers"] == [oauth.ISSUER]
        assert set(r.json()["scopes_supported"]) == set(oauth.SCOPES)
        meta = (await client.get("/.well-known/oauth-authorization-server")).json()
        assert meta["issuer"] == oauth.ISSUER and meta["code_challenge_methods_supported"] == [
            "S256"
        ]
        assert meta["authorization_endpoint"] == oauth.ISSUER + "authorize"
        assert meta["token_endpoint"] == oauth.ISSUER + "token"

    scenario(check)


@pytest.mark.parametrize(
    "changes",
    [
        {"code_challenge_method": "plain"},
        {"resource": None},
        {"redirect_uri": "http://localhost/evil"},
        {"client_id": "bad"},
        {"response_type": "token"},
        {"state": None},
        {"scope": ""},
        {"scope": "admin"},
        {"code_challenge": "short"},
    ],
)
def test_authorize_guards_pkce(changes):
    async def check(demo, client):
        assert (await client.get("/authorize", params=params(**changes))).status_code == 400

    scenario(check)


def test_pkce_and_resource_and_replay():
    async def check(demo, client):
        for changes in (
            {"code_verifier": "y" * 43},
            {"code_verifier": "x" * 42},
            {"redirect_uri": "http://localhost/evil"},
            {"client_id": "bad"},
            {"grant_type": "other"},
            {"resource": None},
            {"resource": "http://localhost/other"},
        ):
            c = await code(client)
            assert (await client.post("/token", data=exchange(c, **changes))).status_code == 400
        c = await code(client)
        assert (await client.post("/token", data=exchange(c))).status_code == 200
        assert (await client.post("/token", data=exchange(c))).status_code == 400

    scenario(check)


@pytest.mark.parametrize(
    "changed",
    [
        "expired",
        "signature",
        "audience",
        "issuer",
        "missing_exp",
        "missing_jti",
        "scope_list",
        "audience_list",
    ],
)
def test_invalid_jwt(changed):
    async def check(demo, client):
        now = int(time.time())
        claims = {
            "iss": oauth.ISSUER,
            "aud": oauth.RESOURCE,
            "sub": "test",
            "scope": "observe:read",
            "iat": now,
            "exp": now + 100,
            "jti": "test",
        }
        key = demo.key
        if changed == "expired":
            claims["exp"] = now - 1
        if changed == "audience":
            claims["aud"] = "http://localhost/other"
        if changed == "issuer":
            claims["iss"] = "http://localhost/other"
        if changed == "signature":
            key = b"x" * 32
        if changed == "missing_exp":
            del claims["exp"]
        if changed == "missing_jti":
            del claims["jti"]
        if changed == "scope_list":
            claims["scope"] = ["observe:read"]
        if changed == "audience_list":
            claims["aud"] = [oauth.RESOURCE]
        token = jwt.encode(claims, key, algorithm="HS256")
        r = await client.post(
            "/mcp",
            headers={"Authorization": "Bearer " + token},
            json=oauth.mcp_request("get_alerts"),
        )
        assert r.status_code == 401

    scenario(check)


def test_scopes_origin_query_and_tools():
    async def check(demo, client):
        token = await oauth.obtain_token(client, "observe:read")
        headers = {"Authorization": "Bearer " + token}
        assert (
            await client.post(
                "/mcp", params={"access_token": token}, json=oauth.mcp_request("get_alerts")
            )
        ).status_code == 401
        r = await client.post(
            "/mcp",
            headers={**headers, "Origin": "http://evil.example"},
            json=oauth.mcp_request("get_alerts"),
        )
        assert r.status_code == 403 and r.json() == {"error": "invalid_origin"}
        assert (
            await client.post(
                "/mcp",
                headers={**headers, "Origin": "http://localhost", "MCP-Name": "get_alerts"},
                json=oauth.mcp_request("get_alerts"),
            )
        ).status_code == 200
        r = await client.post(
            "/mcp", headers=headers, json=oauth.mcp_request("get_logs", {"service": "payment-api"})
        )
        assert (
            r.status_code == 403
            and r.headers["www-authenticate"]
            == 'Bearer error="insufficient_scope", scope="logs:read"'
        )
        payload = oauth.mcp_request("get_alerts")
        payload["method"] = "tools/list"
        payload["params"].pop("name")
        payload["params"].pop("arguments")
        r = await client.post("/mcp", headers={**headers, "MCP-Method": "tools/list"}, json=payload)
        assert r.status_code == 200
        assert {tool["name"] for tool in r.json()["result"]["tools"]} == set(
            oauth.MCP_EXPOSED_TOOLS
        )

    scenario(check)


def test_full_demo(capsys):
    run(oauth.demo())
    assert "8. get_logs: success" in capsys.readouterr().out


@pytest.mark.parametrize(
    "body",
    [
        [oauth.mcp_request("get_logs", {"service": "payment-api"})],
        "get_logs",
        b"not json",
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": ["get_logs"]},
    ],
)
def test_unreadable_body_is_refused_before_the_sdk(body):
    """A batch or malformed body must not bypass the per-tool scope check."""

    async def check(demo, client):
        token = await oauth.obtain_token(client, "observe:read")
        headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
        content = body if isinstance(body, bytes) else oauth.json.dumps(body).encode()
        r = await client.post("/mcp", headers=headers, content=content)
        assert r.status_code == 400 and r.json() == {"error": "invalid_request"}

    scenario(check)


def test_pkce_rfc_vector():
    assert (
        oauth.challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")
        == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    )


def test_expired_code(monkeypatch):
    async def check(demo, client):
        c = await code(client)
        now = oauth.time.time()
        monkeypatch.setattr(oauth.time, "time", lambda: now + 61)
        assert (await client.post("/token", data=exchange(c))).status_code == 400

    scenario(check)


def test_tool_scopes_and_header_mismatch():
    async def check(demo, client):
        token = await oauth.obtain_token(client, "logs:read")
        headers = {"Authorization": "Bearer " + token}
        for name in ("get_alerts", "get_metric", "get_changes"):
            r = await client.post("/mcp", headers=headers, json=oauth.mcp_request(name))
            assert r.status_code == 403 and 'scope="observe:read"' in r.headers["www-authenticate"]
        r = await client.post(
            "/mcp",
            headers={**headers, "MCP-Name": "get_logs"},
            json=oauth.mcp_request("get_logs", {"service": "payment-api"}),
        )
        assert r.status_code == 200
        assert (
            await client.post("/mcp", headers=headers, json=oauth.mcp_request("unknown"))
        ).status_code == 403
        token = await oauth.obtain_token(client, "observe:read")
        headers = {"Authorization": "Bearer " + token, "MCP-Name": "get_alerts"}
        for path in ("/mcp", "/mcp/"):
            r = await client.post(
                path,
                headers=headers,
                json=oauth.mcp_request("get_logs", {"service": "payment-api"}),
            )
            assert r.status_code == 403 and 'scope="logs:read"' in r.headers["www-authenticate"]
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=demo.app, root_path="/sub"), base_url=oauth.ISSUER
        ) as nested:
            r = await nested.post(
                "/sub/mcp",
                headers=headers,
                json=oauth.mcp_request("get_logs", {"service": "payment-api"}),
            )
            assert r.status_code == 403

    scenario(check)


def test_state_mismatch_fails(monkeypatch):
    async def check(demo, client):
        original = demo.authorize
        # Replace the registered endpoint rather than the bound instance method.
        route = next(r for r in demo.app.routes if getattr(r, "path", None) == "/authorize")

        async def bad(request):
            response = await original(request)
            response.headers["location"] = response.headers["location"].replace(
                "state=", "state=bad"
            )
            return response

        from starlette.routing import request_response

        monkeypatch.setattr(route, "app", request_response(bad))
        with pytest.raises(RuntimeError, match="state"):
            await oauth.obtain_token(client, "observe:read")

    scenario(check)


def test_token_refusal_logs_exception_without_token(caplog):
    import logging

    demo = oauth.Demo()
    with caplog.at_level(logging.DEBUG):
        assert run(demo.verify_token("private-invalid-token")) is None
    assert "DecodeError" in caplog.text
    assert "private-invalid-token" not in caplog.text


def test_short_verifier_rejected_even_when_challenge_matches():
    async def check(demo, client):
        verifier = "x" * 42
        response = await client.get(
            "/authorize", params=params(code_challenge=oauth.challenge(verifier))
        )
        code_value = parse_qs(urlparse(response.headers["location"]).query)["code"][0]
        response = await client.post("/token", data=exchange(code_value, code_verifier=verifier))
        assert response.status_code == 400 and response.json() == {"error": "invalid_grant"}

    scenario(check)


def test_list_audience_rejected_before_access_token_construction(monkeypatch):
    from types import SimpleNamespace

    demo = oauth.Demo()
    now = int(time.time())
    claims = {
        "iss": oauth.ISSUER,
        "aud": [oauth.RESOURCE],
        "sub": "test",
        "scope": "observe:read",
        "iat": now,
        "exp": now + 100,
        "jti": "test",
    }
    monkeypatch.setattr(oauth, "AccessToken", lambda **kwargs: SimpleNamespace(**kwargs))
    assert run(demo.verify_token(jwt.encode(claims, demo.key, algorithm="HS256"))) is None


@pytest.mark.parametrize("name", [[], {}, ["get_logs"], 1])
def test_non_string_tool_name_is_refused_cleanly(name):
    async def check(demo, client):
        token = await oauth.obtain_token(client, "observe:read")
        payload = oauth.mcp_request("get_alerts")
        payload["params"]["name"] = name
        r = await client.post("/mcp", headers={"Authorization": "Bearer " + token}, json=payload)
        assert r.status_code == 400 and r.json() == {"error": "invalid_request"}

    scenario(check)


def test_demo_checks_the_granted_scopes(monkeypatch):
    """The demo must not print scopes the authorization server did not grant."""
    original = oauth.Demo.token

    async def wider(self, request):
        response = await original(self, request)
        body = oauth.json.loads(response.body)
        body["scope"] = "observe:read logs:read"
        return oauth.JSONResponse(body, status_code=response.status_code)

    monkeypatch.setattr(oauth.Demo, "token", wider)
    with pytest.raises(BaseException) as raised:
        run(oauth.demo())
    # The error may arrive wrapped in an ExceptionGroup by the ASGI task group.
    errors = getattr(raised.value, "exceptions", (raised.value,))
    assert any(isinstance(e, RuntimeError) and "granted scopes" in str(e) for e in errors)
