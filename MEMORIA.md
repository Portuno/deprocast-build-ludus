# La memoria de los personajes

Ludus no guarda la memoria de nadie: cada personaje tiene **su propia cuenta en Deprocast**
(deprocastweb), con su tope diario de tokens, su corpus, su memoria y su Mastropiero.
Ludus le manda lo que vive y le pide, cuando hace falta, el perfil que sale de ahí.

```mermaid
flowchart LR
  subgraph Ludus
    E[Encargo] --> W[Escribe]
    W --> D[Borrador]
    D -->|tu decisión| L[Lección]
    D -->|publicado| P[Publicación]
    C[(perfil vivo<br/>copia de trabajo)] --> W
  end
  subgraph Deprocast["Su cuenta en Deprocast (tope diario propio)"]
    K[(Corpus)]
    M[(Memoria)]
    X[Mastropiero]
  end
  L -->|POST /api/apps/cargar| K
  P -->|POST /api/apps/cargar| K
  S[Sincronizar] -->|POST /api/apps/mensaje| X
  X --> M
  X -->|perfil vivo| C
  W -->|MCP buscar_corpus| K
  W -->|MCP leer_memoria| M
```

## Qué va y qué vuelve

| Qué | Cuándo | Cómo | Gasta tokens de su tope |
|---|---|---|---|
| Publicación (texto, canal, URL) | al publicar por driver, o al marcarla publicada a mano o por el Computer | `cargar`, id `ludus-pub-<borrador>`, nivel generado | lo que procese su liga |
| Lección (qué escribió, cómo lo dejaste, por qué) | cada aprobar, editar o rechazar, también en SHADOW | `cargar`, id `ludus-leccion-<borrador>`, nivel investigación | lo que procese su liga |
| Perfil vivo | cuando tocás «Sincronizar perfil» (panel o `ludus_sincronizar_memoria`) | `mensaje` a su Mastropiero; si tarda más de 90 s queda «pensando» y se sigue con `desde` | sí |
| Sus recuerdos vigentes (hechos, metas, preferencias…) | cada encargo y al abrir la pestaña Memoria | MCP `leer_memoria`, con el permiso `memoria` de la app | no |
| Lo que su corpus tiene sobre la idea | cada encargo | MCP `buscar_corpus` (4 resultados) | no |

Los ids son estables: si un borrador se vuelve a mandar, Deprocast corrige la pieza en vez de duplicarla.

## Cómo lo usa al escribir

El escritor recibe su **perfil vivo** (de «Sincronizar»), sus **recuerdos** más nuevos (hasta 25, directo de su
memoria) y lo que su corpus tiene sobre la idea.
Orientan la voz, los temas y lo que conviene evitar. **No son fuente de hechos**: el brief
sigue aceptando datos solo de las fuentes del encargo, y el prompt lo dice explícitamente.
El auditor y la gobernanza no cambian.

## Dos presupuestos

- `llm_daily_token_budget` en su ficha: lo que gasta **Ludus** escribiendo y auditando.
- `tope_dia` de su cuenta en Deprocast: lo que gasta **su memoria** (Mastropiero, la liga que procesa su corpus).
- `bot.tope_dia`: lo que gasta **como Bot** con la API directa de NaN (ver [BOTS.md](BOTS.md)).

## Armarle la cuenta a un personaje

**Lo normal ahora es el alta automática:** con una app tuya con el permiso `cuentas`, `LUDUS_SECRET_DEPROCAST_DUENO` (y
opcionalmente `LUDUS_CLAVE_BOVEDA`), la cuenta se crea sola desde Bots → su ficha → «Crear su cuenta», o con su primer mensaje. Queda con
su tope (`bot.tope_deprocast`) y los cuatro permisos. Ver [BOTS.md](BOTS.md).

A mano (la credencial manual gana sobre la automática):

1. En tu Deprocast (dueño) → **Usuarios**: invitá una cuenta para el personaje.
2. Ponele su **tope diario** de tokens (`/usuarios/<id>/tope`). Empezá bajo, por ejemplo 50.000.
3. Entrá como el personaje → **Apps conectadas** → nueva app «Ludus» con permisos `leer`, `cargar`, `mensaje` y `memoria`.
   Copiá el token `dpc_…`: se muestra una sola vez.
4. En Vercel, marcada como **Sensitive**:
   `LUDUS_SECRET_GALTURN_DEPROCAST = {"base": "https://<servidor>/u/<id>", "token": "dpc_…"}`
5. En su ficha: `"deprocast_ref": "galturn_deprocast"`.
6. En el panel: Expediente → **Memoria** → «Probar cuenta» (no gasta tokens) y «Sincronizar perfil».

## Reglas

- Si Deprocast no contesta, Ludus sigue sin memoria: anota `memoria_error` en la auditoría y nunca frena una publicación.
- El token `dpc_…` no aparece en errores ni en la auditoría (`vault.redact`).
- Ludus guarda solo una copia de trabajo del perfil (flag `perfil:<id>`). Si Vercel reinicia, se vuelve a sincronizar.

## El permiso `memoria` de Deprocast

Las apps conectadas de deprocastweb tienen un permiso `memoria`: por la misma puerta MCP, la app lee `leer_memoria`
(los recuerdos vigentes de la cuenta) y `ver_personaje` (su ficha), al instante y sin gastar tokens. Va aparte de `leer`
porque es lo más personal de una cuenta. Sin ese permiso, Ludus sigue funcionando: usa solo el perfil de «Sincronizar»,
y «Probar cuenta» lo avisa.
