# Plan de Ludus

Marcas: **[L]** lo confirmó Lautaro · **[P]** propuesta de Claude, para confirmar.

La versión viva está en el panel, en la vista **Plan**, en `GET /plan` y en la herramienta MCP `ludus_plan`. Allí la lista de pendientes se recalcula con el estado real: qué variables faltan, qué bios no están declaradas y cuántos borradores esperan revisión.

## Las seis fases [P]

```mermaid
flowchart LR
    F1["I · Cimientos<br/>hecho"] --> F2["II · Puertas<br/>hecho"]
    F2 --> F3["III · Llaves<br/>en curso · te toca a vos"]
    F3 --> F4["IV · Memoria y trabajo<br/>en curso"]
    F4 --> F5["V · Oídos y rutina"]
    F5 --> F6["VI · Cuerpo y casa"]
    classDef done fill:#2e7d55,color:#fff,stroke:#2e7d55
    classDef now fill:#c9a227,color:#16130a,stroke:#c9a227
    class F1,F2 done
    class F3 now
```

| Fase | Qué es | Quién |
|---|---|---|
| I · Cimientos | Personajes con trasfondo, tubería borrador → reglas → auditor → gobernanza, auditoría encadenada, panel y MCP. | hecho |
| II · Puertas | Drivers por API oficial en once redes, matriz de conexiones y guía paso a paso. Más el Computer: un navegador en tu máquina para lo que no tiene API (LinkedIn), con aprobación en cada envío ([COMPUTER.md](COMPUTER.md)). | hecho |
| III · Llaves | Crear las cuentas, declarar la ficción en cada bio, sacar los tokens y cargarlos en Vercel. Probar cada puerta. | vos |
| IV · Memoria y trabajo | Hecho: cada personaje con su cuenta en Deprocast y su tope diario; publicaciones y lecciones van a su corpus y su perfil vivo vuelve al escritor ([MEMORIA.md](MEMORIA.md)). Los personajes son Bots que trabajan para vos: chat, cola, loop con la API directa de NaN topeada por Bot, Bot a Bot, tarjetas y alta automática de su cuenta de Deprocast ([BOTS.md](BOTS.md)). Hecho también: carpeta de archivos y rutinas (cron) por Bot. Sigue: shell por Bot, aprobaciones con reglas, un Computer por Bot y la app de escritorio. Falta: Postgres persistente (Neon o Supabase), bóveda cifrada y renovación automática de tokens. | Vos (cuentas) y Ludus |
| V · Oídos y rutina | Leer menciones y respuestas, calendario por personaje y cron que encargue solo. | Ludus |
| VI · Cuerpo y casa | Vídeo (Reels, TikTok, YouTube) e integración en Deprocast junto a la Academia, la Fragua y el Panteón [L]. | Ludus |

## Cómo viaja un encargo

```mermaid
flowchart TB
    A["Vos, el panel u otro agente por MCP"] -->|encargo: idea, fuentes y redes| B["Taller<br/>brief y adaptación por red"]
    B --> C["Tribunal<br/>reglas y auditor"]
    C --> D{"Puerta<br/>modo efectivo"}
    D -->|En las sombras| E["Queda guardado<br/>y se etiqueta"]
    D -->|Bajo tutela| F["Espera tu aprobación"]
    D -->|Por su cuenta y sin dudas| G["Driver de la red"]
    F -->|aprobás| G
    G --> R["Bluesky · X · Threads · Instagram · Facebook · LinkedIn<br/>Reddit · Mastodon · Telegram · Discord · Discourse"]
    K["Bóveda<br/>LUDUS_SECRET_*"] -.-> G
```

El modo efectivo es el más estricto entre el kill switch, el modo del personaje, el del canal, los topes fijos (Reddit y foros nunca pasan de «Bajo tutela») y la bio. Un perfil sin la ficción declarada queda en las sombras.

## Fase III, paso a paso (te toca a vos)

Para cada red de cada personaje, en este orden:

1. **Cuenta.** Creala con el correo del personaje. En Facebook y LinkedIn, el personaje es una página, nunca un perfil personal.
2. **Bio.** Declarar que es un personaje de ficción creado con IA. En X, Mastodon y Bluesky, marcarla además como cuenta automatizada.
3. **Llave.** Seguir la guía de esa red en **Conexiones**.
4. **Vercel.** Cargar la variable `LUDUS_SECRET_<PERSONAJE>_<RED>` con el JSON, marcada como Sensitive, y hacer redeploy.
5. **Probar.** En la matriz, tocar el cruce y pulsar «Probar conexión».
6. **Confirmar la bio.** Poner `profile_disclosed: true` en `tenants/*.json`, para que sobreviva a los reinicios.

Orden sugerido [P], de menos fricción a más:

1. Telegram y Bluesky: sin aprobación.
2. Mastodon y Discord.
3. Threads, Instagram y Facebook: una sola app de Meta.
4. X: API de pago.
5. LinkedIn: necesita aprobación de Community Management API.
6. Reddit: revisa el acceso a la API.
