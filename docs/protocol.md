# Protocolo núcleo ↔ interfaz

WebSocket JSON en `ws://127.0.0.1:8770`. El núcleo (Python) hace todo el audio y la IA; la interfaz solo pinta, reproduce el audio y avisa de lo que ha sonado.

El audio lo reproduce la interfaz, para que la boca y el sonido vayan con el mismo reloj (`AudioContext.currentTime`).

## Núcleo → interfaz

| type | campos | qué es |
|---|---|---|
| `hello` | `state`, `config` | al conectar |
| `config` | `config` | la configuración cambió |
| `status` | `key` (`loading_voice`, `ready`, `starting_llm`) | mensaje mientras carga; la interfaz lo traduce |
| `note` | `key` (`waking`) o `null` | aviso pasajero: el modelo se está cargando |
| `state` | `value`: `loading` `idle` `listening` `thinking` `speaking` | estado del avatar |
| `attention` | `on`, `seconds` | te escucha sin que digas su nombre (tras llamarla o tras responder, en modo híbrido) |
| `user_start` | — | has empezado a hablar |
| `user_energy` | `value` 0..1 | tu volumen mientras escucha (anima la cara) |
| `user_text` | `text`, `stt_ms`? | lo que has dicho (o escrito) |
| `utterance` | `id`, `turn`, `emotion`, `text`, `sample_rate`, `pcm16` (base64, mono), `visemes` | una frase para reproducir |
| `stop` | — | cortar el audio (te ha dejado hablar) |
| `muted` | `value` | micrófono silenciado o no |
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
| `mute` | `on` | silenciar el micrófono |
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
