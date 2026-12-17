---
name: mudanza-local
description: Instalar Ludus en la compu Linux del dueño y mudarlo desde NaN (primero una copia de prueba, después la mudanza que apaga NaN), con la app de escritorio. Usar cuando el dueño pida instalar Ludus en su compu, hacer la mudanza, o "seguir con lo de Ludus en casa".
---

# Mudanza de Ludus a la compu del dueño (Linux)

Corrés en la compu del dueño, no en la nube. Hablale en español rioplatense (voseo), claro y corto.

## Reglas (no negociables)

- **Los secretos no pasan por vos.** Nunca leas, muestres, copies ni pidas por el chat el token del dueño, las llaves
  del LLM ni nada de `~/.config/ludus/entorno`.
  - Para saber qué falta, usá `python -m ludus.local revisar` o `estado`: muestran nombres, nunca valores.
  - Si el dueño pega un secreto en el chat, no lo uses ni lo repitas: pedile que lo cambie en el servicio que corresponde.
- **Lo interactivo lo corre el dueño en su propia terminal:** `sudo`, `traer` (pide el token sin mostrarlo y una
  confirmación) y completar el archivo de variables. Vos le das el comando exacto, en su propio bloque, y esperás.
- **Apagar NaN es irreversible en la práctica:** NaN queda con la base de ese momento. Primero va la copia de prueba
  (`--sin-cerrar`). La mudanza de verdad, solo cuando el dueño diga que la copia está bien.
- **Entre la copia y la mudanza, nada de trabajar en la copia local:** la mudanza la reemplaza. Lo anterior queda en
  `ludus.db.antes-…`, pero no se mezcla.
- **Comandos de sistema:** no instales nada con `sudo` vos, no toques archivos fuera de `~/.ludus-venv`,
  `~/.local/share/ludus`, `~/.config/ludus`, `~/.config/systemd/user/ludus.service`,
  `~/.local/share/applications/ludus.desktop` y el ícono.

Variables de la guía:
- `NAN=https://deprocast-build-ludus-lautarosky-lautaro.apps.nan.builders`
- `PY=~/.ludus-venv/bin/python`

## Paso 0: qué hay

```bash
python3 --version; uname -a; echo "${XDG_SESSION_TYPE:-sin sesión gráfica}"; df -h ~ | tail -1
```

Si Python es menor que 3.11, pará y decile qué instalar según su distro.

## Paso 1: instalar (vos)

Si este repo está clonado, corré `sh deploy/local/instalar.sh`. Si no:

```bash
curl -fsSL https://raw.githubusercontent.com/Portuno/deprocast-build-ludus/main/deploy/local/instalar.sh -o /tmp/ludus-instalar.sh
```

Leelo antes de correrlo y después: `sh /tmp/ludus-instalar.sh`.

- Si falta `python3-venv`, o si al final pide `sudo … playwright install-deps chromium`, dale el comando al dueño y
  esperá a que lo corra.
- Después: `$PY -m ludus.local revisar --desde $NAN`. Todo lo crítico tiene que dar ✓ (Python, Playwright, Chromium,
  puerto, NaN responde). Lo que falta de la mudanza todavía no importa.

## Paso 2: copia de prueba (el dueño)

Pedile que corra en su terminal:

```bash
~/.ludus-venv/bin/python -m ludus.local traer --sin-cerrar --desde https://deprocast-build-ludus-lautarosky-lautaro.apps.nan.builders
```

Le pide el token de NaN, que no se ve al escribirlo. Al terminar lista las variables para copiar de NaN.

Después:
- **Variables:** pedile que copie cada valor desde NaN (*Environment* de la app) a `~/.config/ludus/entorno`, con
  `nano ~/.config/ludus/entorno`, sacando el `# ` de cada línea.
- **`LUDUS_CLAVE_BOVEDA`:** si estaba en NaN, es imprescindible.
- **Si NaN no muestra un valor:** que genere una llave nueva en ese servicio (NaN Builders para las de NaN y el LLM).
- **Vos:** `$PY -m ludus.local revisar` hasta que «Variables copiadas de NaN» dé ✓.

## Paso 3: probar la copia (los dos)

```bash
$PY -m ludus.local arrancar
```

Corrélo en segundo plano. Abre el panel en su ventana: la primera vez, el dueño pone su token con el botón «Token».

Pedile que revise:
- **Bots:** están sus Bots, y un mensaje a uno contesta (eso prueba las llaves de NaN).
- **Borradores y Auditoría:** están, y arriba no hay aviso de «Auditoría rota».
- **Computer:** se abre (se ve la ventana de Chromium) y LinkedIn deja iniciar sesión sin bucle de captchas. Esta es la
  prueba clave de todo esto.
- **Barra del Computer:** «bajá» y «atrás» funcionan.

Mientras tanto, vos mirá `$PY -m ludus.local estado` y los errores de la salida de `arrancar`. Si algo falla,
arreglalo o explicá qué es antes de seguir. **Ojo:** mientras dure la prueba, no actives rutinas ni publiques desde la
copia. NaN sigue prendido y serían dos Ludus publicando.

Cerrá el Ludus local (el proceso que arrancaste) antes del paso 4.

## Paso 4: mudanza de verdad (el dueño, solo si la copia anduvo)

Confirmá con el dueño, con estas palabras o parecidas: «Esto apaga el Ludus de NaN (kill switch) y trae la base de
ahora. ¿Seguimos?». Si dice que sí, pedile que corra:

```bash
~/.ludus-venv/bin/python -m ludus.local traer --desde https://deprocast-build-ludus-lautarosky-lautaro.apps.nan.builders
```

No pisa el archivo de variables: lo que ya completó queda.

## Paso 5: dejarlo como app (vos)

```bash
$PY -m ludus.local escritorio
```

Si `revisar` marcó que no hay systemd de usuario, usá `escritorio --sin-servicio`.

Verificá:
- `systemctl --user status ludus.service --no-pager` está activo, y `$PY -m ludus.local estado` dice «prendido».
- Pedile que abra «Ludus» desde el menú de aplicaciones.
- Pedile que entre al panel de NaN: tiene que ver el aviso «Este Ludus se mudó a tu compu».
- Recién entonces puede apagar la app en NaN (en el panel de NaN Builders).

## Al terminar

Resumile:
- qué quedó dónde (datos, variables, servicio);
- qué se probó y qué no;
- cómo actualizar (`$PY -m ludus.local actualizar`).

Si algo del código de Ludus falló, anotá el error exacto para llevarlo al repo.
