# Odelan 🎙️: asistente personal por voz, local y con permisos

**Un agente de IA que vive en tu Mac:** lo llamas por su nombre, le hablas y responde con voz natural. Investiga, organiza, redacta y hace tareas reales (correo, agenda, navegador, archivos y apps), pero **antes de cualquier acción con efectos te pide permiso.**

## Lo más importante

| | |
|---|---|
| 🗣️ **Palabra de activación propia** | Un detector ligero (~2 % de un núcleo) escucha "Odelan" y Whisper lo confirma antes de activarse. Lo entrené solo con voces sintéticas, sin grabar a nadie. |
| 🧠 **Cerebro híbrido** | Usa OpenAI o un modelo local con Ollama (qwen). Si uno falla (por falta de saldo o de internet), cambia solo al otro. |
| 📚 **Memoria con embeddings locales** | Base de conocimiento con búsqueda semántica (`nomic-embed-text`), sin mandar tus datos fuera. |
| 🔊 **Voz natural** | Kokoro para hablar en español de México. Puedes interrumpirlo diciendo su nombre. |
| 🛡️ **Permisos por nivel** | Algunas acciones son libres, otras piden tu "sí" y otras están bloqueadas, como escribir contraseñas, tarjetas o códigos y descargar archivos. Puedes aprobar por voz, en el panel o en una ventana nativa de macOS. |
| 🖥️ **Control de macOS** | Una app propia en Swift (*Jarvis Control*) con ícono en la barra de menús, ventana de permiso a prueba de clics accidentales y atajo para detener todo. |
| 🎨 **Interfaz en pixel art** | El personaje está dibujado con código, sin imágenes, y mueve la boca según el volumen de su voz. |

## Cómo funciona

```mermaid
flowchart LR
    M[Micrófono] --> W[Detector de 'Odelan'<br/>+ confirmación con Whisper]
    W --> S[Whisper<br/>voz → texto]
    S --> A[Agente<br/>pensar → herramientas → responder]
    A <--> L[LLM<br/>OpenAI ⇄ Ollama]
    A <--> K[Memoria<br/>embeddings locales]
    A --> P{¿La acción tiene efectos?}
    P -- sí --> U[Pide tu permiso<br/>voz · panel · app Swift]
    U --> T
    P -- no --> T[Herramientas<br/>correo · agenda · web · archivos · macOS · Telegram]
    T --> A
    A --> V[Kokoro<br/>texto → voz]
```

## Herramientas que puede usar

Correo (Gmail, Outlook/Microsoft e IMAP), Google Calendar, búsqueda y lectura de páginas web, Chrome con un perfil aislado, archivos dentro de una carpeta de trabajo, comandos (con permiso), recordatorios, resumen de la mañana y avisos por Telegram.

## Tecnologías

`Python` · `FastAPI` · `WebSockets` · `Ollama` · `OpenAI API` · `Whisper` · `Kokoro TTS` · `embeddings` · `Swift / AppKit` · `JavaScript`

## Privacidad desde el diseño

- El audio se procesa en la computadora y no se guarda.
- El servidor solo escucha en `127.0.0.1`.
- Chrome usa un perfil propio: no ve tus pestañas, cuentas ni contraseñas.
- Las claves viven en `.env`, que nunca se sube a git. Usa `.env.example` como guía.

---

Hecho por [Oscar Guzmán](https://github.com/Oscario04) · ¿Quieres un asistente o un agente así para tu negocio? [Escríbeme por LinkedIn](https://www.linkedin.com/in/oscar-guzman-496329280).

---

# Guía de uso

> Antes se llamaba Jarvis. Para llamarlo, di **"Odelan"** o **"Hey Odelan"**. Se conservan los nombres internos
> (`~/jarvis`, `JARVIS_*`, `com.jarvis.*`) y **Jarvis Control**. En esta guía, "Jarvis" también se refiere a Odelan.

Agente que investiga, organiza, redacta y ejecuta tareas. **Toda acción con efectos pide tu autorización.**
Cerebro híbrido (OpenAI ⇄ modelo local con Ollama) y memoria con embeddings locales.

## Usar

```bash
cd ~/jarvis && ./jarvis.sh
```

Abre http://127.0.0.1:8765 · Para detenerlo: `Ctrl+C` en esa terminal.

## Arranque automático (al encender la Mac)

```bash
cd ~/jarvis && ./autostart.sh activar      # servidor + voz arrancan solos al iniciar sesión
./autostart.sh estado                      # ver si están corriendo
./autostart.sh desactivar                  # quitarlo (vuelves a iniciarlo a mano con ./jarvis.sh)
```

Si algo se cae, macOS lo reinicia solo. Registros en `data/logs/server.log` y `data/logs/voz.log`.
Usa unos 3–4 GB de RAM mientras está activo.

### Con voz ("Odelan")

```bash
cd ~/jarvis && ./jarvis.sh voz
```

Di **"Odelan"** o **"Hey Odelan"** (solo o de corrido: "Odelan, ¿qué hora es?") → suena un "tink" y aparece arriba a la
derecha → habla → contesta en voz alta. Di su nombre mientras habla para interrumpirlo.
Tienes unos segundos para seguir la plática sin repetir su nombre. Si pide autorización, responde
**"Sí, autorizo"** o **"No"** (o usa el botón del panel). Si no te entiende, pregunta una vez más "¿Sí o no?"; si
tampoco, no lo hace. Si dices que no, Odelan deja esa tarea y no vuelve a pedir permiso hasta que se lo pidas de nuevo.
Si la voz se reinicia con una autorización pendiente, te la vuelve a preguntar. Todo es local: el audio no sale de tu Mac.
La primera vez, macOS pedirá permiso de micrófono para la Terminal.

**Cómo reconoce su nombre** (`jarvis/wake.py`): un detector pequeño escucha siempre (~2 % de un núcleo). Si algo se parece a
"Odelan" y hay voz con suficiente volumen, Whisper revisa los últimos 2 segundos y solo se activa si lo confirma. El audio se procesa en tu Mac y no se guarda;
lo que decías antes del nombre se descarta. El registro solo anota qué tan parecido sonó y cuánto tardó la revisión.

- Las palabras que suenan casi igual ("o de Alan") pueden activarlo. Con solo su nombre es más fácil que pase que con "Hey Odelan".
- **Si no te oye:** detén la voz con `launchctl bootout gui/$(id -u)/com.jarvis.voz`, corre
  `uv run --extra voz jarvis-voz --calibrar` (no graba nada) y, al terminar, `./autostart.sh activar`.
- **Ajustes en `.env`:** `JARVIS_NAME_THRESHOLD` (0.5; más bajo = te oye más fácil, pero revisa más y gasta más batería),
  `JARVIS_NAME_INTERRUPT` (0.7; para interrumpirlo) y
  `JARVIS_NAME_CHECKS` (8; máximo de revisiones por minuto: la mitad se reserva para señales muy claras). Los anteriores, `JARVIS_WAKE_*`, ya no se usan.
- **Entrenarlo otra vez** (30 a 60 minutos, sin internet): `uv run --extra voz python -m jarvis.wake_train /carpeta/temporal`.
  Usa solo voces sintéticas.

### Chrome

Jarvis controla Chrome con un **perfil propio** (`data/chrome-profile`): no ve tus pestañas, cuentas ni contraseñas.
Si quieres que use un sitio con tu cuenta (p. ej. el portal de tu escuela), pídele que lo abra e **inicia sesión tú**
en esa ventana; la sesión se queda guardada solo en ese perfil.

| Acción en Chrome | Nivel |
|---|---|
| Abrir páginas públicas, leer, desplazarse, seguir enlaces, escribir en campos, Enter en un buscador | Libre |
| Botones que envían/compran/publican/borran/aceptan, enviar formularios, Enter en un formulario, direcciones internas | Pide tu "Sí" |
| Escribir en campos de contraseña, tarjeta, CVV, CLABE o códigos de verificación; descargar archivos | Bloqueado |

## Personaje

Odelan es una **persona en pixel art inspirada en Oscar**, con audífonos en el cuello, chamarra azul y un prendedor OD. Está
dibujada con código (`web/pixel.js`, sin librerías ni imágenes; no hay ninguna foto en el proyecto). El panel muestra la
escena completa; la ventana flotante, solo al personaje. Mueve la boca según el volumen de su voz y, cuando pide permiso,
muestra un celular.

- **Otros personajes:** `persona` (sin audífonos) y `mayordomo`. Para cambiarlo, edita `character = "persona-audifonos"` en
  `web/pixel.js` y actualiza los números `?v=` como se explica en "Otros fondos". Después, reinicia la voz con
  `launchctl kickstart -k gui/$(id -u)/com.jarvis.voz` y recarga el panel.

- **Campanillas:** suena la de la herramienta que intenta usar: correo, agenda, internet, computadora, memoria o
  recordatorios. Que suene no significa que haya terminado. Para agregar una herramienta, cambia `BELLS` en `web/app.js`.
- **Fondo "Mi trabajo":** ANTROPA, Devlisis, una automatización por pasos y Quantum K-Means. Al escuchar, la información
  viene de las personas; al responder, va hacia ellas; al pensar, se conecta con los agentes; al pedir permiso, la
  automatización se detiene. Es solo una animación: no muestra datos reales.
- **Otros fondos:** `volcanes`, `espacio`, `red` y `despacho`. Míralos en <http://127.0.0.1:8765/static/pixel.html>. Para
  usar otro, cambia `background = "trabajo"` en `web/pixel.js`, sube el número `?v=` de `pixel.js` en `avatar.js` y el de
  `avatar.js` en `index.html` y `orb.html`, y recarga el panel.
- Si en macOS activas **Reducir movimiento**, las animaciones se detienen.

| `JARVIS_AVATAR` en `.env` | Personaje |
|---|---|
| `pixel` | Pixel art (el actual) |
| `mayordomo3d` | 3D, estilo holograma (el anterior) |
| `mayordomo3d-color` | 3D a color |
| `mayordomo` | 2D (también se usa si no cargan el pixel art o el 3D) |
| `robot`, `particulas`, `esfera` | Los demás diseños |

Para aplicar el cambio: `./autostart.sh activar`, y recarga el panel con ⌘ + Shift + R. Compara los dos acabados 3D en
<http://127.0.0.1:8765/static/mayordomo3d.html> y los 2D en <http://127.0.0.1:8765/static/bocetos.html>

El 3D funciona sin internet. Usa una versión reducida de Three.js 0.187.0 (licencia MIT, en `web/vendor/`).
Con `JARVIS_TTS=macos` la boca no se mueve, porque esa voz no da acceso a su audio.

## Tus proyectos

Jarvis conoce tus proyectos (Ruta Café, Antropa, Tekuva, VoxArchive, NutriVisión, YeiYei, Forex, Puntada…) por
su nombre o apodo. Las fichas están en `data/proyectos.md`: puedes editarlas a mano y Jarvis las recarga al
reiniciar. Cuando le cuentes un avance ("ya mergearon el PR de YeiYei"), lo anota en la ficha con fecha.

## Recordatorios y resumen de la mañana

- *"Recuérdame entregar el reporte el viernes a las 9"*, *"en 20 minutos recuérdame sacar la ropa"*,
  *"todos los días entre semana a las 8 recuérdame tomar mi medicina"*. También: *"¿qué recordatorios tengo?"*,
  *"cancela el recordatorio 3"*.
- A la hora indicada Jarvis avisa **en voz alta, por Telegram, con notificación de macOS y en el panel**.
  Si la Mac estaba dormida, avisa al despertar (indicando que era para antes).
- **Resumen de la mañana** (agenda de hoy + correos importantes + recordatorios) a la hora de
  `JARVIS_BRIEFING_HORA` en `.env` (por defecto 07:30). Si la Mac estaba apagada, lo da al encenderla
  (antes de mediodía). Pídeselo cuando quieras: *"dame mi resumen del día"*.

## Telegram (desde el celular)

1. En Telegram abre **@BotFather** → `/newbot` → ponle un nombre (p. ej. `Mi Jarvis`) y un usuario que
   termine en `bot` (p. ej. `oscar_jarvis_bot`). Te dará un **token** (`123456:ABC…`).
2. Pégalo en `~/jarvis/.env` en la línea `TELEGRAM_BOT_TOKEN=` y reinicia Jarvis.
3. El panel mostrará `Telegram: envía /vincular 123456 a @tu_bot`. Mándale eso a tu bot.
   Desde ese momento **solo responde a tu cuenta**; cualquier otra persona es ignorada.

Puedes escribirle o mandarle **notas de voz**. Las autorizaciones de cualquier canal te llegan con botones
✅ / ❌. Comandos: `/nueva` (conversación nueva), `/estado`.

> El token es como una contraseña de tu bot: no lo compartas. Si se filtra, en @BotFather usa `/revoke`.

## Buzones de correo (Gmail, Outlook/Microsoft y Hostinger)

Cada minuto Jarvis revisa la bandeja de **todos los buzones conectados** y te avisa por Telegram de lo nuevo. Puedes
conectar los que quieras repitiendo el comando. Jarvis los detecta solo, sin reiniciar.

| Buzón | Comando (desde `~/jarvis`) |
|---|---|
| Gmail | `uv run jarvis-google` |
| Dominio en Hostinger (u otro IMAP) | `uv run jarvis-imap` |
| Outlook.com y Microsoft 365 | `uv run jarvis-microsoft` (antes, registra la app; ver abajo) |

### Gmail
Si la app de Google sigue en modo Prueba, agrega antes el correo en
<https://console.cloud.google.com/auth/audience> → **Usuarios de prueba**.

### Hostinger
Escribe la dirección y la contraseña **de ese buzón** (no la de tu cuenta de Hostinger). No se ve al escribirla,
se prueba antes de guardar y queda en el **Llavero de macOS**, no en un archivo. Si la cambias, repite el comando.

### Outlook y Microsoft 365
Microsoft pide registrar una app **dentro de un directorio** (Microsoft Entra). Una cuenta personal de Outlook por sí
sola no tiene uno. Puedes usar el de tu empresa o escuela **solo si su área de TI lo autoriza**, o crear uno propio.
Microsoft ofrece como vías su programa para desarrolladores o registrarse en Azure; antes de aceptar, revisa los
requisitos, si pide tarjeta y los posibles cobros. Jarvis no necesita ningún servicio de pago de Azure.

1. En <https://entra.microsoft.com> → **Entra ID → App registrations → New registration**.
2. Nombre `Jarvis`. En **Supported account types** elige **Any Entra ID Tenant + Personal Microsoft accounts**
   (sirve para cuentas personales y de trabajo) → **Register**.
3. Copia el **Application (client) ID**. No es una contraseña y no necesitas crear ningún secreto.
4. **Authentication → Add Redirect URI → Mobile and desktop applications** → dirección personalizada
   `http://localhost` → **Configure**.
5. Corre `cd ~/jarvis && uv run jarvis-microsoft`, pega el ID, inicia sesión **en la página de Microsoft** y revisa los
   permisos. Si pide aprobación del administrador, TI debe autorizarla.

Permisos: `Mail.ReadWrite` (leer y guardar borradores), `Mail.Send` (enviar, siempre con tu "Sí") y `User.Read`.
`Mail.ReadWrite` también permitiría modificar o borrar correos; Jarvis no tiene ninguna función para borrarlos.

**Sin registrar una app:** en Outlook crea tú una regla para **reenviar** lo nuevo a un Gmail conectado. Jarvis te
avisará, pero contestará desde Gmail, no desde Outlook. No reenvíes correo del trabajo o la escuela sin autorización.

### Usar los avisos
- **📝 Resumir**, o responde (deslizando) al aviso con texto o voz: *"contéstale que sí, el viernes"*. Tiene la
  instrucción de dejar un borrador si no dices "envíalo". Enviar **siempre** pide tu "Sí" y muestra la cuenta, los
  destinatarios y el texto. Una respuesta **solo** puede salir del buzón que recibió el correo.
- `/correos` muestra los buzones · `/avisos todos`, `/avisos importantes` (sin promociones, listas ni «Otros» de
  Outlook) o `/avisos no`. Lo menos importante llega sin sonido; más de 5 correos juntos llegan en un solo aviso.
- También: *"busca los correos de Ana"* (todos los buzones) o *"envíalo desde ventas@…"*. Solo se revisa la bandeja de
  entrada de Outlook y Hostinger; si un filtro de búsqueda no funciona en un buzón, Jarvis lo dice.

**Privacidad:** los avisos, los resúmenes y lo que pidas por ahí pasan por Telegram. Si un correo parece traer códigos
o contraseñas, se ocultan su asunto y contenido; el filtro reduce el riesgo, pero puede fallar. Los avisos no usan IA.
Los resúmenes usan el modelo principal: con el local se procesan en tu Mac; con una llave de OpenAI, el correo se envía
a OpenAI. Si un buzón es del trabajo, confirma que puedas conectarlo.

La Mac debe estar encendida, despierta y con internet; si no, los avisos llegan cuando vuelva.

**Quitar un buzón:**
- **Gmail:** <https://myaccount.google.com/permissions>, y borra su archivo de `data/google_accounts/`.
- **Microsoft:** personal, <https://account.live.com/consent/Manage>; trabajo o escuela, <https://myapps.microsoft.com>.
  Borra también su archivo de `data/microsoft_accounts/`.
- **Hostinger:** borra su archivo de `data/imap_accounts/` y, en **Acceso a Llaveros**, la entrada
  `Jarvis: correo tu@dominio`.

## Conectar Gmail y Calendar (una sola vez, gratis)

Jarvis usa las APIs oficiales de Google con permisos mínimos: **leer correos, crear borradores, enviar
(siempre con tu "Sí") y ver/crear eventos (crear siempre con tu "Sí")**. No puede borrar correos.

1. Entra a <https://console.cloud.google.com/> con tu cuenta de Google → **Crear proyecto** → nombre `Jarvis`.
2. Menú **APIs y servicios → Biblioteca** → busca y **habilita** `Gmail API` y `Google Calendar API`.
3. Menú **Google Auth Platform** (o "Pantalla de consentimiento de OAuth") → **Comenzar**:
   nombre de la app `Jarvis`, tu correo como soporte, tipo de usuario **Externo**, acepta y crea.
4. En **Público** (Audience) → **Usuarios de prueba** → agrega tu propio correo de Gmail.
5. En **Clientes** → **Crear cliente** → tipo **App de escritorio** → nombre `Jarvis` → **Crear** →
   **Descargar JSON**.
6. Guarda ese archivo como `~/jarvis/data/google_client.json` y corre:

   ```bash
   cd ~/jarvis && uv run jarvis-google
   ```

   Se abre tu navegador: elige tu cuenta → verás "Google no verificó esta app" (es normal: la app es tuya)
   → **Continuar** → marca los permisos → **Continuar**. Reinicia Jarvis y listo.

> Mientras la app esté en modo **Prueba**, Google pide volver a autorizar cada 7 días (repite el paso 6).
> Para evitarlo: Google Auth Platform → Público → **Publicar app**. Sigue siendo privada (solo tú la usas).
>
> Para desconectar: <https://myaccount.google.com/permissions> → Jarvis → Quitar acceso, y borra
> el archivo de la cuenta en `data/google_accounts/`.

| Acción | Nivel |
|---|---|
| Buscar y leer correos, crear borradores, ver calendario | Libre |
| Enviar correos, crear eventos (e invitar) | Pide tu "Sí" mostrando destinatarios y texto exactos |

## Configurar (`.env`)

| Variable | Qué es |
|---|---|
| `OPENAI_API_KEY` | Tu llave de OpenAI (piloto). Vacía = solo modelo local. **Pon un límite de gasto en OpenAI.** |
| `OPENAI_MODEL` | Modelo económico, p. ej. `gpt-5-mini` |
| `LLM_PROVIDER` | `openai` u `ollama`: cuál usar primero. Si falla, usa el otro solo. |
| `OLLAMA_MODEL` | Modelo local gratuito (`qwen3:4b-instruct`) |

## Usar apps de tu Mac (Jarvis Control)

Jarvis puede leer y usar **Notas, Calculadora y TextEdit**. **Cada acción** (abrir, pulsar, seleccionar o escribir)
pide tu permiso en la ventana de **Jarvis Control**, que muestra la app, el control y el texto completo. Leer no pregunta.

**Activarla**
1. Abre la app: `open "$HOME/Applications/Jarvis Control.app"` (su ícono aparece en la barra de menús).
2. En su menú elige **Activar Accesibilidad…** y, en Ajustes del Sistema → Privacidad y seguridad → Accesibilidad,
   activa **solo Jarvis Control** (nunca `python3.12` ni la Terminal).
3. Su menú debe decir **Listo: cada acción pide tu permiso**. No arranca sola: ábrela cuando la quieras usar.

**Detenerla:** **⌃⌥⌘J** pone el control en pausa y niega el permiso abierto. Solo se reanuda desde el menú, y la pausa
se recuerda al reiniciar. También se pausa sola si niegas 3 acciones en 2 minutos sin aprobar otra en medio.
Una acción que ya empezó no se puede deshacer con el atajo.

**Cómo te protege**
- No usa capturas de pantalla ni mueve el mouse o el teclado: activa solo el control aprobado, una vez.
- Las apps permitidas están en el código (`control/Core.swift`) y deben estar firmadas por Apple. No lee campos de contraseña.
- Si algo cambia en la ventana entre la lectura y la acción, la cancela. En notas y documentos solo agrega texto al final.
- Solo acepta conexiones del servidor de Jarvis (`com.jarvis.server`). Por eso no funciona si abres Jarvis a mano con `./jarvis.sh`.
- `data/logs/control.log` guarda la acción, la app y el resultado, nunca textos ni títulos. El historial de Jarvis tampoco
  guarda lo que lee o escribe en las apps, pero **sí tus mensajes y sus respuestas**, que pueden mencionarlo.
- Si una acción falla o no se confirma, Jarvis se detiene y el código (no el modelo) te dice qué pasó.
- Si pides claramente una acción en estas apps, la respuesta del modelo no se muestra ni se dice por voz hasta que Jarvis
  Control confirme una acción. Si no la intenta, se le recuerda una vez; si sigue sin hacerla, el código te avisa. Solo
  reconoce peticiones claras y, si pides varias cosas, puede faltar alguna: revisa el aviso **"Comprobado:"**. Si
  contradice la respuesta, créele al aviso. Que macOS acepte una acción no garantiza el resultado: revísalo en la app.
- El modelo no ve las lecturas, los números de controles ni los "ya lo hice" de turnos anteriores: los copiaba como si
  fueran actuales. Tú sí ves todas sus respuestas.
- No revisa ni puede pulsar los botones rojo, amarillo y verde de la ventana: macOS puede cambiar su contenido por su cuenta.
- Si cambia otra cosa, `control.log` guarda qué tipo de elementos y datos cambiaron, nunca su contenido.
- Límite: un programa malicioso que ya corra con tu usuario podría modificar Jarvis. La ventana de permiso es tu defensa:
  si aparece sin que la esperes, elige **No**.

**Datos privados e internet:** si en una conversación Jarvis usó tus correos, calendario, archivos, la terminal o apps,
buscar, abrir páginas y escribir, hacer clic o usar teclas en Chrome piden permiso y muestran lo que saldría. Estos
permisos se dan en el panel o Telegram, **no por voz**. La protección dura hasta que empiezas otra conversación. No
cubre lo que Jarvis ya guardó en su memoria ni las fichas de proyectos. Si usas Telegram u OpenAI, lo que se mande por
ahí también pasa por esos servicios.

**Cambiarla o quitarla:** `control/build.sh` la prueba, compila e instala; después hay que activar Accesibilidad otra vez
(primero borra el permiso anterior con `tccutil reset Accessibility mx.jarvis.control`, actívalo otra vez, sal de la app y vuelve a abrirla). Para quitarla, elige Salir en su menú, bórrala de la lista de
Accesibilidad y manda a la Papelera `~/Applications/Jarvis Control.app`.

## Niveles de autorización

| Nivel | Herramientas |
|---|---|
| Libre | leer apps permitidas, buscar en memoria y, si no ha usado datos privados en esa conversación, buscar y leer en internet; guardar conocimiento/datos, leer y escribir en `workspace/` |
| Pide tu "Sí" en Jarvis Control | abrir, pulsar, seleccionar o escribir en apps de la Mac |
| Pide tu "Sí" | usar internet después de leer datos privados, ejecutar comandos, leer o escribir archivos fuera de `workspace/` |
| No existe | contraseñas, pagos, datos bancarios |

Todo lo que hace queda en la tabla `actions` de `data/jarvis.db` (bitácora).

## Dónde vive cada cosa

- `data/jarvis.db` — memoria, conocimiento, conversaciones y bitácora (un solo archivo; respáldalo y listo)
- `workspace/` — su carpeta de trabajo
- `~/.ollama/models` — modelos locales

## Desinstalar sin dejar rastro

Primero quita el arranque automático (`./autostart.sh desactivar`) y Jarvis Control (pasos en su sección).

```bash
pkill -f "ollama serve"
rm -rf ~/jarvis
brew uninstall ollama uv
```

Opcional, para liberar los modelos locales: `rm -rf ~/.ollama/models` (~8 GB) y `rm -rf ~/.cache/huggingface` (Whisper, ~460 MB)

## Próximas etapas

