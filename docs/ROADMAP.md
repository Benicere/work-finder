# Hoja de ruta

> **Para:** quien mantiene + IA · **Clase:** VIVO (la sección Hecho es HISTÓRICA) · **Revisado:** 29/12/2026
> **Responde:** ¿dónde está el proyecto, qué sigue y qué se descartó?

## Estado de la copia pública (24/12/2026)

- El bot clásico consulta las seis bolsas públicas desde la PC.
- Para recibir ofertas en el radar, configurá el VPS, `WF_VPS` y la tarea de Windows según el
  [manual](MANUAL.md#3-puesta-en-marcha-una-sola-vez). Telegram es opcional.
- `uv run python radar.py estado` muestra los destinos, las ventanas de hoy y el estado del guardián.

## Ahora

Nada en curso.

## Pendiente

### Recalibrar el umbral — prioridad alta
- **Por qué:** la calibración del 01/12/2026 (`exports/calibracion_2026-12-01_2016.md`, ignorado) dio
  456 avisos reales → 7 a la IA → 0 ventanas. `WF_UMBRAL`, `WF_UMBRAL_SIN_IA` y `WF_DESCARTE_RAPIDO`
  no tienen escrito de dónde salen (regla 15).
- **Cómo:** con las ofertas reales que ya pasaron por `radar.db`, marcar a mano cuáles debieron abrir
  ventana y elegir los umbrales que las separan. Escribir el origen al lado de cada default en
  `src/radar/config.py`.
- **Terminado cuando:** cada umbral dice de qué calibración sale y una nueva corrida de `calibrar`
  abre ventana para las ofertas marcadas como buenas.

### Telegram, cuando haya bot propio — prioridad media
- **Por qué:** con la PC apagada no hay aviso. El código ya está (`telegram_pendiente`).
- **Cómo:** crear el bot con @BotFather y seguir [MANUAL.md §3.3](MANUAL.md#33-telegram-opcional-hoy-sin-configurar).
- **Terminado cuando:** `probar-telegram` llega al celular y una coincidencia estricta real se avisa
  con la PC apagada.

### Columna `estricta` en la cola del VPS — prioridad media
- **Por qué:** `telegram_pendiente` recalcula `coincidencia_estricta` sobre toda la cola no entregada
  en cada pasada del cron. Es el mismo trabajo repetido (regla 1).
- **Cómo:** calcularla una vez al encolar y guardarla en `ofertas.estricta`, con una migración
  idempotente en `abrir()` para la base que ya existe en el VPS.
- **Terminado cuando:** Telegram filtra con `WHERE estricta = 1` y un test lo cubre.

### Protocolo `pendientes N` — prioridad baja
- **Por qué:** hoy el lote que devuelve el VPS es fijo (`MAX_PENDIENTES`); la PC no puede pedir uno
  más chico cuando tiene poco tiempo de ciclo ni uno más grande al ponerse al día.
- **Cómo:** que `despachar_ssh` acepte `pendientes N` (N entero acotado) además de `pendientes`, y que
  `src/radar/vps.py` lo use. Ampliar el test de la clave forzada.
- **Terminado cuando:** la PC elige el tamaño del lote y la clave forzada sigue rechazando todo lo demás.

### Contador `ia_errores` en `estado` — prioridad baja
- **Por qué:** cuando la IA falla, el motor anota el error por oferta (`err_<id>` en `meta`), pero
  `radar.py estado` no muestra cuántas evaluaciones fallaron. Una IA caída se ve recién cuando faltan
  ventanas (regla 14).
- **Cómo:** contador diario en `meta` que suma el motor y que `estado` muestra.
- **Terminado cuando:** `estado` dice cuántas evaluaciones fallaron hoy.

### Unificar "Recordarme en 1 h" — prioridad baja
- **Por qué:** el mismo dato vive en dos lugares: `motor.py` pospone 3600 s y `pc/ventana.ps1` oculta
  la oferta 59 min (regla 1).
- **Cómo:** que el motor ponga la duración en `ventana.json` y la ventana la lea de ahí.
- **Terminado cuando:** el valor aparece una sola vez en el código.

### `estado` con la última llegada del VPS — prioridad baja
- **Por qué:** `estado` no dice hace cuánto llegó algo del VPS (regla 14).
- **Cómo:** guardar en `meta` la hora del último `pendientes` correcto y mostrarla.
- **Terminado cuando:** `estado` responde "hace cuánto que no llega nada".

### Validar con esquema la respuesta del VPS — prioridad baja
- **Por qué:** `src/radar/vps.py` usa el JSON que llega por ssh sin validarlo (regla 7). Si cambia el
  script del VPS y no se copia, el error aparece lejos, en el motor.
- **Cómo:** un modelo Pydantic para `pendientes` y `entregado` en la PC (el VPS sigue en stdlib).
- **Terminado cuando:** una respuesta con otra forma da un error claro en el log del ciclo.

## Descartado

- **DeepSeek como camino principal** — queda opcional y apagado. Ver
  [decisions/0003](decisions/0003-local-ollama-deepseek-off.md).
- **Postularse solo** — el bot encuentra y prepara; Augusto se postula a mano.

## Hecho

### 29/12/2026 — La ventana se minimiza y resume el aviso en español
La ventana no se podía minimizar y mostraba menos de lo que el radar sabía: el horario y la duración del
contrato estaban guardados y no se veían. Ahora se minimiza y vuelve sola si entra otra oferta. La tarjeta
suma ubicación, contrato y un resumen en español con qué harías, horario, contrato y sueldo; "Más info"
abre el aviso completo. El resumen se genera después de abrir la ventana y solo para esas ofertas.
Probado con qwen3.5:9b sobre avisos reales: el control de números rechazaba "14:00" donde el aviso decía
"2PM"; ahora lo acepta. Mira números, no palabras: un dato sin cifras mal entendido puede pasar.

### 24/12/2026 — Motivos a favor y contras a la vista
La ventana mostraba contras con tilde verde, como "Pide Firebase excluyente" en una oferta con puntaje
80. El prompt pedía "motivos" sin aclarar que fueran a favor, y los `faltantes` nunca llegaban a la
ventana. Ahora el prompt los separa, las contras se ven como alertas (⚠, hasta 3) y un faltante
excluyente u obligatorio deja el puntaje de la IA en 60 o menos (lista, sin ventana). Esa regla está en
código porque, re-evaluada con qwen3.5:9b, esa oferta siguió en 85 con la regla escrita solo en el
prompt. Con el prompt nuevo, los motivos de esa oferta y de otra salieron todos a favor.

### 24/12/2026 — Híbrido hasta 2 días y mudanza a países elegidos
Además del remoto, el radar deja pasar el híbrido con hasta 2 días de oficina por semana y la oficina
en Argentina (sin cifra de días, decide la IA), y los avisos con mudanza a los países de
`filtro.PAISES_MUDANZA`, con cualquier presencialidad. La regla vive en
`filtro.compatible_argentina` y el prompt de la IA usa la misma definición. Las palabras sueltas de
modalidad del perfil ("híbrido", "on-site", "relocation required") se ignoran al cargarlo: si no,
tapaban la regla. Get on Board ya no descarta sus avisos híbridos como "no remotos". Se arreglaron tres
errores de jornada de la revisión: "not a full-time position", una coma tras "overlap" y "est" dentro
de "estables". El mismo día quedaron copiados al VPS `filtro.py`, `work_finder_vps.py` (con el arreglo
de Get on Board ante un 429) y `filtro.json` exportado de nuevo; la primera pasada corrió sin errores.
Los archivos anteriores están en `~/work-finder/previo-20261224/` del VPS.

### 24/12/2026 — Solo fuentes públicas
El bot clásico busca en las mismas bolsas con API o feed público que usa el radar (`src/sources.py`).
Todo lo que entra a las dos herramientas viene de Get on Board, Himalayas, Remote OK, Jobicy, We Work
Remotely y Remotive.

### 24/12/2026 — La ventana aparece de verdad
La ventana no salía nunca desde la tarea programada: Windows mataba el proceso al terminar el ciclo
(ver PITFALLS). Había 7 ofertas aprobadas sin mostrar desde el 14/12. Ahora la ventana se crea por WMI
y sobrevive al ciclo (verificado con la tarea real). Get on Board conserva lo
ya bajado si una categoría da 429, y "ventas" a secas dejó de excluir títulos técnicos ("Analista de
Datos - Ventas"). Falta copiar `work_finder_vps.py` al VPS y volver a exportar `filtro.json`.

### 21/12/2026 — Nueve áreas, jornada y deduplicación
Búsqueda en nueve áreas (`config/areas_radar.yaml`). La jornada ya no se confunde con la duración de
una entrevista o una pausa (incluye el caso de "1.5 hours") y un descarte previo a la IA no tapa otra copia
de la misma oferta.
El VPS quedó instalado el mismo día con esta versión: Get on Board pasa de una categoría a ocho y
Jobicy y Remotive van sin filtro de rubro (medido sobre 739 avisos: 12 llegan a la IA; con el filtro
nuevo solo, 2). Los archivos anteriores están en `~/work-finder/previo-20261221/` del VPS.

### 12/12/2026 — Radar menos estricto
En 10 días: 0 ventanas y 4 ofertas buenas en la lista sin aviso. Cambios: ventana también para
jornada completa remota (`WF_VENTANA_JORNADA_COMPLETA=1` en `.env`); títulos de desarrollo genéricos
suman como rol posible, "front end"/"full stack" unificados, "associate"/"entry" como junior y
`WF_DESCARTE_RAPIDO` 35 → 25 (medido: 36 de 137 descartes rápidos llegarían a la IA, 11 irrelevantes);
la duda de la IA y las aprobadas entre `WF_UMBRAL_DUDA` (55) y `WF_UMBRAL` van a la lista en vez de
descartarse; semi-senior en el título (pleno/PL, intermediate, mid-level, ssr) se descarta.

### 04/12/2026 — Normalización de tests y documentación
Tests sin IDs y partidos por conducta y módulo; docs según el protocolo (README en inglés + espejo,
ARCHITECTURE, MANUAL, ROADMAP, PITFALLS, decisiones); `docs/privado/` → `docs/private/`.

### 01/12/2026 — Radar de ofertas
VPS con seis fuentes, guardián de recursos, ventana WPF, Telegram
opcional (commit `7b48811`).

### 19-20/06/2026 — Endurecimiento del bot clásico
Tests offline, capa de validación del LLM, Docker, CI, perfil fuera del código.

## Reglas para mantener este archivo

- Lo terminado pasa a **Hecho** con fecha; Hecho no se reescribe.
- Un pendiente sin porqué y cómo en 2–3 oraciones no está maduro: no entra.
- Nada de números que cambian: se miran con `radar.py estado`.
