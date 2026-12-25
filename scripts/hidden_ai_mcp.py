"""An outside AI app for the walk: the official MCP Python SDK, signing in through Agora's real consent screen.

Run with a Python that has `mcp` installed. Prints one JSON object per line: {"open": url} when the member has to
approve in the browser, {"ready": [tool names]}, then one answer per request read from stdin ({"tool", "args"}).
"""
from __future__ import annotations

import asyncio
import json
import sys

import httpx2
from mcp import Client
from mcp.client.oauth import BrowserAuth
from mcp.client.streamable_http import streamable_http_client


def say(obj: dict) -> None:
    print(json.dumps(obj), flush=True)


async def open_url(url: str) -> None:
    say({"open": url})


async def main(server: str) -> None:
    auth = BrowserAuth("Walk Desktop Assistant", open_url=open_url)
    async with httpx2.AsyncClient(auth=auth, trust_env=False, timeout=180) as http:
        async with Client(streamable_http_client(server, http_client=http)) as client:
            say({"ready": [t.name for t in (await client.list_tools()).tools]})
            loop = asyncio.get_running_loop()
            while line := await loop.run_in_executor(None, sys.stdin.readline):
                req = json.loads(line)
                try:
                    res = await client.call_tool(req["tool"], req.get("args") or {})
                    say({"error": res.is_error, "text": "\n".join(getattr(c, "text", "") for c in res.content),
                         "data": res.structured_content})
                except Exception as exc:  # noqa: BLE001 - the walk reports it as the step's result
                    say({"error": True, "text": f"{type(exc).__name__}: {exc}"})


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
