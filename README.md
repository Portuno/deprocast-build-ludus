# 🏛 Ludus

Ludus es el edificio de Deprocast donde viven los **Personajes**: entidades de ficción, cada una con su trasfondo, sus cuentas, sus credenciales y su presupuesto de IA. Cada personaje convierte ideas o eventos en publicaciones para sus redes. Un sistema de gobernanza decide qué sale solo, qué espera tu aprobación y qué se queda en borrador.

La idea completa y lo que queremos construir están en **[IDEA.md](IDEA.md)**. Las preguntas abiertas están en **[PREGUNTAS.md](PREGUNTAS.md)**.

Por ahora funciona como un servicio independiente. Su contrato de datos (`Persona`, `Event`, `Draft`) está pensado para que Deprocast lo absorba después, junto a la Academia, la Fragua y el Panteón.

## Principio rector: personajes declarados

Cada personaje es **ficción declarada**, como un influencer virtual. La bio de cada perfil dice que es un personaje de ficción operado con IA, y el sistema lo hace cumplir:

- Un canal con `profile_disclosed: false` queda en SHADOW. Genera borradores, pero no publica.
- En Reddit y en los foros, cada mensaje lleva al pie el texto de `disclosure`.
- El auditor rechaza cualquier texto que se haga pasar por una persona real o que niegue ser una IA.
- Los personajes no se responden ni se amplifican entre sí (regla `interaccion_entre_personajes`).
- Solo se publica a través de las APIs oficiales.

## Los seis pisos (propuesta de nombres, para confirmar)

| Piso | Módulo | Qué hace |
|---|---|---|
| 1. Registro | `personas.py`, `tenants/*.json` | Ingiere el System Profile de Deprocast. Todo personaje nuevo entra en SHADOW. |
| 2. Bóveda | `vault.py` | Resuelve las credenciales a partir de referencias. Los JSON nunca guardan secretos. |
| 3. Taller | `adapters.py` | Crea el brief canónico, con hechos trazables a una fuente, y lo adapta a cada canal. |
| 4. Tribunal | `rules.py`, `auditor.py` | Aplica primero las reglas deterministas y después el LLM auditor, con una rúbrica y un veredicto en JSON. |
| 5. Puerta | `governance.py` | Decide el modo efectivo y la acción: shadow, revisión o publicación. |
| 6. Salida | `drivers.py` | Publica y retira por API oficial en once redes (ver Conexiones). Vídeo queda para publicación manual. |

Alrededor están:

- la API (`api.py`);
- el servidor MCP para otros agentes (`mcp.py`);
- la memoria de cada personaje, que vive en su cuenta de Deprocast (`memoria.py`, ver [MEMORIA.md](MEMORIA.md));
- el registro de conexiones (`connections.py`);
- el panel (`/`);
- Telegram (`telegram.py`);
- el registro de auditoría encadenado por hash (`db.py`).

## Gobernanza

El modo efectivo de cada canal es el **más estricto** entre estos cuatro:

1. El kill switch, que pone todo en PAUSED.
2. El modo del personaje.
3. El modo del canal.
4. Los pisos fijos: Reddit y foros nunca bajan de SUPERVISED, y un perfil sin divulgación queda en SHADOW.

| Modo | Qué pasa |
|---|---|
| SHADOW | Genera y audita, pero no publica nunca. Puedes etiquetar cada borrador con "¿lo habrías publicado?". |
| SUPERVISED | El borrador espera en el panel o en Telegram con las opciones aprobar, editar o rechazar. Caduca a las 24 h. |
| AUTONOMOUS | Publica solo si pasa las reglas y el auditor da un score de 0.8 o más. Si no, pasa a revisión humana. |
| PAUSED | No hace nada. |

Hay cuatro salvaguardas más:

- **Promoción a AUTONOMOUS.** Solo es posible si una persona etiquetó al menos 30 borradores y el acuerdo entre auditor y humano llega al 90 %. Los dos umbrales se configuran por variable de entorno.
- **Re-chequeo al publicar.** Justo antes de publicar se vuelven a comprobar el kill switch, el modo y las reglas. Esto vale también para un texto editado por ti.
- **Presupuesto por personaje.** Cada personaje tiene un límite diario de tokens (`llm_daily_token_budget`). Al agotarlo, deja de generar hasta el día siguiente.
- **Auditoría.** El registro es append-only: SQLite impide modificarlo o borrarlo, y `GET /audit` verifica la cadena de hashes.

## Puesta en marcha

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest -q
export LUDUS_ADMIN_TOKEN=elige-uno
.venv/bin/uvicorn app:app --port 8000
curl -X POST localhost:8000/personas/sync -H "Authorization: Bearer $LUDUS_ADMIN_TOKEN"
```

Si `LUDUS_LLM_BASE_URL` no está definida, Ludus usa un LLM simulado (`FakeLLM`). Sirve para probar el flujo sin gastar tokens.

| Variable | Uso |
|---|---|
| `LUDUS_LLM_BASE_URL`, `LUDUS_LLM_API_KEY` | Endpoint compatible con `/chat/completions`. **Falta confirmar que NaN Builders exponga uno.** Si no, solo hay que cambiar `OpenAICompatibleLLM`. |
| `LUDUS_WRITER_MODEL`, `LUDUS_AUDITOR_MODEL` | Modelos distintos para el redactor y el auditor. |
| `LUDUS_SECRETS_FILE` | JSON `{ref: {...}}` con permisos 600, fuera del repo. También se puede usar `LUDUS_SECRET_<REF>`. |
| `LUDUS_TELEGRAM_TOKEN`, `_CHAT_ID`, `_WEBHOOK_SECRET` | Tarjetas de aprobación por Telegram. |

Formato de las credenciales: para Bluesky, `{"identifier": "...", "app_password": "..."}` con un *app password*, no la contraseña principal. Para X, `{"access_token": "..."}`, un token OAuth 2.0 de usuario con permiso `tweet.write`.

## Despliegue en Vercel

Vercel detecta la app FastAPI en `app.py` (exporta `app`) e instala las dependencias de `requirements.txt`. No hace falta `vercel.json`.

1. En Vercel: **Add New → Project →** importar `Portuno/deprocast-build-ludus`. Framework: FastAPI, o "Other" si no lo detecta. Sin comando de build.
2. En **Settings → Environment Variables**, define `LUDUS_ADMIN_TOKEN` antes de compartir la URL. Después, en el panel, el botón **Token** guarda ese valor en el navegador.
3. Cada push a `main` despliega a producción. Cada push a otra rama genera una URL de *preview*.

Limitaciones de esta versión en Vercel:
- **Datos temporales.** La base SQLite vive en `/tmp` y se borra cuando la función se reinicia. Al arrancar vacía, se vuelve a cargar el personaje de ejemplo. Sirve para ver y probar el flujo, no para operar. Para persistir hay que pasar a Postgres (Neon, desde el Marketplace de Vercel) o Turso.
- **Sin LLM real.** Si no defines `LUDUS_LLM_BASE_URL`, los textos son de demostración.
- **Telegram.** El webhook funciona, pero con datos temporales una tarjeta puede apuntar a un borrador que ya no existe.

## El panel

- **Atrio:** la galería de personajes, con retrato, epíteto, modo y puertas.
- **Expediente de cada personaje**, en seis pestañas:
  - **Historia:** capítulos y vínculos.
  - **Voz:** citas, rasgos, objetivos y límites.
  - **Memoria:** su cuenta de Deprocast, su perfil vivo y los botones para probarla y sincronizarla.
  - **Puertas:** las redes, con la opción de probar cada conexión.
  - **Diario:** lo que escribió y qué pasó con cada borrador.
  - **Encargar:** pedirle algo nuevo.
  - **Ficha y fuentes:** el JSON completo y de dónde sale cada dato.
- **Borradores** y **Auditoría**.
- **Conexiones:** la matriz personajes × redes, con guía paso a paso.
- **Plan:** las seis fases y lo que falta.
- **Sistema:** los datos para conectar el MCP.

Cada personaje se describe en su ficha (`tenants/*.json`) con estos campos: `epithet`, `summary`, `origin`, `backstory` (capítulos), `traits`, `goals`, `quotes`, `relationships`, `appearance` (retrato, color, glifo y descripción) y `sources`.

## MCP: Ludus para otros agentes

Ludus es un servidor MCP (transporte Streamable HTTP) en `POST /mcp`. Tiene 39 herramientas: `ludus_estado`, `ludus_plan`, `ludus_listar_personajes`, `ludus_ver_personaje`, `ludus_guardar_personaje`, `ludus_sincronizar_personajes`, `ludus_cambiar_modo`, `ludus_diario`, `ludus_conexiones`, `ludus_probar_conexion`, `ludus_memoria`, `ludus_sincronizar_memoria`, `ludus_encargar`, `ludus_listar_borradores`, `ludus_decidir`, `ludus_marcar_publicado`, `ludus_retirar`, `ludus_kill_switch`, `ludus_auditoria`, `ludus_llaves` (solo lectura: nombres y campos, nunca valores), y las de los Bots: `ludus_bots`, `ludus_bot_mensajes`, `ludus_bot_hablar`, `ludus_bot_elegir`, `ludus_bot_detener`, `ludus_bot_crear_cuenta`, `ludus_bot_rutinas`, `ludus_bot_guardar_rutina`, `ludus_bot_borrar_rutina`, `ludus_bot_probar_rutina`, `ludus_bot_archivos`, `ludus_bot_escribir_archivo`, `ludus_bot_borrar_archivo`, `ludus_bot_reglas`, `ludus_bot_guardar_regla`, `ludus_bot_borrar_regla`, `ludus_bot_permiso`, `ludus_bot_radar` y `ludus_bot_radar_marcar`.

```bash
claude mcp add --transport http ludus https://TU-DOMINIO/mcp --header "Authorization: Bearer TU_TOKEN"
```

- **Token:** `LUDUS_MCP_TOKEN`; si no existe, se usa `LUDUS_ADMIN_TOKEN`.
- **Límites:** un agente encarga, lee, etiqueta y rechaza. Aprobar borradores pendientes requiere `LUDUS_MCP_PUEDE_APROBAR=1`. Por MCP los modos y los permisos de los Bots solo se endurecen, y el kill switch se activa pero no se desactiva.
- **Al día:** cada endpoint de la API tiene su herramienta (`COVERAGE` en `mcp.py`), y un test falla si falta alguna. Ver `CLAUDE.md`.

## Conexiones: todo desde un lugar

La vista **Conexiones** del panel es el centro de mando: una matriz de personajes × redes. Cada cruce dice en qué estado está (no está, apagada, sin driver, falta la llave, falta la bio, lista). Al tocarlo muestra:

- la variable de entorno exacta que hay que cargar;
- la forma del JSON;
- los pasos para crear la cuenta y sacar el token;
- un botón para probar la llave sin publicar nada.

Lo mismo está por MCP con `ludus_conexiones` (`vista: "matriz"`).

| Red | Estado | Credencial (`LUDUS_SECRET_<REF>` con un JSON) |
|---|---|---|
| Bluesky | publica por API | `{"identifier": "...", "app_password": "..."}` |
| X | publica por API | `{"access_token": "..."}` (OAuth 2.0 de usuario, `tweet.write`) |
| Threads | publica por API | `{"access_token": "...", "user_id": "opcional"}` |
| Instagram | publica por API (imagen) | `{"access_token": "...", "ig_user_id": "opcional"}` |
| Facebook (página) | publica por API, con imagen opcional | `{"page_id": "...", "page_access_token": "..."}` |
| LinkedIn (página) | publica por API | `{"access_token": "...", "author_urn": "urn:li:organization:..."}` |
| Reddit | publica por API, tope SUPERVISED | `{"client_id", "client_secret", "username", "password"}` y el subreddit en `communities` |
| Mastodon | publica por API | `{"instance": "https://...", "access_token": "..."}` |
| Telegram (canal) | publica por API, con imagen opcional | `{"bot_token": "...", "chat_id": "@canal"}` |
| Discord | publica por API (webhook) | `{"webhook_url": "https://discord.com/api/webhooks/..."}` |
| Foros Discourse | publica por API, tope SUPERVISED | `{"base_url", "api_key", "api_username"}`, y la categoría en `communities` |
| TikTok, YouTube, Reels | planificadas | necesitan antes el render de vídeo |

Foros sin API (como Forocoches) quedan fuera: prohíben bots y no se usan navegadores automatizados ni antidetect. Los errores nunca muestran el token, tampoco los que van en la URL (Telegram, Discord).

## El Computer (sin API)

Algunas redes no tienen API útil, como LinkedIn para personas. Para esos casos, una red puede ir con `"via": "computer"`: lo aprobado lo publica un navegador real en tu máquina, con tu sesión, como el Computer de Grok.

- Nunca guarda contraseñas: iniciás sesión vos, una vez.
- Te pregunta antes de cada envío.
- Te pasa el control ante un login, 2FA o captcha.
- Deja capturas con su hash en la auditoría.
- Solo actúa donde su política por sitio lo permite.

Con `python -m ludus.computer estacion`, el navegador se ve en vivo en la vista **Computer** del panel. Desde ahí lo manejás: tomás el control, respondés «¿publico?» y le pasás la posta al agente.

Para tenerla siempre disponible, en un servidor con túnel HTTPS: [deploy/estacion/README.md](deploy/estacion/README.md).

Arquitectura, política y uso: [COMPUTER.md](COMPUTER.md). `POST /drafts/{id}/published` (o `ludus_marcar_publicado`) cierra un borrador publicado a mano o por el Computer.

## Memoria

Cada personaje tiene su propia cuenta en Deprocast, con su tope diario de tokens. Ahí entran sus publicaciones y cada decisión de su editor (aprobar, editar, rechazar, con el motivo). Su Mastropiero arma con eso un perfil vivo que el personaje lee antes de escribir, junto con sus recuerdos más nuevos (con el permiso `memoria` de su app, sin gastar tokens) y lo que su corpus tiene sobre la idea. Orienta su voz y sus temas, pero nunca es fuente de hechos. Si Deprocast no contesta, Ludus escribe sin memoria. Pasos y diagrama: [MEMORIA.md](MEMORIA.md).

## Bots

Los personajes también trabajan para vos. Cada uno es un Bot con su chat (vista **Bots**), su trabajo, una cola de tareas y herramientas: recordar y anotar en su memoria de Deprocast, consultar a su Mastropiero, preguntarle a otro Bot, mostrarte opciones, leer páginas públicas, trabajar en su propia carpeta de archivos y proponer publicaciones, que pasan por la puerta de Ludus como cualquier otra. Además tienen rutinas: tareas con horario (cron) que hacen solas.

Gasta créditos de NaN Builders de dos bolsillos, cada uno con su tope:

- **La API directa de NaN:** una clave universal (`LUDUS_NAN_API_KEY`), medida y topeada por Bot.
- **Su propia cuenta de Deprocast:** se da de alta sola desde la tuya, con el permiso `cuentas`. Su token se guarda cifrado.

Solo tus mensajes son instrucciones. Corre mejor como app de NaN Builders (el `Dockerfile` de la raíz, con disco en `/data`) o en un servidor con `./deploy/servidor/instalar.sh`. Todo en [BOTS.md](BOTS.md).

## Plan

La vista **Plan** (y `GET /plan`, y la herramienta MCP `ludus_plan`) muestra las seis fases y una lista viva de pendientes, separada en «te toca a vos» y «le toca a Ludus», calculada con el estado real. El diagrama está en [PLAN.md](PLAN.md).

## Instagram

Instagram no publica texto solo. Cada borrador de Instagram lleva una imagen:

- **La del encargo:** campo «Imagen para Instagram» del panel, o `media_url` por MCP. Tiene que ser un JPEG en una URL pública `https`.
- **Una tarjeta generada por Ludus:** si no le das imagen, Ludus crea una tarjeta de 1080×1350 con la frase, el emblema y el epíteto del personaje, y la marca «Personaje de ficción · creado con IA». Se sirve en `/media/<borrador>.jpg`, que es de donde Meta la descarga al publicar. Ludus necesita conocer su URL pública: en Vercel la toma sola del dominio de producción y, si no, se define con `LUDUS_PUBLIC_URL`.

El pie de foto lo escribe el personaje, con hasta 2200 caracteres y sin enlaces. Antes de usarlo, ten en cuenta estos límites de la API:

- Hasta 100 publicaciones cada 24 horas.
- El token dura 60 días.
- La API no permite borrar publicaciones: se retiran desde la app.
- Los Reels llegarán con el render de vídeo.

## Endpoints

- `POST /events`: recibe una idea con sus fuentes y lanza el pipeline. Con `reply_to`, genera una respuesta a un contenido concreto.
- `GET /reviews/pending`, `POST /reviews/{id}/decision`: decisiones `approve`, `edit` o `reject`.
- `POST /personas/sync`: sincroniza la carpeta de personajes. `PUT /personas/{id}` hace lo mismo por API, pensado para que Deprocast lo llame.
- `GET /personas/{id}`: devuelve la ficha completa con sus conexiones y métricas. `GET /personas/{id}/diario` devuelve su línea de tiempo.
- `POST /personas/{id}/mode`: cambia el modo, con el control de promoción.
- `GET /connections` y `GET /personas/{id}/connections`: muestran el registro de redes y el estado de cada puerta. `GET /connections/matrix` da la matriz completa. `GET /plan` da las fases y los pendientes. `POST /personas/{id}/connections/{canal}/check` prueba una credencial.
- `POST /mcp`: servidor MCP. `GET /retratos/{clave}.svg`: retratos de los personajes.
- `GET /personas/{id}/memoria`, `POST /personas/{id}/memoria/probar` y `POST /personas/{id}/memoria/sincronizar`: su memoria en Deprocast.
- `GET /bots`, `GET /bots/{id}`, `GET|POST /bots/{id}/mensajes`, `POST /bots/{id}/opciones/{mensaje}`, `POST /bots/{id}/detener`, `POST /bots/{id}/cuenta`, `GET /bots/eventos` (SSE), `/bots/{id}/rutinas[/{rutina}[/probar]]`, `/bots/{id}/archivos[/{ruta}]`, `/bots/{id}/reglas[/{regla}]`, `POST /bots/{id}/permisos/{mensaje}` y `GET /rutinas/latido`: los Bots ([BOTS.md](BOTS.md)).
- `GET /personas/{id}/agreement`: devuelve el acuerdo entre auditor y humano y los tokens gastados hoy.
- `POST /drafts/{id}/retract`: retira una publicación.
- `POST /killswitch`, `GET /status`, `GET /audit`.
- `POST /telegram/webhook`: recibe las decisiones tomadas en Telegram.

## Qué falta (siguientes plantas)

1. **Memoria.** Postgres persistente y bóveda cifrada para cargar y renovar tokens desde el panel (fase 4 de [PLAN.md](PLAN.md)).
2. **Vídeo.** Hoy los adaptadores de YouTube, TikTok e Instagram generan guiones por escena. Falta el render: TTS, subtítulos y FFmpeg en 9:16, más la etiqueta de contenido generado por IA de cada plataforma.
3. **Sensores.** Lectura de RSS y feeds para que los eventos lleguen solos y no solo por `POST /events`.
4. **Calendario.** Publicación programada dentro de las horas activas de cada personaje.
5. **Bóveda real.** Un backend para Bitwarden o 1Password.
6. **Foros sin API, como Forocoches.** La mayoría prohíbe bots y multicuentas. Solo entran foros Discourse con permiso escrito de su administración; el resto se publica a mano.
