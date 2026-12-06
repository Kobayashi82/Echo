# Protocolo núcleo ↔ interfaz

WebSocket JSON en `ws://127.0.0.1:8770`. El núcleo (Python) hace todo el audio y la IA; la interfaz solo pinta, reproduce el audio y avisa de lo que ha sonado.

El mismo puerto sirve `ui/` por HTTP (`core/echo/web.py`): `http://localhost:8770/` es la pantalla y `/settings.html` los ajustes.

- Desde este PC entra cualquiera que use `localhost` o una IP como dirección (otro dominio no: así una web no puede apuntar el suyo a 127.0.0.1). El WebSocket solo se acepta desde las páginas de Echo (`echo://app` o la misma dirección) o sin página (scripts, la app).
- Por un proxy de confianza (`web.proxy`, p. ej. el Caddy del VPS con Authelia, por WireGuard): lo que llega de `web.proxy_from` (10.0.0.1) entra. La página usa `wss://` si se abre por https.
- Desde otro dispositivo de la red local (dirección privada, abierta por IP), solo con `web.lan` activado; sin clave. Apagado, la página es `lan-off.html`. Activarlo hace escuchar en `0.0.0.0`; el servidor se reinicia y las páginas se reconectan.

## Pantallas y voz

Las páginas que muestran su cara se anuncian con `screen`. Todas reciben las frases y mueven la boca, pero solo una suena: aquella desde la que le hablaste o escribiste por última vez (`text`, `talk_start`, `talk_audio`), o `take_voice`; si le hablas al micro del PC, la de la app; si no hay ninguna así, la primera del navegador. Las demás la reproducen en silencio y el núcleo ignora sus `playback_started` / `playback_ended`. Los clientes que no se anuncian (como `chat_test.py`) sí cuentan.

El audio lo reproduce la interfaz, para que la boca y el sonido vayan con el mismo reloj (`AudioContext.currentTime`).

## Núcleo → interfaz

| type | campos | qué es |
|---|---|---|
| `hello` | `state`, `config`, `displays` | al conectar (`displays`: los monitores de la app, si ya se conectó) |
| `displays` | `displays` [{width, height, primary}] | los monitores de la app (para los ajustes abiertos en un navegador) |
| `voice_here` | `value`, `screens` | a cada pantalla: si su voz suena en ella, y cuántas hay abiertas |
| `web_info` | `local`, `port`, `lan` (o `null`) | las direcciones para el navegador |
| `kdesktop` | `paired`, `reachable`, `machine`, `commands`, `events`, `error`, `url` | la conexión con K-Desktop (también cuando cambia) |
| `tools` | `items` | también sin pedirlo, cuando cambian las herramientas de K-Desktop |
| `config` | `config` | la configuración cambió |
| `status` | `key` (`loading_voice`, `ready`, `starting_llm`) | mensaje mientras carga; la interfaz lo traduce |
| `note` | `key` (`waking`) o `null` | aviso pasajero: el modelo se está cargando |
| `sheet` | `text` (markdown), `asked` | una respuesta larga, con código o una lista, entera para leer |
| `sheet_close` | — | la hoja se cerró |
| `custom_tools` / `mcp` / `secrets` | … | estado de herramientas propias, servidores MCP y nombres de secretos |
| `doing` | `what` (el tema de la herramienta: `web`, `weather`, `time`, `calc`, `pc`, `notes`, `memory`, `kdesktop`…) o `null`, `tool` | qué está haciendo: la pantalla saca un bocadillo con su icono y mueve la mirada |
| `state` | `value`: `loading` `idle` `listening` `thinking` `speaking` | estado del avatar |
| `attention` | `on`, `seconds` | te escucha sin que digas su nombre (tras llamarla o tras responder, en modo híbrido) |
| `user_start` | — | has empezado a hablar |
| `user_energy` | `value` 0..1 | tu volumen mientras escucha (anima la cara) |
| `user_text` | `text`, `stt_ms`? | lo que has dicho (o escrito) |
| `utterance` | `id`, `turn`, `emotion`, `text`, `sample_rate`, `pcm16` (base64, mono), `visemes`, `pause_ms` | una frase para reproducir; `pause_ms`: la pausa antes de la siguiente, según su puntuación |
| `stop` | — | cortar el audio (te ha dejado hablar) |
| `muted` | `value` | micrófono silenciado o no (también está en `config.mic.muted`) |
| `latency` | tiempos | medidas del turno (depuración) |
| `devices` | `devices` [{index, name}] | micrófonos |
| `models` | `models` [id] | modelos del servidor LLM |
| `error` | `text` | error visible |
| `confirm` | `text` (o `null`), `tool` | pregunta «¿lo hago?» antes de algo arriesgado / se quita |
| `timers` | `items` [{id, kind, label, due}] | temporizadores y recordatorios pendientes |
| `timer_fired` | `timer` | ha saltado uno (ella lo dice a continuación) |
| `memories` | `items` [{id, text, kind, importance, source, created…}] | los recuerdos |
| `memories_changed` | — | algo cambió en la memoria o la actividad: volver a pedirlas |
| `activity` | `items` [{t, kind, what, text?, via?}] | el registro, lo último primero |

`visemes`: `[{v, start_ms, end_ms, weight}]` con `v` en `aa ih ou ee oh mm sil`.

## Interfaz → núcleo

| type | campos | qué es |
|---|---|---|
| `playback_started` | `id`, `text` | empezó a sonar esa frase (la cancelación de eco y la interrupción lo usan) |
| `playback_ended` | `id` | terminó de sonar |
| `text` | `text` | mensaje escrito |
| `interrupt` | — | cortarla |
| `free_models` | — | liberar la gráfica: la corta si estaba hablando y descarga su modelo y Libra (responde `note` `freed`) |
| `mute` | `on`, `save`? | silenciar el micrófono; se guarda salvo con `save: false` (las pruebas) |
| `screen` | `app` (`electron` \| `browser`), `displays`? | esta página muestra su cara |
| `take_voice` | — | que su voz suene en esta pantalla |
| `talk_start` | — | botón de hablar pulsado en esta pantalla (un móvil): ella se calla si hablaba, escucha y responderá aquí (pasa a ser la pantalla con voz); su modelo y su voz empiezan a cargarse |
| `talk_energy` | `value` 0..1 | nivel de tu voz mientras hablas al botón (se reenvía a todas como `user_energy`) |
| `talk_audio` | `pcm16` (base64, int16 LE mono), `sample_rate`, `continuous` | lo que dijiste, entero: Parakeet lo transcribe y es un turno, sin decir su nombre. Con `continuous` (escucha continua en esa pantalla) se decide como con el micro del PC: su nombre o justo después de que conteste |
| `knowledge_state` / `knowledge_files` (`text`, `filter`) / `knowledge_search` (`query`) / `knowledge_check` (`path`) / `knowledge_exclude` (`path`, `on`) / `knowledge_open` (`path`) / `knowledge_rescan` / `knowledge_rebuild` / `knowledge_forget` | | Ajustes › Lo que sabe; responden `knowledge_state`, `knowledge_files`, `knowledge_found`, `knowledge_check` |
| `talk_cancel` | — | soltaste sin decir nada: vuelve al reposo |
| `sheet_note` | — | guarda la hoja de lectura como nota (responde `sheet_saved`) |
| `sheet_close` | — | cierra la hoja en todas las pantallas |
| `custom_list` / `custom_new` / `custom_open` | `file` (open) | herramientas propias: la lista (responde `custom_tools`), una nueva de ejemplo, abrir la carpeta o un archivo en el PC |
| `mcp_list` / `mcp_refresh` / `mcp_import` | — | servidores MCP: su estado (responde `mcp`), volver a leer sus herramientas, importar los de Claude Desktop |
| `secrets_list` / `secret_set` / `secret_remove` | `name`, `value` | secretos: solo los nombres (responde `secrets`) |
| `web_info` | — | pedir las direcciones (responde `web_info`) |
| `kdesktop_state` / `kdesktop_refresh` | — | estado de la conexión con K-Desktop / leer otra vez sus comandos (responde `kdesktop`) |
| `kdesktop_pair` / `kdesktop_unpair` | `code` (código o enlace) / — | emparejar (responde `kdesktop_paired` con `error`: `null`, `badCode`, `unreachable`, `empty`) / desemparejar |
| `time` / `clock` | `t0` / `offset_ms`, `rtt_ms` | ajustar el reloj de la pantalla al del núcleo (responde `time` con `t0` y `now`) / informar del desfase medido (va al log) |
| `say` | `text`, `emotion` | decir un texto tal cual |
| `voice_test` | — | una frase de prueba en el idioma de la voz activa |
| `shutdown` | — | la app se cierra: el núcleo restaura el volumen de los demás programas y sale |
| `listen_now` | — | el atajo para hablarle: escucha sin que digas su nombre |
| `confirm_answer` | `answer`: `yes` `no` `always` | respuesta a «¿lo hago?» |
| `tools_list` / `tool_test` | — / `name`, `args` | Ajustes › Herramientas (responde `tools` / `tool_result`) |
| `undo_last` | — | deshacer lo último que se pueda (responde `undone`) |
| `timers_list` / `timer_cancel` | — / `id` | temporizadores y recordatorios (responde `timers`) |
| `get_config` / `set_config` | `patch` | leer / cambiar ajustes (mezcla profunda) |
| `clear_history` | — | olvidar la conversación |
| `list_devices` / `list_models` | — | pedir listas |
| `memory_list` | — | pedir los recuerdos (responde `memories`) |
| `memory_add` | `text`, `kind`?, `importance`? | añadir un recuerdo |
| `memory_update` | `id`, `text`?, `kind`?, `importance`? | cambiarlo |
| `memory_delete` / `memory_clear` | `id` / — | olvidar uno / todos |
| `activity_list` | — | pedir el registro (responde `activity`) |
