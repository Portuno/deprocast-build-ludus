# Ludus en tu compu (Linux)

Todo Ludus en tu máquina: el panel, los Bots, sus rutinas, sus carpetas y su Computer, sin servidor en la nube. La
mudanza trae todo de NaN con un comando y deja NaN apagado, para que no haya dos Ludus publicando con la misma base.

Lo que cambia:
- **Mientras la compu está apagada, no corre nada:** ni rutinas, ni Bots, ni publicaciones programadas. Al prenderla,
  sigue.
- **El panel es solo tuyo:** escucha en `127.0.0.1`. Desde el celular no se ve, al menos por ahora.
- **El Computer va adentro y con tu conexión:** LinkedIn ya no ve un datacenter. El Computer de casa
  (`ludus.casa`) deja de hacer falta.
- **Instagram con imágenes generadas** necesita una dirección pública (`LUDUS_PUBLIC_URL`) para que Meta las baje.
  En tu compu no hay, así que esas publicaciones no salen. El resto de las redes sí.

## Con Claude

Si usás Claude Code en tu compu, clonás el repo y le pedís la mudanza:

```bash
git clone https://github.com/Portuno/deprocast-build-ludus ~/ludus
```

```bash
cd ~/ludus && claude
```

Después le escribís «Hacé la mudanza de Ludus a esta compu» (o `/mudanza-local`). Sigue
[`.claude/skills/mudanza-local`](../../.claude/skills/mudanza-local/SKILL.md):

- Instala y revisa la compu él.
- Lo que pide `sudo`, tu token o los valores de las variables lo corrés vos en tu terminal: los secretos nunca pasan
  por el chat.
- Primero hace una copia de prueba sin apagar NaN. Apaga NaN solo cuando le digas que la copia anduvo.

## 1. Instalar (una vez)

Todo de una vez, sin sudo: `sh deploy/local/instalar.sh` (desde el repo clonado). Si al final pide un comando con
`sudo`, corrélo. O a mano:

Con Python 3.11 o más nuevo (Ubuntu 24.04, Debian 12, Fedora 39 y posteriores ya lo traen):

```bash
sudo apt install python3-venv
```

```bash
python3 -m venv ~/.ludus-venv
```

```bash
~/.ludus-venv/bin/pip install "ludus[computer] @ https://github.com/Portuno/deprocast-build-ludus/archive/refs/heads/main.zip"
```

```bash
~/.ludus-venv/bin/playwright install --with-deps chromium
```

`--with-deps` instala las librerías del sistema que necesita Chromium, y para eso pide tu contraseña de `sudo`.

## 2. Mudanza desde NaN

```bash
~/.ludus-venv/bin/python -m ludus.local traer --desde https://deprocast-build-ludus-lautarosky-lautaro.apps.nan.builders
```

Te pide el token del dueño, el de NaN (no se muestra al escribirlo). Antes de seguir te avisa que NaN va a quedar
apagado. Después:

- Tu base y las carpetas de los Bots quedan en `~/.local/share/ludus`.
- En el Ludus de NaN queda puesto el kill switch, con un aviso de que se mudó. Ya podés apagar la app en NaN.
- El comando lista las variables que en NaN estaban en *Environment*: las llaves del LLM, de NaN y de las redes.
  Copiá cada valor en `~/.config/ludus/entorno`, una por línea (`NOMBRE=valor`). Los nombres ya están comentados ahí.
  Los valores nunca viajan: si NaN no te los muestra, generá una llave nueva en cada servicio.
- **Si allá tenías `LUDUS_CLAVE_BOVEDA`, copiala igual:** sin ella no se leen los tokens de los Bots ni las llaves
  cargadas desde el panel.

Si querés una copia sin apagar NaN (por ejemplo, para probar), agregá `--sin-cerrar`.

## 3. Usarlo

```bash
~/.ludus-venv/bin/python -m ludus.local arrancar
```

Prende Ludus y abre el panel en su propia ventana. La primera vez, el panel te pide el token (botón **Token**): es el
mismo de NaN y también está en `~/.config/ludus/entorno`.

Para tenerlo como una app más:

```bash
~/.ludus-venv/bin/python -m ludus.local escritorio
```

Con eso:
- «Ludus» aparece en el menú de aplicaciones, con su ícono, y abre el panel en su ventana.
- Ludus queda prendido cada vez que entrás a tu sesión (un servicio de usuario de systemd). Si no lo querés,
  usá `escritorio --sin-servicio`: entonces se prende al abrirlo desde el menú.

Otros comandos:

| Comando | Qué hace |
|---|---|
| `python -m ludus.local estado` | Dónde están los datos, qué variables faltan y si está prendido |
| `python -m ludus.local abrir` | Abre el panel (y prende Ludus si hace falta) |
| `python -m ludus.local actualizar` | Baja la última versión de `main` y reinicia el servicio |
| `python -m ludus.local quitar` | Lo saca del menú y del arranque. Tus datos quedan |

## Volver a la nube

En el panel de NaN, apagá el kill switch y desaparece el aviso de mudanza. Ojo: NaN tiene la base del día de la
mudanza. Para llevar lo nuevo de tu compu allá, hacé la mudanza al revés: prendé la app en NaN y bajá el respaldo de
tu compu con `GET /respaldo`.

## Qué viaja y qué no

| Viaja | No viaja |
|---|---|
| La base: personajes, Bots, chats, borradores, rutinas, permisos, auditoría | El valor de cualquier variable de entorno (solo su nombre) |
| Las llaves y los tokens de las cuentas de Bot, cifrados | Los perfiles del navegador del Computer (sesiones abiertas): iniciás sesión de nuevo en tu compu |
| Las carpetas de los Bots (sin ocultos ni enlaces) | Las capturas de evidencia (quedan en la máquina donde se tomaron) |
