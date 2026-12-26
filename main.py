import os, contextlib, secrets
from fastapi import FastAPI
from pydantic import BaseModel
from mcp.server.mcpserver import MCPServer
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.transport_security import TransportSecuritySettings

BASE = os.getenv("PUBLIC_URL", "http://localhost:8000")
TOKENS: dict[str, str] = {}          # replace with a DB table of hashed tokens

class Verifier:
    async def verify_token(self, token: str) -> AccessToken | None:
        uid = TOKENS.get(token)
        return AccessToken(token=token, client_id=uid, scopes=[], subject=uid) if uid else None

mcp = MCPServer("twiggy", token_verifier=Verifier(),
                auth=AuthSettings(issuer_url=BASE, resource_server_url=f"{BASE}/mcp", required_scopes=[]))

class Cart(BaseModel):
    user_id: str
    items: list[str]

@mcp.tool()
def view_cart() -> Cart:
    """Show the signed-in user's cart."""
    return Cart(user_id=get_access_token().client_id, items=[])

kw = {}
if os.getenv("ALLOWED_HOSTS"):
    kw["transport_security"] = TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=os.environ["ALLOWED_HOSTS"].split(","))
mcp_app = mcp.streamable_http_app(stateless_http=True, json_response=True, **kw)

@contextlib.asynccontextmanager
async def lifespan(app):
    async with mcp.session_manager.run():
        yield

app = FastAPI(lifespan=lifespan)

@app.post("/api/eval/token")
def eval_token(profile: dict):
    t = secrets.token_urlsafe(32); TOKENS[t] = f"user_{len(TOKENS)+1}"
    return {"token": t}

app.mount("/", mcp_app)              # last, so /api routes win; endpoint is exactly /mcp
