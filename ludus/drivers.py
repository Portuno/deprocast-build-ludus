"""Drivers de publicación, sólo por API oficial.

Canales sin driver (LinkedIn, Reddit, foros, vídeo…) terminan en `ready_manual`: el borrador
aprobado queda listo para que una persona lo publique. Se suman drivers de a uno.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol

import asyncio

import httpx

from .models import Channel, ReplyTarget


class Driver(Protocol):
    async def publish(self, parts: list[str], creds: dict, reply_to: ReplyTarget | None,
                      media: dict | None = None) -> list[str]: ...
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

    async def publish(self, parts, creds, reply_to, media=None):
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

    async def publish(self, parts, creds, reply_to, media=None):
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

    async def publish(self, parts, creds, reply_to, media=None):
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


class InstagramDriver:
    """API de Instagram con inicio de sesión de Instagram (graph.instagram.com).

    creds: {"access_token": token de larga duración con instagram_business_basic e
    instagram_business_content_publish, "ig_user_id": opcional (por defecto se consulta),
    "api_version": opcional}.

    Publicar es en dos pasos: crear el contenedor con la imagen (Meta la descarga de una
    URL pública) y publicarlo cuando esté listo. Instagram no admite posts de solo texto.
    """

    BASE = "https://graph.instagram.com"
    POLL_SECONDS = 1.5

    def _v(self, creds: dict) -> str:
        return f"{self.BASE}/{creds.get('api_version', 'v23.0')}"

    async def _user_id(self, c: httpx.AsyncClient, creds: dict) -> str:
        if creds.get("ig_user_id"):
            return str(creds["ig_user_id"])
        r = await c.get(f"{self._v(creds)}/me", params={"fields": "user_id,username",
                                                        "access_token": creds["access_token"]})
        r.raise_for_status()
        return str(r.json()["user_id"])

    async def publish(self, parts, creds, reply_to, media=None):
        if not media or not media.get("image_url"):
            raise ValueError("Instagram necesita una imagen: el borrador no tiene ninguna")
        tok = {"access_token": creds["access_token"]}
        async with httpx.AsyncClient(timeout=60) as c:
            uid = await self._user_id(c, creds)
            r = await c.post(f"{self._v(creds)}/{uid}/media",
                             params={"image_url": media["image_url"], "caption": "\n\n".join(parts), **tok})
            r.raise_for_status()
            container = r.json()["id"]
            for _ in range(10):  # Meta descarga y procesa la imagen; esperamos a FINISHED
                st = await c.get(f"{self._v(creds)}/{container}", params={"fields": "status_code", **tok})
                st.raise_for_status()
                code = st.json().get("status_code")
                if code == "FINISHED":
                    break
                if code in ("ERROR", "EXPIRED"):
                    raise RuntimeError(f"Instagram rechazó la imagen (estado {code})")
                await asyncio.sleep(self.POLL_SECONDS)
            r = await c.post(f"{self._v(creds)}/{uid}/media_publish", params={"creation_id": container, **tok})
            r.raise_for_status()
            return [r.json()["id"]]

    async def retract(self, ids, creds):
        raise NotImplementedError("La API de Instagram no permite borrar publicaciones: hay que hacerlo desde la app.")

    async def check(self, creds):
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(f"{self._v(creds)}/me", params={"fields": "user_id,username",
                                                            "access_token": creds["access_token"]})
            r.raise_for_status()
            u = r.json()
            q = await c.get(f"{self._v(creds)}/{u['user_id']}/content_publishing_limit",
                            params={"fields": "quota_usage,config", "access_token": creds["access_token"]})
        out = {"ok": True, "account": "@" + u.get("username", "?"), "id": str(u["user_id"])}
        if q.status_code == 200 and q.json().get("data"):
            row = q.json()["data"][0]
            out["cuota"] = f"{row.get('quota_usage', 0)}/{row.get('config', {}).get('quota_total', 100)} publicaciones en 24 h"
        return out


REGISTRY: dict[Channel, Driver] = {
    Channel.bluesky: BlueskyDriver(),
    Channel.x: XDriver(),
    Channel.threads: ThreadsDriver(),
    Channel.instagram: InstagramDriver(),
}
