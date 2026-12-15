"""POST /mcp: the Model Context Protocol, streamable HTTP without sessions. One JSON-RPC message in, one out (or 202 for a
notification). It writes nothing but its audit row, so it asks for no Idempotency-Key. Mounted by app/modules/ask."""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError

from app.db import engine
from app.errors import ServiceError
from app.platform import audit
from app.platform.access import needs, signed_in
from app.platform.actor import Actor
from app.platform.errors import STATUS, DataError

from .tools import TOOLS, check_open

logger = logging.getLogger("tdi.mcp")
router = APIRouter(tags=["mcp"])
VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
INSTRUCTIONS = (
    "Finance figures of the Fakhruddin Group, read as the person signed in and cut to their access. Figures are computed by "
    "the data engine. Repeat a figure exactly as given, with its label (Certified, Composed or Exploratory), place, period and "
    "as-of date; never work out a figure yourself. To show an answer again, keep its reference id, not its figures. Read aloud "
    "only the `spoken` line. Nothing can be changed here.")


class RpcError(Exception):
    def __init__(self, code: int, message: str):
        self.code, self.message = code, message


def _reply(id_, result=None, error: RpcError | None = None) -> JSONResponse:
    body = {"jsonrpc": "2.0", "id": id_}
    body |= {"error": {"code": error.code, "message": error.message}} if error else {"result": jsonable_encoder(result)}
    return JSONResponse(body)


def _audit(action: str, name: str, **what) -> None:
    """One row a call. Only what was recognised is written: a name an assistant made up is not repeated."""
    with engine().begin() as conn:
        audit.record(conn, action, "mcp", name, after={k: v for k, v in what.items() if v} or None)


def _listed() -> list[dict]:
    out = []
    for name, tool in TOOLS.items():
        schema = tool.args.model_json_schema()
        schema.pop("title", None)
        out.append({"name": name, "title": tool.title, "description": tool.description, "inputSchema": schema,
                    "annotations": {"title": tool.title, "readOnlyHint": True, "destructiveHint": False,
                                    "openWorldHint": False}})
    return out


def _call(actor: Actor, params: dict) -> dict:
    name, sent = params.get("name"), params.get("arguments") or {}
    tool = TOOLS.get(name) if isinstance(name, str) else None
    if tool is None:
        _audit("mcp.refused", "unknown", code="unknown_tool")
        raise RpcError(-32602, "No such tool. See tools/list.")
    seen: dict = {}
    try:
        check_open(tool)
        answer = tool.run(actor, tool.args.model_validate(sent), seen)
    except ValidationError as error:
        fields = sorted({".".join(str(p) for p in e["loc"]) for e in error.errors() if e["type"] != "extra_forbidden"})
        _audit("mcp.refused", name, code="invalid")
        return _refused("invalid", "Check the arguments" + (f": {', '.join(fields)}." if fields else "."))
    except ServiceError as error:
        code = error.code if error.code in STATUS else "data_unavailable" if error.status_code >= 500 else "invalid"
        _audit("mcp.refused", name, code=code, **seen)
        detail = error.detail if isinstance(error, DataError) else error.message
        return _refused(code, detail, (getattr(error, "current", None) or {}).get("options")
                        if isinstance(getattr(error, "current", None), dict) else None)
    except Exception:
        _audit("mcp.refused", name, code="data_unavailable", **seen)
        raise
    _audit("mcp.read", name, **seen)
    answer = jsonable_encoder(answer)
    return {"content": [{"type": "text", "text": json.dumps(answer, ensure_ascii=False)}], "structuredContent": answer,
            "isError": False}


def _refused(code: str, detail: str, options: list[str] | None = None) -> dict:
    said = {"code": code, "detail": detail, **({"options": options} if options else {})}
    return {"content": [{"type": "text", "text": json.dumps(said, ensure_ascii=False)}], "structuredContent": said,
            "isError": True}


def _handle(actor: Actor, message: dict):
    method, params = message.get("method"), message.get("params") or {}
    if not isinstance(params, dict):
        raise RpcError(-32602, "`params` must be an object.")
    if method == "initialize":
        asked = params.get("protocolVersion")
        _audit("mcp.connected", "session")
        return {"protocolVersion": asked if asked in VERSIONS else VERSIONS[0], "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "treppan-data-intelligence", "title": "Treppan Data Intelligence", "version": "1.0.0"},
                "instructions": INSTRUCTIONS}
    if method == "ping":
        return {}
    if method == "tools/list":
        _audit("mcp.listed", "tools")
        return {"tools": _listed()}
    if method == "tools/call":
        return _call(actor, params)
    raise RpcError(-32601, "This server has tools only.")


@router.post("/mcp")
def mcp(request: Request, actor: Actor = Depends(needs(signed_in()))):
    if actor.previewing:
        raise DataError("forbidden", "Assistants are off while a role is previewed.")
    try:
        message = json.loads(getattr(request.state, "body", b"") or b"")
    except ValueError:
        return _reply(None, error=RpcError(-32700, "Send one JSON-RPC message."))
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return _reply(None, error=RpcError(-32600, "Send one JSON-RPC 2.0 message."))
    id_ = message.get("id")
    if id_ is None:
        return Response(status_code=202)                # a notification: nothing to answer
    if isinstance(id_, bool) or not isinstance(id_, (str, int)):
        return _reply(None, error=RpcError(-32600, "An id is a string or a number."))
    try:
        return _reply(id_, _handle(actor, message))
    except RpcError as error:
        return _reply(id_, error=error)
