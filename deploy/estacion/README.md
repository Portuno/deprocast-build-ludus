# La estación del Computer en un servidor, con túnel HTTPS

> **Lo más fácil: ya viene adentro de Ludus.** La imagen de la raíz (`Dockerfile`, la que usa NaN Builders) trae
> Playwright y Chromium, y Ludus sirve su propia estación en `/estacion/`: el panel la abre solo (vista Computer y
> «Abrir su Computer»), con un token derivado del tuyo que nunca se imprime. No hace falta otra máquina, túnel ni
> variables. Tope de navegadores abiertos: `LUDUS_COMPUTER_MAX` (2 por defecto adentro de Ludus). `LUDUS_COMPUTER=0`
> la apaga. Los perfiles quedan en `/data/computer`.
>
> **¿Solo de a tandas, desde tu compu?** Usá el [Computer de casa](../casa/README.md): un comando, sin Docker, dominio
> ni variables en NaN. Lo que sigue es para una estación siempre prendida.

La estación corre en una máquina siempre prendida y se publica con un **túnel de Cloudflare**:

- no abre puertos;
- el HTTPS lo pone Cloudflare;
- el panel de Ludus la muestra en la vista **Computer** y en la ficha de cada Bot («Abrir su Computer»).

Cada personaje tiene **su Computer**: su propio navegador, con su perfil y sus sesiones, su pantalla y su control. Mirás
uno a la vez y cambiás entre ellos; los que están abiertos aparecen arriba («Otros Computers»). Como mucho hay
`LUDUS_COMPUTER_MAX` navegadores abiertos a la vez (4 por defecto, unos 500 MB cada uno): al abrir otro se cierra el que
está libre hace más tiempo. LinkedIn usa **tu** perfil para todos los personajes, así que lo tiene abierto uno a la vez.

```
Panel (Vercel) ──iframe──► https://computer.tu-dominio  ──túnel──►  estación (Docker) ──► Chromium
                                                                        │
                                          lo aprobado ◄── Ludus API ◄───┘
```

## Dónde ponerla

| Opción | Qué implica |
|---|---|
| **Una máquina en tu casa** (PC vieja, mini PC, Raspberry Pi 4/5 de 64 bits) | **Recomendada.** LinkedIn ve una conexión doméstica, como la tuya de siempre: menos verificaciones de seguridad. |
| **Un VPS** (Hetzner, DigitalOcean…) | Siempre disponible, pero LinkedIn suele pedir verificación al entrar desde un datacenter. La resolvés tomando el control. No usamos proxies para disimular la IP. |

En ambos casos hace falta Docker (con Compose) y unos 2 GB de RAM libres para Chromium.

## 1 · Crear el túnel (una vez)

1. Tené un dominio en Cloudflare (el plan gratis alcanza).
2. Entrá a Zero Trust → Networks → Tunnels → **Create a tunnel** → Cloudflared. Nombre: `ludus-computer`.
3. Copiá el **token** del túnel: es el valor de `--token` en el comando que muestra.
4. En **Public Hostname**, agregá:
   - Subdomain: `computer`
   - Domain: el tuyo
   - Service: `HTTP` → `estacion:8770`

¿Sin dominio todavía? Abajo está la prueba rápida con `trycloudflare.com`.

## 2 · Levantar la estación

En la máquina:

```bash
git clone https://github.com/Portuno/deprocast-build-ludus.git ludus && cd ludus
```

```bash
cp deploy/estacion/.env.example deploy/estacion/.env && chmod 600 deploy/estacion/.env
```

Completá `deploy/estacion/.env`:

- **`LUDUS_URL`:** tu Ludus en Vercel.
- **`LUDUS_ADMIN_TOKEN`:** el mismo que en Vercel.
- **`LUDUS_COMPUTER_PUBLIC_URL`:** `https://computer.tu-dominio.com`.
- **`LUDUS_COMPUTER_TOKEN`:** generalo con `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`.
- **`LUDUS_LLM_*`:** el mismo LLM de Ludus.
- **`CLOUDFLARE_TUNNEL_TOKEN`:** el del paso 1.

Después:

```bash
docker compose -f deploy/estacion/compose.yml up -d --build
```

```bash
docker compose -f deploy/estacion/compose.yml logs -f
```

Tenés que ver «Estación lista» y el túnel conectado.

## 3 · Conectar el panel

1. En el servidor de Ludus (NaN: variables de entorno), agregá `LUDUS_COMPUTER_URL=https://computer.tu-dominio.com`.
   Si además querés que los Bots lean con su Computer (`computer_leer`), agregá `LUDUS_COMPUTER_TOKEN` con **el mismo
   token** de la estación, como «Sensitive».
2. Panel → **Computer**: tiene que decir «● Estación en línea».
3. Completá la dirección con `#t=<tu LUDUS_COMPUTER_TOKEN>` y tocá **Conectar**. Queda guardada solo en ese navegador.
4. Bots → su ficha → **Abrir su Computer**. Elegí LinkedIn, tocá **Abrir** e iniciá sesión escribiendo en la pantalla.
   La sesión queda en el volumen del servidor.

### Lo que puede pedir un Bot

Con `LUDUS_COMPUTER_URL` y `LUDUS_COMPUTER_TOKEN` en Ludus, cada Bot tiene la herramienta `computer_leer`: le pide a la
estación (`POST /leer`, con el token) que lea una página en **su** Computer. Solo en sitios donde el Computer puede actuar
(hoy, LinkedIn con tu sesión), solo lee, y pide tu permiso cada vez salvo que le des «Siempre» para esa URL. Lo ves en
vivo; si aparece un login, la lectura espera a que tomes el control. Publicar sigue siendo solo lo aprobado, con
«Publicar lo aprobado» en su Computer.

## Prueba rápida sin dominio

```bash
docker compose -f deploy/estacion/compose.yml --profile rapido up -d --build estacion tunel-rapido
```

```bash
docker compose -f deploy/estacion/compose.yml logs tunel-rapido | grep trycloudflare
```

Usá esa URL como `LUDUS_COMPUTER_PUBLIC_URL` y como `LUDUS_COMPUTER_URL`. Ojo: cambia cada vez que se reinicia el túnel, así que es solo para probar.

## Mantenimiento

- **Actualizar:**
  ```bash
  git pull && docker compose -f deploy/estacion/compose.yml up -d --build
  ```
- **Rotar el token:** cambiá `LUDUS_COMPUTER_TOKEN` en `.env`, ejecutá `docker compose … up -d` y volvé a conectar desde el panel.
- **Cerrar todas las sesiones de navegador:**
  ```bash
  docker compose -f deploy/estacion/compose.yml down && docker volume rm ludus-computer_computer-data
  ```
  En el volumen están las cookies y las capturas: tratalo como si fueran contraseñas.
- **Una capa más, opcional:** Cloudflare Access delante de `computer.tu-dominio.com` (login con tu correo). Con Access, el iframe del panel puede no cargar por las cookies de terceros: en ese caso usá «abrila en otra pestaña».

## Qué protege a la estación

- **`POST /leer` con el mismo token:** sin CORS, así que un navegador no lo puede llamar; solo sitios con política
  permitida y nunca escribe.
- **Token obligatorio fuera de 127.0.0.1:** fijo, de 24 caracteres o más, y nunca impreso en los logs.
- **WebSocket del mismo origen:** solo acepta la página de la propia estación (o `LUDUS_COMPUTER_PUBLIC_URL`). Los intentos con token incorrecto se frenan.
- **Embebido restringido:** solo el panel de `LUDUS_URL` puede meterla en un iframe (`frame-ancestors`).
- **Puertos cerrados:** la estación no publica ninguno; el único acceso es el túnel.
- **Sin privilegios:** corre como usuario `pwuser` dentro del contenedor.
