# Manual

> **Para:** quien usa u opera (Augusto) · **Clase:** VIVO · **Revisado:** 29/12/2026
> **Responde:** ¿cómo se instala, se despliega, se usa, se revisa y se apaga work_finder?

## Índice

1. Qué es
2. Cómo se usa
3. Puesta en marcha (una sola vez)
4. Operación del día a día
5. Apagar todo
6. Cuando algo falla
7. Lo que no hay que hacer

## 1. Qué es

Probá `uv run python radar.py demo` antes de configurar el perfil. Es una simulación en consola y no contacta al VPS.

El **radar** busca ofertas remotas de media jornada que encajan con el perfil y abre una ventana
grande, encima de todo, con un botón directo a la oferta. Corre solo: cada 10 minutos, el VPS revisa cuáles de las seis
fuentes ya se pueden consultar. La PC trae las novedades cada minuto, las evalúa con IA local
y muestra la ventana. Cómo decide: [ARCHITECTURE.md §5](ARCHITECTURE.md#5-reglas-del-radar).

El **bot clásico** (`main.py`) es una búsqueda a demanda en las mismas bolsas públicas que puntúa
con IA y redacta cartas de presentación y mensajes para reclutadores. El envío es manual.
Las búsquedas y la calibración comparten una copia local de cada fuente en `data/feeds/`.
Si repetís la búsqueda antes de que venza su intervalo, se vuelven a filtrar esas ofertas.

## 2. Cómo se usa

### La ventana

Muestra puesto, empresa, ubicación, contrato, fuente, hace cuánto se publicó, jornada, puntaje y motivos.
Unos segundos después aparece un resumen en español (qué harías, horario, contrato y sueldo); con la PC
ocupada puede tardar varios minutos. "Revisalo en el aviso" quiere decir que hay un dato, pero la IA no lo
copió bien. Botones:

- **Abrir oferta**: la abre en Chrome y la marca como vista.
- **Más info**: abre la opinión de la IA, el desglose del puntaje y el aviso completo, sin salir de la ventana.
- **Copiar mensaje**: se habilita cuando la IA terminó la nota para el reclutador.
- **No me interesa**: pide un motivo opcional (no encaja / sueldo / empresa / estafa / otro).
- **Recordarme en 1 h**.
- **Minimizar** (arriba a la derecha): la deja en la barra de tareas. Vuelve sola si entra otra oferta.

Varias ofertas van en una sola ventana. Se cierra cuando se atendieron todas.

### Comandos del radar

```bash
uv run python radar.py ciclo              # lo que corre la tarea cada minuto
uv run python radar.py calibrar           # pipeline completo sobre una muestra real, sin ventanas → exports/
uv run python radar.py lista              # ofertas en la lista (sin ventana)
uv run python radar.py estado             # cola, ventanas de hoy, lo aprendido, guardián
uv run python radar.py exportar-filtro    # data/radar/filtro.json para el VPS
```

`estado` imprime el destino `WF_VPS` (con la IP): no pegues su salida en documentos versionados.

Probar la ventana sin mostrarla: `powershell -STA -File pc\ventana.ps1 -CapturaPng captura.png`
(datos de ejemplo; `-ConMotivos` dibuja el panel de motivos y `-ConDetalle`, el de "Más info"; `-Datos carpeta` usa un `ventana.json`
real). `-Demo` la muestra con datos de ejemplo (Esc la cierra).

### Comandos del bot clásico

```bash
uv run python main.py search              # API/RSS + puntaje + cover letters (make run)
uv run python main.py results [--all]     # tabla de recomendados (o todos)
uv run python main.py show 1              # cover letter + mensaje del empleo #1
uv run python main.py export              # vuelca a exports/empleos_AAAA-MM-DD.md
uv run python main.py mark 1 applied      # found/analyzed/applied/interview/rejected/discarded
```

En Windows, si otro entorno virtual está activo, antes: `$env:VIRTUAL_ENV=$null`.

## 3. Puesta en marcha (una sola vez)

### 3.1 PC

```powershell
uv sync                                               # dependencias (make install)
Copy-Item config\profile.example.yaml config\profile.yaml   # completar con tus datos
Copy-Item .env.example .env                           # elegir backend; WF_* del radar
```

El perfil del radar es `config/perfil_match.yaml` (lo arma otro proceso; si no está, el radar usa
`config/profile.yaml`). La IA local es Ollama con el modelo de `WF_MODELO`.

### 3.2 VPS

`$VPS` es `usuario@IP` del VPS; la misma línea va en `.env` como `WF_VPS=...`. Sin ella el radar no
consulta el VPS.

```powershell
$VPS = "deploy@IP_DEL_VPS"

# 1. Clave propia para el radar (sin contraseña: la usa la tarea programada)
ssh-keygen -t ed25519 -f "$env:USERPROFILE\.ssh\work_finder_ed25519" -N '""' -C work-finder-radar

# 2. Copiar el script al VPS
ssh $VPS "mkdir -p ~/work-finder && chmod 700 ~/work-finder"
scp servidor\work_finder_vps.py servidor\filtro.py servidor\.env.example "${VPS}:~/work-finder/"

# 3. Filtro armado desde el perfil (palabras clave, exclusiones, palabras fuertes para Telegram)
uv run python radar.py exportar-filtro
scp data\radar\filtro.json "${VPS}:~/work-finder/filtro.json"

# 4. Primera pasada a mano y ver qué devuelve
ssh $VPS "python3 ~/work-finder/work_finder_vps.py revisar && python3 ~/work-finder/work_finder_vps.py estado | head -c 600"
```

En el VPS (`ssh $VPS`):

```bash
# 5. Cron cada 10 min (cada fuente respeta su propio intervalo)
crontab -e
*/10 * * * * cd /home/deploy/work-finder && nice -n 15 timeout 300 /usr/bin/python3 work_finder_vps.py revisar >/dev/null 2>&1

# 6. Autorizar la clave de la PC, forzada a un solo comando (una línea en ~/.ssh/authorized_keys)
restrict,command="/usr/bin/python3 /home/deploy/work-finder/work_finder_vps.py ssh" ssh-ed25519 AAAA...(work_finder_ed25519.pub) work-finder-radar
```

`restrict` no da consola, túneles ni reenvíos: con esa clave la PC solo puede pedir
`pendientes`/`estado` y `entregado N`.

### 3.3 Telegram (opcional, hoy sin configurar)

Bot **propio** creado con @BotFather (no el del bot de trading: el radar lee los botones con
`getUpdates`). En el VPS:

```bash
cp ~/work-finder/.env.example ~/work-finder/.env && chmod 600 ~/work-finder/.env && nano ~/work-finder/.env
python3 ~/work-finder/work_finder_vps.py probar-telegram
```

### 3.4 Activar la tarea de la PC

```powershell
uv run python radar.py ciclo                                    # una vuelta a mano: mirar logs\app.log
powershell -ExecutionPolicy Bypass -File pc\instalar_tarea.ps1   # tarea cada minuto + al iniciar sesión
```

## 4. Operación del día a día

- **¿Anda?** `uv run python radar.py estado`: ventanas de hoy, destinos y lo que decidiría
  el guardián ahora.
- **Registro:** `logs/app.log` en la PC; `~/work-finder/radar.log` en el VPS.
- **Cambió el perfil:** `radar.py exportar-filtro` y volver a copiar `filtro.json` al VPS.
- **Cambió `servidor/*.py`:** volver a copiar `work_finder_vps.py` y `filtro.py` al VPS (el VPS no
  tiene git).
- **Calibrar:** `radar.py calibrar` sobre una muestra real; el reporte queda en `exports/`.

## 5. Apagar todo

```powershell
# PC: sacar la tarea (el radar deja de correr; los datos de data/radar/ quedan)
Unregister-ScheduledTask -TaskName 'Work Finder Radar' -Confirm:$false
# Pausarla sin borrarla:
Disable-ScheduledTask -TaskName 'Work Finder Radar'     # Enable-ScheduledTask para volver
```

En el VPS:

1. `crontab -e` y borrar la línea de `work_finder_vps.py`.
2. Borrar la línea de la clave `work-finder-radar` en `~/.ssh/authorized_keys`.
3. `rm -r ~/work-finder` (cola, filtro, `.env` de Telegram y log).

Para cortar solo el VPS desde la PC sin tocar el servidor: dejar `WF_VPS=` vacío en `.env`.

## 6. Cuando algo falla

| Síntoma | Qué hacer |
|---|---|
| No aparece ninguna ventana | `radar.py estado`: ¿hay ofertas en `lista`/`descartada`? Con criterios estrictos, 0 ventanas en un día es normal (ver ROADMAP, recalibrar umbral). ¿Partida en curso? |
| `VPS: ssh falló` en el log | Probar `ssh -i $env:USERPROFILE\.ssh\work_finder_ed25519 $VPS pendientes`. Revisar la línea de `authorized_keys`. |
| La IA nunca corre (`sin_recursos`) | `radar.py estado` → `guardian.motivo`. ¿Ollama levantado? ¿Está el modelo de `WF_MODELO`? |
| Acentos rotos en la ventana | El `.ps1` perdió el BOM (`uv run pytest tests/test_pc_scripts.py`). |

## 7. Lo que no hay que hacer

- No bajar los intervalos de las fuentes por debajo de lo que pide cada API.
- No reusar el token de Telegram ni la clave de DeepSeek del bot de trading.
- No mover `data/`, `config/`, `pc/` ni `servidor/`: la tarea programada corre desde esta carpeta.
