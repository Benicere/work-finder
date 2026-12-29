# Trampas y límites conocidos

> **Para:** IA + quien mantiene · **Clase:** VIVO · **Revisado:** 24/12/2026
> **Responde:** ¿qué ya nos mordió, cómo se reconoce y qué límites tiene el proyecto?

## Trampas

- **Acentos rotos en la ventana** → un `.ps1` guardado sin BOM (PowerShell 5.1) → guardar en UTF-8
  con BOM; `tests/test_pc_scripts.py` lo controla.
- **`PermissionError` al escribir `ventana.json`** → la ventana lo está leyendo → escritura atómica con
  reintentos (`util.escribir_json_atomico`); si igual falla, el ciclo sigue.
- **"USA (Remote)" pasaba como remoto** → "Remote" anulaba el país → solo zonas explícitas.
- **"apps híbridas" excluía como trabajo híbrido** → faltaba contexto de modalidad → se pide contexto y
  se respetan negaciones simples.
- **"5+ years" al principio de un texto largo no se detectaba** → la ventana de contexto arrancaba en
  un índice negativo → corregido; hay test.
- **Dos avisos sin empresa se deduplicaban entre sí** → la clave era solo el título → sin empresa,
  dedup solo por id.
- **"1.5 hours" tomado como media jornada** (una oferta real) → horas sueltas sin contexto de jornada
  → corregido: se examina el texto cercano a cada duración; hay tests.
- **La ventana nunca aparecía desde la tarea programada** → la
  tarea corre el ciclo dentro de un job de Windows que, al terminar, mata a todos sus procesos; un hijo
  "suelto" (`DETACHED_PROCESS`) moría a los 0,3 s, y `CREATE_BREAKAWAY_FROM_JOB` no alcanza con los jobs
  anidados → `util.lanzar_suelto` crea el proceso por WMI (`Win32_Process.Create`, padre `WmiPrvSE`).
  A mano, desde una terminal, no se nota: por eso pasó las pruebas.
- **El ciclo volvía a medir recursos aunque el guardián ya dijo "esperar"** → corregido: el resto del
  ciclo no mide ni llama a la IA.
- **pytest: "import file mismatch"** → dos archivos de test con el mismo nombre (`tests/` no es
  paquete) → los del radar llevan el prefijo `test_radar_`.
- **`uv run` usa otro entorno** → hay un `VIRTUAL_ENV` de otro proyecto activo → `$env:VIRTUAL_ENV=$null`.
- **El perfil descartaba todo híbrido aunque la regla lo aceptara** → `perfil_match.yaml` traía
  "híbrido" y "on-site" como dealbreakers y exclusiones, que se aplican antes → `perfil.cargar` quita
  las palabras de `filtro.PALABRAS_MODALIDAD`.
- **Contras con tilde verde en la ventana** (una oferta real: "Pide Firebase excluyente…" como motivo, puntaje
  80) → el prompt pedía "motivos" sin decir que fueran a favor, y la ventana no mostraba los `faltantes`
  → el prompt separa a favor y contras, los faltantes van a las alertas (⚠) y un faltante excluyente
  topea el puntaje en código: el modelo local ignoraba esa regla escrita en el prompt.
- **Ollama cerrado = radar sin IA** → la IA aparece como "modelo no disponible en Ollama" aunque el
  modelo esté instalado → abrir Ollama (arranca con Windows desde la carpeta Inicio).
- **"30 horas semanales estables" daba jornada desconocida** → `est` (huso horario) sin límite de
  palabra coincidía con "estables" → las palabras de `_NO_JORNADA` piden límite de palabra.

## Límites conocidos

- **Solo fuentes con API o feed público.** Cada bolsa tiene su intervalo y backoff (Remotive pide
  máx. 4 consultas por día y Jobicy una por hora). En la PC, el bot clásico y la calibración
  comparten los resultados en `data/feeds/` hasta que vence el intervalo. El VPS lleva su propia cuenta.
- **qwen3 "piensa"** y puede devolver etiquetas `<think>`: `src/ai.py` las saca y `src/validation.py`
  aísla el JSON y lo valida.
- **Duplicados del bot clásico.** Las URL ya guardadas quedan fuera del cupo de cada búsqueda.
  Dentro de una búsqueda también se comparan título y empresa normalizados. Si falta la empresa,
  solo se compara la URL.
- **No se postula solo.** Encuentra, puntúa y prepara materiales; `mark` lleva el estado.
- **Las cover letters de qwen3:8b necesitan revisión humana**: a veces inventan skills, dejan
  `[Nombre]`, agregan comentarios como "(298 caracteres)" o eligen mal el idioma del mensaje. El
  puntaje, en cambio, está validado por esquema.
- **El VPS no tiene git**: los cambios a `servidor/*.py` se copian a mano ([MANUAL §4](MANUAL.md#4-operación-del-día-a-día)).
