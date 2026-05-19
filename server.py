"""
Flux Klein 4B — local MCP server with lightweight OAuth 2.1 auth.

Auth flow:
  1. Claude.ai hits /authorize → redirects to /login (our HTML form)
  2. User enters MCP_SECRET in the form → POST /login
  3. Server validates secret, generates auth code, redirects back to client
  4. Client exchanges code at /token → gets access token (== the secret itself)
  5. Every MCP request carries Authorization: Bearer <secret>
  6. TokenVerifier checks it matches MCP_SECRET
"""

import base64
import io
import logging
import os
import secrets
import sys
import time
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from dotenv import load_dotenv
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    TokenError,
    construct_redirect_uri,
)
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse

load_dotenv()

logging.basicConfig(level=logging.INFO, stream=sys.stdout)
log = logging.getLogger(__name__)

MCP_SECRET: str = os.environ["MCP_SECRET"]
MCP_BASE_URL: str = os.environ.get("MCP_BASE_URL", "http://localhost:8765").rstrip("/")
MCP_PORT: int = int(os.environ.get("MCP_PORT", "8765"))

MFLUX_VENV = os.path.expanduser("~/Desktop/mflux-klein")

# ---------------------------------------------------------------------------
# In-memory stores (single-process, no persistence needed)
# ---------------------------------------------------------------------------

_clients: dict[str, OAuthClientInformationFull] = {}
_auth_codes: dict[str, AuthorizationCode] = {}
_access_tokens: dict[str, AccessToken] = {}
_refresh_tokens: dict[str, RefreshToken] = {}

# ---------------------------------------------------------------------------
# OAuth provider — the "secret form" variant
# ---------------------------------------------------------------------------

class SecretFormOAuthProvider(OAuthAuthorizationServerProvider):
    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        return _clients.get(client_id)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        _clients[client_info.client_id] = client_info

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        # Redirect to our own login page, carrying all OAuth params we'll need later.
        login_url = (
            f"{MCP_BASE_URL}/login"
            f"?client_id={client.client_id}"
            f"&redirect_uri={params.redirect_uri}"
            f"&code_challenge={params.code_challenge}"
            f"&state={params.state or ''}"
            f"&resource={params.resource or ''}"
        )
        return login_url

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        code = _auth_codes.get(authorization_code)
        if code and code.client_id == client.client_id:
            return code
        return None

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        _auth_codes.pop(authorization_code.code, None)
        access_token = MCP_SECRET  # token IS the secret
        refresh_tok = secrets.token_hex(32)
        _access_tokens[access_token] = AccessToken(
            token=access_token,
            client_id=client.client_id,
            scopes=authorization_code.scopes,
            expires_at=None,
        )
        _refresh_tokens[refresh_tok] = RefreshToken(
            token=refresh_tok,
            client_id=client.client_id,
            scopes=authorization_code.scopes,
        )
        return OAuthToken(
            access_token=access_token,
            token_type="bearer",
            refresh_token=refresh_tok,
        )

    async def load_access_token(self, token: str) -> AccessToken | None:
        if token == MCP_SECRET:
            # accept the static secret directly even without a prior OAuth dance
            return AccessToken(
                token=token,
                client_id="direct",
                scopes=[],
                expires_at=None,
            )
        return _access_tokens.get(token)

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        tok = _refresh_tokens.get(refresh_token)
        if tok and tok.client_id == client.client_id:
            return tok
        return None

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: RefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        new_refresh = secrets.token_hex(32)
        _refresh_tokens.pop(refresh_token.token, None)
        _refresh_tokens[new_refresh] = RefreshToken(
            token=new_refresh,
            client_id=client.client_id,
            scopes=scopes or refresh_token.scopes,
        )
        return OAuthToken(
            access_token=MCP_SECRET,
            token_type="bearer",
            refresh_token=new_refresh,
        )

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        if isinstance(token, AccessToken):
            _access_tokens.pop(token.token, None)
        else:
            _refresh_tokens.pop(token.token, None)


# ---------------------------------------------------------------------------
# Model — load once at startup
# ---------------------------------------------------------------------------

_model: Any = None


@asynccontextmanager
async def lifespan(app: FastMCP):
    global _model
    log.info("Loading Flux2Klein 4B model (quantize=4)…")
    sys.path.insert(0, os.path.join(MFLUX_VENV, "lib", "python3.14", "site-packages"))
    from mflux.models.flux2.variants import Flux2Klein  # noqa: PLC0415
    _model = Flux2Klein(quantize=4)
    log.info("Model loaded.")
    yield
    _model = None


# ---------------------------------------------------------------------------
# FastMCP server
# ---------------------------------------------------------------------------

_auth_settings = AuthSettings(
    issuer_url=MCP_BASE_URL,  # type: ignore[arg-type]
    resource_server_url=MCP_BASE_URL,  # type: ignore[arg-type]
    client_registration_options=ClientRegistrationOptions(enabled=True),
)

_base_host = MCP_BASE_URL.replace("https://", "").replace("http://", "").split("/")[0]

mcp = FastMCP(
    name="flux-klein-local",
    instructions="Generate images locally using FLUX.2 Klein 4B on Apple Silicon.",
    auth=_auth_settings,
    auth_server_provider=SecretFormOAuthProvider(),
    host="127.0.0.1",
    port=MCP_PORT,
    lifespan=lifespan,
    streamable_http_path="/",
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["127.0.0.1", f"127.0.0.1:{MCP_PORT}", "localhost", f"localhost:{MCP_PORT}", _base_host],
        allowed_origins=["https://" + _base_host],
    ),
)


@mcp.tool()
def generate_image(prompt: str) -> str:
    """Generate a 1024x1024 image from a text prompt using FLUX.2 Klein 4B running locally on Apple Silicon. Returns a base64-encoded PNG."""
    if _model is None:
        raise RuntimeError("Model not loaded")

    result = _model.generate_image(
        seed=42,
        prompt=prompt,
        num_inference_steps=4,
        height=1024,
        width=1024,
    )

    buf = io.BytesIO()
    result.image.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


# ---------------------------------------------------------------------------
# Custom routes: /login (GET form + POST handler)
# ---------------------------------------------------------------------------

LOGIN_HTML = """\
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>FLUX Klein — Authorize</title>
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 420px; margin: 80px auto; padding: 0 1rem; }}
    h1 {{ font-size: 1.25rem; }}
    input[type=password] {{ width: 100%; padding: .5rem; font-size: 1rem; box-sizing: border-box; }}
    button {{ margin-top: .75rem; padding: .5rem 1.25rem; font-size: 1rem; cursor: pointer; }}
    .err {{ color: #c00; margin-top: .5rem; }}
  </style>
</head>
<body>
  <h1>🖼 FLUX Klein — Local MCP</h1>
  <p>Enter your server secret to authorize access.</p>
  <form method="POST" action="/login">
    <input type="hidden" name="client_id"      value="{client_id}">
    <input type="hidden" name="redirect_uri"   value="{redirect_uri}">
    <input type="hidden" name="code_challenge" value="{code_challenge}">
    <input type="hidden" name="state"          value="{state}">
    <input type="hidden" name="resource"       value="{resource}">
    <input type="password" name="secret" placeholder="Secret" autofocus>
    {error}
    <br><button type="submit">Authorize</button>
  </form>
</body>
</html>
"""


def _get_starlette_app():
    """Return the underlying Starlette app so we can bolt on extra routes."""
    return mcp.streamable_http_app()


# We need to add /login routes to the app FastMCP builds.
# The cleanest approach: wrap the ASGI app and handle /login ourselves first.

from starlette.applications import Starlette  # noqa: E402
from starlette.routing import Route  # noqa: E402


async def login_get(request: Request) -> HTMLResponse:
    p = request.query_params
    html = LOGIN_HTML.format(
        client_id=p.get("client_id", ""),
        redirect_uri=p.get("redirect_uri", ""),
        code_challenge=p.get("code_challenge", ""),
        state=p.get("state", ""),
        resource=p.get("resource", ""),
        error="",
    )
    return HTMLResponse(html)


async def login_post(request: Request) -> HTMLResponse | RedirectResponse:
    form = await request.form()
    entered = form.get("secret", "")
    client_id = form.get("client_id", "")
    redirect_uri = str(form.get("redirect_uri", ""))
    code_challenge = str(form.get("code_challenge", ""))
    state = str(form.get("state", ""))
    resource = str(form.get("resource", ""))

    if not secrets.compare_digest(str(entered), MCP_SECRET):
        html = LOGIN_HTML.format(
            client_id=client_id,
            redirect_uri=redirect_uri,
            code_challenge=code_challenge,
            state=state,
            resource=resource,
            error='<p class="err">Incorrect secret. Try again.</p>',
        )
        return HTMLResponse(html, status_code=401)

    # Issue an auth code
    code = secrets.token_urlsafe(32)
    _auth_codes[code] = AuthorizationCode(
        code=code,
        client_id=client_id,
        scopes=[],
        expires_at=time.time() + 300,
        code_challenge=code_challenge,
        redirect_uri=redirect_uri,  # type: ignore[arg-type]
        redirect_uri_provided_explicitly=bool(redirect_uri),
        resource=resource or None,
    )

    callback = construct_redirect_uri(
        redirect_uri,
        code=code,
        state=state or None,
    )
    return RedirectResponse(callback, status_code=302)


login_routes = [
    Route("/login", login_get, methods=["GET"]),
    Route("/login", login_post, methods=["POST"]),
]


# ---------------------------------------------------------------------------
# Build the final ASGI app
# ---------------------------------------------------------------------------

def build_app():
    mcp_app = mcp.streamable_http_app()
    login_app = Starlette(routes=login_routes)

    async def app(scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/login"):
            await login_app(scope, receive, send)
        else:
            await mcp_app(scope, receive, send)

    return app


if __name__ == "__main__":
    uvicorn.run(
        build_app(),
        host="127.0.0.1",
        port=MCP_PORT,
        log_level="info",
    )
