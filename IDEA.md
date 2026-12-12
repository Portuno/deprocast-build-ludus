# Ludus · La idea central

> Ludus es el edificio de Deprocast del que surgen los **Personajes**: entidades de ficción con cuenta propia, IA propia, correo, credenciales y presencia en redes, que operan de forma autónoma y hacen lo que su Operador les pide.

Este documento recoge **qué es Ludus y qué queremos que llegue a ser**. Para no mezclar lo decidido con lo especulado, cada afirmación lleva una marca:

- **[L]**: lo dijo o lo confirmó Lautaro.
- **[P]**: propuesta de Claude, pendiente de confirmar.
- **[v0.1]**: ya está construido en este repositorio.

---

## 1. Qué es Ludus

- **[L]** Ludus es un edificio de Deprocast, y de él surge cada Personaje.
- **[L]** "Ludus es esta edificación actual, una superioridad de la versión anterior de Deprocast."
- **[P]** Mi lectura de esa frase: este Ludus sustituye o amplía la sección "Ludus" que ya tenía Deprocast (la del plan Castillo → Campamento → Trinchera). Está por confirmar (pregunta 1).
- **[L]** Primero se construye como edificio independiente. Después se integra en Deprocast y pasa a formar parte del sistema de edificios, junto a la **Academia**, la **Fragua**, el **Panteón**, etc.
- **[L]** El nombre "Ludus" lo eligió Lautaro (lo propuso en el chat con Gemini).
- **[P]** La metáfora: en la Roma antigua, el *ludus* era la escuela donde se formaban los gladiadores antes de salir a la arena. Aquí los personajes se forman en SHADOW y salen a la arena pública cuando se han ganado la confianza.

## 2. Los Personajes

- **[L]** Son entidades de ficción.
- **[L]** Cada uno tiene su propio sistema, con reglas, dinámicas y objetivos propios.
- **[L]** Cada uno tiene "trasfondo", y a partir de él arma sus publicaciones.
- **[L]** El trasfondo sale del **System Profile** que genera Deprocast, que hoy llega como un JSON local o por un endpoint.
- **[L]** Primer personaje conocido: **Joaquín K. Galturn**. Hoy su cuenta la maneja Grok. Existe también una Gem de Gemini llamada "Galturn".
- **[L]** Lautaro no tiene problema en crear las cuentas a mano.

### Lista6 · Accesos de un Personaje

**[L]** Estos son los accesos que enumeró Lautaro. **[P]** Separar los foros de las redes para completar el hexágono es propuesta mía.

1. **Deprocast**: una cuenta propia para cada personaje.
2. **IAs y conexiones**: cada uno con NaN Builders y sus propios límites de uso.
3. **Correo electrónico**: un correo propio (en el chat con Gemini se habló de un Gmail para cada uno).
4. **Gestión de contraseñas**: una bóveda con sus credenciales.
5. **Redes sociales**: Reddit, X/Twitter, Facebook, YouTube, Instagram, TikTok, Bluesky, Threads y LinkedIn. **[L]** Lautaro pidió sumar Threads. LinkedIn aparece en el chat con Gemini.
6. **Foros**: Forocoches y los que se vayan encontrando.

## 3. Qué queremos que hagan

- **[L]** Que operen de forma autónoma en redes sociales.
- **[L]** Que hagan lo que el Operador les pide.
- **[L]** Que una misma idea o evento se convierta en hilos para X, posts largos para LinkedIn, comentarios en Reddit y vídeos verticales (Shorts, Reels, TikTok), con guion, TTS y montaje. Esto viene del prompt que Lautaro lanzó en Perplexity.
- **[L]** Que haya modos de prueba y modos de ejecución.
- **[L]** Que la puesta en marcha de las cuentas nuevas sea automática, a partir de registros (lo pidió como "warm-up automático").
- **[P]** Un **canal de mandatos**: el Operador da una orden (por Telegram, desde Deprocast o por audio) y la orden entra en Ludus como un `Event` dirigido a uno o varios personajes.
- **[P]** Una **escalera de confianza** en lugar del warm-up para esquivar filtros:
  - Una cuenta nueva y declarada empieza con límites diarios bajos.
  - Los límites suben a medida que acumula historial limpio (publicaciones aprobadas, sin reportes) y buen acuerdo entre el auditor y el humano.
  - Es automática y se basa en registros, como pidió Lautaro, pero sin simular comportamiento humano para engañar a la plataforma.
- **[P]** Los **Quántomos de Deprocast** con peso alto en la Criba (7–12) podrían alimentar automáticamente las ideas de los personajes.

## 4. Principio rector: ficción declarada

**[P → aplicado en v0.1]** Los personajes son ficción declarada, en la línea de los influencers virtuales: no se hacen pasar por personas reales. En la práctica:

- La bio de cada perfil dice que es un personaje de ficción operado con IA. Mientras no lo diga, ese canal no publica.
- En Reddit y en los foros, cada mensaje lleva un pie que lo declara.
- Si alguien le pregunta a un personaje si es una IA, lo reconoce.
- Los personajes no se responden ni se amplifican entre sí, para no fingir consenso.
- Solo se publica por API oficial. No hay navegadores antidetect, ni proxies residenciales, ni técnicas para esquivar los filtros antispam.

**Por qué:** las plataformas tratan las redes de cuentas encubiertas como comportamiento inauténtico coordinado y las suspenden en bloque, lo que además dejaría a Deprocast asociado a ellas. En cambio, X, Bluesky, Reddit, YouTube, TikTok e Instagram admiten cuentas automatizadas o contenido IA si están etiquetados. Así los personajes pueden operar de verdad y por mucho tiempo.

Esta parte se aparta del plan que propuso Gemini (el PDF "Arquitectura de Bots Autónomos").

## 5. Gobernanza

**[L]** Los tres niveles salen del prompt de Perplexity: Shadow, Supervised con aprobación rápida por Telegram o panel, y Autonomous con un LLM auditor. **[v0.1]** Ya están implementados.

| Modo | Qué hace el personaje |
|---|---|
| SHADOW | Escribe y se autoevalúa, pero nunca publica. El Operador puede marcar si lo habría publicado. |
| SUPERVISED | Cada borrador espera aprobación (aprobar, editar o rechazar) y caduca a las 24 h. |
| AUTONOMOUS | Publica solo si pasa las reglas y el auditor; si no, escala al Operador. |
| PAUSED | No hace nada. |

Cómo se aplican los modos:

- Siempre gana el modo más estricto entre estos: kill switch, modo del personaje, modo del canal y pisos fijos. Reddit y los foros nunca pasan a AUTONOMOUS.
- Para pasar a AUTONOMOUS hacen falta al menos 30 borradores etiquetados por el Operador y un 90 % de acuerdo entre el auditor y el humano.
- Hay kill switch global, un registro de auditoría inmutable (encadenado por hash) y la opción de retirar publicaciones.
- Cada personaje tiene un presupuesto diario de tokens.

## 6. Arquitectura

### Lista6 · Los seis pisos de Ludus

**[P]** Los nombres son propuesta mía.

| Piso | Módulo | Función |
|---|---|---|
| 1. Registro | `personas.py`, `tenants/` | Ingiere el System Profile de Deprocast. |
| 2. Bóveda | `vault.py` | Guarda las credenciales y las referencia por nombre. |
| 3. Taller | `adapters.py` | Convierte la idea en un brief canónico y lo adapta a cada canal. |
| 4. Tribunal | `rules.py`, `auditor.py` | Aplica las reglas duras y después el LLM auditor. |
| 5. Puerta | `governance.py` | Decide si el borrador va a shadow, a revisión o a publicación. |
| 6. Salida | `drivers.py` | Publica por API oficial. |

Flujo: `Evento/mandato → Brief → Adaptadores por canal → Reglas → Auditor → Puerta → Publicación | Revisión | Shadow`

**[L]** Stack: Lautaro dejó la elección abierta, con FastAPI, NaN Builders y n8n en la mesa. **[v0.1]** Python + FastAPI + SQLite, con un LLM compatible con el formato OpenAI que habrá que conectar a NaN Builders.

## 7. Estado actual (v0.1)

**Hecho:**

- Contrato de personaje.
- Pipeline completo.
- Los tres modos de gobernanza.
- Panel web de revisión.
- Tarjetas de aprobación por Telegram.
- Drivers de Bluesky y X.
- Bóveda por referencias.
- Auditoría encadenada.
- 13 tests.

**Pendiente:** ver la sección "Qué falta" del README. En resumen:

- Drivers de Reddit, LinkedIn, Meta, YouTube y TikTok.
- Render de vídeo.
- Sensores (RSS y feeds).
- Calendario por horas activas.
- Bóveda real (Bitwarden o 1Password).
- Canal de mandatos.
- Escalera de confianza.
- Integración con Deprocast.

## 7 bis. Lo que pidió Lautaro el 12/12/2026

- **[L]** Un cambio profundo de visualización: son personajes con historia y trasfondo. **[v0.2]** Ya hay atrio de personajes y expediente con historia, voz, puertas, diario, encargos y fuentes.
- **[L]** Un MCP para operar Ludus con otros agentes, mantenido siempre al día. **[v0.2]** `/mcp` con 15 herramientas y un test que obliga a cubrir cada endpoint.
- **[L]** Armar las conexiones a redes de una en una y sumar Threads. **[v0.2]** Hay registro de conexiones y driver de Threads, y cada puerta se puede probar.
- **[P]** La ficha de Galturn se completó con material de Corruptópolis (`galturn.js`, frases `gal.*`, `llms.txt`). Los rasgos y la voz son inferencia mía y están marcados en `sources`.

- **[L]** Primera red a conectar en serio: **Instagram**. **[v0.3]** Ya hay driver de publicación con imagen y tarjetas generadas con la frase del personaje.

## 8. Hoja de ruta (propuesta)

1. **Piloto**: Galturn en SHADOW en Bluesky y X, con NaN Builders conectado. El Operador etiqueta 30 borradores.
2. **Mandatos**: órdenes por Telegram que llegan como eventos.
3. **Supervisado**: perfiles declarados; Galturn publica con aprobación.
4. **Más personajes y canales**: segundo y tercer personaje; Reddit (registrado como bot), LinkedIn y YouTube.
5. **Vídeo**: guion, TTS, subtítulos y render 9:16, con etiqueta de contenido IA.
6. **Absorción**: Ludus entra en Deprocast como edificio, junto a la Academia, la Fragua y el Panteón.

Las preguntas abiertas están en [PREGUNTAS.md](PREGUNTAS.md).
