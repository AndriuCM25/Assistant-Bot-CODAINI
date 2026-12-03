# Reto de laboratorio 02: Integración de agentes con fuentes de datos externas

## 1. Problemática empresarial

El **Asistente Comercial** responde con tarifas y cursos tomados de documentos PDF. Esos datos cambian (ajustes de precio, cupos que se agotan, nuevas fechas de inicio) y cada cambio obligaba a editar el PDF y volver a cargarlo. Mientras tanto el agente podía dar precios o cupos desactualizados.

**Necesidad:** que el agente consulte los valores vigentes en una base de datos, sin cambiar sus instrucciones ni sus PDF.

## 2. Arquitectura de la solución

```mermaid
flowchart LR
    U[Usuario<br/>navegador] -->|mensaje| F[Flask /api/chat]
    F -->|responses.create<br/>conversation + agent_reference| A[Agente comercial<br/>Microsoft Foundry]
    A -->|PDF| K[(Base de conocimiento<br/>PDF)]
    A -.->|function_call<br/>consultar_tarifas / consultar_cursos| F
    F -->|SQL parametrizado<br/>solo lectura| D[(SQLite<br/>data/codaini.db)]
    D --> F
    F -->|function_call_output| A
    A -->|respuesta final| F --> U
```

El modelo **no** accede a la base de datos: solo puede *pedir* una de las dos funciones registradas; el backend la ejecuta y devuelve el resultado.

## 3. Tecnología seleccionada y justificación

| Opción en Foundry | Valoración |
|---|---|
| **Function calling** (elegida) | La consulta se ejecuta en nuestro backend: las credenciales y el SQL nunca salen del servidor, se controlan los parámetros y es solo lectura. No exige exponer la base a Internet. |
| OpenAPI tool / MCP | Obliga a publicar una API o servidor adicional; excesivo para dos consultas. |
| Azure AI Search | Pensado para texto no estructurado; no mejora el caso de precios y cupos. |
| Fabric Data Agent / Azure SQL directo | Requiere servicios y permisos adicionales fuera del alcance del laboratorio. |

## 4. Base de datos implementada

Archivo `data/codaini.db` (SQLite) creado con `python scripts/init_db.py`. **26 registros ficticios de prueba**:

| Tabla | Registros | Contenido |
|---|---|---|
| `servicios` | 11 | código, nombre, categoría, precio mín/máx, unidad, plazo, vigencia, fecha de actualización |
| `cursos` | 5 | código, nombre, horas, duración, precio por participante |
| `convocatorias` | 10 | curso, fecha de inicio, modalidad, cupos totales/disponibles, estado |

Datos ficticios con cifras tomadas de las tarifas publicadas en la web; las fechas y cupos de las convocatorias son inventados para la prueba.

## 5. Configuración de la herramienta en Foundry

Las definiciones están en `tools.py` (`TOOL_DEFINITIONS`): `consultar_tarifas(texto?, categoria?)` y `consultar_cursos(texto?)`.

Para registrarlas en el agente comercial (crea una **nueva versión** copiando la actual y agregando solo las funciones; conserva instrucciones, modelo y búsqueda en PDF):

```bash
az login
python scripts/registrar_herramienta_foundry.py            # simulación: muestra qué haría
python scripts/registrar_herramienta_foundry.py --aplicar  # crea la nueva versión
```

Alternativa manual: portal de Foundry → agente comercial → *Tools* → *Add* → *Function* y pegar nombre, descripción y parámetros de `tools.py`.

## 6. Cumplimiento de restricciones técnicas

| Restricción | Cómo se cumple |
|---|---|
| Datos ficticios o autorizados | Datos de prueba propios, sin información personal |
| No guardar credenciales en JavaScript | El front no contiene claves ni SQL; el SQL está solo en `db.py` |
| Consultas parametrizadas | Todo valor va en `?`; los comodines `%` y `_` del usuario se escapan |
| Solo lectura | Conexión SQLite `mode=ro` + `PRAGMA query_only`; solo existen dos funciones, ambas `SELECT`; el backend ejecuta únicamente las funciones de una lista cerrada |
| No inventar valores si no hay datos | Si no hay filas o la base falla, el resultado dice «no hay registros / no disponible» e incluye la orden de no inventar. No se tocaron las instrucciones del agente |

## 7. Pruebas

Automáticas (`pytest`, 16 pruebas en total — ✅ todas pasan):

- Hay ≥ 20 registros.
- Búsqueda sin tildes y por palabras sueltas («introduccion ia» → *Introducción a la IA*).
- Intento de inyección SQL (`x' OR '1'='1`) → sin resultados, sin efecto.
- Base no disponible / función inexistente / parámetros inválidos → respuesta controlada.
- La conexión rechaza `UPDATE`.
- Tras actualizar un registro, la consulta devuelve el valor nuevo.
- Flujo completo del agente con function calling (simulado): pide la función → se ejecuta → responde con el dato.

### Evidencia antes y después (completar con capturas en el chat real)

1. **Antes.** Pregunta al Asistente Comercial: «¿Cuánto cuesta una landing page básica?» → **S/ 800 – 1,200**. Pregunta: «¿Cuántos cupos quedan en Introducción a la IA?» → **12 (inicio 25/01/2027)**.
2. **Actualizar datos** (sin tocar PDF ni instrucciones):
   ```bash
   python scripts/actualizar_registro.py tarifa LANDING_BASICA --precio-min 900 --precio-max 1300
   python scripts/actualizar_registro.py cupos INTRO_IA 2027-01-25 --cupos 0
   ```
3. **Después.** Repetir las preguntas en una conversación nueva → **S/ 900 – 1,300** y la convocatoria aparece **llena**. La interfaz muestra la etiqueta «🗄️ Consultado en base de datos».
4. **Sin datos.** Preguntar por un servicio inexistente («¿Cuánto cuesta un servicio de blockchain?») → el agente indica que no tiene el dato.

## 8. Limitaciones a tener en cuenta

- **Vercel tiene el sistema de archivos de solo lectura.** `data/codaini.db` se despliega junto con la app y se puede consultar, pero no editar en producción; para ver cambios allí hay que volver a desplegar. Para datos que cambien a diario en producción, conviene migrar la misma capa `db.py` a Azure SQL o PostgreSQL (el resto de la solución no cambia).
- Las tarifas que aparecen **escritas en `index.html`** son estáticas: si cambias un precio en la base, la página web seguirá mostrando el anterior hasta que se edite.

## 9. Sustentación técnica

Foundry decide *cuándo* se necesita un dato externo a partir de la descripción de cada función. Devuelve un `function_call` con los argumentos; Flask valida y ejecuta una consulta parametrizada, y regresa el resultado como `function_call_output` dentro de la misma conversación (máx. 5 rondas). El agente redacta entonces la respuesta con el dato vigente. Cambiar un precio es cambiar una fila: no hay que reentrenar ni volver a cargar PDF.
