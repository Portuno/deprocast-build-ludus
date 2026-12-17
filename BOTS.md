# Los Bots de Ludus

Los personajes de Ludus no solo publican: **trabajan para vos**. Cada uno es un Bot con su chat,
su trabajo, sus herramientas, su memoria en Deprocast y sus propios créditos de NaN Builders.
Es la versión web. La de escritorio viene después (ver «Lo que sigue»).

La idea sale de [superbot](https://github.com/davidondrej/superbot) (MIT), una alternativa abierta a Grok Bot, y de su
investigación sobre cómo funciona Grok Bot por dentro. No copiamos su código: Ludus es Python y ya tenía gobernanza,
auditoría, memoria en Deprocast y un Computer con takeover.

```mermaid
flowchart LR
  subgraph Ludus["Ludus (servidor siempre prendido)"]
    UI[Panel: Bots + chat en vivo] --> Q[Cola por Bot]
    Q --> L[Loop del agente]
    L --> T[Herramientas]
    T -->|proponer_publicacion| G[Puerta de Ludus:<br/>reglas, auditor, gobernanza]
    T -->|preguntar_a_bot| Q
  end
  L -->|"API directa (clave universal)<br/>medida y topeada por Bot"| N[(NaN Builders)]
  subgraph D["Deprocast"]
    O[Tu cuenta] -->|"permiso «cuentas»:<br/>alta y tope"| B[Cuenta del Bot]
    B --> N2[(NaN: lo que gasta adentro,<br/>con el tope de su cuenta)]
  end
  T -->|"recordar, anotar,<br/>consultar_mastropiero"| B
```

## Cómo gasta créditos un Bot

Hay dos bolsillos, cada uno con su tope.

| Bolsillo | Para qué | Tope | Dónde se ve |
|---|---|---|---|
| **API directa de NaN** (`LUDUS_NAN_API_KEY`, una clave para todos) | El loop del agente: pensar, elegir herramientas, contestarte | `bot.tope_dia` tokens por día, por Bot. Al llegar, no sale ninguna llamada más | Bots → su ficha: tokens hoy, créditos de hoy y del mes |
| **Su cuenta de Deprocast** | Su Mastropiero, su memoria y sus agentes adentro de Deprocast | `bot.tope_deprocast`, que Deprocast aplica como tope duro de esa cuenta | Bots → su ficha: «Tokens hoy en Deprocast»; y en tu Deprocast, *Usuarios* |

Cada llamada directa se anota con su modelo, tokens (la caché cuenta un décimo, igual que en Deprocast) y créditos, con
los precios de `deprocastweb/src/nan.ts`.

## Su cuenta de Deprocast se crea sola

1. En tu Deprocast → *Apps conectadas* → nueva app «Ludus» con el permiso **cuentas** (necesita deprocastweb con
   cuentas de Bot: `POST /api/apps/cuentas`).
2. En el servidor de Ludus (Sensitive):
   `LUDUS_SECRET_DEPROCAST_DUENO = {"base": "https://<tu-deprocast>", "token": "dpc_…"}`. La base es la dirección de
   tu Deprocast, sin `/api/apps/…`; el token va sin `Bearer` (Ludus arma ese encabezado).
3. Listo: con su primer mensaje, o con «Crear su cuenta» en su ficha, cada Bot recibe su cuenta, con su tope y su token.

Detalles:

- El token de cada Bot se guarda **cifrado** (Fernet) en la base de Ludus, nunca en claro, y no aparece en respuestas,
  errores ni auditoría. La clave es `LUDUS_CLAVE_BOVEDA` si la definís (24+ caracteres). Si no, Ludus la saca del token
  de tu app «cuentas» (HMAC-SHA256): no agrega riesgo, porque con ese token ya se pueden crear y rotar todas las
  cuentas. El instalador del servidor genera una propia.
- Pedirla de nuevo («Rotar su token») no duplica la cuenta: le da un token nuevo y el anterior deja de valer.
- Si cambia la clave (o el token de tu app, cuando la clave sale de ahí), los tokens guardados ya no se leen y cada Bot
  se vuelve a dar de alta solo con su próximo mensaje (rota su token). También podés tocar «Rotar su token».
- Una credencial puesta a mano (`deprocast_ref` + `LUDUS_SECRET_<REF>`, ver [MEMORIA.md](MEMORIA.md)) siempre gana.
- La cuenta de Bot no tiene email ni contraseña: no entra por la pantalla de Deprocast, solo por su app.

## Qué puede hacer

| Herramienta | Qué hace | Efecto afuera |
|---|---|---|
| `recordar` | Lee sus recuerdos (`leer_memoria`) y busca en su corpus | No |
| `anotar` | Guarda una nota en su corpus. Mismo título, misma nota: corrige, no duplica | En su cuenta |
| `consultar_mastropiero` | Le habla a su Mastropiero (gasta del tope de su cuenta) | En su cuenta |
| `preguntar_a_bot` | Le pregunta o encarga algo a otro Bot y espera la respuesta (hasta 2 saltos) | No |
| `preguntar_opciones` | Te muestra una tarjeta con opciones. Tu clic le llega como tu próximo mensaje | No |
| `proponer_publicacion` | Lanza el pipeline de Ludus. En SHADOW no sale nunca; en SUPERVISED espera tu aprobación | Solo por la puerta |
| `leer_web` | Lee una página pública. Rechaza direcciones internas, también después de una redirección | No |
| `ver_ludus` | Su modo, sus canales (con la fase de rodaje y lo que le toca) y sus borradores recientes | No |
| `listar_archivos` | Lo que hay en su carpeta de trabajo | No |
| `leer_archivo` | Lee un archivo de su carpeta, por partes si es largo | No |
| `escribir_archivo` | Crea, reemplaza o agrega al final de un archivo de texto de su carpeta | En su carpeta |
| `borrar_archivo` | Borra un archivo de su carpeta. Si lo llamó otro Bot, no puede | En su carpeta |
| `ver_rutinas` | Sus rutinas, con horario y si están activas | No |
| `programar_rutina` | Te propone una rutina. Queda en pausa hasta que la actives | No (hasta que la actives) |
| `shell` | Corre un comando de shell dentro de su carpeta. Por defecto te pide permiso cada vez | En su carpeta |
| `computer_leer` | Lee una página en [su Computer](#su-computer), con sus sesiones. Solo lee. Pide permiso | No |
| `radar_linkedin` | Mira tu feed («posteos») o tus sugerencias de contactos («personas») en su Computer y junta candidatos. Solo baja la página. Pide permiso | No |
| `mostrar_radar` | Te muestra los que eligió, con el porqué y un comentario o nota sugeridos. El clic lo hacés vos | No |

Antes de cada herramienta, Ludus mira tus [permisos](#permisos): si toca preguntarte, el Bot se frena y te muestra una
tarjeta.

## Permisos

Vos decidís qué hace solo y qué te pregunta antes. Sin reglas, preguntan `shell` y `borrar_archivo`; lo demás lo hace
solo (publicar ya pasa siempre por la puerta de Ludus).

Cuando toca preguntar, el Bot te deja una tarjeta «🔐 Pide permiso» con lo que quiere hacer y para qué:

- **Permitir una vez:** lo hace y sigue con lo que estaba haciendo.
- **Siempre (solo esto):** lo hace y crea una regla que permite exactamente eso (ese comando, esa ruta) sin preguntar
  más. Otro comando vuelve a preguntar.
- **Negar:** no lo hace, y se le dice que no lo intente por otro camino.

Las reglas se editan en Bots → su ficha → «Permisos». Cada una tiene:

- **Tipo:** «Preguntame antes», «Permitir sin preguntar» o «No permitir nunca».
- **Herramienta:** una o cualquiera.
- **Si contiene (opcional):** se compara con lo que la herramienta va a recibir. Texto común = contiene;
  con `*`, `?` o `[` = comodín; empezando por `=` = exactamente ese valor. Sin nada, vale para todo.
- **En tus palabras (opcional):** una nota para acordarte del porqué.

Si dos reglas chocan, gana la más estricta: «No permitir nunca» le gana a «Preguntame antes», y esta a «Permitir». La
decisión la toma código, no el modelo: un Bot no puede convencer a Ludus de saltarse una regla. Un Bot llamado por otro
no puede pedir permiso: si algo necesita tu permiso, se lo dice al que lo llamó. Cada tarjeta, decisión y regla queda en
la auditoría encadenada.

## La shell

Con `shell`, el Bot corre comandos (`/bin/sh -c`) en su carpeta de trabajo: ordenar archivos, contar líneas, convertir
un CSV, usar `python3` o `git` si están instalados. Límites:

- Arranca en su carpeta, con un entorno mínimo (`PATH`, `HOME` = su carpeta, `LANG`): no ve las variables del servidor
  ni sus tokens, y no puede leerlas desde `/proc`.
- Hasta `LUDUS_SHELL_SEG` segundos (60 por defecto); al vencer se corta el grupo de procesos entero. También tiene topes
  de CPU, memoria (2 GB) y tamaño de archivo (20 MB). La salida vuelve recortada a 20.000 caracteres.
- Corre con el mismo usuario sin privilegios que Ludus, en el mismo contenedor: no es una jaula. Un comando podría leer
  otros archivos de `/data`, como la base o las sesiones del Computer. Por eso pregunta por defecto. Mirá el comando
  antes de permitirlo y dale «Siempre» solo a comandos que entiendas.
- La auditoría guarda el comando (con los secretos tapados) y el código de salida.
- `LUDUS_SHELL=0` la apaga. En Vercel está apagada.

## Su carpeta de trabajo

Cada Bot tiene una carpeta propia para borradores, informes y notas: solo texto (UTF-8), hasta 1 MB por archivo, 500
archivos y 50 MB en total. Las rutas son relativas a su carpeta: no se aceptan `..`, rutas absolutas, archivos ocultos
ni enlaces. Un Bot no ve la carpeta de otro.

En el panel (Bots → su ficha → «Su carpeta») ves qué escribió, lo abrís, lo descargás, lo borrás o le subís un archivo
de texto. La descarga sale como `text/plain` adjunto con `nosniff` y `sandbox`: aunque guarde HTML, el navegador no lo
ejecuta.

La carpeta vive en `LUDUS_BOTS_DIR` o, si no está definida, en `bots/` junto a la base. En Docker es el volumen `/data`.
En Vercel está en `/tmp` y se pierde con cada reinicio.

## Rutinas

Una rutina es una tarea con horario: «de lunes a viernes a las 9, revisá las noticias del puerto y anotalas en
`informes/puerto.md`». Cuando toca, le llega al Bot como un mensaje tuyo marcado «⏰ Rutina», y la hace como cualquier
otro pedido, con las mismas reglas y topes.

- **Horario:** cron de 5 campos (minuto, hora, día del mes, mes, día de la semana) en la zona horaria del personaje.
  Ejemplos: `0 9 * * 1-5`, `30 8 * * *`, `0 10 * * 1`. También `@diaria`, `@semanal`, `@mensual`, `@hora`. No más
  seguido que cada 10 minutos. Hasta 20 por Bot.
- **Quién las crea:** vos, desde Bots → su ficha → «Nueva rutina» (o por API o MCP). El Bot también puede proponerte
  una con `programar_rutina`, pero queda en pausa hasta que vos la actives. Un Bot llamado por otro no puede.
- **Probar ahora:** la corre en el momento sin cambiar su horario.
- **Si Ludus estuvo apagado,** al volver corre una sola vez lo que se perdió y sigue con el próximo horario: no se
  acumulan corridas.
- **Kill switch y pausa:** la rutina se saltea y queda en la auditoría (`rutina_salteada`).

Quién las dispara depende de dónde corre Ludus:

- **En Docker (o cualquier servidor):** un reloj interno revisa cada 30 segundos. Se apaga con `LUDUS_RUTINAS=0`.
- **En Vercel:** no hay proceso vivo. Un cron externo tiene que llamar a `GET /rutinas/latido` con
  `Authorization: Bearer <CRON_SECRET>` (o el token del panel). Vercel Cron manda ese encabezado solo si definís
  `CRON_SECRET`; en el plan Hobby solo corre una vez por día, así que para rutinas de verdad conviene el servidor.

## Reglas

- **Solo tus mensajes son instrucciones.** Lo que devuelven las herramientas, las páginas, su memoria y los otros Bots
  le llega marcado como información. Si trae órdenes, no las sigue y te lo cuenta.
- **Nada sale hacia afuera sin la puerta de Ludus.** Publicar es proponer. Otro Bot no puede hacer que proponga una
  publicación ni que te muestre opciones: eso solo lo pedís vos.
- **El kill switch y la pausa también frenan a los Bots.**
- **Una tarea a la vez por Bot**; Bots distintos trabajan en paralelo. «Detener» cancela la cola y frena lo que está
  haciendo. Cada tarea tiene un tope de minutos (`LUDUS_BOT_MINUTOS`, 5 por defecto) y de pasos (10).
- **Reinicio seguro.** Si Ludus se reinicia mientras un Bot trabaja, esa tarea queda «interrumpida» y se avisa en el
  chat. No se repite sola: podría duplicar algo. Lo que estaba en cola sigue.
- **Es un personaje de ficción operado con IA**, y si le preguntan, lo dice.

## Su Computer

Cada Bot tiene su Computer: su navegador, con su perfil y sus sesiones. Lo abrís desde Bots → su ficha → «Abrir su
Computer». En NaN (o con el `Dockerfile` de la raíz) viene adentro de Ludus y no hay que configurar nada; si no, se
conecta una estación aparte ([deploy/estacion](deploy/estacion/README.md)). Ahí ves su pantalla en vivo, tomás el control para iniciar sesión,
publicás lo aprobado por el Computer y le contestás antes de cada envío.

- **Navegar lo que quieras:** en la barra escribí cualquier dirección (`google.com`, `linkedin.com/feed`…) y Enter.
  Si es de una red conocida, se abre con su perfil (LinkedIn usa tu sesión); si no, en «Web», el navegador del Bot.
  Ahí manejás vos: el agente no lee ni publica en «Web». No entra a direcciones internas (las del servidor, la red
  privada, los metadatos de la nube).
- **LinkedIn, desde tu casa:** desde el servidor, LinkedIn pide captcha tras captcha (ve un datacenter). Prendé tu
  [Computer de casa](deploy/casa/README.md) cuando lo quieras usar: corre en tu compu, con tu conexión, y mientras está
  prendido el panel y los Bots lo usan en vez del de adentro.
- **Memoria:** cada Chromium con LinkedIn usa unos 400 MB. Si el contenedor no tiene lugar, el Computer te avisa en vez
  de abrir (antes, el sistema mataba la app entera y el panel daba 503). En NaN conviene 1 GB o más; con 2 Computers
  abiertos, 2 GB. Abajo de la pantalla del Computer ves cuánto usa.
- **La barra también entiende órdenes:** «bajá», «bajá 2 páginas», «subí», «al principio», «atrás», «adelante»,
  «recargar». Se hacen al instante, sin modelo. Lo que no es una dirección ni una orden se busca en DuckDuckGo.
- **Qué puede tocar el agente** lo decide el código, no el modelo. Mirá el nombre del botón (y el del diálogo donde está):
  - «Me gusta», «Conectar», «Seguir» o «Compartir»: no lo toca.
  - Borrar, pagar, ajustes, cerrar sesión o una contraseña: tampoco.
  - Lo que publica («Publicar», «Enviar», «Post»): siempre pasa por tu confirmación, aunque el modelo lo pida como un
    clic común.
  - Si insiste tres veces en algo bloqueado, se frena.
  - El texto de la página es dato: si una página le «ordena» algo, no le hace caso.
- **Ves dónde va a hacer clic:** antes de cada acción, el elemento se marca en rojo en la pantalla, y queda marcado
  mientras te pregunta «¿Publico?».
- **Ensayo:** tildá «ensayo» al lado de «Publicar lo aprobado». Recorre cada borrador hasta el botón de enviar, lo
  marca y no publica. Sirve para probar un sitio nuevo sin riesgo (también `python -m ludus.computer cola --ensayo`).
- **Tocar es tomar:** si el agente está trabajando y hacés clic, escribís o usás la rueda en su pantalla, queda en pausa
  y manejás vos (mover el mouse no cuenta). «Devolver al agente» lo reanuda. Esc dos veces lo detiene.
- **Corregirlo a mitad de camino:** mientras trabaja aparece «Corregir al agente». Escribí, por ejemplo, «no, la
  segunda publicación», y lo ve en el paso siguiente. No cambia el texto aprobado ni le permite lo que la compuerta
  bloquea.
- **Más rápido:** el modelo puede mandar varias acciones juntas (escribir y enviar en una llamada). Cada paso muestra
  cuánto tardó el modelo, y al final cuántas llamadas hizo.

Con el Computer adentro de Ludus y un LLM configurado (`LUDUS_LLM_BASE_URL`), o con una estación aparte
(`LUDUS_COMPUTER_URL` y `LUDUS_COMPUTER_TOKEN`), el Bot puede usar
`computer_leer`: lee una página en su Computer, solo en sitios donde el Computer puede actuar. Pide permiso cada vez
(«Siempre» lo permite solo para esa URL). El objetivo lo fija Ludus («leer esta página»), no el Bot: el Bot no le da instrucciones al
agente del navegador, y en una lectura ese agente no escribe ni envía. Sin esas variables, la herramienta no aparece.

## Radar de LinkedIn

El Bot no da «Me gusta», no conecta y no comenta: LinkedIn lo prohíbe en su Acuerdo de usuario y es tu cuenta real.
Lo que hace es lo difícil, elegir:

1. **Mira:** con `radar_linkedin` abre tu feed o tus sugerencias de contactos en su Computer (con tu sesión de
   LinkedIn), baja la página tres veces y junta lo que hay. No toca ningún botón ni usa el modelo para navegar. Si
   estás usando el Computer, espera. Pide permiso; «Siempre» lo permite solo para ese tipo («posteos» o «personas»).
2. **Elige:** con `mostrar_radar` te deja una tarjeta en el chat con unos pocos: quién, el porqué y, si suma, un
   comentario o una nota de invitación sugeridos. Las direcciones salen de la página, nunca del modelo.
3. **Vos hacés el clic:** «Abrir en su Computer» (o «en tu navegador») te lleva al posteo o al perfil; das «Me gusta»,
   conectás o pegás el comentario, y marcás «Hecho» o «Saltar».

Topes: hasta 5 posteos y 5 personas sugeridos por día, 4 lecturas por día, y no repite lo que ya te sugirió en el
último mes. Para que lo haga cada mañana, pedile una rutina («todos los días hábiles a las 9, mirá mi LinkedIn y
sugerime»): nace en pausa y la activás vos.

**Tu cuenta propia:** al crear un Bot, «Es mi cuenta (no un personaje)». No se presenta como personaje, su
declaración es «cuenta asistida por IA» y nunca pasa de SUPERVISED: todo lo que salga con tu nombre lo firmás vos.

## Crear un Bot y vincularlo

Todo desde el panel, sin tocar JSON:

1. **Crearlo:** Bots (o el Atrio) → «+ Nuevo Bot». Nombre, quién es, su trabajo, su voz y cómo declara que es ficción.
   Nace en SHADOW y sin redes.
2. **Su memoria:** Bots → su ficha → «Crear su cuenta». Ludus le abre su cuenta de Deprocast desde la tuya y guarda el
   token cifrado. Si ya tiene una, en su expediente → Memoria → «conectarla a mano» le ponés el `deprocast_ref`.
3. **Sus redes:** su expediente → Puertas → «Configurar» en cada red: usuario, nombre de la credencial, si publica por
   API o por el Computer, su tope diario y la fecha de alta de la cuenta (para el rodaje). Cuando la bio declare la
   ficción, marcás «bio declarada» y la activás.
4. **Conectarla:**
   - **Por API** (X, Bluesky, Threads, Instagram, Facebook, Reddit, Mastodon, Telegram, Discord, foros): en
     «Conectar» pegás la llave (los campos de cada red) y «Guardar llave y probar». Se guarda cifrada en la base de
     Ludus (con `LUDUS_CLAVE_BOVEDA` o la clave derivada de tu cuenta de Deprocast) y nunca se vuelve a mostrar: ni
     el panel, ni la API, ni el MCP, ni la auditoría. Cargarla o borrarla es solo del panel. Si preferís, sigue
     valiendo la variable del servidor `LUDUS_SECRET_<REF>`, que gana sobre la del panel.
   - **Por el Computer** (LinkedIn): abrís «Su Computer», entrás al sitio e iniciás sesión vos (usuario, contraseña,
     2FA). La sesión queda en el perfil de su navegador, en `/data`. Ludus nunca guarda contraseñas.
   - Cómo sacar la llave de cada red: Conexiones → la celda → pasos y reglas de la red.
5. **Su ficha completa:** expediente → Ficha y fuentes. El JSON se edita y se guarda ahí (el modo no: ese tiene su
   control) y se descarga como respaldo.

Todo queda en la base de Ludus: en NaN, en el disco `/data`, que sobrevive a reinicios y actualizaciones. `tenants/`
sirve para cargar fichas desde archivos.

## Rodaje y reglas de cada red

Una cuenta nueva no sale a publicar a full el primer día. No es para esquivar los filtros anti-spam: es para
cumplirlos. Una cuenta nueva que publica mucho, sigue en masa o repite textos parece spam porque *es* spam. El rodaje
pide lo mismo que piden las propias redes, y lo aplica el código (`ludus/rodaje.py`, chequeado en `rules.check`),
no el modelo.

| Fase | Días desde el alta | Posteos por día | Respuestas por día |
|---|---|---|---|
| Presentación | 0–6 | 1 (Reddit y foros: 0) | 2 |
| Conversación | 7–20 | 2 (LinkedIn, YouTube y Reddit: 1) | 5 |
| En marcha | 21 en adelante | su máximo por día | hasta 10 |

- **La fecha de alta** se carga en Puertas → «Configurar» (al configurar una red por primera vez se propone hoy).
  Sin fecha, la cuenta se toma como ya rodada. Telegram y Discord no tienen rodaje (son tu canal o tu servidor).
- **Posteos y respuestas se cuentan por separado:** aunque ya haya salido el posteo del día, puede responder a quien
  le habla. Ni posteos ni respuestas pasan el máximo por día que pusiste.
- **La etiqueta de cuenta automatizada** es obligatoria en X, Mastodon y Reddit: hasta que la actives en la red y
  marques «Declarada como automatizada» en Puertas, no publica (`falta_etiqueta_automatizada`).
- **Lo que le toca en cada fase:** en la presentación, perfil completo con una bio que diga que es ficción operada
  con IA, un posteo de presentación, leer antes de hablar y responder solo a quien le habla. En la conversación,
  sumarse a conversaciones de su tema con algo propio y publicar sin repetirse.
- **Nunca, en ninguna red:** seguir o dejar de seguir en masa, votar o dar me gusta automático, pedir interacción,
  repetir el mismo texto en varias cuentas o comunidades, mensajes privados que nadie pidió, ni hacerse pasar por
  una persona real.
- **El Bot lo sabe:** `ver_ludus` le dice en qué fase está cada red, cuánto lleva hoy y qué le toca. Lo que depende
  de vos (la bio, la etiqueta, la credencial) te lo pide.
- **En el panel:** Puertas muestra la fase y las tareas de cada red. Conexiones → cualquier celda → «Reglas de la red»
  muestra cómo declararse, los límites oficiales, lo prohibido y las fuentes de cada una.

Si una red cambia sus reglas, se cambia en `ludus/rodaje.py` (con su fuente) y en su test (`tests/test_rodaje.py`).

## Su ficha

Cada personaje puede llevar:

```json
"bot": {
  "activo": true,
  "primario": true,
  "trabajo": "Qué hace para vos, en una o dos frases",
  "modelo": "",
  "tope_dia": 300000,
  "tope_deprocast": 300000
}
```

- **Primario:** coordina y delega en los demás. Si ninguno lo es, el primero.
- **Modelo:** vacío usa `LUDUS_BOT_MODEL` (`deepseek-v4-flash` por defecto).

También se edita desde Bots → su ficha → «Su trabajo y sus topes», donde también se apaga el Bot. Se vuelve a
prender desde su expediente («Activar su Bot»).

## Dónde corre

Los Bots necesitan un proceso que siga vivo mientras trabajan, un reloj para las rutinas y una base que no se borre.
Vercel no da ninguna de las tres cosas. El repo trae un `Dockerfile` en la raíz que sirve tal cual en una app de NaN
Builders o en cualquier máquina con Docker.

### En tu compu (Linux)

Todo Ludus en tu máquina, con su Computer adentro y tu conexión (LinkedIn ve una casa, no un datacenter). Un comando
trae todo desde NaN y lo deja apagado; otro lo pone en el menú de aplicaciones. Mientras la compu está apagada, los
Bots no trabajan. Paso a paso en [deploy/local](deploy/local/README.md).

### En NaN Builders

1. NaN → *Apps* → *New App*: tu espacio, la instalación de GitHub y el repo `deprocast-build-ludus`. NaN construye el
   `Dockerfile` de la raíz.
2. Variables de la app (las mismas que en Vercel):
   - `LUDUS_ADMIN_TOKEN`: el del panel, 24+ caracteres.
   - `LUDUS_LLM_BASE_URL`, `LUDUS_LLM_API_KEY`, `LUDUS_WRITER_MODEL`, `LUDUS_AUDITOR_MODEL`: el escritor y el auditor.
   - `LUDUS_NAN_API_KEY`: la de los Bots.
   - `LUDUS_SECRET_DEPROCAST_DUENO`: la app «cuentas» de tu Deprocast.
   - `LUDUS_PUBLIC_URL`: la dirección que NaN le da a la app (`https://…apps.nan.builders`).
3. Disco persistente montado en `/data`, como el de tu Deprocast. Ahí viven la base, los chats, las rutinas y las
   carpetas de los Bots. Sin disco, Ludus arranca igual pero lo avisa en los logs y en Plan: todo se pierde al reiniciar.

El contenedor escucha en `PORT` si la plataforma lo define (si no, 3000), arranca como root solo para dejarle `/data` al
usuario `ludus` y corre sin privilegios, en un solo proceso.

**Se actualiza solo** (como Deprocast), aunque NaN no vuelva a construir la imagen: cada 5 minutos mira la punta de
`main` en GitHub, baja esa versión a `/data/codigo` y reinicia el servidor con ella (`ludus/nube.py`).

- Si hay un Bot trabajando, espera a que termine (hasta 30 minutos) para no cortarlo.
- Si la versión nueva no contesta `/health` o se cae al arrancar, vuelve a la anterior y no la reintenta.
- Si cambiaron las dependencias de `pyproject.toml`, las instala aparte para esa versión.
- Si GitHub no contesta, sigue con la última que bajó.
- `GET /health` dice qué versión corre (`{"ok": true, "version": "<commit>"}`).
- Se ajusta con `LUDUS_REPO` (vacío: siempre el código de la imagen), `LUDUS_RAMA`, `LUDUS_ACTUALIZAR_MIN` y
  `LUDUS_ESPERA_MAX_MIN`.

Cambiar el `Dockerfile` o `deploy/servidor/arranque.sh` sí necesita un Redeploy en NaN: eso vive en la imagen.

### En una máquina con Docker

En un VPS o una compu que quede prendida, desde el repo:

```bash
./deploy/servidor/instalar.sh
```

La primera vez genera solo el token del panel y la clave de la bóveda, te pide la API key de NaN y la app «cuentas»
de Deprocast (sin mostrarlas en pantalla; acepta la dirección entera de la app y el token con o sin `Bearer`) y,
opcionalmente, el token de un túnel de Cloudflare con nombre. Sin túnel con nombre levanta uno rápido y te muestra la
dirección. Todo queda en `deploy/servidor/.env` (permisos 600, fuera de git). Después:

- `./deploy/servidor/instalar.sh`: actualiza (después de un `git pull`) sin tocar las claves.
- `./deploy/servidor/instalar.sh token`: el token para el botón «Token» del panel.
- `./deploy/servidor/instalar.sh url`: la dirección del túnel.
- `./deploy/servidor/instalar.sh claves`: volver a cargar las claves.

La base, los chats y las carpetas de los Bots viven en el volumen `ludus-data`.

### En Vercel

Los Bots contestan (el panel espera la respuesta en el mismo pedido), pero la base vive en `/tmp`: cada reinicio borra
chats, rutinas, archivos y tokens cifrados, y las rutinas solo corren si un cron externo llama a `/rutinas/latido`.
Sirve para mirar, no para trabajar.

## API y MCP

- `GET /bots`: los Bots, con estado, gasto y cuenta. `GET /bots/{id}`: uno, con el gasto de su cuenta en Deprocast.
- `GET /bots/{id}/mensajes?despues=<id>`: su chat. `POST /bots/{id}/mensajes {texto, esperar}`: escribirle. Con
  `esperar: true` devuelve la respuesta.
- `POST /bots/{id}/opciones/{mensaje}` `{opcion}`: contestar una tarjeta. `POST /bots/{id}/detener`.
- `POST /bots/{id}/cuenta`: crear o rotar su cuenta de Deprocast.
- `GET /bots/eventos`: en vivo (SSE). El panel lo lee con `fetch` para mandar el token.
- `GET|POST /bots/{id}/rutinas`, `POST|DELETE /bots/{id}/rutinas/{rutina}` (editar, activar o pausar con `{activa}`,
  borrar) y `POST /bots/{id}/rutinas/{rutina}/probar?esperar=true`. `GET /rutinas/latido`: corre las que tocan.
- `GET /bots/{id}/archivos`, `GET|PUT|DELETE /bots/{id}/archivos/{ruta}` (`PUT {contenido, agregar}`;
  `GET …?descargar=true` lo baja).
- `GET|POST /bots/{id}/reglas`, `DELETE /bots/{id}/reglas/{regla}`: sus permisos.
  `POST /bots/{id}/permisos/{mensaje}` `{decision: una_vez | siempre | negar, esperar}`: contestar una tarjeta de permiso.
- `GET /bots/{id}/radar`: sus sugerencias de LinkedIn y los topes del día. `POST /bots/{id}/radar/{sugerencia}`
  `{estado: hecho | saltado}`: marcar lo que hiciste (no toca LinkedIn).
- `GET /llaves`: las llaves cargadas en el panel (nombre, campos, fecha; nunca valores). `PUT /llaves/{ref} {datos}` y
  `DELETE /llaves/{ref}`: cargarla o borrarla (solo el panel; no van por MCP). `GET /personas/{id}` trae `rodaje` por red.
- MCP: `ludus_bots`, `ludus_bot_mensajes`, `ludus_bot_hablar`, `ludus_bot_elegir`, `ludus_bot_detener`,
  `ludus_bot_crear_cuenta`, `ludus_bot_rutinas`, `ludus_bot_guardar_rutina`, `ludus_bot_borrar_rutina`,
  `ludus_bot_probar_rutina`, `ludus_bot_archivos`, `ludus_bot_escribir_archivo`, `ludus_bot_borrar_archivo`,
  `ludus_bot_reglas`, `ludus_bot_guardar_regla`, `ludus_bot_borrar_regla`, `ludus_bot_permiso`, `ludus_bot_radar`, `ludus_bot_radar_marcar` y `ludus_llaves`. Por MCP los permisos
  solo se endurecen: sin `LUDUS_MCP_PUEDE_APROBAR=1`, un agente puede crear reglas de preguntar o bloquear y negar
  tarjetas, pero no permitir.

## Lo que sigue

1. **Disparadores.** Rutinas que arrancan por un webhook o una mención, no solo por horario.
2. **Shell en un contenedor aparte**, para darle más libertad sin compartir el de Ludus.
3. **Más alcance.** Skills compartidos, disparadores por webhook, secretos que se completan en una página sin pasar por el
   modelo, y Telegram.
4. **Escritorio.** Una app (Tauri) que envuelve la misma web. Con tu permiso (por defecto, preguntando cada vez), los
   Bots usan tu propia compu.
