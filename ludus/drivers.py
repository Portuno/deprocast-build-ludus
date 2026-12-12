"""Drivers de publicación, sólo por API oficial.

Canales sin driver (LinkedIn, Reddit, foros, vídeo…) terminan en `ready_manual`: el borrador
aprobado queda listo para que una persona lo publique. Se suman drivers de a uno.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol

import httpx

from .models import Channel, ReplyTarget


class Driver(Protocol):
    async def publish(self, parts: list[str], creds: dict, reply_to: ReplyTarget | None) -> list[str]: ...
    async def retract(self, ids: list[str], creds: dict) -> None: ...


class BlueskyDriver:
    """AT Protocol. creds: {"identifier": handle, "app_password": ..., "service": opcional}."""

    async def _session(self, c: httpx.AsyncClient, creds: dict) -> tuple[str, str, str]:
        base = creds.get("service", "https://bsky.social").rstrip("/")
        r = await c.post(f"{base}/xrpc/com.atproto.server.createSession",
                         json={"identifier": creds["identifier"], "password": creds["app_password"]})
        r.raise_for_status()
        s = r.json()
        return base, s["accessJwt"], s["did"]

    async def publish(self, parts, creds, reply_to):
        out, root, parent = [], None, None
        async with httpx.AsyncClient(timeout=30) as c:
            base, jwt, did = await self._session(c, creds)
            for text in parts:
                record = {"$type": "app.bsky.feed.post", "text": text,
                          "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
                if parent:
                    record["reply"] = {"root": root, "parent": parent}
                r = await c.post(f"{base}/xrpc/com.atproto.repo.createRecord",
                                 headers={"Authorization": f"Bearer {jwt}"},
                                 json={"repo": did, "collection": "app.bsky.feed.post", "record": record})
                r.raise_for_status()
                ref = {"uri": r.json()["uri"], "cid": r.json()["cid"]}
                root = root or ref
                parent = ref
                out.append(ref["uri"])
        return out

    async def retract(self, ids, creds):
        async with httpx.AsyncClient(timeout=30) as c:
            base, jwt, did = await self._session(c, creds)
            for uri in reversed(ids):
                r = await c.post(f"{base}/xrpc/com.atproto.repo.deleteRecord",
                                 headers={"Authorization": f"Bearer {jwt}"},
                                 json={"repo": did, "collection": "app.bsky.feed.post",
                                       "rkey": uri.rsplit("/", 1)[-1]})
                r.raise_for_status()


class XDriver:
    """API v2 de X. creds: {"access_token": token OAuth 2.0 de usuario con tweet.write}."""

    API = "https://api.x.com/2/tweets"

    async def publish(self, parts, creds, reply_to):
        out: list[str] = []
        prev = reply_to.external_id if reply_to and reply_to.external_id else None
        headers = {"Authorization": f"Bearer {creds['access_token']}"}
        async with httpx.AsyncClient(timeout=30) as c:
            for text in parts:
                body: dict = {"text": text}
                if prev:
                    body["reply"] = {"in_reply_to_tweet_id": prev}
                r = await c.post(self.API, headers=headers, json=body)
                r.raise_for_status()
                prev = r.json()["data"]["id"]
                out.append(prev)
        return out

    async def retract(self, ids, creds):
        headers = {"Authorization": f"Bearer {creds['access_token']}"}
        async with httpx.AsyncClient(timeout=30) as c:
            for tid in reversed(ids):
                (await c.delete(f"{self.API}/{tid}", headers=headers)).raise_for_status()


REGISTRY: dict[Channel, Driver] = {
    Channel.bluesky: BlueskyDriver(),
    Channel.x: XDriver(),
}
