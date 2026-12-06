# Diseño de las herramientas (fase 2)

Partimos del asistente de K-Desktop. Su idea central: **no fiarse del modelo**. Un modelo local elige bien entre pocas herramientas y mal entre muchas, y cada herramienta cuesta instrucciones (contexto y tiempo). Por eso el programa decide todo lo que puede sin la IA, le pasa a la IA solo lo imprescindible y comprueba lo que dice que ha hecho.

## El camino de cada orden

```
lo que dices
  │
  ├─ 1. Frases fijas (sin IA, al momento)
  │     hora, temporizadores y recordatorios, «cancela», «para», «repite», «deshaz eso»,
  │     «recuerda que…», «abre youtube», «pon música», el tiempo de hoy o de mañana, qué suena…
  │     La orden entera tiene que encajar con una forma de decirlo. Si encaja, se hace y ella lo dice con sus palabras.
  │
  ├─ 2. Frase exacta de una herramienta (sin IA)
  │     Si dices exactamente uno de sus ejemplos y no necesita datos («buenas noches» → rutina), se hace sin más.
  │
  └─ 3. La IA, con muy poco a mano
        · Solo 3–5 herramientas por orden: las más cercanas por significado a lo que dices (EmbeddingGemma
          comparando con las frases de ejemplo de cada una), más las usadas en el intercambio anterior
          («¿y cuánto le queda?»).
        · Si no le basta ninguna, tiene «find_tools» para buscar otra por significado.
        · Como mucho 3 rondas y 3 llamadas; después tiene que contestar sin herramientas.
        · Sin herramientas que vengan a cuento (una charla), no se le pasa ninguna: cero contexto extra.
```

## El control

- **Antes de hacer.** El programa ejecuta las herramientas, no el modelo. Cada una tiene un riesgo: *sin preguntar*, *la primera vez* o *siempre*. Lo arriesgado (cerrar programas, borrar, apagar) pregunta por voz y en pantalla. Se contesta «sí», «no» o «sí, y no vuelvas a preguntar».
- **Lo que dice que ha hecho.** Se comprueba contra lo que de verdad hizo en ese turno. Si dice «te he puesto un temporizador» y ninguna herramienta de temporizadores ha funcionado, esa frase se quita y se dice la verdad (como `ActionClaims` en K-Desktop). Si pediste algo y no se hizo, también se dice. Tampoco vale «ahora te lo abro», «ya está sonando» o «he mirado» sin haberlo hecho.
- **Su respuesta.**
  - Se quita lo que no se puede decir en voz alta.
  - Se quitan las preguntas vacías del final («¿algo más?»), que harían que escuchara una respuesta que nadie da.
  - Se quitan las llamadas que Bonsai escribe como texto en vez de como llamada; esas se ejecutan igual.
- **Valores que no valen.** Si el modelo da un valor que no vale (un número fuera de rango, una opción que no existe), se le explica y puede corregirlo.
- **Activity.** Todo queda en la actividad: qué, cómo (frase fija, frase exacta o IA), si funcionó y, si se puede, **deshacer**.

## Las herramientas

Cada herramienta tiene:
- nombre;
- descripción para el modelo, corta y en inglés;
- **frases de ejemplo** en español e inglés, que sirven para elegirla;
- parámetros con esquema;
- riesgo;
- si solo consulta o cambia algo;
- cómo se deshace.

La descripción solo se manda cuando la herramienta va a cuento.

Primera tanda (fase 2):

| Tema | Herramientas |
|---|---|
| Hora y avisos | hora y fecha · temporizador · recordatorio a una hora · ver lo pendiente · quitar un aviso · cuentas con fechas |
| Cálculo | calculadora · convertir unidades · convertir monedas (BCE) |
| Tiempo | el tiempo (Open-Meteo), de hoy o los próximos días, de tu ciudad o de otra |
| Internet | buscar en internet · leer una página · abrir una web (la dirección dicha, un sitio conocido o una búsqueda cuyo dominio lleve el nombre; nunca adivina probando .com) |
| PC | abrir y cerrar un programa · volumen general · qué suena y controlarlo · reproducir (si el reproductor no está abierto, abre el habitual, le da al play y comprueba que suena) · estado del PC (CPU, GPU, memoria, disco) · bloquear · la papelera (si está vacía) |
| Notas | apuntar · buscar · cambiar · borrar |
| Archivos | buscar (índice de Windows y un repaso de tus carpetas) · abrir o enseñar en su carpeta · leer (también PDF escaneados e imágenes) |
| Pantalla y textos | leer la pantalla (OCR de Windows) · captura · portapapeles · lo seleccionado (leer, traducir, corregir, resumir, tono, lista, más corto o largo) |
| Lo que sabe | buscar en tus documentos (por palabras y significado, con documento y página) |
| Memoria | recordar · olvidar (ya existen como frases fijas; también como herramienta) |

Los temporizadores y recordatorios sobreviven a un reinicio (`data/timers.json`). Cuando saltan, ella lo dice con su voz y la cara reacciona, aunque estés con otra cosa.

## En Ajustes

- **Herramientas**: todas por temas, con buscador. Cada una con su interruptor, «cuándo pregunta» y *Probar* (un pequeño formulario).
- **Actividad**: lo que ha hecho, con *Deshacer*.

## Lo que viene después (fase 3)

Herramientas propias en JSON (http, script, rutina, comando de K-Desktop; `tools/custom.py`, `data/tools/`), secretos cifrados (`vault.py`) y servidores MCP (`tools/mcp.py`). Entran por el mismo embudo: también se eligen por sus frases de ejemplo, así que tener cien no cuesta más contexto que tener cinco. Los comandos de K-Desktop, cuyo ejemplo es solo su nombre, se ofrecen solo si se nombran o el parecido es muy alto.

## De dónde sale cada una

El asistente de K-Desktop se quitó de K-Desktop en el commit fedf695d (5.1.1); su código está en el commit anterior:
`git show fedf695d^:src/KDesktop.Assistant.Tools/Builtin/<Archivo>.cs`. Echo copia de ahí el diseño y los textos de
las herramientas (Files, Sight, Clipboard, Writing, Computer) y de «Lo que sabe» (Knowledge/).

## Comandos de K-Desktop

- No preguntan antes por defecto (son del usuario); Ajustes › Conexiones › «Preguntar antes de cada comando» lo cambia.
- Se ofrecen al modelo solo si se nombran (o el parecido es muy alto). Y se ejecutan sin consultar al modelo («sin duda») solo si la orden empieza por su verbo y dice su nombre entero («vacía la papelera», «abre la papelera»): «mira si la papelera está vacía» no abre ni vacía nada.
