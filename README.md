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
| 6. Salida | `drivers.py` | Publica y retira por API oficial: Bluesky y X por ahora. El resto queda listo para publicación manual. |

Alrededor están la API (`api.py`), el panel de revisión (`/`), Telegram (`telegram.py`) y el registro de auditoría encadenado por hash (`db.py`).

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
.venv/bin/pytest -q                      # 13 tests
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

## Endpoints

- `POST /events`: recibe una idea con sus fuentes y lanza el pipeline. Con `reply_to`, genera una respuesta a un contenido concreto.
- `GET /reviews/pending`, `POST /reviews/{id}/decision`: decisiones `approve`, `edit` o `reject`.
- `POST /personas/sync`: sincroniza la carpeta de personajes. `PUT /personas/{id}` hace lo mismo por API, pensado para que Deprocast lo llame.
- `POST /personas/{id}/mode`: cambia el modo, con el control de promoción.
- `GET /personas/{id}/agreement`: devuelve el acuerdo entre auditor y humano y los tokens gastados hoy.
- `POST /drafts/{id}/retract`: retira una publicación.
- `POST /killswitch`, `GET /status`, `GET /audit`.
- `POST /telegram/webhook`: recibe las decisiones tomadas en Telegram.

## Qué falta (siguientes plantas)

1. **Drivers.** Faltan Reddit (app registrada, cuenta marcada como bot), LinkedIn, Facebook/Instagram (Graph API) y YouTube (Data API). TikTok tiene una API de publicación con aprobación previa. Hasta que existan, los borradores de esos canales quedan en `ready_manual`.
2. **Vídeo.** Hoy los adaptadores de YouTube, TikTok e Instagram generan guiones por escena. Falta el render: TTS, subtítulos y FFmpeg en 9:16, más la etiqueta de contenido generado por IA de cada plataforma.
3. **Sensores.** Lectura de RSS y feeds para que los eventos lleguen solos y no solo por `POST /events`.
4. **Calendario.** Publicación programada dentro de las horas activas de cada personaje.
5. **Bóveda real.** Un backend para Bitwarden o 1Password.
6. **Foros como Forocoches.** La mayoría prohíbe bots y multicuentas. Para cada foro hay que conseguir permiso de la administración antes de sumar un driver. Mientras tanto, sus borradores se publican a mano.
