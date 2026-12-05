// Echo's interface in Spanish and English. Elements say what they show with data-i18n (text), data-i18n-ph
// (placeholder), data-i18n-title (tooltip) and data-i18n-label (HUD label); code uses t("key", {vars}).

const STR = {
  es: {
    // screen
    "st.loading": "cargando", "st.idle": "en reposo", "st.listening": "escuchando", "st.thinking": "pensando", "st.speaking": "hablando",
    "st.loading_voice": "cargando voz y oído…", "st.starting_llm": "arrancando el LLM…", "st.ready": "lista", "st.waking": "despertando el cerebro…",
    "st.muted": "micro silenciado", "st.attentive": "te escucho", "st.call": "di «{name}»", "st.connecting": "conectando con el núcleo…",
    "input.ph": "Escribe a {name} · Enter envía · Mayús+Enter, otra línea · Esc cierra",
    "ctl.end": "Terminar la conversación",
    "confirm.q": "¿Lo hago?", "confirm.yes": "Sí", "confirm.no": "No", "confirm.always": "Sí, y no vuelvas a preguntar",
    "timer.timer": "Temporizador", "timer.reminder": "Recordatorio", "timer.cancel": "Quitar",
    "ctl.mute": "Micrófono", "ctl.type": "Escribirle", "ctl.window": "Ventana", "ctl.full": "Pantalla completa", "ctl.settings": "Ajustes",
    "ctl.stop": "Detener", "ctl.free": "Liberar la gráfica", "ctl.volume": "Volumen de su voz", "input.send": "Enviar",
    "st.freed": "gráfica liberada",
    "ctl.exitfull": "Salir de pantalla completa", "ctl.voice.here": "Su voz suena aquí", "ctl.voice.take": "Que su voz suene aquí",
    "start.title": "Echo en el navegador", "start.go": "Haz clic para empezar",
    "start.why": "El navegador necesita un clic antes de dejar sonar su voz.",

    // settings: frame
    "set.title": "AJUSTES", "set.saved": "Guardado", "set.offline": "Conectando con el núcleo…",
    "nav.avatar": "Avatar", "nav.display": "Pantalla", "nav.voice": "Voz", "nav.listen": "Escucha", "nav.brain": "Cerebro",
    "nav.memory": "Memoria", "nav.activity": "Actividad", "nav.tools": "Herramientas", "nav.general": "General", "nav.notes": "Notas",
    "notes.lead": "Lo que le pides que apunte: «apunta que…», «toma nota de…». También te las lee, las busca, las cambia y las borra.",
    "notes.search": "Buscar en las notas", "notes.new": "Añadir una nota", "notes.empty": "No hay notas. Dile «apunta que…».",
    "notes.delete": "Borrar", "notes.added": "Apuntado",
    "general.lead": "Cómo se comporta el programa.",
    "general.autostart": "Iniciar con Windows", "general.autostart.hint": "Echo se abre al entrar en tu sesión.",
    "general.hidden": "Iniciar minimizado", "general.hidden.hint": "Arranca solo en la bandeja, sin enseñar la ventana; te sigue escuchando.",
    "general.showspeak": "Aparecer cuando habla", "general.showspeak.hint": "Si está oculta y te responde o salta un aviso, se muestra (sin quitarte el foco).",
    "general.close": "Cerrar la ventana la deja en la bandeja", "general.close.hint": "Apagado, cerrar la ventana cierra Echo.",
    "general.keys": "Atajos de teclado", "general.key.toggle": "Mostrar u ocultar", "general.key.toggle.hint": "Desde cualquier programa.",
    "general.key.talk": "Hablarle", "general.key.talk.hint": "Te escucha sin que digas su nombre (si ya habla, se calla y te escucha).",
    "general.keys.hint": "Pulsa el botón y luego la combinación. Retroceso lo quita; Esc cancela.",
    "general.key.press": "Pulsa la combinación…", "general.key.none": "Sin atajo", "general.key.space": "Espacio",
    "web.title": "Navegador", "web.local": "En este PC", "web.local.hint": "La misma pantalla y los mismos ajustes; lo que cambies en uno se ve al momento en el otro.",
    "web.open": "Abrir", "web.copy": "Copiar", "web.copied": "Copiado",
    "web.lan": "Otros dispositivos de tu red", "web.lan.hint": "El móvil o la tablet, con la dirección de abajo (lleva una clave). La primera vez, Windows puede preguntar si dejas pasar a Python por el firewall: permite las redes privadas.",
    "web.lan.url": "Dirección para tus dispositivos", "web.lan.none": "No encuentro la red de este PC.",
    "web.newkey": "Cambiar la clave", "web.newkey.hint": "Los dispositivos que ya entraron tendrán que usar la dirección nueva.",
    "web.newkey.confirm": "¿Seguro? Pulsa otra vez", "web.newkey.done": "Clave nueva",
    "web.proxy": "Desde internet, por tu VPS", "web.proxy.hint": "Para abrirla con tu dominio a través de un proxy que ya pide contraseña (Caddy con Authelia, por WireGuard). Lo que llega de su dirección entra sin la clave de Echo.",
    "web.proxy.from": "Dirección del proxy", "web.proxy.from.hint": "La del VPS en el túnel (por ejemplo 10.0.0.1). Varias, separadas por comas.",
    "web.voice": "Su voz suena en una sola pantalla: en la de la app si está abierta. Con el botón del altavoz de cualquier otra, pasa a sonar allí.",
    "tools.lead": "Lo que puede hacer por ti. Solo le llegan las que vienen a cuento de lo que dices; en una charla, ninguna.",
    "tools.enabled": "Usar herramientas", "tools.enabled.hint": "Apagadas, solo charla.",
    "tools.location": "Dónde estás", "tools.location.ph": "Tu ciudad, p. ej. Madrid", "tools.location.hint": "Para el tiempo cuando no dices el sitio.",
    "tools.note": "Lo más habitual (la hora, un temporizador, una nota, el tiempo, abrir algo, «deshaz eso») va sin pasar por la IA: al momento.",
    "tools.search": "Buscar una herramienta", "tools.count": "{n} encendidas de {total}",
    "tools.try": "Probar", "tools.run": "Ejecutar", "tools.running": "Ejecutando…",
    "risk.safe": "Sin preguntar", "risk.once": "La primera vez", "risk.always": "Siempre pregunta", "risk.approved": "(ya aprobada)",
    "topic.time": "Hora y avisos", "topic.calc": "Cálculo y conversiones", "topic.weather": "El tiempo", "topic.web": "Internet",
    "topic.pc": "El PC", "topic.notes": "Notas", "topic.memory": "Memoria", "topic.kdesktop": "K-Desktop",
    "nav.links": "Conexiones", "links.lead": "Otros programas que Echo puede usar.",
    "kd.enabled": "Usar K-Desktop", "kd.enabled.hint": "Sus comandos y sus eventos pasan a ser cosas que Echo sabe hacer.",
    "kd.url": "Dirección", "kd.url.hint": "La de su app web (en K-Desktop: Ajustes › App web, con el servidor web activado).",
    "kd.pair": "Emparejar", "kd.code.ph": "Código o enlace de emparejamiento", "kd.pair.go": "Emparejar",
    "kd.pair.hint": "En K-Desktop: Ajustes › App web › Emparejar un dispositivo. Pega aquí el código que sale (o el enlace) antes de que caduque.",
    "kd.see": "Verlos en Herramientas", "kd.refresh": "Leer otra vez", "kd.unpair": "Desemparejar",
    "kd.unpair.confirm": "¿Seguro? Pulsa otra vez",
    "kd.hidden": "También los comandos ocultos", "kd.hidden.hint": "Los que en K-Desktop marcaste como ocultos.",
    "kd.note": "Cada comando, y cada evento cuyo disparador sea «Llamada desde fuera» (los demás se disparan solos), es una herramienta más: aparece en Herramientas con su interruptor, y la primera vez te pregunta antes de hacerlo. Si cambias los comandos en K-Desktop, Echo se entera al momento. La clave de la conexión se guarda cifrada para tu usuario de Windows.",
    "kd.st.off": "Apagado", "kd.st.unpaired": "Sin emparejar", "kd.st.ok": "Conectado", "kd.st.unreachable": "No responde",
    "kd.summary": "Conectado con <b>{machine}</b>: {commands} comandos y {events} eventos.",
    "kd.summary.unreachable": "K-Desktop no responde en {url}. ¿Está abierto y con su servidor web activado? Echo lo vuelve a intentar sola.",
    "kd.err.badCode": "Ese código no vale: puede que haya caducado. Genera otro en K-Desktop.",
    "kd.err.unreachable": "No encuentro K-Desktop en esa dirección.", "kd.err.revoked": "K-Desktop quitó el emparejamiento: vuelve a emparejar.",
    "kd.err.empty": "Pega el código primero.", "kd.paired": "Emparejado",
    "act.undo": "Deshizo", "act.fired": "Sonó el aviso", "act.do_undo": "Deshacer", "act.undone": "Deshecho", "act.nothing_undo": "No hay nada reciente que deshacer",
    "via.timer": "a su hora", "via.settings2": "probando desde Ajustes",

    // avatar
    "avatar.lead": "Quién es. Escríbelo en inglés: así lo entiende mejor el modelo, aunque te conteste en otro idioma.",
    "avatar.name": "Nombre", "avatar.name.hint": "También es la palabra con la que la llamas.",
    "avatar.backstory": "Historia", "avatar.personality": "Personalidad",
    "avatar.note": "Cómo habla (respuestas cortas en una charla, largas si se lo pides, las etiquetas de emoción que mueven la cara y la voz) lo pone Echo por su cuenta.",

    // display
    "display.lead": "Dónde aparece y qué cara pone.",
    "display.face": "Cara", "display.face.screen": "Cara de pantalla", "display.face.screen.d": "Ojos y boca de luz",
    "display.face.orb": "Núcleo", "display.face.orb.d": "Una esfera de energía con cara",
    "display.mode": "Dónde aparece",
    "display.mode.screen": "Pantalla completa", "display.mode.screen.d": "Ocupa todo un monitor",
    "display.mode.window": "Ventana", "display.mode.window.d": "Una ventana normal, que mueves y cambias de tamaño",
    "display.mode.desktop": "Sobre el escritorio", "display.mode.desktop.d": "Flotando encima de todo, sin fondo",
    "display.monitor": "Monitor", "display.monitor.n": "Monitor {n} · {w}×{h}", "display.monitor.primary": " · principal",
    "display.size": "Tamaño en el escritorio", "display.size.hint": "También con la rueda del ratón sobre ella.",
    "display.keys": "F cambia entre pantalla completa y ventana.",

    // voice
    "voice.lead": "Cómo suena y en qué idioma te habla. El estilo cambia solo con la emoción de cada frase.",
    "voice.saved": "Voces guardadas", "voice.saved.hint": "Elige una para usarla al momento.",
    "voice.edit": "Ajustar la voz", "voice.modified": "Cambios sin guardar en «{name}»", "voice.unmodified": "Es «{name}», tal cual",
    "voice.language": "Idioma", "voice.language.hint": "En el que te contesta y habla, le hables en el que le hables.",
    "voice.speaker": "Voz", "voice.female": "mujer", "voice.male": "hombre",
    "voice.pace": "Ritmo", "voice.pace.slow": "Pausado", "voice.pace.normal": "Normal", "voice.pace.fast": "Rápido",
    "voice.effect": "Efecto anime", "voice.effect.hint": "Tono y timbre más agudos, con WORLD.",
    "voice.pitch": "Tono", "voice.formant": "Timbre",
    "voice.test": "Escuchar", "voice.update": "Guardar en «{name}»", "voice.saveas": "Guardar como nueva…",
    "voice.newname": "Nombre de la voz", "voice.create": "Crear", "voice.cancel": "Cancelar", "voice.delete": "Borrar esta voz", "voice.delete.confirm": "Pulsa otra vez para borrarla",
    "voice.created": "Voz creada", "voice.deleted": "Voz borrada", "voice.updated": "Voz guardada",

    // listen
    "listen.lead": "Cuándo te hace caso. No se oye a sí misma ni a lo que suena en el PC.",
    "listen.enabled": "Escuchar el micrófono", "listen.enabled.hint": "Apagado, solo le escribes (T).",
    "listen.device": "Micrófono", "listen.device.default": "El predeterminado de Windows",
    "listen.aec": "Cancelación del eco", "listen.aec.hint": "Para que no se oiga a sí misma ni a lo que suena en el PC (vídeos, juegos, música).",
    "listen.aec.windows": "La de Windows", "listen.aec.echo": "La de Echo",
    "listen.aec.on": "En uso: la de Windows, que quita todo lo que suena por los altavoces.",
    "listen.aec.off": "En uso: la de Echo (este micrófono no ofrece la de Windows o está elegida la de Echo).",
    "listen.mode": "Cómo la llamas",
    "listen.mode.hybrid": "Híbrido", "listen.mode.hybrid.d": "Por su nombre, y después charla unos segundos sin repetirlo",
    "listen.mode.wake": "Por su nombre", "listen.mode.wake.d": "Solo cuando empiezas con su nombre",
    "listen.mode.open": "Charla continua", "listen.mode.open.d": "Todo lo que digas es para ella",
    "listen.mode.hint": "«{name}, …», «Oye {name}, …» o «…, {name}?». Decir su nombre mientras habla la interrumpe; «para» o «calla» la cortan.",
    "listen.followup": "Charla después de responder",
    "listen.bargein": "Cortarla mientras habla", "listen.bargein.smart": "Hablándole", "listen.bargein.name": "Solo con su nombre",
    "listen.bargein.off": "No",
    "listen.bargein.hint": "Hablándole: en cuanto le dices un par de palabras se calla y te escucha («vale» o «ajá» sueltos no la cortan). «Para» o «calla» la cortan siempre.",
    "listen.duck": "Bajar el volumen de lo demás", "listen.duck.hint": "Mientras te escucha y habla. Con un vídeo de fondo, tu frase termina cuando callas tú y te entiende mejor.",
    "listen.ducklevel": "Volumen de lo demás mientras tanto",
    "listen.tune": "Afinar", "listen.vad": "Sensibilidad de la voz", "listen.vad.hint": "Más alto: hace falta hablar más claro para que empiece a escuchar.",
    "listen.silence": "Pausa que cierra tu frase",

    // brain
    "brain.lead": "El modelo con el que piensa, en un servidor compatible con OpenAI (Llama-Swap, llama.cpp…).",
    "brain.url": "Servidor", "brain.model": "Modelo", "brain.start": "Si no responde, arrancarlo con",
    "brain.temperature": "Creatividad", "brain.maxtokens": "Respuesta más larga",
    "brain.maxtokens.hint": "Lo máximo que puede escribir de una vez (un cuento largo son unos 1.500).",
    "brain.history": "Turnos que recuerda de la conversación", "brain.newtopic": "Tema nuevo tras",
    "brain.newtopic.hint": "Horas sin hablar tras las que empieza una conversación nueva. Los recuerdos se quedan.",
    "brain.keep": "Mantener el modelo cargado tras hablar", "brain.keep.hint": "Nunca lo carga por su cuenta: solo cuando le hablas. Después lo mantiene este rato para que una pausa no cueste una recarga de unos segundos. «—»: lo decide el servidor.",
    "brain.forget": "Olvidar la conversación", "brain.forgotten": "Conversación olvidada",

    // memory
    "memory.lead": "Lo que sabe de ti. Al responder le vienen a la cabeza los recuerdos que tienen que ver con lo que dices.",
    "memory.enabled": "Usar la memoria", "memory.enabled.hint": "Apagada, no recuerda nada entre conversaciones.",
    "memory.learn": "Aprender sola de las conversaciones",
    "memory.learn.hint": "Después de cada charla apunta lo que cuentas de ti que vale la pena recordar. Nunca lo que dice ella.",
    "memory.recall": "Recuerdos que tiene presentes al responder",
    "memory.voice": "También por voz: «recuerda que…», «olvida lo de…», «¿qué sabes de mí?».",
    "memory.search": "Buscar en sus recuerdos", "memory.count": "{n} de {total}",
    "memory.new": "Añadir un recuerdo, en inglés: «The user's sister is called Ana»", "memory.add": "Añadir", "memory.added": "Recordado",
    "memory.empty": "Todavía no recuerda nada de ti. Cuéntale cosas, o dile «recuerda que…».",
    "memory.kind.fact": "Dato", "memory.kind.like": "Gusto", "memory.kind.event": "Suceso",
    "memory.src.said": "Lo dijiste", "memory.src.learned": "Aprendido", "memory.src.manual": "Añadido",
    "memory.edit": "Editar", "memory.forget": "Olvidar", "memory.importance": "Importancia",
    "memory.clear": "Olvidarlo todo", "memory.clear.confirm": "Pulsa otra vez para olvidarlo todo", "memory.cleared": "Memoria borrada",

    // activity
    "activity.lead": "Lo que ha hecho por su cuenta o porque se lo pediste.", "activity.empty": "Aún no ha hecho nada.",
    "act.remembered": "Recordó", "act.learned": "Aprendió", "act.forgot": "Olvidó", "act.edited": "Cambió el recuerdo",
    "act.forgot everything": "Olvidó todo lo que sabía de ti",
    "via.rule": "porque se lo dijiste", "via.ai": "de la conversación", "via.settings": "desde Ajustes",
  },
  en: {
    "st.loading": "loading", "st.idle": "idle", "st.listening": "listening", "st.thinking": "thinking", "st.speaking": "speaking",
    "st.loading_voice": "loading voice and hearing…", "st.starting_llm": "starting the LLM…", "st.ready": "ready", "st.waking": "waking up her brain…",
    "st.muted": "mic muted", "st.attentive": "listening to you", "st.call": "say “{name}”", "st.connecting": "connecting to the core…",
    "input.ph": "Write to {name} · Enter sends · Shift+Enter, new line · Esc closes",
    "ctl.end": "End the conversation",
    "confirm.q": "Shall I?", "confirm.yes": "Yes", "confirm.no": "No", "confirm.always": "Yes, don't ask again",
    "timer.timer": "Timer", "timer.reminder": "Reminder", "timer.cancel": "Remove",
    "ctl.mute": "Microphone", "ctl.type": "Write", "ctl.window": "Window", "ctl.full": "Full screen", "ctl.settings": "Settings",
    "ctl.stop": "Stop", "ctl.free": "Free the GPU", "ctl.volume": "Her voice's volume", "input.send": "Send",
    "st.freed": "GPU freed",
    "ctl.exitfull": "Exit full screen", "ctl.voice.here": "Her voice plays here", "ctl.voice.take": "Play her voice here",
    "start.title": "Echo in the browser", "start.go": "Click to start",
    "start.why": "The browser needs a click before it lets her voice play.",

    "set.title": "SETTINGS", "set.saved": "Saved", "set.offline": "Connecting to the core…",
    "nav.avatar": "Avatar", "nav.display": "Display", "nav.voice": "Voice", "nav.listen": "Listening", "nav.brain": "Brain",
    "nav.memory": "Memory", "nav.activity": "Activity", "nav.tools": "Tools", "nav.general": "General", "nav.notes": "Notes",
    "notes.lead": "What you ask her to note down: “note that…”, “take a note of…”. She also reads, finds, changes and deletes them.",
    "notes.search": "Search the notes", "notes.new": "Add a note", "notes.empty": "No notes. Tell her “note that…”.",
    "notes.delete": "Delete", "notes.added": "Noted",
    "general.lead": "How the program behaves.",
    "general.autostart": "Start with Windows", "general.autostart.hint": "Echo opens when you sign in.",
    "general.hidden": "Start minimized", "general.hidden.hint": "Starts in the tray only, without showing the window; she still listens.",
    "general.showspeak": "Show up when she talks", "general.showspeak.hint": "If hidden and she answers or a reminder goes off, she shows up (without taking the focus).",
    "general.close": "Closing the window keeps her in the tray", "general.close.hint": "Off, closing the window quits Echo.",
    "general.keys": "Keyboard shortcuts", "general.key.toggle": "Show or hide", "general.key.toggle.hint": "From any program.",
    "general.key.talk": "Talk to her", "general.key.talk.hint": "She listens without you saying her name (if she is talking, she stops and listens).",
    "general.keys.hint": "Click the button, then press the keys. Backspace clears it; Esc cancels.",
    "general.key.press": "Press the keys…", "general.key.none": "No shortcut", "general.key.space": "Space",
    "web.title": "Browser", "web.local": "On this PC", "web.local.hint": "The same screen and the same settings; a change in one shows at once in the other.",
    "web.open": "Open", "web.copy": "Copy", "web.copied": "Copied",
    "web.lan": "Other devices in your network", "web.lan.hint": "Your phone or tablet, with the address below (it carries a key). The first time, Windows may ask whether Python may pass the firewall: allow private networks.",
    "web.lan.url": "Address for your devices", "web.lan.none": "This PC's network wasn't found.",
    "web.newkey": "Change the key", "web.newkey.hint": "Devices that already came in will need the new address.",
    "web.newkey.confirm": "Sure? Click again", "web.newkey.done": "New key",
    "web.proxy": "From the internet, through your VPS", "web.proxy.hint": "To open it with your domain through a proxy that already asks for a password (Caddy with Authelia, over WireGuard). What comes from its address gets in without Echo's key.",
    "web.proxy.from": "Proxy address", "web.proxy.from.hint": "The VPS's in the tunnel (for example 10.0.0.1). Several, separated by commas.",
    "web.voice": "Her voice plays on one screen only: the app's, if it is open. The speaker button on any other one moves it there.",
    "tools.lead": "What she can do for you. Only those that fit what you say reach her; in a chat, none.",
    "tools.enabled": "Use tools", "tools.enabled.hint": "Off, just chat.",
    "tools.location": "Where you are", "tools.location.ph": "Your city, e.g. London", "tools.location.hint": "For the weather when you don't say where.",
    "tools.note": "The most common (the time, a timer, a note, the weather, opening something, “undo that”) skips the AI: instant.",
    "tools.search": "Find a tool", "tools.count": "{n} on of {total}",
    "tools.try": "Try", "tools.run": "Run", "tools.running": "Running…",
    "risk.safe": "Never asks", "risk.once": "Asks the first time", "risk.always": "Always asks", "risk.approved": "(already approved)",
    "topic.time": "Time and reminders", "topic.calc": "Maths and conversions", "topic.weather": "Weather", "topic.web": "Internet",
    "topic.pc": "The PC", "topic.notes": "Notes", "topic.memory": "Memory", "topic.kdesktop": "K-Desktop",
    "nav.links": "Connections", "links.lead": "Other programs Echo can use.",
    "kd.enabled": "Use K-Desktop", "kd.enabled.hint": "Its commands and events become things Echo can do.",
    "kd.url": "Address", "kd.url.hint": "The address of its web app (in K-Desktop: Settings › Web app, with the web server on).",
    "kd.pair": "Pair", "kd.code.ph": "Pairing code or link", "kd.pair.go": "Pair",
    "kd.pair.hint": "In K-Desktop: Settings › Web app › Pair a device. Paste the code it shows (or the link) before it expires.",
    "kd.see": "See them in Tools", "kd.refresh": "Read again", "kd.unpair": "Unpair",
    "kd.unpair.confirm": "Sure? Click again",
    "kd.hidden": "Hidden commands too", "kd.hidden.hint": "Those you marked as hidden in K-Desktop.",
    "kd.note": "Each command, and each event whose trigger is «Call from outside» (the others fire by themselves), is one more tool: it shows in Tools with its switch, and the first time she asks before doing it. If you change the commands in K-Desktop, Echo knows at once. The connection's key is kept encrypted for your Windows user.",
    "kd.st.off": "Off", "kd.st.unpaired": "Not paired", "kd.st.ok": "Connected", "kd.st.unreachable": "Not answering",
    "kd.summary": "Connected to <b>{machine}</b>: {commands} commands and {events} events.",
    "kd.summary.unreachable": "K-Desktop is not answering at {url}. Is it open, with its web server on? Echo keeps trying by herself.",
    "kd.err.badCode": "That code doesn't work: it may have expired. Make another one in K-Desktop.",
    "kd.err.unreachable": "K-Desktop isn't at that address.", "kd.err.revoked": "K-Desktop removed the pairing: pair again.",
    "kd.err.empty": "Paste the code first.", "kd.paired": "Paired",
    "act.undo": "Undid", "act.fired": "Went off", "act.do_undo": "Undo", "act.undone": "Undone", "act.nothing_undo": "Nothing recent to undo",
    "via.timer": "on time", "via.settings2": "trying it from Settings",

    "avatar.lead": "Who she is. Write it in English: the model understands it best, even when she answers in another language.",
    "avatar.name": "Name", "avatar.name.hint": "It is also the word you call her with.",
    "avatar.backstory": "Backstory", "avatar.personality": "Personality",
    "avatar.note": "How she talks (short answers in a chat, long ones when you ask, the emotion tags that move her face and voice) is set by Echo itself.",

    "display.lead": "Where she shows up and which face she wears.",
    "display.face": "Face", "display.face.screen": "Screen face", "display.face.screen.d": "Eyes and mouth made of light",
    "display.face.orb": "Core", "display.face.orb.d": "An energy sphere with a face",
    "display.mode": "Where she shows up",
    "display.mode.screen": "Full screen", "display.mode.screen.d": "Takes a whole monitor",
    "display.mode.window": "Window", "display.mode.window.d": "A normal window you can move and resize",
    "display.mode.desktop": "On the desktop", "display.mode.desktop.d": "Floating over everything, no background",
    "display.monitor": "Monitor", "display.monitor.n": "Monitor {n} · {w}×{h}", "display.monitor.primary": " · primary",
    "display.size": "Size on the desktop", "display.size.hint": "Also with the mouse wheel over her.",
    "display.keys": "F switches between full screen and window.",

    "voice.lead": "How she sounds and which language she speaks. The style follows the emotion of each sentence.",
    "voice.saved": "Saved voices", "voice.saved.hint": "Pick one to use it right away.",
    "voice.edit": "Tune the voice", "voice.modified": "Unsaved changes to “{name}”", "voice.unmodified": "It is “{name}”, as saved",
    "voice.language": "Language", "voice.language.hint": "The one she answers and speaks in, whatever language you use.",
    "voice.speaker": "Voice", "voice.female": "female", "voice.male": "male",
    "voice.pace": "Pace", "voice.pace.slow": "Slow", "voice.pace.normal": "Normal", "voice.pace.fast": "Fast",
    "voice.effect": "Anime effect", "voice.effect.hint": "Higher pitch and timbre, with WORLD.",
    "voice.pitch": "Pitch", "voice.formant": "Timbre",
    "voice.test": "Listen", "voice.update": "Save to “{name}”", "voice.saveas": "Save as new…",
    "voice.newname": "Voice name", "voice.create": "Create", "voice.cancel": "Cancel", "voice.delete": "Delete this voice", "voice.delete.confirm": "Click again to delete it",
    "voice.created": "Voice created", "voice.deleted": "Voice deleted", "voice.updated": "Voice saved",

    "listen.lead": "When she pays attention. She never hears herself or what the PC plays.",
    "listen.enabled": "Listen to the microphone", "listen.enabled.hint": "Off, you only write to her (T).",
    "listen.device": "Microphone", "listen.device.default": "Windows default",
    "listen.aec": "Echo cancellation", "listen.aec.hint": "So she never hears herself or what the PC plays (videos, games, music).",
    "listen.aec.windows": "Windows'", "listen.aec.echo": "Echo's own",
    "listen.aec.on": "In use: Windows', which removes everything played on the speakers.",
    "listen.aec.off": "In use: Echo's own (this microphone doesn't offer Windows' or Echo's own is selected).",
    "listen.mode": "How you call her",
    "listen.mode.hybrid": "Hybrid", "listen.mode.hybrid.d": "By her name, then a few seconds of chat without repeating it",
    "listen.mode.wake": "By her name", "listen.mode.wake.d": "Only when you start with her name",
    "listen.mode.open": "Open chat", "listen.mode.open.d": "Everything you say is for her",
    "listen.mode.hint": "“{name}, …”, “Hey {name}, …” or “…, {name}?”. Saying her name while she talks interrupts her; “stop” or “quiet” cut her off.",
    "listen.followup": "Chat after answering",
    "listen.bargein": "Cut her off while she talks", "listen.bargein.smart": "By talking", "listen.bargein.name": "Only with her name",
    "listen.bargein.off": "No",
    "listen.bargein.hint": "By talking: as soon as you say a couple of words she stops and listens (a lone “okay” or “mhm” doesn't). “Stop” or “quiet” always cut her off.",
    "listen.duck": "Turn everything else down", "listen.duck.hint": "While she listens and talks. With a video playing, your sentence ends when you stop and she understands you better.",
    "listen.ducklevel": "Volume of everything else meanwhile",
    "listen.tune": "Fine tuning", "listen.vad": "Voice sensitivity", "listen.vad.hint": "Higher: you need to speak more clearly for her to start listening.",
    "listen.silence": "Pause that ends your sentence",

    "brain.lead": "The model she thinks with, on an OpenAI-compatible server (Llama-Swap, llama.cpp…).",
    "brain.url": "Server", "brain.model": "Model", "brain.start": "If it does not answer, start it with",
    "brain.temperature": "Creativity", "brain.maxtokens": "Longest answer",
    "brain.maxtokens.hint": "The most she can write in one go (a long story is about 1,500).",
    "brain.history": "Turns of the conversation she keeps", "brain.newtopic": "New topic after",
    "brain.newtopic.hint": "Hours without talking after which a new conversation starts. Memories stay.",
    "brain.keep": "Keep the model loaded after talking", "brain.keep.hint": "It never loads it on its own: only when you talk to her. Then it keeps it this long so a pause doesn't cost a reload of a few seconds. “—”: the server decides.",
    "brain.forget": "Forget the conversation", "brain.forgotten": "Conversation forgotten",

    "memory.lead": "What she knows about you. When she answers, the memories related to what you say come to mind.",
    "memory.enabled": "Use memory", "memory.enabled.hint": "Off, she remembers nothing between conversations.",
    "memory.learn": "Learn from conversations on her own",
    "memory.learn.hint": "After each chat she notes what you told her about yourself that is worth remembering. Never what she says.",
    "memory.recall": "Memories she keeps in mind when answering",
    "memory.voice": "Also by voice: “remember that…”, “forget about…”, “what do you know about me?”.",
    "memory.search": "Search her memories", "memory.count": "{n} of {total}",
    "memory.new": "Add a memory, in English: “The user's sister is called Ana”", "memory.add": "Add", "memory.added": "Remembered",
    "memory.empty": "She doesn't remember anything about you yet. Tell her things, or say “remember that…”.",
    "memory.kind.fact": "Fact", "memory.kind.like": "Likes", "memory.kind.event": "Event",
    "memory.src.said": "You said it", "memory.src.learned": "Learned", "memory.src.manual": "Added",
    "memory.edit": "Edit", "memory.forget": "Forget", "memory.importance": "Importance",
    "memory.clear": "Forget everything", "memory.clear.confirm": "Click again to forget everything", "memory.cleared": "Memory erased",

    "activity.lead": "What she has done on her own or because you asked.", "activity.empty": "Nothing yet.",
    "act.remembered": "Remembered", "act.learned": "Learned", "act.forgot": "Forgot", "act.edited": "Edited the memory",
    "act.forgot everything": "Forgot everything she knew about you",
    "via.rule": "because you told her", "via.ai": "from the conversation", "via.settings": "from Settings",
  },
};

let lang = localStorage.uiLang || "es";

export function getLang() { return lang; }
export function locale() { return lang === "es" ? "es-ES" : "en-GB"; }

export function setLang(l) {
  if (!STR[l]) return false;
  const changed = l !== lang;
  lang = l; localStorage.uiLang = l;
  document.documentElement.lang = l;
  return changed;
}

export function t(key, vars = {}) {
  let s = STR[lang][key] ?? STR.es[key] ?? key;
  for (const [k, v] of Object.entries(vars)) s = s.replaceAll(`{${k}}`, v);
  return s;
}

/** The name of a language («es» -> «español» / «Spanish») in the interface's language. */
export function languageName(code) {
  try {
    const n = new Intl.DisplayNames([lang], { type: "language" }).of(code);
    return n.charAt(0).toUpperCase() + n.slice(1);
  } catch { return code; }
}

export function applyI18n(root = document, vars = {}) {
  for (const el of root.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n, vars);
  for (const el of root.querySelectorAll("[data-i18n-ph]")) el.placeholder = t(el.dataset.i18nPh, vars);
  for (const el of root.querySelectorAll("[data-i18n-title]")) el.title = t(el.dataset.i18nTitle, vars);
  for (const el of root.querySelectorAll("[data-i18n-label]")) el.dataset.label = t(el.dataset.i18nLabel, vars);
}
