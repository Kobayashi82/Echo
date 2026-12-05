# Protocolo núcleo ↔ interfaz

WebSocket JSON en `ws://127.0.0.1:8770`. El núcleo (Python) hace todo el audio y la IA; la interfaz solo pinta, reproduce el audio y avisa de lo que ha sonado.

El audio lo reproduce la interfaz, para que la boca y el sonido vayan con el mismo reloj (`AudioContext.currentTime`).

## Núcleo → interfaz

| type | campos | qué es |
|---|---|---|
| `hello` | `state`, `config` | al conectar |
| `config` | `config` | la configuración cambió |
| `status` | `text` | mensaje mientras carga (voz, oído, LLM) |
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

`visemes`: `[{v, start_ms, end_ms, weight}]` con `v` en `aa ih ou ee oh mm sil`.

## Interfaz → núcleo

| type | campos | qué es |
|---|---|---|
| `playback_started` | `id`, `text` | empezó a sonar esa frase (la cancelación de eco y la interrupción lo usan) |
| `playback_ended` | `id` | terminó de sonar |
| `text` | `text` | mensaje escrito |
| `interrupt` | — | cortarla |
| `mute` | `on` | silenciar el micrófono |
| `say` | `text`, `emotion` | decir un texto tal cual (probar la voz) |
| `get_config` / `set_config` | `patch` | leer / cambiar ajustes (mezcla profunda) |
| `clear_history` | — | olvidar la conversación |
| `list_devices` / `list_models` | — | pedir listas |
