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
    async def check(self, creds: dict) -> dict:
        """Prueba la credencial sin publicar nada. Devuelve {"ok": True, "account": ...}."""
        ...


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

    async def check(self, creds):
        async with httpx.AsyncClient(timeout=30) as c:
            _, _, did = await self._session(c, creds)
        return {"ok": True, "account": creds["identifier"], "id": did}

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

    async def check(self, creds):
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get("https://api.x.com/2/users/me",
                            headers={"Authorization": f"Bearer {creds['access_token']}"})
            r.raise_for_status()
        u = r.json()["data"]
        return {"ok": True, "account": "@" + u["username"], "id": u["id"]}


class ThreadsDriver:
    """API de Threads (Meta). creds: {"access_token": token de larga duración con
    threads_basic y threads_content_publish, "user_id": opcional, por defecto "me"}.

    Publicar es en dos pasos: crear el contenedor y publicarlo. Un hilo se arma
    respondiendo a la publicación anterior (reply_to_id).
    """

    API = "https://graph.threads.net/v1.0"

    async def publish(self, parts, creds, reply_to):
        out: list[str] = []
        uid = creds.get("user_id", "me")
        prev = reply_to.external_id if reply_to and reply_to.external_id else None
        tok = {"access_token": creds["access_token"]}
        async with httpx.AsyncClient(timeout=30) as c:
            for text in parts:
                params = {"media_type": "TEXT", "text": text, **tok}
                if prev:
                    params["reply_to_id"] = prev
                r = await c.post(f"{self.API}/{uid}/threads", params=params)
                r.raise_for_status()
                r = await c.post(f"{self.API}/{uid}/threads_publish",
                                 params={"creation_id": r.json()["id"], **tok})
                r.raise_for_status()
                prev = r.json()["id"]
                out.append(prev)
        return out

    async def retract(self, ids, creds):
        async with httpx.AsyncClient(timeout=30) as c:
            for mid in reversed(ids):
                r = await c.delete(f"{self.API}/{mid}", params={"access_token": creds["access_token"]})
                r.raise_for_status()

    async def check(self, creds):
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(f"{self.API}/{creds.get('user_id', 'me')}",
                            params={"fields": "id,username", "access_token": creds["access_token"]})
            r.raise_for_status()
        u = r.json()
        return {"ok": True, "account": "@" + u.get("username", "?"), "id": u.get("id")}


REGISTRY: dict[Channel, Driver] = {
    Channel.bluesky: BlueskyDriver(),
    Channel.x: XDriver(),
    Channel.threads: ThreadsDriver(),
}
