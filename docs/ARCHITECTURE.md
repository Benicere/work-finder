# Arquitectura

> **Para:** quien mantiene · **Clase:** VIVO · **Revisado:** 29/12/2026
> **Responde:** ¿cómo está armado work_finder, qué hace cada pieza y qué reglas no se rompen?

## Índice

1. El problema que resuelve el diseño
2. Vista general
3. Componentes
4. Modelo de datos
5. Reglas del radar
6. Flujos clave
7. Invariantes
8. Configuración y secretos
9. Riesgos y mitigaciones
10. Lo que este documento no cubre

## 1. El problema que resuelve el diseño

Encontrar ofertas remotas de media jornada para un perfil junior y **llegar entre los primeros**,
sin perder tiempo con ofertas que no encajan y sin que la búsqueda cuelgue la PC ni abuse de las
fuentes. De ahí salen tres decisiones: velocidad (una ventana que aparece al
instante), calidad (criterios estrictos, pocas ventanas) y bajo perfil (pocos pedidos, con pausas).

Hay dos herramientas en el mismo repo:

- **Radar de ofertas** (`radar.py`, `src/radar/`, `servidor/`, `pc/`): corre solo, en el VPS y en
  la PC, y avisa con una ventana. Es la herramienta en uso.
- **Bot clásico** (`main.py`): búsqueda a demanda en las mismas bolsas públicas (`src/sources.py`),
  puntaje con IA y cover letters. Código en inglés.

## 2. Vista general

```
VPS (24/7, cron cada 10 min, solo Python estándar, termina en cada pasada)
  └─ ~/work-finder/work_finder_vps.py revisar
       ├─ Get on Board · Remotive · Remote OK · Himalayas · Jobicy · We Work Remotely
       ├─ prefiltro (servidor/filtro.py) + dedup → cola.db
       └─ Telegram opcional: solo si la PC no consultó en 10 min (máx. 3 por día)

PC (tarea "Work Finder Radar", cada minuto y al iniciar sesión)
  └─ pc/lanzar_oculto.vbs → .venv\Scripts\pythonw.exe radar.py ciclo
       ├─ ssh (clave propia, forzada a un solo comando) → "pendientes" / "entregado N"
       ├─ dedup entre fuentes → prefiltro → puntaje rápido → IA (Ollama, con guardián)
       ├─ ventana (pc/ventana.ps1) YA, salvo partida de LoL en curso
       └─ en 2º plano: resumen del aviso en español y nota corta para el reclutador ("Copiar mensaje")
```

## 3. Componentes

### Radar: VPS

| Archivo | Qué hace |
|---|---|
| `servidor/work_finder_vps.py` | Script del VPS. **Solo biblioteca estándar** (python3 del sistema, sin venv). Una pasada por cron: `revisar`, `estado`/`pendientes`, `entregado N`, `ssh` (despachador de `SSH_ORIGINAL_COMMAND`), `probar-telegram`. Intervalo propio por fuente (Remotive ≤ 4 por día, Jobicy ≤ 1 por hora, Himalayas con cursor), backoff exponencial, prefiltro, dedup por id y por empresa+título, cola en `cola.db`, tope de memoria `RLIMIT_AS` de 300 MB. |
| `servidor/filtro.py` | Reglas deterministas compartidas VPS/PC (stdlib): jornada (es/en), compatibilidad con Argentina, exclusión por seniority/años/estafa, `excluido_por_titulo`, `url_segura`, `clave_dedup`, `DIAS_DEDUP`, `prefiltro`, `coincidencia_estricta`. Las funciones aceptan `norm=True` cuando el texto ya viene normalizado. |
| `servidor/filtro.json` | (en el VPS) lo genera `radar.py exportar-filtro` desde el perfil. |

### Radar: PC

`src/radar/demo.py` ejecuta el prefiltro, la deduplicación y el puntaje real con cuatro avisos ficticios. Fuerza la decisión sin IA para cada aviso pendiente en una base temporal.

| Archivo | Qué hace |
|---|---|
| `radar.py` | Entrada (argparse): `ciclo`, `calibrar`, `lista`, `estado`, `exportar-filtro`. |
| `src/radar/config.py` | Variables `WF_*` (`RadarConfig`). `WF_VPS` no tiene valor por defecto: vacío = no se consulta el VPS (se avisa una vez). `max_anios_de(perfil)` = `WF_MAX_ANIOS` o lo del perfil. |
| `src/radar/util.py` | `escribir_json_atomico` (tmp + `os.replace` + reintentos ante `PermissionError`), flags para no abrir consola, `lanzar_suelto` (crea el proceso por WMI para que no muera con el job de la tarea programada; si WMI falla, `Popen`), `ruta_system32`. |
| `src/radar/perfil.py` | Lee `config/perfil_match.yaml` (lo escribe **otro proceso**: acá es solo lectura); si no existe, arma el perfil desde `config/profile.yaml`. Al cargar quita de exclusiones y dealbreakers las palabras sueltas de modalidad (`filtro.PALABRAS_MODALIDAD`): la modalidad la decide `compatible_argentina`. `texto_para_ia(privado=False)` saca resumen y evidencias. |
| `src/radar/puntaje.py` | Puntaje rápido determinista + motivos; `destino_final` (ventana/lista/descartada). |
| `src/radar/recursos.py` | Guardián de recursos (ver §5.4). Una sola lectura de procesos por medición; `info_modelo` cacheado por proceso; `plan_actual(cfg)`. |
| `src/radar/ia.py` | Evaluación con esquema estricto (`EvaluacionIA`), reglas duras de rechazo, resumen del aviso en español (`resumir`, con `comprobar_resumen`) y nota para el reclutador. `preparar()` = guardián → texto del perfil (la regla de privacidad vive solo ahí) → kwargs. |
| `src/radar/vps.py` | Cliente ssh del VPS (`pendientes`, `entregado N`). |
| `src/radar/almacen.py` | SQLite sincrónico (WAL) en `data/radar/radar.db`; feedback → exclusiones aprendidas. |
| `src/radar/motor.py` | Orquestación: ingresar → evaluar → decidir → mostrar → completar los textos (resumen y mensaje). Atrapa solo `AIError` y `LLMValidationError`. `src.radar.ia` se importa tarde (los ciclos sin trabajo son rápidos). |
| `src/radar/ventana.py` | Puente con `pc/ventana.ps1`: `ventana.json` (con la lista de juegos), `acciones.jsonl`, `ventana.latido`. `ventana.json` se reescribe solo si cambió. `detalle` arma lo que abre "Más info". |
| `src/radar/calibracion.py` | Pipeline completo sobre una muestra real, sin ventanas → `exports/calibracion_*.md`. |
| `pc/ventana.ps1` | Ventana WPF (UTF-8 **con BOM**, `-STA`). Opciones `-Demo`, `-CapturaPng`, `-ConMotivos`, `-ConDetalle`, `-Datos`. Relee `ventana.json` solo si cambió su fecha; valida la URL (`[uri]::TryCreate`, http/https) y se la pasa a Chrome entre comillas. |
| `pc/lanzar_oculto.vbs` | Lo que ejecuta la tarea: `pythonw.exe radar.py ciclo`, sin consola, esperando a que termine. |
| `pc/instalar_tarea.ps1` | Registra la tarea "Work Finder Radar" (cada minuto + al iniciar sesión). Lo corre Augusto, no Claude. |

### Bot clásico

| Archivo | Qué hace |
|---|---|
| `main.py` | CLI (typer): `search`, `results`, `show`, `export`, `mark`. |
| `config/profile.py` | Lee `config/profile.yaml` (ignorado, datos personales) → `CV_PROFILE` / `SEARCH_CONFIG`. Plantilla: `config/profile.example.yaml`. |
| `src/settings.py` | Lee el entorno una vez (`get_settings()` / `reload_settings()`). |
| `src/logging_config.py` | Consola (rich) + `logs/app.log` rotativo. `WORK_FINDER_LOG_DIR` cambia la carpeta (los tests usan una temporal). |
| `src/ai.py` | Backend de IA compartido (ollama/claude/deepseek). Saca los `<think>` de qwen3. Toda falla del backend sale como `AIError`. Acepta `options`, `keep_alive`, `think` y `timeout` (lo que decide el guardián). Con `think=False`, Ollama recibe `num_predict = max_tokens`. |
| `src/validation.py` | LLM → Validador → App (ver §7). |
| `src/sources.py` | Comparte con la calibración la caché de las seis fuentes en `data/feeds/`. Filtra por palabras clave, omite URL guardadas y elimina duplicados por URL o por título y empresa antes de aplicar el tope. |
| `src/ats_optimizer/` | Matcher de keywords ATS determinista (sin costo de IA). |
| `src/matcher/scorer.py` | Filtro de exclusión previo a la IA + puntaje con IA + validación + ATS. |
| `src/generator/cover_letter.py` | Cover letter + mensaje corto para el reclutador. |
| `src/storage/database.py` | aiosqlite. UPSERT por URL (`ON CONFLICT`), estados, índice por puntaje. |

## 4. Modelo de datos

| Base | Dónde | Tablas | Quién la crea |
|---|---|---|---|
| `cola.db` | VPS, `~/work-finder/` | `ofertas` (cola hacia la PC, estado de Telegram), `vistos`, `claves` (dedup), `fuentes` (intervalo y backoff por fuente), `meta` | `work_finder_vps.py` al abrir (`CREATE TABLE IF NOT EXISTS`) |
| `radar.db` | PC, `data/radar/` | `ofertas` (destino, estado, resumen, nota), `feedback`, `meta` | `src/radar/almacen.py` (`ESQUEMA`) |
| `jobs.db` | PC, `data/` | `jobs` | `src/storage/database.py` (`init_db`) |

Una columna nueva de `ofertas` va en `ESQUEMA` y en `almacen.COLUMNAS_NUEVAS`, que la agrega con `ALTER` a
la base que ya existe. Los tiempos se guardan como epoch en segundos (`REAL`). Archivos de estado de la PC en
`data/radar/`: `ventana.json`, `acciones.jsonl` (y `acciones.*.tomado` mientras se aplica).

## 5. Reglas del radar

### 5.1 Qué abre ventana

- **Ventana:** remoto trabajable desde Argentina **+** media jornada o ≤ 4 h por día detectadas
  **+** puntaje final ≥ `WF_UMBRAL` **+** la IA dice "aplicar". Máximo `WF_TOPE_VENTANAS_DIA` por
  día: lo que pase el tope va a la lista.
- **Lista (sin ventana):** remoto, buen puntaje, jornada completa (`radar.py lista`). Con
  `WF_VENTANA_JORNADA_COMPLETA=1` también abre ventana.
- **Lista también:** evaluada por la IA con puntaje final entre `WF_UMBRAL_DUDA` y `WF_UMBRAL`, y la
  **duda** de la IA (no dice "aplicar" pero no se cumple ninguna regla dura) con final ≥
  `WF_UMBRAL_DUDA`. Una duda nunca abre ventana: el "descartar" del modelo es una opinión, alcanza para
  no interrumpir pero no para esconder la oferta.
- **Descartado:** reglas duras (`ia.rechazo`, siempre descartan): senior/lead (por título o porque la
  fuente lo dice), más años de experiencia de los que respalda el perfil, no trabajable desde
  Argentina, señales de estafa. Además: empresas o palabras marcadas con "No me interesa", o puntaje
  bajo.

- **Requisito excluyente que falta:** si un faltante de la IA dice "excluyente", "obligatorio",
  "required" o "must have", el puntaje de la IA no pasa de `ia.TOPE_EXCLUYENTE` (60). Lo aplica el
  validador de `EvaluacionIA`, no el prompt: el modelo local no lo respetaba. Con los umbrales por
  defecto, la oferta queda en la lista, sin ventana.

**Qué muestra la ventana:** `motivos` (✔) son solo razones a favor. Las contras de la IA
(`faltantes`) se suman a las `alertas` del prefiltro y se ven con ⚠, hasta 3.

Los valores por defecto de cada `WF_*` están en `src/radar/config.py` (y comentados en
`.env.example`); no se repiten acá.

#### Cómo se determina la jornada (C06)

`servidor/filtro.py` comparte la regla entre la PC y el VPS. `detectar_jornada` prioriza
las horas de trabajo explícitas, después las frases del aviso y por último la etiqueta de la fuente.
Una oferta que admite ambas modalidades cuenta como parcial. «No part-time» descarta esa opción.
Una jornada de cuatro horas de lunes a viernes sigue siendo parcial aunque la fuente diga `full_time`.

La duración de una entrevista, una prueba, una pausa o el solapamiento con otro huso horario
puede parecer una jornada corta. El filtro examina el texto cercano a cada duración y sigue
buscando el horario real. Un mínimo semanal de 40 horas prevalece sobre cuatro horas diarias
de coincidencia. Las duraciones por tarea o por proyecto pueden seguir siendo ambiguas.
Para comprobar cambios, compará las dos versiones sobre las mismas ofertas y revisá cada diferencia.

#### Qué se considera una oferta repetida en la PC (C03)

`Motor.ingresar` descarta siempre un ID ya registrado. Para un ID distinto,
`Almacen.existe_clave` busca empresa y título durante el plazo de `DIAS_DEDUP`.
Si falta la empresa, solo se compara el ID.

La consulta excluye las filas con `ia_estado = 'no_hace_falta'`. Corresponden a descartes
por prefiltro, regla del perfil, puntaje rápido bajo o jornada completa no aceptada.
Así, una descripción recortada de una fuente puede descartarse y otra más completa
de la misma vacante todavía puede llegar a evaluación. Una vez que la oferta avanza,
otra copia válida vuelve a contar como duplicada. La consulta se aplica a las filas
existentes sin migrarlas. Las ofertas ignoradas que nunca se guardaron no se recuperan.

### 5.2 Puntaje

- Puntaje final = 0,65 · IA + 0,35 · puntaje rápido (`puntaje.combinar`).
- Puntaje rápido < `WF_DESCARTE_RAPIDO`: se descarta sin gastar IA.
- Rol por título: objetivo +35, posible +18. Si no encaja con ningún rol del perfil pero es un título
  de desarrollo genérico (oficio + área: "Software Engineer", "Backend Developer"; o "programador",
  "code reviewer"), cuenta como posible (+18). "Front end", "back end" y "full stack" se unifican
  antes de comparar. "Associate" y "entry" en el título cuentan como junior. Semi-senior en el título
  (pleno/PL, intermediate, mid-level, middle, semi-senior, ssr) se descarta como un rol que no querés.
- Si el guardián dice "esperar", solo abre ventana una oferta de media jornada con puntaje rápido ≥
  `WF_UMBRAL_SIN_IA` (marcada "sin IA").
- La IA falla tres veces seguidas con la misma oferta → decide el puntaje rápido.

### 5.3 Texto de la oferta

- **Jornada:** se lee el texto completo ("4 horas", "4 hs", "medio tiempo", "part-time", "20 horas
  semanales", "20 hours/week"...) y el tipo que informa la fuente. Husos horarios y plazos ("4 horas
  de diferencia", "respondemos dentro de las 4 h") no cuentan.
- **Trabajable desde Argentina** (`filtro.compatible_argentina`, decisión del 24/12/2026). Pasa en
  tres casos, en este orden:
  1. **Mudanza** (relocation o visa) a un país de `PAISES_MUDANZA`: habla inglesa, nórdicos y otros
     muy desarrollados (Suiza, Países Bajos, Alemania, Austria, Luxemburgo, Bélgica, Singapur). Con
     mudanza no importa la presencialidad. El destino se busca en la ubicación y cerca de la mención,
     no en toda la descripción. Mudanza a otro país o sin destino claro: se descarta. Pedir
     autorización de trabajo o ciudadanía la descarta, salvo que la mención sea de visa.
  2. **Híbrido** con hasta `MAX_DIAS_OFICINA` (2) días de oficina por semana y la oficina en Argentina
     (ubicación o descripción nombran Argentina o una ciudad argentina). Sin cifra de días pasa igual
     y lo decide la IA. Un rango ("2-3 days") cuenta por el extremo alto. Visitas por mes o trimestre,
     "office hours" y "home office" no son días de oficina. Más días o presencial: se descarta.
  3. **Remoto** con zona explícita que incluye Argentina. "Remote" no anula un país ("USA (Remote)"
     no pasa).
  La modalidad necesita contexto ("apps híbridas" no cuenta) y las negaciones simples se respetan
  ("no on-site required"). El prompt de la IA usa la misma definición para `trabajable_desde_argentina`.
- **Dedup:** el mismo aviso en dos fuentes cuenta una vez (empresa + título normalizados, durante
  `DIAS_DEDUP` días, igual en el VPS y en la PC). Sin empresa, solo por id.
- **Links:** solo `http(s)://` sin espacios ni comillas; la ventana lo vuelve a validar.

### 5.4 Guardián de recursos

Antes de **cada** llamada al modelo mide VRAM (nvidia-smi) y RAM total del sistema, contando lo que
usan los demás programas (lo que ya ocupa el mismo modelo cargado cuenta como libre: se recarga).
Tope: `WF_VRAM_TOPE` / `WF_RAM_TOPE`. Si dice "esperar", el resto del ciclo no vuelve a medir.

1. **GPU**: calcula `num_gpu` (capas) para no pasar el tope.
2. **CPU** con pocos hilos y prioridad baja, si la RAM alcanza. Con partida o pantalla completa:
   nunca GPU (ni nvidia-smi); CPU con 2 hilos y prioridad mínima (`WF_CPU_EN_PARTIDA=0` lo apaga).
3. **DeepSeek**: opcional y apagado (ver [decisions/0003](decisions/0003-local-ollama-deepseek-off.md)).
4. **Esperar** al próximo ciclo.

### 5.5 Perfil y áreas

El radar local combina el perfil habitual con `config/areas_radar.yaml`. Las nueve áreas
aportan consultas intercaladas y títulos para el prefiltro, el puntaje y la IA. Las
habilidades y la experiencia siguen viniendo del perfil. Una ruta explícita o `WF_PERFIL`
usa únicamente ese perfil. El bot clásico es independiente. El VPS recibe las
áreas por `filtro.json` (`radar.py exportar-filtro`, copiado a mano) y pide a Get on Board las
categorías donde caen (`FILTRO_BASE`); Jobicy y Remotive se piden sin filtrar por rubro.

### 5.6 La ventana y el feedback

Siempre encima y centrada. No se mueve ni se cierra con Alt+F4: se cierra cuando se atendieron todas las
ofertas. **Se puede minimizar**: queda en la barra de tareas, también después de una partida, y vuelve sola
si entra otra oferta. La ventana aparece **ya**; el resumen y la nota para el reclutador se generan después
y aparecen solos. Un texto que falla `motor.MAX_ERRORES_IA` veces no se reintenta: la ventana puede quedar
minimizada durante horas.

**Resumen en español:** qué harías, horario, contrato y sueldo. Se pide aparte y solo para las ofertas que
abren ventana, así no alarga cada evaluación. No lleva el perfil. El código compara cada número con el
aviso (`ia.comprobar_resumen`): si no está, muestra "revisalo en el aviso" en lugar del dato. Tampoco dice
"no figura" si el modelo no encontró sueldo y el aviso nombra un monto.

**"Más info"** abre en la misma tarjeta la jornada según la IA (si el filtro no la detectó), el desglose del
puntaje, la opinión de la IA, las contras que no entraron y el aviso completo.

Durante una partida (`League of Legends.exe`, no `LeagueClientUx.exe`)
no aparece y espera sin límite; si estaba abierta, se esconde.

Al empezar el ciclo se aplican los clics pendientes (`acciones.jsonl`). El archivo se renombra a
`acciones.*.tomado` y se borra recién cuando sus cambios quedaron guardados: cada lote se aplica en una
sola transacción, con su marca en `meta`. Si el proceso se corta, el ciclo siguiente retoma ese lote
antes que los clics nuevos, sin duplicar el feedback. Solo lo hace quien tiene `ciclo.lock`, así que un
`.tomado` a la vista siempre es huérfano.

"No me interesa" con motivo empresa o estafa excluye la empresa; dos "no encaja" con la misma palabra
del título la excluyen. No se reentrena nada: son reglas (`radar.py estado` muestra lo aprendido).

## 6. Flujos clave

### 6.1 Ciclo de la PC (`radar.py ciclo`, cada minuto)

Un candado (`data/radar/ciclo.lock`) evita dos ciclos a la vez.

1. Aplica `acciones.jsonl` (botones de la ventana).
2. Si `WF_VPS` está configurado: `pendientes` por ssh → ingresa → `entregado N`. Si el VPS falla,
   se anota y el ciclo sigue.
3. Evalúa con IA lo pendiente durante la mitad del tiempo por ciclo (`WF_SEGUNDOS_IA`); muestra la
   ventana **ya**. Antes decide, con la evaluación guardada y sin llamar a la IA, las ofertas
   evaluadas que un corte dejó sin destino.
4. Genera los textos de cada oferta (resumen y después nota para el reclutador), también hasta la mitad; con el tiempo que queda, evalúa y
   muestra de nuevo.

Los pasos 3 y 4 comparten un solo plazo, que empieza con la primera evaluación. Vencido, no empieza
otra llamada a la IA. La que está en curso no se corta: el ciclo puede pasarse lo que tarde esa
llamada (su tope es el `timeout` que fija el guardián, `recursos.TIMEOUT_*`). Si una sola evaluación
consume todo el plazo (modelo en CPU), los textos esperan a un ciclo con menos cola.

### 6.2 Pasada del VPS (`revisar`, cron)

La espera mínima de cada fuente se mide desde el fin de la consulta, con hasta un 15 % de demora extra.
Las esperas de `Retry-After` se respetan aunque superen un día.

Por cada fuente a la que le toca: pedir → normalizar → prefiltro → dedup → encolar. Una fuente caída
entra en backoff sin frenar a las demás. Después, Telegram si corresponde.

## 7. Invariantes

| Nunca pasa | Quién lo garantiza |
|---|---|
| Se usa crudo algo que devolvió un modelo | `src/validation.py` (`validate_llm` + Pydantic: `ScoreResult`, `EvaluacionIA`, `ResumenIA`); `recommended` se recalcula con el umbral |
| El resumen muestra un número que no está en el aviso | `ia.comprobar_resumen`; `test_radar_ia.py` |
| La IA corre en GPU durante una partida | `recursos.planificar`; `test_radar_recursos.py` |
| La clave de la PC ejecuta otra cosa en el VPS | `restrict,command=` en `authorized_keys` + `despachar_ssh`; `test_radar_vps.py` |
| Una URL rara llega a Chrome | `filtro.url_segura` + validación en `ventana.ps1` |
| Un `.ps1` se guarda sin BOM | `test_pc_scripts.py` |
| Un corte deja una oferta evaluada y sin destino, o gasta tope diario sin abrir ventana | una sola transacción: `Motor._cerrar_evaluacion` y `Almacen.abrir_ventana`; `test_radar_motor.py` |
| `COLUMNAS` y la tabla difieren | `test_radar_almacen.py` |

## 8. Configuración y secretos

| Capa | Dónde | Versionado |
|---|---|---|
| Perfil del bot clásico | `config/profile.yaml` | no (plantilla `profile.example.yaml`) |
| Perfil del radar | `config/perfil_match.yaml`, `config/perfil_completo.md` | no; los escribe otro proceso |
| Variables y claves de la PC | `.env` | no (plantilla `.env.example`) |
| Variables y token de Telegram del VPS | `~/work-finder/.env` (permisos 600) | no (plantilla `servidor/.env.example`) |
| Clave ssh del radar | `%USERPROFILE%\.ssh\work_finder_ed25519` | no |
| Análisis personales | `docs/private/` | no |

La IP del VPS va solo en `.env` (`WF_VPS`); la documentación usa `$VPS` / `deploy@IP_DEL_VPS`.

## 9. Riesgos y mitigaciones

| Riesgo | Mitigación |
|---|---|
| Una fuente se satura o bloquea | intervalo propio por fuente, backoff ante errores, respeta los límites que pide cada API |
| La IA cuelga la PC o compite con un juego | guardián con tope de VRAM/RAM, sin GPU en partida |
| El script del VPS molesta al bot de trading que corre ahí | stdlib, `nice`, `timeout 300`, `RLIMIT_AS` 300 MB, una pasada y termina |
| Ofertas de estafa | `filtro.excluido` (señales de estafa) + regla dura en la IA |
| La ventana tapa algo importante | se minimiza; no aparece durante una partida; "Recordarme en 1 h" |

## 10. Lo que este documento no cubre

Cómo se instala y se opera: [MANUAL.md](MANUAL.md). Qué falta: [ROADMAP.md](ROADMAP.md). Lo que
ya mordió: [PITFALLS.md](PITFALLS.md). Por qué se eligió cada cosa: [decisions/](decisions/).
