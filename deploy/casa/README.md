# Tu Computer en casa, de a tandas

LinkedIn no deja entrar desde el servidor de Ludus: ve una conexión de datacenter y pide captcha tras captcha. La
salida es que el Computer corra **en tu compu, con tu conexión de siempre**, solo cuando lo prendés. Ludus sigue en NaN:
mientras tu Computer de casa está prendido, el panel y los Bots (radar, lecturas) lo usan; cuando lo cerrás, vuelven al
de adentro.

No hace falta cuenta de Cloudflare, dominio, Docker ni tocar variables en NaN.

## Una vez

**Windows** (PowerShell):

1. Python 3.12 o más nuevo: `winget install --id Python.Python.3.12` (o desde python.org, tildando «Add to PATH»).
2. Cloudflared (el túnel): `winget install --id Cloudflare.cloudflared`
3. Cerrá y abrí PowerShell de nuevo, y después:

```powershell
python -m venv $HOME\ludus-casa
```

```powershell
& $HOME\ludus-casa\Scripts\python -m pip install "ludus[computer] @ https://github.com/Portuno/deprocast-build-ludus/archive/refs/heads/main.zip"
```

```powershell
& $HOME\ludus-casa\Scripts\python -m playwright install chromium
```

**Mac:** `brew install python cloudflared`, y los mismos pasos con `~/ludus-casa/bin/python`.

## Cada vez que lo quieras usar

```powershell
& $HOME\ludus-casa\Scripts\python -m ludus.casa --ludus https://deprocast-build-ludus-lautarosky-lautaro.apps.nan.builders
```

Te pide tu token de admin de Ludus (no se ve al escribirlo) y, cuando dice **«Listo»**, ya está conectado:

- **LinkedIn:** en la ventana de Chromium que se abre (o desde el panel → «Su Computer»), entrá a linkedin.com e
  iniciá sesión con tu usuario, contraseña y 2FA. La sesión queda guardada en tu compu (`~/.ludus`) para la próxima.
- **El radar:** en el chat de tu Bot, «fijate mi LinkedIn y sugerime posteos» o «personas para conectar».
- **Para cerrar:** Ctrl+C en PowerShell. Si apagás la compu sin cerrarlo, Ludus deja de usarlo solo en unos minutos.

## Qué pasa por dentro

- `cloudflared` abre un túnel rápido (una dirección `https://…trycloudflare.com` nueva en cada tanda) hacia la estación,
  que escucha solo en tu compu (127.0.0.1).
- La estación se registra en Ludus con esa dirección y un token nuevo (`PUT /computer/estacion`). Ludus lo guarda cifrado
  y se lo da solo al panel. Cada 4 minutos avisa que sigue prendida; al cerrar se da de baja.
- Tus contraseñas van directo a Chromium, en tu compu. Ni Ludus ni la estación las guardan.
- Para que los Bots también puedan **leer páginas** y **publicar lo aprobado** con este Computer (no solo el radar),
  definí antes `LUDUS_LLM_BASE_URL` y `LUDUS_LLM_API_KEY` en esa terminal, los mismos de Ludus.
