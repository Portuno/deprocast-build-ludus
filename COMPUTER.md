# El Computer de Ludus

Marcas: **[L]** lo dijo Lautaro (documento del 13/12/2026) · **[P]** propuesta de Claude, para confirmar.

## El problema [L]

Ludus conecta las redes por API, y eso trae varios límites:

- las APIs tardan en aprobarse;
- en X la API es paga;
- en LinkedIn está restringida;
- no hacen todo lo que hace una persona: likes, comentarios, conexiones.

Grok tiene un «Computer»: un navegador que el agente maneja y que vos podés tomar. Le pasás usuario y contraseña y funciona, sin API. La idea es recrear eso dentro de Ludus.

## Qué hace Grok, en criollo [P]

No hay magia ni permisos especiales:

- es un Chromium que corre en una máquina, con un modelo que mira la página y decide dónde hacer clic;
- vos ves la pantalla y podés agarrar el mouse cuando hace falta;
- inicia sesión como inicias vos, con usuario y contraseña en la página real, y guarda la sesión;
- actúa **en tu cuenta, como si fueras vos**.

Las normas de cada red no cambian por usar un navegador en lugar de la API.

## Cómo queda en Ludus

```mermaid
flowchart LR
    E["Encargo"] --> T["Taller · Tribunal"]
    T --> P{"Puerta"}
    P -->|"via: api"| D["Driver oficial"]
    P -->|"via: computer<br/>siempre Bajo tutela"| A["Aprobás en el panel"]
    A --> Q["ready_manual"]
    Q --> C["Computer en tu máquina<br/>python -m ludus.computer cola"]
    C -->|"antes de enviar"| OK["Te pregunta: ¿publico?"]
    OK --> R["La red"]
    C -->|"login · 2FA · captcha · duda"| H["Tomás el control"]
    H --> C
    C -->|"URL + hashes de capturas"| AU["Auditoría encadenada"]
```

El Computer es un **driver más**: una red con `"via": "computer"` en la ficha del personaje no usa la API, y lo aprobado lo publica el navegador. Todo lo demás sigue igual: el encargo, el brief, las reglas, el auditor, la gobernanza y la auditoría.

## Las ocho piezas del documento, y dónde quedaron

| # | Pieza [L] | En Ludus |
|---|---|---|
| 1 | API primero donde exista y alcance | `SITES` en `computer.py`: si la red tiene API útil, la política es `usar_api` y el Computer no publica ahí. |
| 2 | Computer por personaje, perfil persistente y aislado, sesión iniciada por Lautaro | `~/.ludus/navegador/<cuenta>` con permisos 700, fuera del repo. `python -m ludus.computer login …` abre la ventana; iniciás sesión vos. **No se guarda la contraseña.** |
| 3 | Takeover humano: login, 2FA, captcha | Si aparece un login o el modelo pide «ayuda», el bucle se detiene y te pasa la ventana. Nunca resuelve captchas. |
| 4 | Acciones tipadas que pasan por Tribunal y Puerta | Hoy: `leer`, `publicar` y `comentar` (respondiendo a una URL). El texto que escribe es **exactamente** el del borrador aprobado: el modelo solo elige dónde hacer clic. |
| 5 | Auditoría visual | Capturas antes, justo antes de enviar y después, en `~/.ludus/evidencia/`. Su sha256, la URL y la hora van a la auditoría encadenada (`POST /drafts/{id}/published`). |
| 6 | Límites duros | El kill switch se revisa antes de cada cola, con `--max` acciones por corrida y el `daily_limit` del canal. `via: computer` tiene un tope fijo: nunca pasa de «Bajo tutela». |
| 7 | Disclosure | Sin `profile_disclosed`, el canal queda en sombras, igual que por API. |
| 8 | Memoria persistente | Fase IV del plan: Postgres y bóveda cifrada para las sesiones. |

## Política por sitio [P]

Para verla en tu máquina: `python -m ludus.computer sitios`.

| Sitio | Política | Por qué |
|---|---|---|
| LinkedIn | `tu_cuenta` | LinkedIn exige personas reales: un perfil personal de Galturn es una cuenta falsa y se cierra. Lo viable es **tu** sesión, publicando como la **página** de Galturn que administrás, con cada envío aprobado y poco volumen. Su Acuerdo de usuario prohíbe la automatización: el riesgo es para tu cuenta, igual que con Grok. |
| X | `usar_api` | Sus reglas de automatización prohíben automatizar la web. |
| Facebook, Instagram, Threads | `usar_api` | Meta prohíbe el acceso automatizado sin permiso, y su API ya está en Ludus. |
| Bluesky, Reddit | `usar_api` | La API es abierta o suficiente. Leer sí se puede. |
| Forocoches | `prohibido` | Prohíbe bots y multicuentas. |

Para sumar un sitio hay que agregarlo a `SITES` con su política, y leer antes sus normas.

## Qué queda afuera, a propósito

- Navegadores antidetect, proxies residenciales o trucos para que no se note que es automatizado.
- Resolver captchas.
- Guardar contraseñas en Vercel o en un JSON.
- Granjas de cuentas: el segundo personaje entra recién cuando Galturn tenga métricas y cero incidentes [L].

## Cómo se usa hoy (fase I del documento)

En tu máquina:

```bash
pip install -e '.[computer]' && playwright install chromium
```

```bash
python -m ludus.computer login joaquin_galturn linkedin
```

```bash
python -m ludus.computer leer joaquin_galturn linkedin
```

```bash
LUDUS_ADMIN_TOKEN=… LUDUS_LLM_BASE_URL=… LUDUS_LLM_API_KEY=… python -m ludus.computer cola --ludus https://tu-ludus.vercel.app
```

1. **`login`:** se abre Chromium y entrás con TU cuenta de LinkedIn.
2. **`leer`:** solo lee el feed y no escribe nada.
3. **`cola`:** publica lo aprobado y te pregunta antes de cada envío.

En la ficha de Galturn (`tenants/*.json`), el canal de LinkedIn queda así:

```json
"linkedin": {"enabled": true, "via": "computer", "handle": "Joaquín K. Galturn",
             "page_url": "https://www.linkedin.com/company/<página>/", "profile_disclosed": true}
```

## Siguientes pasos [P]

1. **Ver el Computer desde el panel.** Transmitir la pantalla (screencast por CDP) y un botón «tomar control», para no depender de la terminal. Sirve también para correrlo en un servidor con pantalla virtual en vez de en tu PC.
2. **Más acciones tipadas.** Like y conectar con una nota aprobada, cada una con su presupuesto diario.
3. **Lectura como sensor.** Lo que lee el Computer entra como contexto de encargos («qué se está diciendo»), siempre citando la URL.
4. **Sesiones en bóveda cifrada** cuando exista Postgres.
