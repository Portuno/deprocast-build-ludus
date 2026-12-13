"""Drivers de publicación, sólo por API oficial.

Canales sin driver (TikTok, YouTube…) terminan en `ready_manual`: el borrador
aprobado queda listo para que una persona lo publique. Se suman drivers de a uno.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol

import asyncio
import hashlib

import httpx

from .models import Channel, ChannelConfig, ReplyTarget


class Driver(Protocol):
    async def publish(self, parts: list[str], creds: dict, reply_to: ReplyTarget | None,
                      media: dict | None = None, cfg: ChannelConfig | None = None) -> list[str]: ...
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

    async def publish(self, parts, creds, reply_to, media=None, cfg=None):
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

    async def publish(self, parts, creds, reply_to, media=None, cfg=None):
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

    async def publish(self, parts, creds, reply_to, media=None, cfg=None):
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

    async def publish(self, parts, creds, reply_to, media=None, cfg=None):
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


def _first_line(parts: list[str], limit: int) -> str:
    line = parts[0].strip().splitlines()[0] if parts and parts[0].strip() else "Sin título"
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


class FacebookPageDriver:
    """Pages API (Graph de Facebook). Un personaje es una página, nunca un perfil personal.

    creds: {"page_id": ..., "page_access_token": token de página con pages_manage_posts,
    "api_version": opcional}. Con imagen publica en /photos; si responde, comenta.
    """

    BASE = "https://graph.facebook.com"

    def _v(self, creds: dict) -> str:
        return f"{self.BASE}/{creds.get('api_version', 'v23.0')}"

    async def publish(self, parts, creds, reply_to, media=None, cfg=None):
        tok = {"access_token": creds["page_access_token"]}
        text = "\n\n".join(parts)
        async with httpx.AsyncClient(timeout=60) as c:
            if reply_to and reply_to.external_id:
                r = await c.post(f"{self._v(creds)}/{reply_to.external_id}/comments", data={"message": text, **tok})
            elif media and media.get("image_url"):
                r = await c.post(f"{self._v(creds)}/{creds['page_id']}/photos",
                                 data={"url": media["image_url"], "caption": text, **tok})
            else:
                r = await c.post(f"{self._v(creds)}/{creds['page_id']}/feed", data={"message": text, **tok})
            r.raise_for_status()
            j = r.json()
            return [j.get("post_id") or j["id"]]

    async def retract(self, ids, creds):
        async with httpx.AsyncClient(timeout=30) as c:
            for pid in reversed(ids):
                r = await c.delete(f"{self._v(creds)}/{pid}", params={"access_token": creds["page_access_token"]})
                r.raise_for_status()

    async def check(self, creds):
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(f"{self._v(creds)}/{creds['page_id']}",
                            params={"fields": "id,name", "access_token": creds["page_access_token"]})
            r.raise_for_status()
        u = r.json()
        return {"ok": True, "account": u.get("name", "?"), "id": u.get("id")}


_LI_RESERVED = set("\\|{}@[]()<>#*_~")


def linkedin_escape(text: str) -> str:
    """El campo `commentary` usa el formato «little text»: estos caracteres van escapados."""
    return "".join("\\" + ch if ch in _LI_RESERVED else ch for ch in text)


def linkedin_version(today: datetime | None = None) -> str:
    """LinkedIn exige la cabecera LinkedIn-Version (AAAAMM) y retira cada versión al año.
    Por defecto usamos la de hace dos meses: ya publicada y lejos de caducar."""
    d = today or datetime.now(timezone.utc)
    y, m = d.year, d.month - 2
    if m <= 0:
        y, m = y - 1, m + 12
    return f"{y}{m:02d}"


class LinkedInDriver:
    """Posts API de LinkedIn. creds: {"access_token": token con w_organization_social (página) o
    w_member_social, "author_urn": "urn:li:organization:123", "api_version": opcional AAAAMM}."""

    API = "https://api.linkedin.com/rest"

    def _h(self, creds: dict) -> dict:
        return {"Authorization": f"Bearer {creds['access_token']}",
                "LinkedIn-Version": str(creds.get("api_version") or linkedin_version()),
                "X-Restli-Protocol-Version": "2.0.0"}

    async def publish(self, parts, creds, reply_to, media=None, cfg=None):
        body = {
            "author": creds["author_urn"], "commentary": linkedin_escape("\n\n".join(parts)),
            "visibility": "PUBLIC", "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False,
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [],
                             "thirdPartyDistributionChannels": []},
        }
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{self.API}/posts", headers=self._h(creds), json=body)
            r.raise_for_status()
        return [r.headers.get("x-restli-id") or r.json().get("id")]

    async def retract(self, ids, creds):
        from urllib.parse import quote
        async with httpx.AsyncClient(timeout=30) as c:
            for urn in reversed(ids):
                r = await c.delete(f"{self.API}/posts/{quote(urn, safe='')}", headers=self._h(creds))
                r.raise_for_status()

    async def check(self, creds):
        urn = creds["author_urn"]
        async with httpx.AsyncClient(timeout=30) as c:
            if urn.startswith("urn:li:organization:"):
                r = await c.get(f"{self.API}/organizations/{urn.rsplit(':', 1)[-1]}", headers=self._h(creds))
                r.raise_for_status()
                name = r.json().get("localizedName", "?")
            else:
                r = await c.get("https://api.linkedin.com/v2/userinfo",
                                headers={"Authorization": f"Bearer {creds['access_token']}"})
                r.raise_for_status()
                name = r.json().get("name", "?")
        return {"ok": True, "account": name, "id": urn}


class RedditDriver:
    """API oficial de Reddit (OAuth, app «script» de la propia cuenta del personaje).

    creds: {"client_id", "client_secret", "username", "password"}. Con `reply_to.external_id`
    (fullname t3_/t1_) comenta; si no, abre un post de texto en el primer subreddit de
    `communities`. Reddit exige un User-Agent que identifique la app y su autor.
    """

    TOKEN = "https://www.reddit.com/api/v1/access_token"
    API = "https://oauth.reddit.com"

    def _ua(self, creds: dict) -> str:
        return f"python:ludus:v0.4 (by /u/{creds['username']})"

    async def _client(self, c: httpx.AsyncClient, creds: dict) -> dict:
        r = await c.post(self.TOKEN, auth=(creds["client_id"], creds["client_secret"]),
                         data={"grant_type": "password", "username": creds["username"], "password": creds["password"]},
                         headers={"User-Agent": self._ua(creds)})
        r.raise_for_status()
        j = r.json()
        if "access_token" not in j:
            raise RuntimeError(f"Reddit no dio token: {j.get('error', 'sin detalle')}")
        return {"Authorization": f"bearer {j['access_token']}", "User-Agent": self._ua(creds)}

    @staticmethod
    def _errors(j: dict) -> None:
        errs = j.get("json", {}).get("errors") or []
        if errs:
            raise RuntimeError("Reddit rechazó la publicación: " + "; ".join(" ".join(map(str, e)) for e in errs))

    async def publish(self, parts, creds, reply_to, media=None, cfg=None):
        text = "\n\n".join(parts)
        async with httpx.AsyncClient(timeout=30) as c:
            h = await self._client(c, creds)
            if reply_to and reply_to.external_id:
                r = await c.post(f"{self.API}/api/comment", headers=h,
                                 data={"thing_id": reply_to.external_id, "text": text, "api_type": "json"})
                r.raise_for_status()
                self._errors(r.json())
                return [r.json()["json"]["data"]["things"][0]["data"]["name"]]
            subs = [s for s in (cfg.communities if cfg else []) if s.strip()]
            if not subs:
                raise ValueError("Reddit: el canal no tiene subreddit en `communities` y el encargo no responde a nadie")
            r = await c.post(f"{self.API}/api/submit", headers=h, data={
                "sr": subs[0].removeprefix("r/").strip("/"), "kind": "self", "title": _first_line(parts, 300),
                "text": text, "api_type": "json"})
            r.raise_for_status()
            self._errors(r.json())
            return [r.json()["json"]["data"]["name"]]

    async def retract(self, ids, creds):
        async with httpx.AsyncClient(timeout=30) as c:
            h = await self._client(c, creds)
            for fullname in reversed(ids):
                (await c.post(f"{self.API}/api/del", headers=h, data={"id": fullname})).raise_for_status()

    async def check(self, creds):
        async with httpx.AsyncClient(timeout=30) as c:
            h = await self._client(c, creds)
            r = await c.get(f"{self.API}/api/v1/me", headers=h)
            r.raise_for_status()
        u = r.json()
        return {"ok": True, "account": "u/" + u.get("name", "?"), "id": u.get("id")}


class MastodonDriver:
    """API de Mastodon (fediverso). creds: {"instance": "https://botsin.space", "access_token":
    token de una app de la cuenta con write:statuses y read:accounts}."""

    async def publish(self, parts, creds, reply_to, media=None, cfg=None):
        base = creds["instance"].rstrip("/")
        h = {"Authorization": f"Bearer {creds['access_token']}"}
        prev = reply_to.external_id if reply_to and reply_to.external_id else None
        out: list[str] = []
        async with httpx.AsyncClient(timeout=30) as c:
            for i, text in enumerate(parts):
                body = {"status": text, "visibility": creds.get("visibility", "public")}
                if prev:
                    body["in_reply_to_id"] = prev
                r = await c.post(f"{base}/api/v1/statuses", json=body,
                                 headers=h | {"Idempotency-Key": "ludus-" + hashlib.sha256(f"{i}|{prev}|{text}".encode()).hexdigest()[:32]})
                r.raise_for_status()
                prev = r.json()["id"]
                out.append(prev)
        return out

    async def retract(self, ids, creds):
        base = creds["instance"].rstrip("/")
        async with httpx.AsyncClient(timeout=30) as c:
            for sid in reversed(ids):
                r = await c.delete(f"{base}/api/v1/statuses/{sid}",
                                   headers={"Authorization": f"Bearer {creds['access_token']}"})
                r.raise_for_status()

    async def check(self, creds):
        base = creds["instance"].rstrip("/")
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(f"{base}/api/v1/accounts/verify_credentials",
                            headers={"Authorization": f"Bearer {creds['access_token']}"})
            r.raise_for_status()
        u = r.json()
        return {"ok": True, "account": "@" + u.get("acct", "?"), "id": u.get("id"), "bot": u.get("bot", False)}


class TelegramDriver:
    """Bot API de Telegram, publicando en un canal propio donde el bot es administrador.

    creds: {"bot_token": de @BotFather, "chat_id": "@canal" o id numérico}. El token va en la
    ruta de la URL: `vault.redact` lo tapa en cualquier error.
    """

    API = "https://api.telegram.org"

    async def _call(self, c: httpx.AsyncClient, creds: dict, method: str, payload: dict) -> dict:
        r = await c.post(f"{self.API}/bot{creds['bot_token']}/{method}", json=payload)
        j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code != 200 or not j.get("ok"):
            raise RuntimeError(f"Telegram {method}: {j.get('description', r.status_code)}")
        return j["result"]

    async def publish(self, parts, creds, reply_to, media=None, cfg=None):
        text = "\n\n".join(parts)
        chat = creds["chat_id"]
        extra = {}
        if reply_to and reply_to.external_id:
            extra["reply_parameters"] = {"message_id": int(reply_to.external_id), "allow_sending_without_reply": True}
        out: list[str] = []
        async with httpx.AsyncClient(timeout=30) as c:
            if media and media.get("image_url"):
                cap = text if len(text) <= 1024 else ""
                m = await self._call(c, creds, "sendPhoto", {"chat_id": chat, "photo": media["image_url"],
                                                             "caption": cap, **extra})
                out.append(str(m["message_id"]))
                if cap:
                    return out
                extra = {"reply_parameters": {"message_id": m["message_id"]}}
            m = await self._call(c, creds, "sendMessage", {"chat_id": chat, "text": text,
                                                           "link_preview_options": {"is_disabled": True}, **extra})
            out.append(str(m["message_id"]))
        return out

    async def retract(self, ids, creds):
        async with httpx.AsyncClient(timeout=30) as c:
            for mid in reversed(ids):
                await self._call(c, creds, "deleteMessage", {"chat_id": creds["chat_id"], "message_id": int(mid)})

    async def check(self, creds):
        async with httpx.AsyncClient(timeout=30) as c:
            me = await self._call(c, creds, "getMe", {})
            chat = await self._call(c, creds, "getChat", {"chat_id": creds["chat_id"]})
        return {"ok": True, "account": f"@{me.get('username', '?')} → {chat.get('title') or chat.get('username')}",
                "id": str(chat.get("id"))}


class DiscordWebhookDriver:
    """Webhook de un canal de Discord (Ajustes del canal → Integraciones → Webhooks).

    creds: {"webhook_url": "https://discord.com/api/webhooks/<id>/<token>"}. Nunca menciona a nadie.
    """

    async def publish(self, parts, creds, reply_to, media=None, cfg=None):
        url = creds["webhook_url"].rstrip("/")
        body = {"content": "\n\n".join(parts)[:2000], "allowed_mentions": {"parse": []}}
        if media and media.get("image_url"):
            body["embeds"] = [{"image": {"url": media["image_url"]}}]
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(url, params={"wait": "true"}, json=body)
            r.raise_for_status()
        return [str(r.json()["id"])]

    async def retract(self, ids, creds):
        url = creds["webhook_url"].rstrip("/")
        async with httpx.AsyncClient(timeout=30) as c:
            for mid in reversed(ids):
                (await c.delete(f"{url}/messages/{mid}")).raise_for_status()

    async def check(self, creds):
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(creds["webhook_url"].rstrip("/"))
            r.raise_for_status()
        w = r.json()
        return {"ok": True, "account": w.get("name", "?"), "id": f"canal {w.get('channel_id')}"}


class DiscourseDriver:
    """Foros hechos con Discourse, y solo con permiso escrito de su administración.

    creds: {"base_url": "https://foro.example", "api_key": clave de usuario o de admin,
    "api_username": usuario del personaje}. Responde a un tema si `reply_to.external_id`
    es su id; si no, abre tema en la categoría (id numérico) del primer elemento de `communities`.
    """

    def _h(self, creds: dict) -> dict:
        return {"Api-Key": creds["api_key"], "Api-Username": creds["api_username"]}

    async def publish(self, parts, creds, reply_to, media=None, cfg=None):
        base = creds["base_url"].rstrip("/")
        body: dict = {"raw": "\n\n".join(parts)}
        if reply_to and reply_to.external_id:
            body["topic_id"] = int(reply_to.external_id)
        else:
            body["title"] = _first_line(parts, 120)
            cats = [s for s in (cfg.communities if cfg else []) if s.strip().isdigit()]
            if cats:
                body["category"] = int(cats[0])
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{base}/posts.json", headers=self._h(creds), json=body)
            r.raise_for_status()
        return [str(r.json()["id"])]

    async def retract(self, ids, creds):
        base = creds["base_url"].rstrip("/")
        async with httpx.AsyncClient(timeout=30) as c:
            for pid in reversed(ids):
                (await c.delete(f"{base}/posts/{pid}.json", headers=self._h(creds))).raise_for_status()

    async def check(self, creds):
        base = creds["base_url"].rstrip("/")
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get(f"{base}/u/{creds['api_username']}.json", headers=self._h(creds))
            r.raise_for_status()
        u = r.json().get("user", {})
        return {"ok": True, "account": f"{u.get('username', '?')} en {base}", "id": str(u.get("id"))}


REGISTRY: dict[Channel, Driver] = {
    Channel.bluesky: BlueskyDriver(),
    Channel.x: XDriver(),
    Channel.threads: ThreadsDriver(),
    Channel.instagram: InstagramDriver(),
    Channel.facebook: FacebookPageDriver(),
    Channel.linkedin: LinkedInDriver(),
    Channel.reddit: RedditDriver(),
    Channel.mastodon: MastodonDriver(),
    Channel.telegram: TelegramDriver(),
    Channel.discord: DiscordWebhookDriver(),
    Channel.forum: DiscourseDriver(),
}
