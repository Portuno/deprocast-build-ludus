"""Servidor MCP de Ludus (Streamable HTTP, JSON-RPC 2.0) en POST /mcp.

Otros agentes operan Ludus con las mismas reglas que el panel. Hay tres límites:
  · Un agente puede encargar, leer, etiquetar shadow y rechazar. Aprobar o editar
    un borrador pendiente solo se permite con LUDUS_MCP_PUEDE_APROBAR=1.
  · Por MCP los modos solo se endurecen (nunca se sube a AUTONOMOUS).
  · El kill switch se puede activar, pero solo se desactiva desde el panel.

Para mantenerlo al día: cada endpoint nuevo de la API se agrega aquí y en COVERAGE.
El test test_mcp_cubre_la_api falla si falta alguno.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from . import bots, computer, connections, cuentas, governance, llaves, memoria, permisos, personas, pipeline, plan, radar
from .config import Settings
from .db import PENDING, SHADOWED, Store
from .llm import BudgetedLLM, FakeLLM
from .models import Channel, Decision, DecisionKind, Event, ManualPublication, Mode, MODE_STRICTNESS, Persona

PROTOCOL_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
SERVER_INFO = {"name": "ludus", "title": "Ludus · personajes de Deprocast", "version": "0.11.0"}
INSTRUCTIONS = (
    "Ludus es el edificio de Deprocast donde viven personajes de ficción declarados. "
    "Empieza con ludus_listar_personajes y ludus_ver_personaje. Para que un personaje escriba, "
    "usa ludus_encargar: genera borradores que pasan por reglas, auditor y gobernanza. "
    "Nada se publica sin pasar por la puerta: en SHADOW nunca, en SUPERVISED espera a una persona. "
    "Los personajes también son Bots que trabajan para su dueño: ludus_bots los lista y ludus_bot_hablar les escribe."
)

# Endpoint REST → herramienta MCP equivalente. Mantener sincronizado (lo comprueba un test).
# Las únicas rutas que a propósito no van por MCP, con el porqué.
SIN_MCP: dict[str, str] = {
    "GET /computer/acceso": "da el token para manejar el Computer (y contestar «¿publico?»): solo el panel",
    "GET /computer/estacion": "el Computer de casa lo maneja la estación y el panel, no un agente",
    "PUT /computer/estacion": "registra la estación de casa con su token: solo `python -m ludus.casa`",
    "DELETE /computer/estacion": "la da de baja la estación de casa al cerrarse",
    "PUT /llaves/{ref}": "los secretos de las redes los carga solo una persona, en el panel",
    "DELETE /llaves/{ref}": "los secretos de las redes los maneja solo una persona, en el panel",
    "GET /respaldo": "baja la base entera (con las llaves cifradas) y puede apagar este Ludus: solo el dueño, "
                     "con `python -m ludus.local traer`",
}

COVERAGE: dict[str, str] = {
    "GET /status": "ludus_estado",
    "GET /personas": "ludus_listar_personajes",
    "GET /personas/{pid}": "ludus_ver_personaje",
    "PUT /personas/{pid}": "ludus_guardar_personaje",
    "POST /personas/sync": "ludus_sincronizar_personajes",
    "POST /personas/{pid}/mode": "ludus_cambiar_modo",
    "GET /personas/{pid}/agreement": "ludus_ver_personaje",
    "GET /personas/{pid}/diario": "ludus_diario",
    "GET /personas/{pid}/connections": "ludus_conexiones",
    "POST /personas/{pid}/connections/{channel}/check": "ludus_probar_conexion",
    "GET /connections": "ludus_conexiones",
    "GET /connections/matrix": "ludus_conexiones",
    "GET /plan": "ludus_plan",
    "POST /events": "ludus_encargar",
    "GET /drafts": "ludus_listar_borradores",
    "GET /reviews/pending": "ludus_listar_borradores",
    "POST /reviews/{did}/decision": "ludus_decidir",
    "POST /drafts/{did}/retract": "ludus_retirar",
    "POST /drafts/{did}/published": "ludus_marcar_publicado",
    "GET /computer": "ludus_conexiones",
    "GET /personas/{pid}/memoria": "ludus_memoria",
    "POST /personas/{pid}/memoria/probar": "ludus_memoria",
    "POST /personas/{pid}/memoria/sincronizar": "ludus_sincronizar_memoria",
    "POST /killswitch": "ludus_kill_switch",
    "GET /audit": "ludus_auditoria",
    "GET /bots": "ludus_bots",
    "GET /bots/{pid}": "ludus_bots",
    "GET /bots/eventos": "ludus_bot_mensajes",  # el stream en vivo: por MCP se lee el chat
    "GET /bots/{pid}/mensajes": "ludus_bot_mensajes",
    "POST /bots/{pid}/mensajes": "ludus_bot_hablar",
    "POST /bots/{pid}/opciones/{mid}": "ludus_bot_elegir",
    "POST /bots/{pid}/detener": "ludus_bot_detener",
    "POST /bots/{pid}/cuenta": "ludus_bot_crear_cuenta",
    "GET /bots/{pid}/rutinas": "ludus_bot_rutinas",
    "GET /rutinas/latido": "ludus_bot_rutinas",  # con latido=true
    "POST /bots/{pid}/rutinas": "ludus_bot_guardar_rutina",
    "POST /bots/{pid}/rutinas/{rid}": "ludus_bot_guardar_rutina",
    "DELETE /bots/{pid}/rutinas/{rid}": "ludus_bot_borrar_rutina",
    "POST /bots/{pid}/rutinas/{rid}/probar": "ludus_bot_probar_rutina",
    "GET /bots/{pid}/archivos": "ludus_bot_archivos",
    "GET /bots/{pid}/archivos/{ruta:path}": "ludus_bot_archivos",
    "PUT /bots/{pid}/archivos/{ruta:path}": "ludus_bot_escribir_archivo",
    "DELETE /bots/{pid}/archivos/{ruta:path}": "ludus_bot_borrar_archivo",
    "GET /bots/{pid}/reglas": "ludus_bot_reglas",
    "GET /llaves": "ludus_llaves",
    "POST /bots/{pid}/reglas": "ludus_bot_guardar_regla",
    "DELETE /bots/{pid}/reglas/{rid}": "ludus_bot_borrar_regla",
    "POST /bots/{pid}/permisos/{mid}": "ludus_bot_permiso",
    "GET /bots/{pid}/radar": "ludus_bot_radar",
    "POST /bots/{pid}/radar/{rid}": "ludus_bot_radar_marcar",
}


@dataclass
class Tool:
    name: str
    title: str
    description: str
    schema: dict
    handler: Callable[[dict], Awaitable[Any]]
    read_only: bool = False


class ToolError(Exception):
    pass


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


STR = {"type": "string"}
CHANNELS = {"type": "string", "enum": [c.value for c in Channel]}


def build_tools(store: Store, llm: BudgetedLLM, s: Settings, notify=None, engine=None) -> dict[str, Tool]:
    can_approve = os.environ.get("LUDUS_MCP_PUEDE_APROBAR") == "1"

    def persona_or_fail(pid: str) -> Persona:
        p = store.get_persona(pid)
        if not p:
            raise ToolError(f"no existe el personaje «{pid}». Usa ludus_listar_personajes.")
        return p

    async def estado(_):
        return {"kill_switch": store.killed(), "pendientes": len(store.list_drafts(PENDING)),
                "auditoria_integra": store.verify_audit(), "mcp_puede_aprobar": can_approve,
                "personajes": [{"id": p.id, "nombre": p.name, "modo": p.mode.value} for p in store.list_personas()]}

    async def listar(_):
        return [{"id": p.id, "nombre": p.name, "epiteto": p.epithet, "resumen": p.summary, "modo": p.mode.value,
                 "canales": [c.value for c, cfg in p.channels.items() if cfg.enabled]} for p in store.list_personas()]

    async def ver(a):
        p = persona_or_fail(a["persona_id"])
        n, rate = governance.agreement(store, p.id)
        return {"personaje": p.model_dump(mode="json"),
                "conexiones": connections.persona_status(p),
                "acuerdo_auditor_humano": {"etiquetados": n, "acuerdo": rate},
                "tokens_hoy": store.tokens_today(p.id)}

    async def guardar(a):
        p = Persona.model_validate(a["personaje"])
        personas.upsert(store, p, actor="mcp")
        return {"guardado": p.id, "modo": store.get_persona(p.id).mode.value,
                "nota": "Un personaje nuevo entra siempre en SHADOW; el modo no cambia al guardar."}

    async def sincronizar(_):
        return personas.sync_dir(store, s.tenants_dir)

    async def cambiar_modo(a):
        p = persona_or_fail(a["persona_id"])
        target = Mode(a["modo"])
        if MODE_STRICTNESS[target] < MODE_STRICTNESS[p.mode]:
            raise ToolError("Por MCP solo se puede endurecer el modo (p. ej. a SHADOW o PAUSED). "
                            "Para darle más autonomía, hazlo desde el panel.")
        store.upsert_persona(p.model_copy(update={"mode": target}))
        store.audit("mcp", "mode_changed", p.id, {"de": p.mode.value, "a": target.value, "motivo": a.get("motivo", "")})
        return {"id": p.id, "modo": target.value}

    async def diario(a):
        p = persona_or_fail(a["persona_id"])
        return diary(store, p.id, int(a.get("limite", 50)))

    async def conexiones(a):
        if a.get("persona_id"):
            return connections.persona_status(persona_or_fail(a["persona_id"]))
        if a.get("vista") == "matriz":
            return connections.matrix(store.list_personas())
        if a.get("vista") == "computer":
            return computer.describe()
        return connections.describe()

    async def plan_(_):
        real = not isinstance(getattr(llm, "inner", llm), FakeLLM)
        return {"fases": plan.fases(), "pendientes": plan.pendientes(store, s, llm_real=real)}

    async def probar(a):
        return await connections.check(persona_or_fail(a["persona_id"]), Channel(a["canal"]))

    async def encargar(a):
        ev = Event.model_validate(a)
        out = await pipeline.run_event(ev, store, llm, s, notify)
        return {"borradores": out, "nota": "" if out else "No se generó nada: kill switch, personaje en pausa o presupuesto agotado."}

    async def listar_borradores(a):
        store.expire_reviews()
        return store.list_drafts(a.get("estado"), a.get("persona_id"), int(a.get("limite", 50)))

    async def decidir(a):
        store.expire_reviews()
        d = store.get_draft(a["borrador_id"])
        if not d:
            raise ToolError("borrador inexistente")
        kind = DecisionKind(a["decision"])
        if d["status"] == PENDING and kind != DecisionKind.reject and not can_approve:
            raise ToolError("Aprobar o editar borradores pendientes por MCP está desactivado "
                            "(LUDUS_MCP_PUEDE_APROBAR). Puedes rechazarlo o dejarlo para el panel.")
        dec = Decision(decision=kind, body=a.get("cuerpo"), feedback=a.get("motivo", ""),
                       actor=f"mcp:{a.get('agente', 'anonimo')}")
        return await pipeline.apply_decision(d["id"], dec, store, s.public_url)

    async def marcar_publicado(a):
        pub = ManualPublication(url=a.get("url", ""), via=a.get("via", "manual"), evidencia=a.get("evidencia") or {},
                                pasos=int(a.get("pasos", 0)), actor=f"mcp:{a.get('agente', 'anonimo')}")
        return await pipeline.mark_published(a["borrador_id"], pub, store)

    async def memoria_(a):
        p = persona_or_fail(a["persona_id"])
        if a.get("probar"):
            return await memoria.probe(store, p)
        return await memoria.view(store, p)

    async def sincronizar_memoria(a):
        p = persona_or_fail(a["persona_id"])
        if store.killed():
            raise ToolError("kill switch activo")
        try:
            return await memoria.sync(store, p)
        except memoria.MemoryError as e:
            raise ToolError(str(e))

    async def retirar(a):
        return await pipeline.retract(a["borrador_id"], store, actor="mcp")

    async def kill(a):
        if not a.get("activar", True):
            raise ToolError("El kill switch solo se desactiva desde el panel.")
        store.set_flag("kill_switch", "on")
        store.audit("mcp", "kill_switch", None, {"on": True, "motivo": a.get("motivo", "")})
        return {"kill_switch": True}

    async def auditoria(a):
        return {"integra": store.verify_audit(), "entradas": store.audit_log(int(a.get("limite", 50)))}

    def eng() -> "bots.Bots":
        if engine is None:
            raise ToolError("los Bots no están disponibles en este servidor")
        return engine

    async def bots_(a):
        e = eng()
        if a.get("persona_id"):
            return await e.summary(persona_or_fail(a["persona_id"]), con_deprocast=True)
        prim = e.primary()
        return {"bots": [await e.summary(p) for p in e.roster()], "primario": prim.id if prim else None,
                "listo": {"nan": e.chat is not None, "cuentas": cuentas.ready()}}

    async def bot_mensajes(a):
        persona_or_fail(a["persona_id"])
        return {"mensajes": eng().messages(a["persona_id"], after=int(a.get("despues", 0)),
                                           limit=max(1, min(int(a.get("limite", 50)), 200))),
                **eng().state_of(a["persona_id"])}

    async def bot_hablar(a):
        persona_or_fail(a["persona_id"])
        try:
            return await eng().ask_and_wait(a["persona_id"], a["texto"], actor=f"mcp:{a.get('agente', 'agente')}")
        except bots.BotError as e:
            raise ToolError(str(e)) from None

    async def bot_elegir(a):
        persona_or_fail(a["persona_id"])
        e = eng()
        try:
            m = e.choose(a["persona_id"], int(a["mensaje_id"]), a["opcion"], actor=f"mcp:{a.get('agente', 'agente')}")
        except bots.BotError as err:
            raise ToolError(str(err)) from None
        await e.run(a["persona_id"])
        return {"mensaje": m, "respuestas": [x for x in e.messages(a["persona_id"], after=m["id"])
                                             if x["rol"] in (bots.BOT, bots.CARD, bots.SYSTEM)]}

    async def bot_detener(a):
        persona_or_fail(a["persona_id"])
        return eng().stop(a["persona_id"], actor="mcp")

    async def bot_cuenta(a):
        p = persona_or_fail(a["persona_id"])
        try:
            return await cuentas.provision(store, p, actor="mcp")
        except cuentas.CuentaError as e:
            raise ToolError(str(e)) from None

    def bot_call(fn):
        try:
            return fn()
        except (bots.BotError, ValueError) as e:  # ArchivoError y CronError son ValueError
            raise ToolError(str(e)) from None

    async def bot_rutinas(a):
        if a.get("latido"):
            return {"corrieron": await eng().heartbeat()}
        persona_or_fail(a.get("persona_id", ""))
        return {"rutinas": eng().routines(a["persona_id"])}

    async def bot_guardar_rutina(a):
        persona_or_fail(a["persona_id"])
        data = {k: a.get(k) for k in ("nombre", "cron", "tarea", "activa")}
        rid = int(a["rutina_id"]) if a.get("rutina_id") else None
        return bot_call(lambda: eng().save_routine(a["persona_id"], data, actor=f"mcp:{a.get('agente', 'agente')}", rid=rid))

    async def bot_borrar_rutina(a):
        persona_or_fail(a["persona_id"])
        return bot_call(lambda: eng().delete_routine(a["persona_id"], int(a["rutina_id"]), actor="mcp"))

    async def bot_probar_rutina(a):
        persona_or_fail(a["persona_id"])
        e = eng()
        m = bot_call(lambda: e.fire_routine(a["persona_id"], int(a["rutina_id"]), actor="mcp", manual=True))
        await e.run(a["persona_id"])
        return {"mensaje": m, "respuestas": [x for x in e.messages(a["persona_id"], after=m["id"])
                                             if x["rol"] in (bots.BOT, bots.CARD, bots.SYSTEM)]}

    async def bot_archivos(a):
        persona_or_fail(a["persona_id"])
        sp = eng().espacio(a["persona_id"])
        if a.get("ruta"):
            return bot_call(lambda: sp.leer(a["ruta"], int(a.get("desde") or 0)))
        return {"archivos": sp.listar(), "uso": sp.uso()}

    async def bot_escribir_archivo(a):
        persona_or_fail(a["persona_id"])
        r = bot_call(lambda: eng().espacio(a["persona_id"]).escribir(a["ruta"], a.get("contenido", ""), bool(a.get("agregar"))))
        store.audit("mcp", "bot_archivo", f"{a['persona_id']}:{r['ruta']}", {"bytes": r["bytes"]})
        return r

    async def bot_borrar_archivo(a):
        persona_or_fail(a["persona_id"])
        r = bot_call(lambda: eng().espacio(a["persona_id"]).borrar(a["ruta"]))
        store.audit("mcp", "bot_archivo_borrado", f"{a['persona_id']}:{a['ruta']}", {})
        return r

    # Permisos: por MCP solo se endurece. Aflojar (permitir, borrar una regla que pregunta o bloquea, aceptar un
    # pedido) es como aprobar un borrador: requiere LUDUS_MCP_PUEDE_APROBAR=1.
    async def llaves_(a):
        return {"llaves": llaves.listar()}

    async def bot_reglas(a):
        persona_or_fail(a["persona_id"])
        return {"reglas": eng().reglas.listar(a["persona_id"]), "defecto": permisos.DEFECTO}

    async def bot_guardar_regla(a):
        persona_or_fail(a["persona_id"])
        if a.get("tipo") == "permitir" and not can_approve:
            raise ToolError("por MCP solo se agregan reglas de preguntar o bloquear (permitir requiere LUDUS_MCP_PUEDE_APROBAR=1)")
        return bot_call(lambda: eng().reglas.guardar(a["persona_id"], a.get("tipo", ""), a.get("herramienta", "*"),
                                                     a.get("patron", ""), a.get("texto", ""), "mcp", validas=bots.TOOL_NAMES))

    async def bot_borrar_regla(a):
        persona_or_fail(a["persona_id"])
        r = next((x for x in eng().reglas.listar(a["persona_id"]) if x["id"] == int(a["regla_id"])), None)
        if not r:
            raise ToolError("esa regla no existe")
        if r["tipo"] != "permitir" and not can_approve:
            raise ToolError("borrar una regla que pregunta o bloquea afloja los permisos: requiere LUDUS_MCP_PUEDE_APROBAR=1")
        return bot_call(lambda: eng().reglas.borrar(a["persona_id"], int(a["regla_id"]), "mcp"))

    async def bot_radar(a):
        persona_or_fail(a["persona_id"])
        return {"sugerencias": radar.listar(store, a["persona_id"]), **radar.resumen(store, a["persona_id"])}

    async def bot_radar_marcar(a):
        persona_or_fail(a["persona_id"])
        try:
            return radar.marcar(store, a["persona_id"], int(a["sugerencia_id"]), a.get("estado", ""), "mcp")
        except radar.RadarError as e:
            raise ToolError(str(e))
        except KeyError:
            raise ToolError("no existe esa sugerencia")

    async def bot_permiso(a):
        persona_or_fail(a["persona_id"])
        if a.get("decision") != "negar" and not can_approve:
            raise ToolError("por MCP solo se puede negar un pedido de permiso (aceptarlo requiere LUDUS_MCP_PUEDE_APROBAR=1)")
        r = bot_call(lambda: eng().decide(a["persona_id"], int(a["mensaje_id"]), a.get("decision", ""), "mcp"))
        await eng().run(a["persona_id"])
        r["respuestas"] = [x for x in eng().messages(a["persona_id"], after=r["mensaje"]["id"])
                           if x["rol"] in (bots.BOT, bots.CARD, bots.SYSTEM, bots.PERMIT, bots.RADAR)]
        return r

    pid = {"persona_id": STR}
    tools = [
        Tool("ludus_estado", "Estado de Ludus", "Kill switch, pendientes, integridad de la auditoría y personajes.",
             _obj({}), estado, True),
        Tool("ludus_listar_personajes", "Listar personajes", "Todos los personajes con epíteto, resumen, modo y canales.",
             _obj({}), listar, True),
        Tool("ludus_ver_personaje", "Ver personaje", "Ficha completa: trasfondo, rasgos, citas, relaciones, conexiones y métricas.",
             _obj(pid, ["persona_id"]), ver, True),
        Tool("ludus_guardar_personaje", "Crear o actualizar personaje",
             "Guarda la ficha de un personaje (mismo esquema que tenants/*.json). Nunca cambia su modo.",
             _obj({"personaje": {"type": "object"}}, ["personaje"]), guardar),
        Tool("ludus_sincronizar_personajes", "Sincronizar personajes", "Vuelve a leer la carpeta tenants/.",
             _obj({}), sincronizar),
        Tool("ludus_cambiar_modo", "Endurecer modo", "Pasa un personaje a un modo más estricto (SHADOW, PAUSED…).",
             _obj(pid | {"modo": {"type": "string", "enum": [m.value for m in Mode]}, "motivo": STR}, ["persona_id", "modo"]),
             cambiar_modo),
        Tool("ludus_diario", "Diario del personaje", "Lo que escribió, lo que se decidió y lo que publicó, por orden.",
             _obj(pid | {"limite": {"type": "integer"}}, ["persona_id"]), diario, True),
        Tool("ludus_conexiones", "Conexiones",
             "Sin persona_id: las redes que soporta Ludus, con pasos para conectarlas. Con persona_id: el estado de "
             "sus puertas y la variable de entorno de cada credencial. Con vista=matriz: personajes × redes. "
             "Con vista=computer: qué sitios puede usar el Computer (navegador) y con qué política.",
             _obj(pid | {"vista": {"type": "string", "enum": ["redes", "matriz", "computer"]}}), conexiones, True),
        Tool("ludus_plan", "Plan de Ludus", "Las seis fases y la lista viva de lo que falta, y a quién le toca.",
             _obj({}), plan_, True),
        Tool("ludus_probar_conexion", "Probar conexión", "Comprueba la credencial de un canal sin publicar nada.",
             _obj(pid | {"canal": CHANNELS}, ["persona_id", "canal"]), probar, True),
        Tool("ludus_encargar", "Encargar a un personaje",
             "Le das una idea (y fuentes) a un personaje; genera borradores por canal que pasan por reglas, auditor y "
             "gobernanza. Para Instagram puedes pasar media_url con una imagen; si no, se genera una tarjeta.",
             _obj({"persona_id": STR, "idea": STR,
                   "sources": {"type": "array", "items": _obj({"url": STR, "title": STR, "facts": {"type": "array", "items": STR}}, ["url"])},
                   "channels": {"type": "array", "items": CHANNELS},
                   "reply_to": _obj({"channel": CHANNELS, "url": STR, "author": STR, "external_id": STR, "context": STR},
                                    ["channel", "url", "author"]),
                   "media_url": {"type": "string", "description": "Imagen JPEG pública (https) para Instagram. "
                                 "Sin ella, Ludus genera una tarjeta con la frase."}},
                  ["persona_id", "idea"]), encargar),
        Tool("ludus_listar_borradores", "Listar borradores", "Filtra por estado (pending_review, shadowed, published…) y personaje.",
             _obj({"estado": STR, "persona_id": STR, "limite": {"type": "integer"}}), listar_borradores, True),
        Tool("ludus_decidir", "Decidir sobre un borrador",
             "approve/edit/reject. En shadow solo etiqueta. Aprobar pendientes requiere LUDUS_MCP_PUEDE_APROBAR=1.",
             _obj({"borrador_id": STR, "decision": {"type": "string", "enum": ["approve", "edit", "reject"]},
                   "cuerpo": {"type": "array", "items": STR}, "motivo": STR, "agente": STR}, ["borrador_id", "decision"]),
             decidir),
        Tool("ludus_marcar_publicado", "Marcar como publicado",
             "Cierra un borrador listo para publicar a mano: ya salió (a mano o por el Computer). Guarda URL y "
             "hashes de evidencia en la auditoría.",
             _obj({"borrador_id": STR, "url": STR, "via": {"type": "string", "enum": ["manual", "computer"]},
                   "evidencia": {"type": "object"}, "pasos": {"type": "integer"}, "agente": STR}, ["borrador_id"]),
             marcar_publicado),
        Tool("ludus_memoria", "Memoria del personaje",
             "Su perfil vivo (lo que aprendió de su editor y de lo que publicó), que vive en su cuenta de Deprocast, "
             "sus recuerdos vigentes (si su app tiene el permiso «memoria»; si no, recuerdos=null) "
             "y el estado de esa conexión con los pasos para armarla. Con probar=true comprueba la cuenta sin gastar tokens.",
             _obj(pid | {"probar": {"type": "boolean"}}, ["persona_id"]), memoria_, True),
        Tool("ludus_sincronizar_memoria", "Sincronizar memoria",
             "Le pide al Mastropiero de su cuenta de Deprocast que lea las lecciones nuevas, las anote en su memoria "
             "y devuelva el perfil vivo. Gasta tokens de su tope diario en Deprocast. Si tarda, queda «pensando»: "
             "consultalo con ludus_memoria.",
             _obj(pid, ["persona_id"]), sincronizar_memoria),
        Tool("ludus_retirar", "Retirar publicación", "Borra de la red una publicación hecha por un driver.",
             _obj({"borrador_id": STR}, ["borrador_id"]), retirar),
        Tool("ludus_kill_switch", "Kill switch", "Detiene toda generación y publicación. Solo se desactiva desde el panel.",
             _obj({"activar": {"type": "boolean"}, "motivo": STR}), kill),
        Tool("ludus_auditoria", "Auditoría", "Últimas entradas del registro inmutable y si la cadena verifica.",
             _obj({"limite": {"type": "integer"}}), auditoria, True),
        Tool("ludus_bots", "Bots", "Los personajes como Bots que trabajan para su dueño: trabajo, estado (libre, "
             "trabajando, en cola), gasto de NaN de hoy contra su tope y su cuenta de Deprocast. Con persona_id, uno "
             "solo y el gasto de su cuenta en Deprocast.", _obj(pid), bots_, True),
        Tool("ludus_bot_mensajes", "Chat de un Bot", "Los mensajes del chat de un Bot (los tuyos, sus respuestas, "
             "las herramientas que usó, las tarjetas de opciones). Con despues=<id>, solo lo nuevo.",
             _obj(pid | {"despues": {"type": "integer"}, "limite": {"type": "integer"}}, ["persona_id"]), bot_mensajes, True),
        Tool("ludus_bot_hablar", "Hablarle a un Bot", "Le escribe a un Bot como su dueño y espera la respuesta. "
             "Trabaja con sus herramientas (memoria en Deprocast, otros Bots, leer la web, proponer publicaciones "
             "que pasan por la gobernanza). Gasta créditos de NaN de su tope.",
             _obj(pid | {"texto": STR, "agente": STR}, ["persona_id", "texto"]), bot_hablar),
        Tool("ludus_bot_elegir", "Elegir en una tarjeta", "Contesta una tarjeta de opciones de un Bot y espera lo que sigue.",
             _obj(pid | {"mensaje_id": {"type": "integer"}, "opcion": STR, "agente": STR},
                  ["persona_id", "mensaje_id", "opcion"]), bot_elegir),
        Tool("ludus_bot_detener", "Detener un Bot", "Cancela lo que tiene en cola y frena lo que está haciendo.",
             _obj(pid, ["persona_id"]), bot_detener),
        Tool("ludus_bot_crear_cuenta", "Crear la cuenta de Deprocast de un Bot",
             "Da de alta su cuenta de Deprocast desde la del dueño (o rota su token si ya existe), con su tope "
             "(bot.tope_deprocast). El token queda cifrado en Ludus y nunca se muestra.",
             _obj(pid, ["persona_id"]), bot_cuenta),
        Tool("ludus_bot_rutinas", "Rutinas de un Bot", "Sus rutinas (horario, tarea, activa o propuesta por el Bot, "
             "próxima corrida). Con latido=true (sin persona_id) corre las que ya tocan, como el cron.",
             _obj(pid | {"latido": {"type": "boolean"}}), bot_rutinas),
        Tool("ludus_bot_guardar_rutina", "Crear o editar una rutina",
             "Una tarea que el Bot hace solo, con horario cron de 5 campos en su zona horaria (p. ej. «0 9 * * 1-5»). "
             "Sin rutina_id la crea; con rutina_id la edita (activa=true activa una propuesta por el Bot). "
             "Como mucho cada 10 minutos.",
             _obj(pid | {"rutina_id": {"type": "integer"}, "nombre": STR, "cron": STR, "tarea": STR,
                         "activa": {"type": "boolean"}, "agente": STR}, ["persona_id"]), bot_guardar_rutina),
        Tool("ludus_bot_borrar_rutina", "Borrar una rutina", "Borra una rutina de un Bot.",
             _obj(pid | {"rutina_id": {"type": "integer"}}, ["persona_id", "rutina_id"]), bot_borrar_rutina),
        Tool("ludus_bot_probar_rutina", "Probar una rutina", "La corre ahora, sin cambiar su horario, y espera la respuesta.",
             _obj(pid | {"rutina_id": {"type": "integer"}}, ["persona_id", "rutina_id"]), bot_probar_rutina),
        Tool("ludus_bot_archivos", "Archivos de un Bot", "Sin ruta: lista su carpeta de trabajo. Con ruta: lee ese "
             "archivo (por partes con desde).", _obj(pid | {"ruta": STR, "desde": {"type": "integer"}}, ["persona_id"]),
             bot_archivos, True),
        Tool("ludus_bot_escribir_archivo", "Escribir un archivo de un Bot",
             "Deja un archivo de texto en su carpeta de trabajo (p. ej. un brief o datos para que trabaje).",
             _obj(pid | {"ruta": STR, "contenido": STR, "agregar": {"type": "boolean"}}, ["persona_id", "ruta", "contenido"]),
             bot_escribir_archivo),
        Tool("ludus_bot_borrar_archivo", "Borrar un archivo de un Bot", "Borra un archivo o carpeta de su carpeta de trabajo.",
             _obj(pid | {"ruta": STR}, ["persona_id", "ruta"]), bot_borrar_archivo),
        Tool("ludus_llaves", "Llaves cargadas desde el panel",
             "Qué credenciales de redes se cargaron cifradas en el panel (nombre, campos y fecha; nunca los valores). "
             "Cargarlas o borrarlas lo hace solo una persona en el panel.",
             _obj({}, []), llaves_, read_only=True),
        Tool("ludus_bot_reglas", "Reglas de permiso de un Bot",
             "Sus reglas (preguntar, permitir, bloquear) y qué pregunta por defecto antes de cada herramienta.",
             _obj(pid, ["persona_id"]), bot_reglas, read_only=True),
        Tool("ludus_bot_guardar_regla", "Agregar una regla de permiso",
             "tipo: preguntar | bloquear (permitir requiere LUDUS_MCP_PUEDE_APROBAR=1). herramienta: su nombre o «*». "
             "patron: texto que tienen que contener los argumentos (* y ? comodines; «=valor» exacto).",
             _obj(pid | {"tipo": {"type": "string", "enum": ["preguntar", "permitir", "bloquear"]}, "herramienta": STR,
                         "patron": STR, "texto": STR}, ["persona_id", "tipo"]), bot_guardar_regla),
        Tool("ludus_bot_borrar_regla", "Borrar una regla de permiso",
             "Borra una regla. Si pregunta o bloquea, afloja los permisos: requiere LUDUS_MCP_PUEDE_APROBAR=1.",
             _obj(pid | {"regla_id": {"type": "integer"}}, ["persona_id", "regla_id"]), bot_borrar_regla),
        Tool("ludus_bot_permiso", "Contestar un pedido de permiso",
             "decision: negar (siempre) o una_vez / siempre (requiere LUDUS_MCP_PUEDE_APROBAR=1). El Bot retoma con la respuesta.",
             _obj(pid | {"mensaje_id": {"type": "integer"}, "decision": {"type": "string", "enum": ["una_vez", "siempre", "negar"]}},
                  ["persona_id", "mensaje_id", "decision"]), bot_permiso),
        Tool("ludus_bot_radar", "Sugerencias del radar de LinkedIn",
             "Lo que un Bot le sugirió a su dueño en LinkedIn (posteos, personas), con el porqué y su estado. "
             "El clic lo hace siempre una persona: ningún Bot da «Me gusta» ni conecta.",
             _obj(pid, ["persona_id"]), bot_radar, read_only=True),
        Tool("ludus_bot_radar_marcar", "Marcar una sugerencia del radar",
             "estado: hecho (la persona ya hizo el clic) o saltado. Solo lleva la cuenta: no hace nada en LinkedIn.",
             _obj(pid | {"sugerencia_id": {"type": "integer"}, "estado": {"type": "string", "enum": ["hecho", "saltado"]}},
                  ["persona_id", "sugerencia_id", "estado"]), bot_radar_marcar),
    ]
    return {t.name: t for t in tools}


def diary(store: Store, pid: str, limit: int = 50) -> list[dict]:
    """Línea de tiempo del personaje: borradores y su destino."""
    out = []
    for d in store.list_drafts(persona_id=pid, limit=limit):
        out.append({"ts": d["published_at"] or d["created_at"], "borrador": d["id"], "canal": d["channel"],
                    "estado": d["status"], "modo": d["mode"], "texto": d["body"],
                    "veredicto": d["verdict"], "decidido_por": d["decided_by"], "etiqueta": d["human_label"],
                    "imagen": _image_of(d)})
    return out


def _image_of(d: dict) -> str | None:
    m = d.get("media") or {}
    return m.get("image_url") or (f"/media/{d['id']}.jpg" if m.get("card") else None)


def _result(rid, result):
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def _error(rid, code, msg):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": msg}}


async def handle(msg: Any, tools: dict[str, Tool]) -> dict | None:
    """Procesa un mensaje JSON-RPC. Devuelve None para notificaciones."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
        return _error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")
    rid, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
    if rid is None:  # notificación (p. ej. notifications/initialized)
        return None
    if method == "initialize":
        asked = params.get("protocolVersion")
        version = asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        return _result(rid, {"protocolVersion": version, "capabilities": {"tools": {"listChanged": False}},
                             "serverInfo": SERVER_INFO, "instructions": INSTRUCTIONS})
    if method == "ping":
        return _result(rid, {})
    if method == "tools/list":
        return _result(rid, {"tools": [
            {"name": t.name, "title": t.title, "description": t.description, "inputSchema": t.schema,
             "annotations": {"readOnlyHint": t.read_only, "destructiveHint": t.name in ("ludus_retirar",)}}
            for t in tools.values()]})
    if method == "tools/call":
        t = tools.get(params.get("name"))
        if not t:
            return _error(rid, -32602, f"herramienta desconocida: {params.get('name')}")
        try:
            data = await t.handler(params.get("arguments") or {})
        except (ToolError, pipeline.LudusError, ValueError, KeyError) as e:
            return _result(rid, {"content": [{"type": "text", "text": str(e)}], "isError": True})
        text = json.dumps(data, ensure_ascii=False, indent=1, default=str)
        res = {"content": [{"type": "text", "text": text}]}
        if isinstance(data, dict):
            res["structuredContent"] = data
        return _result(rid, res)
    return _error(rid, -32601, f"método no soportado: {method}")
