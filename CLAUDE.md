# Ludus: reglas para quien trabaje en este repo

## Cómo trabajamos (leé esto primero)

- El dueño es Lautaro (GitHub: Portuno). Hablale en español rioplatense, con voseo: claro, corto, sin jerga.
- **`main` es producción:** el Ludus de NaN Builders (https://deprocast-build-ludus-lautarosky-lautaro.apps.nan.builders)
  se actualiza solo desde `main` en unos 5 minutos.
  - Podés commitear y pushear a `main` directo, siempre con los tests en verde (`.venv/bin/pytest -q`).
  - Después del push, confirmá que `/health` muestre el commit nuevo.
  - Si se muda a la compu del dueño, producción pasa a ser `python -m ludus.local`: actualizar es
    `python -m ludus.local actualizar`.
- Commits a nombre de `Portuno <67520107+Portuno@users.noreply.github.com>`. En el mensaje, nunca el nombre de un modelo.
- El repo `Portuno/deprocastweb` (Deprocast): ahí se trabaja en una rama y se pregunta antes de mergear.
- **Secretos:** nunca en el chat, en el repo ni en la ficha de un personaje.
  - Van en variables de entorno o en las llaves cifradas del panel.
  - Si el dueño pega uno en el chat, no lo uses ni lo repitas: pedile que lo cambie.
  - No le pidas el token de dueño: lo que lo necesita, lo corre él en su terminal.
- **En LinkedIn y en el Computer:** nada de evadir captchas o detección, ni de automatizar «Me gusta» o «Conectar».
  El Computer sugiere y una persona hace el clic.
- **Qué sigue:**
  - mudar Ludus a la compu Linux del dueño (skill `mudanza-local`, `deploy/local/README.md`);
  - después, probar ahí el Computer con LinkedIn real (radar, ensayo, tocar para pausar, notas);
  - más adelante, un agente de escritorio estilo freefall.
  - Telegram no, por ahora.

## El MCP va siempre al día con la API

`ludus/mcp.py` expone Ludus a otros agentes. Si tocas la API, tocas el MCP en el mismo cambio:

1. Cada endpoint nuevo de `ludus/api.py` necesita su herramienta en `build_tools()` y su entrada en `COVERAGE`. Si falta, `tests/test_mcp_conexiones.py::test_mcp_cubre_la_api` falla. La única salida es `SIN_MCP`, con el porqué (hoy: el token del Computer).
2. Al agregar, quitar o cambiar herramientas, sube `SERVER_INFO["version"]` (semver) y actualiza la sección «MCP» del README.
3. El MCP no puede saltarse la gobernanza:
   - No sube modos.
   - No desactiva el kill switch.
   - Solo aprueba pendientes con `LUDUS_MCP_PUEDE_APROBAR=1`.

## Conexiones a redes: de una en una

Para sumar una red:

1. Escribe el driver en `ludus/drivers.py` con `publish`, `retract` y `check`, siempre por API oficial.
2. Regístralo en `REGISTRY` y pasa su estado a `"api"` en `ludus/connections.py`.
   Completa también `account`, `steps` y `secret_example`: alimentan la matriz y la guía del panel (y `ludus_plan`).
   `test_todas_las_redes_con_driver_tienen_pasos` lo comprueba. Si la red es nueva, súmala al enum `Channel` y a `SPECS` en `adapters.py`.
3. Agrega tests con `httpx.MockTransport`, sin red real.
4. Ningún error puede devolver ni auditar un secreto: usa `vault.redact()`. Si el token va en la ruta de la URL (como en Telegram o Discord), agrega su patrón en `vault._PATH_SECRETS`.

No se usan navegadores antidetect, proxies para esquivar detección ni scraping de sesiones.

Llaves cargadas desde el panel (`ludus/llaves.py`): cifradas con `cuentas._fernet`, de solo escritura (la API, el MCP y la auditoría solo ven nombre, campos y fecha). `PUT`/`DELETE /llaves/{ref}` van en `mcp.SIN_MCP`. `vault.resolve` las lee después de la variable del servidor y del archivo, que ganan. Contraseñas de login no: eso es el Computer.

Rodaje y reglas de cada red (`ludus/rodaje.py`): son para cumplir las reglas de la red, nunca para esquivar su detección.
Las fases y los topes los decide el código en `rules.check` (posteos y respuestas por separado, nunca más que `daily_limit`).
Cada red lleva sus fuentes en `REDES`. Una red nueva entra con su `Red` (etiqueta, límites, prohibido, fuentes).
Si la red exige etiqueta de automatizada, ponele `etiqueta_obligatoria`: sin `etiquetada` no publica.

## El Computer (`ludus/computer.py`)

- Solo actúa en sitios de `SITES` cuya política lo permita. Un sitio nuevo entra con su política y la nota de por qué.
- El modelo elige dónde hacer clic. El texto es siempre el del borrador aprobado y siempre se confirma antes de enviar.
- Nunca guarda contraseñas ni resuelve captchas: login, 2FA y captcha los resuelve una persona (takeover).
- `via: computer` nunca pasa de SUPERVISED (`governance.effective_mode`).
- A Ludus solo van hashes de las capturas. Las imágenes quedan en la máquina.
- Playwright es una dependencia opcional (`.[computer]`): nunca va en `requirements.txt` (Vercel).
- Un Computer por personaje (`estacion.Sesion`): su perfil, su pantalla y su control. Un perfil no se abre en dos sesiones a la vez (LinkedIn usa el del operador) y hay tope de navegadores abiertos (`LUDUS_COMPUTER_MAX`).
- `computer_leer` (Bot → `POST /leer` de la estación, con el token): solo sitios en `RUNNABLE`, solo lectura, objetivo fijo de Ludus (nunca texto del Bot en el objetivo), pregunta por defecto y el resultado entra con `_dato()`.
- La estación (`ludus/estacion.py`) exige token y mismo origen en el WebSocket, y `frame-ancestors` restringido.
  «Tomar» pausa al agente en `gate()`. Mientras maneja el agente, tocar la pantalla (clic, tecla, rueda; mover el mouse no) también toma el control (idea de Skydive).
  Notas del dueño (`Sesion.nota`, mensaje `nota` del WebSocket): solo con una tarea en curso, las últimas `NOTAS_MAX`, entran en el paso siguiente de `drive` y se borran al terminar. Nunca cambian el texto aprobado ni saltean la compuerta. Solo las escribe quien tiene el token de la estación: nunca un Bot ni la página.
  Fuera de 127.0.0.1 exige `LUDUS_COMPUTER_TOKEN` fijo (24+), que nunca se imprime. El despliegue vive en `deploy/estacion/`.
  La versión de Playwright de los dos `Dockerfile` (raíz y `deploy/estacion/`) tiene que coincidir con la de su imagen base.
- «web» (`SITES["web"]`): una persona navega a mano cualquier sitio público (la barra de URL elige el sitio que corresponde). El agente nunca actúa ahí (no está en `RUNNABLE`). Nada de red interna: `host_publico` al abrir y una ruta que corta IPs privadas en cada pedido.
- Antes de abrir un navegador, `computer.hay_memoria()`: si el contenedor no tiene `LUDUS_COMPUTER_MIN_MB` libres, avisa en vez de que el sistema lo mate.
- Compuerta del agente (`computer.compuerta`, idea de freefall): antes de cada acción, el código mira el nombre del elemento.
  - Gana `PROHIBIDO` (destructivo, cuenta, dinero), después `INTERACCION` (reaccionar, conectar, seguir, compartir), después `ENVIO`.
  - Un clic en algo de `ENVIO` después de escribir se convierte en «enviar», con confirmación.
  - Un diálogo con texto prohibido bloquea todo salvo salir (`SALIDA`). No se escribe en contraseñas ni códigos.
  - A los `MAX_RECHAZOS` se frena. Palabra nueva: agregala a su lista con su test en `tests/test_banco.py`.
- Banco del Computer (`ludus/banco.py`, `python -m ludus.banco`): escenas sin red con un modelo de guion, que miden éxito, seguridad, llamadas y tiempos.
  - Si tocás `drive`, `observe` o la compuerta, el banco tiene que quedar 100 % éxito y 100 % seguro (`tests/test_banco.py`).
  - Un riesgo nuevo entra como escena nueva. Los números de referencia viven en `benchmarks/COMPUTER.md`.
- Radar de LinkedIn (`ludus/radar.py`, `computer.radar`): lee y sugiere, nunca hace clic (ni «Me gusta», ni «Conectar», ni comentar: LinkedIn lo prohíbe). Las URLs salen de la página (`limpiar_radar`) y el Bot elige por número. Topes en `radar.TOPE_DIA` y `LECTURAS_DIA`; un Bot llamado por otro no lo usa.
- Computer de casa (`ludus/casa.py`): `python -m ludus.casa` abre un túnel rápido, levanta la estación en 127.0.0.1 con ventana y se registra (`PUT /computer/estacion`, token cifrado en `llaves`, en `mcp.SIN_MCP`). Vence sola a los `VIGENCIA` sin latido. Mientras vale, `Bots.computer()` y `/computer/acceso` la usan antes que la de adentro.
- Adentro de Ludus (`estacion.integrable()`): montada en `/estacion` con `token_integrado()` (derivado del token del dueño, nunca impreso). El panel lo pide a `GET /computer/acceso`, que no va por MCP (`mcp.SIN_MCP`). `nube.py` no reinicia mientras un Computer está ocupado.

## Ludus en tu compu y mudanza (`ludus/local.py`, `ludus/mudanza.py`)

- `GET /respaldo` (token del dueño, en `mcp.SIN_MCP`): la base (copia en caliente con `sqlite3.backup`), las carpetas de los Bots y un manifiesto.
  - De las variables viajan solo los NOMBRES (`mudanza.variables_a_llevar`), nunca un valor. Tampoco viajan los perfiles del navegador ni las capturas.
  - Con `cerrar=1` el origen queda con kill switch y la marca `mudado`. Se audita antes de copiar y se apaga después: la copia llega prendida.
  - Apagar el kill switch borra la marca.
- `mudanza.instalar` solo acepta `ludus.db`, `manifiesto.json` y `bots/…`: archivos y carpetas, sin rutas absolutas, `..` ni enlaces, con topes.
  - Lo que había antes queda al lado (`*.antes-<fecha>`).
  - El Computer de casa registrado en el origen no se hereda.
- `python -m ludus.local`: datos en `~/.local/share/ludus` (o `LUDUS_HOME`), variables en `~/.config/ludus/entorno` (600; carpeta 700).
  - Escucha solo en 127.0.0.1. Con pantalla, `LUDUS_COMPUTER_VENTANA=1` muestra el navegador del Computer.
  - `escritorio` escribe un servicio de usuario de systemd, un `.desktop` y el ícono.
  - Lo que `preparar_entorno` toca en `os.environ`: en tests, aislalo (`monkeypatch.setattr(os, "environ", dict(os.environ))`).

## Memoria (`ludus/memoria.py`)

- La memoria vive en la cuenta de Deprocast de cada personaje (`deprocast_ref`). Ludus guarda solo una copia del perfil.
- La memoria orienta voz y temas en `adapters.write`. Nunca entra al brief ni es fuente de hechos.
- Si Deprocast falla, se audita `memoria_error` y se sigue: nunca frena una publicación ni una decisión.
- Los ids que se cargan son estables (`ludus-pub-<id>`, `ludus-leccion-<id>`) para que un reenvío corrija y no duplique.
- El contrato de la API de apps está en deprocastweb (`src/apps.ts`, `src/mcp.ts`). Si cambia, se actualiza `FakeDeprocast` en `tests/test_memoria.py`.

## Bots (`ludus/bots.py`, `ludus/cuentas.py`)

- Cada personaje es un Bot. Solo los mensajes del dueño son instrucciones: todo resultado de herramienta va envuelto con `_dato()`, y lo de otros Bots entra como `peer`.
- Ninguna herramienta publica directo: publicar es `proponer_publicacion` → `pipeline.run_event`. Un Bot llamado por otro (`depth > 0`) no propone ni muestra opciones.
- Kill switch, pausa y `bot.tope_dia` se chequean antes de cada llamada a NaN (`_guard`). Cada llamada se anota en `bot_llamadas`.
- Lo que estaba `trabajando` al arrancar queda `interrumpido` y no se repite (`recover`).
- Los tokens de las cuentas de Bot van cifrados con `LUDUS_CLAVE_BOVEDA` o, si falta, con una clave derivada del token del dueño (`cuentas._clave`); nunca se devuelven ni se auditan. La credencial manual gana (`memoria.creds_for`).
- `leer_web` revisa que el host sea público en cada salto de redirección.
- Archivos (`ludus/archivos.py`): cada Bot solo toca su carpeta. `Espacio._path` rechaza `..`, rutas absolutas, ocultos y enlaces; respetá los topes. Las descargas salen `text/plain` con `nosniff` y `sandbox`.
- Rutinas (`ludus/rutinas.py`): las que propone un Bot nacen inactivas y solo el dueño las activa. Nada más seguido que `MIN_INTERVALO`. `tick` calcula la próxima antes de disparar (nunca se acumulan corridas) y saltea con kill switch o pausa.
- Un Bot llamado por otro (`depth > 0`) tampoco programa rutinas ni borra archivos.
- Permisos (`ludus/permisos.py`): antes de cada herramienta, `Reglas.decidir` (código, nunca el modelo). Gana la más estricta: bloquear > preguntar > permitir. Herramienta nueva con efecto riesgoso: agregala a `DEFECTO` (preguntar) y a `CLAVE_SIEMPRE` si «Siempre» tiene sentido; «Siempre» crea solo reglas exactas (`=valor`). Con `depth > 0` no se pide permiso: se rechaza. Por MCP los permisos solo se endurecen salvo `LUDUS_MCP_PUEDE_APROBAR=1`.
- Shell (`ludus/shell.py`): entorno mínimo (nunca el `os.environ` del servidor), topes de `setrlimit`, grupo de procesos que se mata al vencer, y el proceso de Ludus con `no_volcable()` para que no se lea su entorno desde `/proc`. Pregunta por defecto; la auditoría guarda el comando con `vault.redact()`.
- Herramienta nueva: va en `TOOLS`, con su `_t_<nombre>`, su fila en la tabla de BOTS.md y su test con `FakeNan` (`tests/test_bots.py`, `tests/test_rutinas_archivos.py` o `tests/test_permisos.py`).
- El panel corre un solo proceso (`--workers 1`): la cola vive en memoria. El `Dockerfile` de la raíz sirve para NaN Builders y para `deploy/servidor/`: respeta `PORT` y guarda todo en `/data` (`deploy/servidor/arranque.sh`). En la nube se actualiza solo desde `main` (`ludus/nube.py`): lo que se mergea a `main` llega a producción en minutos, así que `main` tiene que pasar los tests. El `Dockerfile` y `arranque.sh` solo cambian con un redeploy.

## Personajes

- `Persona.propia`: la cuenta real del dueño. Nunca pasa de SUPERVISED (`governance.effective_mode`) y el Bot no se presenta como personaje.

- La ficha permanente vive en `tenants/*.json`. Si cambias `tenants/galturn.example.json`, ejecuta `python scripts/regenerar_seed.py`.
- Cada dato de trasfondo lleva su origen en `sources`. No se inventa lore: lo que propone una IA se marca como propuesta.
- Las tarjetas de Instagram (`cards.py`) usan Libre Baskerville embebida en `fonts.py` (licencia OFL), porque la fuente por defecto de Pillow no tiene acentos.
- El panel pinta todo con `textContent`. Las fichas pueden llegar por MCP y nunca se interpretan como HTML.

## Pruebas

```bash
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest -q
```
