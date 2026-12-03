# Reto de laboratorio 01: Implementación del contexto conversacional

## 1. Análisis del backend original

| Elemento | Qué hacía |
|---|---|
| `POST /api/chat` | Llamaba a `responses.create` con el agente de Foundry (`agent_reference`) y encadenaba con `previous_response_id`. |
| Si el encadenamiento fallaba | `except Exception → ask(None)`: reintentaba **sin historial y sin avisar**. El usuario veía respuestas que "olvidaban" todo y no había forma de saber por qué. |
| Estado del lado del cliente | Se guardaba el `response_id` de la última respuesta por agente. Un id de respuesta apunta a un único punto de la cadena; no es una conversación gestionable (no se puede listar, borrar ni reutilizar). |
| Botón de reinicio | Se llamaba «↺ Nueva» y solo limpiaba la pantalla y el id local; el contexto seguía existiendo en Foundry. |

**Hallazgo:** cada llamada a un agente de Foundry es independiente salvo que se indique a qué conversación pertenece. El código original sí intentaba encadenar con `previous_response_id`, pero era frágil: cualquier error provocaba un reinicio silencioso del contexto (el síntoma «el agente no recuerda») y no había una conversación real que gestionar.

## 2. Mecanismos de Foundry evaluados

| Mecanismo | Ventajas | Inconvenientes |
|---|---|---|
| Reenviar todo el historial en cada `input` | Simple | Crece sin límite, cuesta más tokens, lo controla el navegador |
| `previous_response_id` | Fácil | Cadena de respuestas, no una entidad; difícil de reiniciar/eliminar |
| **Conversations API** (`conversations.create` + `conversation=<id>`) | Foundry guarda los mensajes y las llamadas a herramientas; un id por conversación; se puede eliminar | Hay que guardar el id por agente |

**Elegido: Conversations API.** No se modificaron las instrucciones del agente ni su base de conocimiento: el contexto lo aporta únicamente Foundry.

## 3. Cambios realizados

- `app.py`
  - `POST /api/chat` recibe `conversation_id`; si no viene, crea una conversación (`metadata.agent`) y la devuelve.
  - Cada llamada a `responses.create` usa `conversation=<id>` + `agent_reference`.
  - Si Foundry rechaza el id (400/404), se crea una conversación nueva **y se avisa** con `context_reset: true`.
  - El `conversation_id` se valida con una expresión regular antes de usarlo.
  - Nuevo `DELETE /api/chat/<conversation_id>` para el botón de reinicio.
- `public/static/app.js`
  - Un `conversation_id` **independiente por agente** (`conversation.agente1`, `conversation.agente2`).
  - Botón **«↺ Nueva conversación»**: borra la conversación de ese agente en Foundry, limpia el chat y deja `null` el id; el otro agente no se afecta.
  - Aviso visible si el contexto tuvo que reiniciarse.
- `public/index.html`: rótulo del botón.
- `requirements.txt`: `openai` declarado de forma explícita (antes solo llegaba como dependencia indirecta).

## 4. Pruebas funcionales

Automáticas (`pytest`, con Foundry simulado) — `tests/test_chat_flow.py`:

| Prueba | Resultado |
|---|---|
| El agente conserva contexto entre mensajes | ✅ |
| Comercial y Soporte tienen conversaciones independientes | ✅ |
| «Nueva conversación» borra en Foundry y el agente olvida | ✅ |
| Conversación inexistente → se avisa (`context_reset`), no se oculta | ✅ |
| Validación de agente, mensaje e id | ✅ |

Manuales contra Foundry real (**completar con capturas**):

| Interacción | Mensaje | Resultado esperado | Captura |
|---|---|---|---|
| Usuario | ¿Cuáles son los requisitos para solicitar vacaciones? | Responde según su documentación | _pendiente_ |
| Usuario | ¿Con cuántos días de anticipación debo hacerlo? | Responde sobre **vacaciones** sin que se repita el tema | _pendiente_ |
| Cambiar a Soporte y preguntar «¿y con cuánto tiempo?» | — | No conoce el tema de vacaciones (independiente) | _pendiente_ |
| Pulsar «Nueva conversación» y repetir la 2.ª pregunta | — | Ya no sabe de qué se habla | _pendiente_ |

> Con los agentes de CODAINI puedes usar el mismo guion: «¿Cuánto cuesta una landing page básica?» → «¿y cuánto demora?».

## 5. Explicación técnica (sustentación)

Un agente de Foundry no tiene memoria entre llamadas. Una **conversación** es un objeto del servicio donde Foundry almacena cada mensaje del usuario, cada respuesta y las llamadas a herramientas. Al pasar `conversation=<id>`, Foundry reconstruye el contexto en el servidor. El navegador solo guarda el id (uno por agente), así el backend queda sin estado y funciona en Vercel (serverless).
