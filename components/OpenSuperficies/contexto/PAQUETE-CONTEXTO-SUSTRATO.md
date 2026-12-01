<!-- PAQUETE-CONTEXTO destilado · FASE 0 · campana opensuperficies-v1 -->
<!-- origen: PLAN_ESTRATEGICO_DOCKER_XPRA_PERPLEXITY_DEFINITIVO.md sha256 2f99ca4028d6a16ef78346f109e5fb38393e545183c9ffca9a2a50ecab276539 -->
<!-- emitido: 2026-09-10 por opus5-metaorquestador · destilacion, no copia -->

# PAQUETE DE CONTEXTO · SUSTRATO (LA CAPSULA)

## 0 · Que es esto y a quien sirve

El plano arquitectonico mide **30487 tokens o200k [MEASURED]** y por eso NO viaja entero en ningun
sobre de unidad: el techo del taller es 12000. Este paquete es la mitad del plano que trata de **lo
que vive DENTRO del contenedor**, destilada por debajo del techo. Su gemelo,
`PAQUETE-CONTEXTO-MOTOR.md`, trata de **lo que conduce el contenedor desde fuera**.

| sirve a | que saca de aqui |
|---|---|
| `U-00` | Dockerfile literal, ENV de cuarentena, usuario uid-agnostico, R-01, R-06, R-10, R-11, R-12 |
| `U-01` | `entrypoint.sh` literal: flock, `purge_locks`, `evict_cache`, layout del perfil |
| `U-02` | `launch-chromium.sh` y `xpra-layer.sh` literales, R-05, R-07, R-09, rasterizacion |
| `U-03` | `verify-quarantine.sh` literal de 13 puertas y la captura de la linea base de `:1` |
| `U-12` | techos de capacidad, invocacion de arranque y la regla dura de montajes prohibidos |

Lo que NO esta aqui: el CLI de host, el contrato de superficie, el motor CDP, los umbrales de
cosecha y los codigos de salida, todos en `PAQUETE-CONTEXTO-MOTOR.md`. La hoja de ruta del plano
tampoco viaja: la sustituye el grafo Q6 del PLAN, que es el que manda.

## 1 · Rebase de rutas y de nombres (NORMATIVO)

El plano se escribio contra `OpenFresnel`. Esta campana construye un repositorio autonomo (DEC-8).
Toda ruta del plano se reescribe asi antes de teclearla. Escribir fuera de estos dos arboles es
frontera prohibida (Q9) y obliga a PARAR y registrar.

| en el plano | en esta campana |
|---|---|
| `OpenFresnel/docker/Dockerfile.browser-arm64` | `OpenSuperficies/docker/Dockerfile.browser-arm64` |
| `OpenFresnel/docker/entrypoint.sh` | `OpenSuperficies/docker/entrypoint.sh` |
| `OpenFresnel/docker/launch-chromium.sh` | `OpenSuperficies/docker/launch-chromium.sh` |
| `OpenFresnel/docker/xpra-layer.sh` | `OpenSuperficies/docker/xpra-layer.sh` |
| `OpenFresnel/docker/verify-quarantine.sh` | `OpenSuperficies/docker/verify-quarantine.sh` |
| imagen `opennewton-browser-arm64:1.0.0` | imagen `opensuperficies-browser-arm64:1.0.0` |
| `OpenFresnel/staging/superficies/<inst>/` | `OpenSuperficies/staging/superficies/<inst>/` · **D-F0-02** |
| `/tmp/xpra-surface-<inst>/`, `/tmp/display1-baseline.txt` | identicos: estado efimero, sancionado por INV-1 |

⛔ **D-F0-02 declarada:** `staging/` es un DECIMO directorio que el PLAN no enumera. Se elige por ser
la opcion mas conservadora frente a la frontera de Q9: los perfiles, los adjuntos y la cosecha son
estado de ejecucion, no artefactos, y quedan FUERA del inventario de U-10 y FUERA del censo de INV-7.
Registrado como `BLQ-F0-01`. El nombre del contenedor y de la red sigue siendo `newton-srf-<inst>`
porque INV-3 lo audita literalmente con `pgrep -c -f newton-srf`.

## 2 · Las correcciones medidas al corpus (leer antes de teclear una linea)

Catorce de las quince del plano; la quince (R-15, pines de dos guias re-anclados) viaja en el
paquete MOTOR, que es quien las cita. Cinco de ellas ROMPEN la build o el gate tal y como esta
escrito el corpus. Medidas el 2026-09-10
sobre este host y sobre una imagen `debian:12-slim` arm64 real [MEASURED].

| id | lo que dice el corpus | veredicto medido | correccion vinculante |
|---|---|---|---|
| `R-01` | `apt-get install ... xpra xpra-html5` | **ROMPE LA BUILD**: en bookworm arm64 `xpra-html5` tiene `Candidate: ABSENT`; el cliente HTML5 ya viaja dentro de `xpra` 3.1.3-0.1 en `/usr/share/xpra/www/index.html` | quitar `xpra-html5` de la linea de `apt-get` |
| `R-02` | `?read-only=yes` deja el visor en solo lectura | **INERTE**: el cliente HTML5 3.1.x no lee ese parametro; `server_readonly` sale de `hello["readonly"]` (`Client.js:1778`, `server_core.py:1938`) | readonly es **del servidor**: `xpra ... --readonly=yes`, conmutado reciclando la capa xpra |
| `R-03` | `keyboard=`, `toolbar_position=` en la URL | **INERTES**: solo existen los 41 parametros censados en §4 | usar solo los parametros medidos; la puerta de puntero se hace por overlay |
| `R-04` | `--compress=1` significa lz4 | **VALIDO pero mal explicado**: `replace_option("--compress","--compression_level")` (`parsing.py:829`) es el nivel 0-9 | conservar `--compress=1`; el compresor se elige con `--compressors=lz4` |
| `R-05` | CDP a `127.0.0.1` dentro mas `-p 127.0.0.1:922N:9222` | **INALCANZABLE**: bind a loopback dentro del contenedor mas puerto publicado da `curl` 000; bind `0.0.0.0` da 200 | `--remote-debugging-address=0.0.0.0` **y** una red bridge propia por instancia |
| `R-06` | el gate del entorno usa `docker exec ... env` | **GATE IMPOSIBLE**: `docker exec` solo ve el ENV de la IMAGEN; los `export` del entrypoint son invisibles | declarar las variables de cuarentena como `ENV` del Dockerfile |
| `R-07` | `--start-child=...` mas `--exit-with-children=yes` | **INCOMPATIBLE** con el conmutador en caliente: reciclar xpra mataria Chromium | Chromium lo arranca el entrypoint; xpra corre con `--use-display --exit-with-children=no` |
| `R-08` | `xpra control ... readonly` conmuta en caliente | **NO EXISTE** ese comando de control en 3.1.5 (censo de `ArgsControlCommand`) | conmutar reciclando **solo** la capa xpra |
| `R-09` | esperar a `/tmp/.X11-unix/X100` tras `Xvfb -nolisten unix` | **CUELGUE INFINITO**: con `-nolisten unix` el display es alcanzable por socket abstracto y el fichero NO se crea | mantener `-nolisten unix` y sondear SIEMPRE con `xdpyinfo`, jamas con `-e` sobre el socket |
| `R-10` | `--user "$(id -u):$(id -g)"` con `USER tenant` 10001 | **CONFLICTO** de propiedad sobre los bind mounts del operador (uid 1000) | imagen uid-agnostica: `USER 10001` por defecto, todo lo escribible en gid 0 con `g+rwX` |
| `R-11` | `--disable-gpu` en el Chromium del entrypoint | **CONTRADICE** al runbook: elimina la pila GL entera | eliminar `--disable-gpu` |
| `R-12` | `mkdir /tmp/.X11-unix && chmod 1777` en la imagen | **INNECESARIO Y CONTRAINDICADO** con `-nolisten unix`: fabrica la forma exacta del path que el gate G prohibe | eliminar |
| `R-13` | `--remote-allow-origins=*` | **PRESCINDIBLE**: solo hace falta si el cliente manda cabecera `Origin`, y el motor CDP crudo no la manda | eliminar |
| `R-14` | `--restart unless-stopped` | **PELIGROSO**: resucita un contenedor tras una brecha de cuarentena sin re-auditar | eliminar; el arranque es siempre explicito y auditado |

## 3 · Constantes medidas del sustrato [MEASURED 2026-09-10]

| clave | valor | comando que lo mide |
|---|---|---|
| `HOST_ARCH` / `KERNEL` | `aarch64` / `6.17.0-1018-nvidia` | `uname -m`, `uname -r` |
| `CPU_CORES` / `RAM` / `DOCKER` | 20 / 121 GiB (78 libres) / 29.2.1 cgroup v2 | `nproc`, `free -g`, `docker info` |
| `XPRA_HOST` / `XPRA_CONTENEDOR` | 3.1.5 / 3.1.3-0.1 (bookworm arm64) | `xpra --version`, `apt-cache policy xpra` |
| `XPRA_HTML5_EN_PAQUETE` | si: `/usr/share/xpra/www/index.html` | instalacion real en `debian:12-slim` |
| `CHROMIUM_CONTENEDOR` | 152.0.7977.82-1~deb12u1 | `apt-cache policy chromium` |
| `XVFB_NOLISTEN_UNIX_ALCANZABLE` | si, y sin fichero de socket | `Xvfb :198` mas `xdpyinfo` |
| `CDP_BIND_LOOPBACK_PUBLICADO` | **inalcanzable**: curl 000 contra 200 | dos contenedores de prueba |
| `RED_PROPIA_AISLA` | si: timeout contra 200 | bridge por defecto contra red de usuario |
| `DOCKER_EXEC_VE_SOLO_ENV_IMAGEN` | si | imagen de prueba con `ENV` mas `export` |

⚠️ Perecedero: los candidatos de paquete de bookworm arm64 caducan a los **30 dias** desde el
2026-09-10. Se re-miden con `apt-cache policy` dentro de `debian:12-slim`, jamas de memoria.

## 4 · Frontera de loopback, red por instancia y conmutador en caliente

Una instancia es **una capsula hermetica** que contiene toda su pila grafica: Xvfb, gestor de
ventanas, navegador y capa de streaming. El host no presta ni un socket X11, ni un bus, ni un portal.

| puerto host | puerto contenedor | protocolo | consumidor | autenticacion |
|---|---|---|---|---|
| `127.0.0.1:1002N` (10020-10099) | `10000` | WebSocket mas HTTP del cliente HTML5 | navegador del operador | ninguna (loopback mas red propia) |
| `127.0.0.1:922M` (9220-9299) | `9222` | CDP sobre WebSocket | el motor | **NINGUNA: quien lo alcanza controla el navegador y roba las cookies** [CITED] |

Mitigacion obligatoria del puerto CDP sin autenticacion (R-05): **una red bridge de usuario por
instancia**. Medido: un contenedor del bridge por defecto NO alcanza a un contenedor de una red de
usuario (timeout); un hermano de la misma red si (200). Por tanto: una red, un contenedor, cero
hermanos.

**Conmutador en caliente** (resuelve R-02 y R-08). Matar la capa xpra NO mata Xvfb ni Chromium, y
las tres razones estan medidas en el codigo de 3.1.5 [MEASURED]: con `--use-display` el servidor
calcula `clobber=2` y no arranca el Xvfb (`scripts/server.py:377-378`); `init_display_pid(0)` deja
`display_pid=0` cuando nadie escribio `_XPRA_SERVER_PID` en la raiz X11, con lo que `kill_display()`
es un no-op (`x11/x11_server_base.py:75-99`); y con clobber tampoco arranca D-Bus (`server.py:788`).

La sesion, las cookies y el streaming en curso sobreviven al reciclado. Coste de la conmutacion:
[TARGET] menor o igual a 2,0 s de parpadeo del visor, cero perdida de estado del inquilino.

**URL canonica del visor** (16 parametros de cadena y 25 booleanos censados sobre el binario; listas
identicas en host 3.1.5 y contenedor 3.1.3 [MEASURED]):

```
http://127.0.0.1:${XPRA_PORT}/?floating_menu=yes&clipboard=no&printing=no&file_transfer=no&sound=no&video=no&reconnect=yes&steal=yes&autohide=yes
```

NO EXISTEN como parametros de URL: `read-only`, `readonly`, `keyboard`, `toolbar_position`.
`clipboard=no` no es cosmetica: un visor que sincroniza portapapeles le pisa el texto al automatizador.

## 5 · `docker/Dockerfile.browser-arm64` (literal normativo · U-00)

Candidatos del canal bookworm arm64 verificados [MEASURED 2026-09-10]: `chromium` y
`chromium-sandbox` 152.0.7977.82-1~deb12u1, `xpra` 3.1.3-0.1, `xvfb` 2:21.1.7-3+deb12u13,
`openbox` 3.6.1-10, `libgl1-mesa-dri` 22.3.6-1+deb12u2. El resto de la lista se re-mide con
`apt-cache policy` si la build falla: el candidato caduca a los 30 dias.

```dockerfile
# syntax=docker/dockerfile:1
FROM debian:12-slim

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8

# R-01: NO existe el paquete `xpra-html5` en bookworm; el cliente HTML5 viaja
# dentro de `xpra` (/usr/share/xpra/www/index.html). Verificado en bookworm arm64.
RUN apt-get update && apt-get install -y --no-install-recommends \
      xvfb openbox fluxbox xpra \
      chromium chromium-sandbox \
      mesa-utils libgl1-mesa-dri libglx-mesa0 \
      x11-utils x11-xserver-utils xdotool \
      python3 python3-lz4 python3-pil libjpeg62-turbo \
      fonts-dejavu-core fonts-liberation ca-certificates \
      procps psmisc strace curl \
 && rm -rf /var/lib/apt/lists/*

# Ausencias deliberadas: dbus, dbus-x11, xdg-desktop-portal*, pulseaudio, cups.
# Su ausencia ES el contrato de aislamiento, no una optimizacion.

# ---------------------------------------------------------------------------
# R-06: las variables de cuarentena van en ENV de la IMAGEN, no solo exportadas
# por el entrypoint: `docker exec ... env` solo ve el ENV de la imagen, asi que el
# gate H del auditor es imposible de pasar si viven unicamente en el entrypoint.
# ---------------------------------------------------------------------------
ENV DBUS_SESSION_BUS_ADDRESS="disabled:" \
    DBUS_SYSTEM_BUS_ADDRESS="disabled:" \
    XDG_RUNTIME_DIR="/run/newton-tenant" \
    XDG_CURRENT_DESKTOP="" \
    XDG_SESSION_TYPE="x11" \
    GTK_USE_PORTAL=0 \
    GDK_BACKEND=x11 \
    QT_QPA_PLATFORM=xcb \
    NO_AT_BRIDGE=1 \
    GIO_USE_VFS=local \
    DISPLAY=":100" \
    LIBGL_ALWAYS_SOFTWARE=1 \
    GALLIUM_DRIVER=llvmpipe \
    LP_NUM_THREADS=4

# ---------------------------------------------------------------------------
# R-10: imagen UID-AGNOSTICA. El default es el tenant 10001 exigido por el
# mandato, pero todo lo escribible pertenece al gid 0 con g+rwX, de modo que el
# wrapper del host puede pasar `--user "$(id -u):$(id -g)"` y seguir escribiendo
# en los bind mounts del operador (uid 1000) sin sudo y sin chown.
# ---------------------------------------------------------------------------
RUN useradd -m -u 10001 -g 0 -s /bin/bash tenant \
 && mkdir -p /run/newton-tenant /uploads /cosecha /data/profile /home/tenant \
 && chown -R 10001:0 /run/newton-tenant /uploads /cosecha /data /home/tenant \
 && chmod -R g+rwX  /run/newton-tenant /uploads /cosecha /data /home/tenant \
 && chmod 0700 /run/newton-tenant

COPY entrypoint.sh        /usr/local/bin/entrypoint.sh
COPY launch-chromium.sh   /usr/local/bin/launch-chromium.sh
COPY xpra-layer.sh        /usr/local/bin/xpra-layer.sh
RUN chmod 0755 /usr/local/bin/entrypoint.sh \
               /usr/local/bin/launch-chromium.sh \
               /usr/local/bin/xpra-layer.sh

ENV HOME=/home/tenant
USER 10001:0
WORKDIR /home/tenant
EXPOSE 10000 9222
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
```

⛔ **D-U00-01 declarada:** en la ola 0 los tres scripts que copia el bloque `COPY` son recursos de
U-01 y U-02 en el grafo Q6 y NO EXISTEN. Un `COPY` sobre fichero ausente aborta la build y U-00
declara dependencias vacias. Por eso U-00 escribe esas seis lineas mas el `ENTRYPOINT` **comentadas
y verbatim** dentro de un bloque rotulado `BLOQUE U-02`, y **U-02 las descomenta, jamas las
reescribe**. Consecuencia medible: la imagen de U-00 no declara `ENTRYPOINT` y su oraculo invoca
`docker run --rm --entrypoint ...` de forma explicita.

⛔ **D-U00-02 declarada:** Q7 U-00 pide "13 de 13" variables de cuarentena y el bloque `ENV` de
arriba tiene **catorce** asignaciones contadas una a una [MEASURED]. Cual queda fuera de la cuenta
de trece es AUSENTE en el corpus y no se inventa: el gate verifica el **superconjunto de catorce**.

## 6 · `docker/entrypoint.sh` (PID 1 · literal normativo · U-01 y U-02)

Fusiona el escritor unico (flock, `purge_locks`, `evict_cache`) con la pila grafica, corrigiendo
R-05, R-07 y R-09.

```bash
#!/usr/bin/env bash
# PID 1 de una capsula Topologia B: cuarentena, escritor unico, display, WM,
# navegador y capa xpra reciclable. Linux aarch64.
#
#   /data/profile  <- bind mount de <base>/perfil
#   /uploads       <- bind mount de <base>/uploads (adjuntos, solo lectura util)
#   /cosecha       <- bind mount de <base>/cosecha (salida)
#
# Invariantes:
#   * exactamente un Chromium por user-data-dir, siempre;
#   * los Singleton* de un SIGKILL/OOM se purgan ANTES de arrancar;
#   * las caches se evictan mientras cookies/LocalStorage sobreviven;
#   * matar la capa xpra NO mata Xvfb ni Chromium (conmutador en caliente);
#   * 0 huerfanos tras el teardown.
set -Eeuo pipefail

DISPLAY_NUM="${DISPLAY_NUM:-100}"
GEOMETRY="${GEOMETRY:-1280x900x24}"
WM="${WM:-openbox}"
START_URL="${START_URL:-about:blank}"
PROFILE_ROOT="${PROFILE_ROOT:-/data/profile}"
PROFILE_MODE="${PROFILE_MODE:-persistent}"
CDP_PORT="${CDP_PORT:-9222}"
XPRA_BIND_PORT="${XPRA_BIND_PORT:-10000}"
XPRA_READONLY="${XPRA_READONLY:-yes}"
CACHE_BUDGET_MB="${CACHE_BUDGET_MB:-512}"
LOCKDIR="$PROFILE_ROOT/.orchestrator"

log() { printf '[entrypoint %s] %s\n' "$(date -Is)" "$*" >&2; }

# --- 1. Cuarentena: reafirmada aqui aunque ya venga del ENV de la imagen ------
# 'disabled:' y no "sin definir": GTK autolanza un bus cuando la variable falta.
export DBUS_SESSION_BUS_ADDRESS="disabled:" DBUS_SYSTEM_BUS_ADDRESS="disabled:"
export XDG_RUNTIME_DIR="/run/newton-tenant" XDG_CURRENT_DESKTOP="" XDG_SESSION_TYPE="x11"
export GTK_USE_PORTAL=0 GDK_BACKEND=x11 QT_QPA_PLATFORM=xcb NO_AT_BRIDGE=1 GIO_USE_VFS=local
export LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe LP_NUM_THREADS="${LP_NUM_THREADS:-4}"
export DISPLAY=":${DISPLAY_NUM}"
mkdir -p "$XDG_RUNTIME_DIR" && chmod 0700 "$XDG_RUNTIME_DIR" || true

# --- 2. Layout del perfil ----------------------------------------------------
mkdir -p "$PROFILE_ROOT/persistent" "$PROFILE_ROOT/scratch" "$LOCKDIR"
if [[ "$PROFILE_MODE" == "ephemeral" ]]; then
  RUN_ID="${RUN_ID:-$(cat /proc/sys/kernel/random/uuid)}"
  USER_DATA_DIR="$PROFILE_ROOT/scratch/$RUN_ID"
  mkdir -p "$USER_DATA_DIR"
  if [[ -n "${SEED_FROM_PERSISTENT:-}" ]]; then
    for rel in "Default/Cookies" "Default/Cookies-journal" "Default/Local Storage" "Local State"; do
      src="$PROFILE_ROOT/persistent/$rel"; [[ -e "$src" ]] || continue
      mkdir -p "$USER_DATA_DIR/$(dirname "$rel")"; cp -a "$src" "$USER_DATA_DIR/$rel"
    done
    log "perfil sembrado desde persistent/ (solo cookies y estado de sesion)"
  fi
  trap 'rm -rf --one-file-system "$USER_DATA_DIR"' EXIT
else
  USER_DATA_DIR="$PROFILE_ROOT/persistent"
fi

# --- 3. Escritor unico: la garantia real, no el SingletonLock de Chromium -----
exec 9>"$LOCKDIR/profile.flock"
if ! flock -n 9; then
  log "FATAL: el perfil $USER_DATA_DIR ya lo sostiene otro contenedor vivo"
  exit 69
fi
echo "$$" > "$LOCKDIR/last-pid" || true

# --- 4. Purga de locks residuales (SIGKILL / OOM) ----------------------------
purge_locks() {
  local d="$1" removed=0
  for f in SingletonLock SingletonSocket SingletonCookie; do
    if [[ -L "$d/$f" || -e "$d/$f" ]]; then rm -f "$d/$f" && removed=1; fi
  done
  find "$d" -maxdepth 4 -type f \( -name 'LOCK' -o -name 'lockfile' -o -name '*.lock' \) \
       -delete 2>/dev/null || true
  for lsf in "$d/Local State" "$d/Default/Preferences"; do
    [[ -f "$lsf" ]] || continue
    python3 - "$lsf" <<'PY' 2>/dev/null || true
import json,sys
p=sys.argv[1]
try:
    d=json.load(open(p))
except Exception:
    sys.exit(0)
prof=d.get("profile",{})
prof["exit_type"]="Normal"; prof["exited_cleanly"]=True
d["profile"]=prof
json.dump(d,open(p,"w"))
PY
  done
  [[ $removed -eq 1 ]] && log "purgados Singleton* residuales en $d"
  return 0
}
purge_locks "$USER_DATA_DIR"

# --- 5. Eviction selectiva de cache ------------------------------------------
# NUNCA se tocan: Cookies*, Local Storage, Session Storage, IndexedDB,
# Local State, Login Data, Preferences.
evict_cache() {
  local d="$1" used
  used=$(du -sm "$d" 2>/dev/null | cut -f1 || echo 0)
  if (( used > CACHE_BUDGET_MB )); then
    log "perfil en ${used}MB > ${CACHE_BUDGET_MB}MB: evictando caches"
    rm -rf --one-file-system \
      "$d/Default/Cache" "$d/Default/Code Cache" \
      "$d/Default/Service Worker/CacheStorage" "$d/Default/Service Worker/ScriptCache" \
      "$d/Default/GPUCache" "$d/GrShaderCache" "$d/ShaderCache" \
      "$d/GraphiteDawnCache" "$d/component_crx_cache" \
      "$d/Default/DawnGraphiteCache" "$d/Default/DawnWebGPUCache" \
      "$d/Default/optimization_guide_model_and_features_store" \
      2>/dev/null || true
  fi
}
evict_cache "$USER_DATA_DIR"

# --- 6. Display virtual ------------------------------------------------------
# R-09: con -nolisten unix NO nace /tmp/.X11-unix/X${N} y el display sigue siendo
# alcanzable por socket abstracto. Sondear con xdpyinfo, jamas con -e sobre el socket.
Xvfb ":${DISPLAY_NUM}" -screen 0 "${GEOMETRY}" \
  -nolisten tcp -nolisten unix \
  -dpi 96 -ac +extension GLX +extension RANDR +render -noreset &
XVFB_PID=$!
for _ in $(seq 1 100); do
  xdpyinfo -display ":${DISPLAY_NUM}" >/dev/null 2>&1 && break
  sleep 0.05
done
xdpyinfo -display ":${DISPLAY_NUM}" >/dev/null 2>&1 || { log "FATAL: :${DISPLAY_NUM} no acepta conexiones"; exit 3; }
log "Xvfb listo en :${DISPLAY_NUM} (${GEOMETRY}) pid=${XVFB_PID}"

xsetroot -solid '#101014' 2>/dev/null || true
"${WM}" & WM_PID=$!

# --- 7. Chromium: hijo del entrypoint, NUNCA de xpra (R-07) ------------------
CHROME_LOG="/tmp/chromium.log"
USER_DATA_DIR="$USER_DATA_DIR" CDP_PORT="$CDP_PORT" \
  setsid /usr/local/bin/launch-chromium.sh "${START_URL}" >"$CHROME_LOG" 2>&1 &
CHROME_SH_PID=$!
# El pid util se resuelve POR EFECTO leyendo /proc, jamas con $! tras un setsid.
CHROME_PID=""
for _ in $(seq 1 100); do
  CHROME_PID=$(pgrep -n -f "remote-debugging-port=${CDP_PORT}" || true)
  [[ -n "$CHROME_PID" ]] && break
  sleep 0.1
done
[[ -n "$CHROME_PID" ]] || { log "FATAL: Chromium no aparecio en /proc"; exit 3; }
CHROME_PGID=$(ps -o pgid= -p "$CHROME_PID" | tr -d ' ')
log "chromium pid=${CHROME_PID} pgid=${CHROME_PGID} cdp=0.0.0.0:${CDP_PORT} perfil=${USER_DATA_DIR}"

# --- 8. Capa xpra: reciclable, no duena de nada ------------------------------
XPRA_PIDFILE="/tmp/xpra-layer.pid"
XPRA_READONLY="$XPRA_READONLY" DISPLAY_NUM="$DISPLAY_NUM" XPRA_BIND_PORT="$XPRA_BIND_PORT" \
  /usr/local/bin/xpra-layer.sh start
log "capa xpra arriba en 0.0.0.0:${XPRA_BIND_PORT} readonly=${XPRA_READONLY}"

# --- 9. Teardown: matar el GRUPO y despues limpiar, nunca al reves -----------
shutdown() {
  log "apagando"
  /usr/local/bin/xpra-layer.sh stop || true
  kill -TERM "-${CHROME_PGID}" 2>/dev/null || true
  for _ in $(seq 1 30); do kill -0 "$CHROME_PID" 2>/dev/null || break; sleep 0.5; done
  kill -KILL "-${CHROME_PGID}" 2>/dev/null || true
  kill -TERM "$WM_PID" "$XVFB_PID" 2>/dev/null || true
  sleep 0.3
  kill -KILL "$WM_PID" "$XVFB_PID" 2>/dev/null || true
  purge_locks "$USER_DATA_DIR"
  evict_cache "$USER_DATA_DIR"
  log "apagado completo"
}
trap shutdown TERM INT

# PID 1 vigila a Chromium: si el navegador muere, la capsula muere.
while kill -0 "$CHROME_PID" 2>/dev/null; do sleep 2; done
log "chromium termino; cerrando capsula"
shutdown
exit 0
```

## 7 · `docker/launch-chromium.sh` (literal normativo · U-02)

```bash
#!/usr/bin/env bash
set -euo pipefail
URL="${1:-about:blank}"
USER_DATA_DIR="${USER_DATA_DIR:-/data/profile/persistent}"
CDP_PORT="${CDP_PORT:-9222}"
CACHE_BUDGET_MB="${CACHE_BUDGET_MB:-512}"
WINDOW_SIZE="${WINDOW_SIZE:-1280,900}"

# --use-angle=gl ata ANGLE a Mesa llvmpipe: ~49% menos CPU que SwANGLE bajo
# WebGL2 con Xvfb headed [CITED].
# --disable-gpu esta DELIBERADAMENTE AUSENTE (R-11): elimina la pila GL entera.
# --disable-dev-shm-usage esta DELIBERADAMENTE AUSENTE: se resuelve con --shm-size=2gb.
# --remote-debugging-address=0.0.0.0 es OBLIGATORIO (R-05): un bind a 127.0.0.1
# dentro del contenedor es INALCANZABLE desde el puerto publicado (medido: 000).
# El aislamiento lo da la red bridge propia mas la publicacion solo a loopback.
# --user-data-dir explicito NO es opcional: desde Chrome 136 los switches contra
# el directorio por defecto se ignoran y CDP no acepta la conexion [CITED];
# la imagen trae Chromium 152 [MEASURED].
# --no-sandbox es obligado aqui: con --cap-drop=ALL y no-new-privileges el
# sandbox setuid no puede elevar. La frontera de seguridad es el contenedor.
exec chromium \
  --user-data-dir="${USER_DATA_DIR}" \
  --remote-debugging-address=0.0.0.0 \
  --remote-debugging-port="${CDP_PORT}" \
  --no-sandbox \
  --no-first-run \
  --no-default-browser-check \
  --disable-infobars \
  --disable-session-crashed-bubble \
  --use-gl=angle \
  --use-angle=gl \
  --ignore-gpu-blocklist \
  --disable-gpu-compositing \
  --enable-features=NetworkService,NetworkServiceInProcess \
  --disable-features=Translate,MediaRouter,OptimizationHints,OptimizationGuideModelDownloading,UseXdgDesktopPortal \
  --window-size="${WINDOW_SIZE}" \
  --window-position=0,0 \
  --start-maximized \
  --password-store=basic \
  --use-mock-keychain \
  --disable-breakpad \
  --disable-component-update \
  --disable-background-networking \
  --disable-background-timer-throttling \
  --disable-backgrounding-occluded-windows \
  --disable-renderer-backgrounding \
  --disable-sync \
  --metrics-recording-only \
  --disk-cache-dir=/tmp/chromium-cache \
  --disk-cache-size=$(( CACHE_BUDGET_MB * 1024 * 1024 / 4 )) \
  "${URL}"
```

## 8 · `docker/xpra-layer.sh` (capa reciclable · literal normativo · U-02)

44 de 44 flags verificados uno a uno contra `xpra start-desktop --help` de 3.1.5 [MEASURED 2026-09-10].

```bash
#!/usr/bin/env bash
# Capa de streaming, deliberadamente DESECHABLE. No es duena del display ni del
# navegador: con --use-display, xpra ni arranca el Xvfb (server.py:377) ni lo
# mata al salir (x11_server_base.py:88-99), asi que reciclarla conmuta readonly
# en caliente sin perder la sesion del tenant.
set -euo pipefail
DISPLAY_NUM="${DISPLAY_NUM:-100}"
XPRA_BIND_PORT="${XPRA_BIND_PORT:-10000}"
XPRA_READONLY="${XPRA_READONLY:-yes}"
PIDFILE="/tmp/xpra-layer.pid"
LOGFILE="/tmp/xpra-layer.log"

start() {
  xpra start-desktop ":${DISPLAY_NUM}" \
    --use-display \
    --bind-tcp=0.0.0.0:"${XPRA_BIND_PORT}" \
    --html=on \
    --readonly="${XPRA_READONLY}" \
    --mmap=no \
    --encodings=rgb,jpeg,scroll \
    --encoding=auto \
    --min-quality=80 \
    --min-speed=90 \
    --speed=100 \
    --compress=1 \
    --compressors=lz4 \
    --auto-refresh-delay=0.15 \
    --bandwidth-limit=0 \
    --video-scaling=off \
    --pixel-depth=24 \
    --dpi=96 \
    --resize-display=no \
    --speaker=no --microphone=no --pulseaudio=no --av-sync=no \
    --printing=no --file-transfer=no --open-files=no --open-url=no \
    --webcam=no --notifications=no --bell=no --clipboard=no --mdns=no \
    --dbus-launch= --dbus-proxy=no --dbus-control=no \
    --start-new-commands=no --sharing=no --systemd-run=no \
    --exit-with-children=no \
    --daemon=no >"$LOGFILE" 2>&1 &
  echo $! > "$PIDFILE"
  for _ in $(seq 1 100); do
    curl -fsS --max-time 1 "http://127.0.0.1:${XPRA_BIND_PORT}/" >/dev/null 2>&1 && return 0
    sleep 0.1
  done
  echo "xpra-layer: el endpoint HTML5 no respondio en 10 s" >&2
  return 3
}

stop() {
  [[ -f "$PIDFILE" ]] || return 0
  local p; p=$(cat "$PIDFILE")
  kill -TERM "$p" 2>/dev/null || true
  for _ in $(seq 1 40); do kill -0 "$p" 2>/dev/null || break; sleep 0.25; done
  kill -KILL "$p" 2>/dev/null || true
  rm -f "$PIDFILE"
}

case "${1:-start}" in
  start)  start ;;
  stop)   stop ;;
  # readonly yes|no : reciclado en caliente. Xvfb y Chromium NO se tocan.
  readonly) XPRA_READONLY="${2:?yes|no}"; stop; sleep 0.2; start ;;
  *) echo "uso: xpra-layer.sh {start|stop|readonly yes|no}" >&2; exit 2 ;;
esac
```

**Flags rechazados, y por que no se "mejoran":** `--sound=no` es invalido (se usa el trio
`--speaker/--microphone/--pulseaudio=no`); `--quality=100` fuerza sin perdidas en todo y la palanca
upstream es `--min-quality`; `--compress=0` cambia lz4 barato por ~1,1 Gbps de socket loopback mas
copia JS; `--auto-refresh-delay=0` desactiva el refresco sin perdidas y vuelve permanentes los
artefactos JPEG sobre texto; `--encoding=h264` esta desactivado upstream en el cliente HTML5;
`--min-speed` sube de 80 a 90 porque en loopback lo escaso es la latencia, no el ancho de banda.

## 9 · Rasterizacion software en ARMv9 y techos de capacidad

| parametro | valor | estado |
|---|---|---|
| Backend GL | ANGLE hacia Mesa llvmpipe (`--use-gl=angle --use-angle=gl`) | [CITED] |
| Ahorro de CPU frente a SwANGLE | 49 % | [CITED] |
| `LP_NUM_THREADS` | 4 | [CITED] |
| `--shm-size` | 2 gb (sustituye a `--disable-dev-shm-usage`) | [CITED] |
| `--cpus` por capsula | 5; una capsula pintando mide ~513 % de CPU | [CITED] |
| Techo de slots pintando | 4 (4 x 5 = 20 nucleos fisicos) | [MEASURED/derivado] |
| Slots residentes | 12-16; 60-120 MB por capsula ociosa | [CITED] |
| RSS Chromium mas llvmpipe | 0,9-1,5 GiB | [CITED] |
| CPU en reposo entre acciones | 0,1-0,3 nucleos | [CITED] |

## 10 · Invocacion de arranque (plantilla exacta) y la regla dura

```bash
docker network create "newton-srf-${INST}" 2>/dev/null || true   # R-05: red propia por instancia
docker run -d \
  --name "newton-srf-${INST}" \
  --network "newton-srf-${INST}" \
  --shm-size=2gb \
  --memory=4g --memory-swap=4g \
  --cpus=5 \
  --pids-limit=512 \
  --security-opt no-new-privileges \
  --cap-drop=ALL \
  --user "$(id -u):$(id -g)" \
  -p "127.0.0.1:${XPRA_PORT}:10000" \
  -p "127.0.0.1:${CDP_PORT}:9222" \
  -v "${DIR_PERFIL}:/data/profile:rw" \
  -v "${DIR_UPLOADS}:/uploads:rw" \
  -v "${DIR_COSECHA}:/cosecha:rw" \
  --tmpfs /tmp:rw,nosuid,nodev,size=512m \
  -e DISPLAY_NUM=100 \
  -e GEOMETRY="${WIDTH}x${HEIGHT}x24" \
  -e WM=openbox \
  -e PROFILE_MODE="${PROFILE_MODE:-persistent}" \
  -e XPRA_READONLY=yes \
  -e START_URL="${URL}" \
  opensuperficies-browser-arm64:1.0.0
```

⛔ **Regla dura, jamas anadir:** `-v /run/user/1000:/run/user/1000`, `-v /run/dbus:/run/dbus`,
`-v /tmp/.X11-unix:/tmp/.X11-unix`, `--ipc=host`, `--network=host`, `--privileged`, `-e DISPLAY=:1`,
`--restart unless-stopped` (R-14). Cada uno de ellos anula por si solo el contrato de aislamiento
del Display `:1`.

## 11 · `docker/verify-quarantine.sh` (13 puertas · literal normativo · U-03)

Se ejecuta DESDE EL HOST. Correcciones frente al original: la puerta H mira el ENV de la imagen
(R-06, ahora pasable); la puerta J no depende del socket de fichero (R-09); la puerta N es nueva
(aislamiento de red, R-05); la puerta C exige linea base explicita.

```bash
#!/usr/bin/env bash
set -uo pipefail
C="${1:?uso: verify-quarantine.sh <contenedor> <xpra_port>}"
P="${2:?puerto xpra publicado}"
FAIL=0
ok()  { printf '  [ OK ] %s\n' "$1"; }
bad() { printf '  [FAIL] %s\n' "$1"; FAIL=1; }
BEFORE_TREE="${BEFORE_TREE:-/tmp/display1-baseline.txt}"

echo "== A. Arbol de ventanas de :1 inalterado =="
xwininfo -root -children -display :1 > /tmp/display1-now.txt 2>/dev/null
if [ -f "$BEFORE_TREE" ] && diff -q "$BEFORE_TREE" /tmp/display1-now.txt >/dev/null; then
  ok "el arbol de :1 es identico byte a byte a la linea base"
else
  bad "el arbol de :1 cambio (o no hay linea base capturada)"
fi

echo "== B. Ningun cliente del tenant en :1 =="
if xlsclients -display :1 2>/dev/null | grep -Eiq 'chromium|xpra|xvfb|portal|openbox|fluxbox'; then
  bad "hay un cliente de clase tenant conectado a :1"
else
  ok "sin clientes chromium/xpra/portal en :1"
fi

echo "== C. El foco de :1 nunca fue robado =="
AW_NOW=$(DISPLAY=:1 xdotool getactivewindow 2>/dev/null || echo none)
if [ -z "${AW_BASELINE:-}" ]; then
  bad "AW_BASELINE no exportada: el gate del foco no puede juzgar"
elif [ "$AW_BASELINE" = "$AW_NOW" ]; then
  ok "ventana activa de :1 estable ($AW_NOW)"
else
  bad "la ventana activa de :1 cambio: ${AW_BASELINE} -> ${AW_NOW}"
fi

echo "== D. Ningun backend de portal desperto en la sesion del host =="
if command -v busctl >/dev/null && busctl --user list 2>/dev/null | grep -q 'portal'; then
  bad "hay un xdg-desktop-portal vivo en el bus del operador"
else
  ok "ningun servicio de portal activado"
fi

echo "== E. El contenedor no alcanza ningun D-Bus =="
if docker exec "$C" sh -lc 'command -v dbus-send >/dev/null 2>&1'; then
  if docker exec "$C" dbus-send --session --dest=org.freedesktop.DBus / \
       org.freedesktop.DBus.ListNames >/dev/null 2>&1; then
    bad "el contenedor alcanzo un bus de sesion"
  else
    ok "bus de sesion inalcanzable desde el contenedor"
  fi
else
  ok "dbus-send ni siquiera esta instalado (ausencia por contrato)"
fi

echo "== F. Sin runtime dir del host dentro del contenedor =="
if [ -z "$(docker exec "$C" sh -c 'ls -A /run/user 2>/dev/null')" ]; then
  ok "/run/user vacio o ausente"
else
  bad "/run/user poblado dentro del contenedor"
fi

echo "== G. Sin bind mounts prohibidos =="
if docker inspect "$C" --format '{{range .Mounts}}{{.Source}}:{{.Destination}} {{end}}' \
     | grep -Eq '/run/user|/run/dbus|\.X11-unix'; then
  bad "hay un socket del host bind-montado"
else
  ok "sin montajes de /run/user, /run/dbus ni sockets X11"
fi

echo "== H. Entorno de cuarentena en la imagen (R-06) =="
ENVDUMP=$(docker exec "$C" env 2>/dev/null)
for kv in 'DBUS_SESSION_BUS_ADDRESS=disabled:' 'DBUS_SYSTEM_BUS_ADDRESS=disabled:' \
          'GTK_USE_PORTAL=0' 'GDK_BACKEND=x11' 'QT_QPA_PLATFORM=xcb' 'DISPLAY=:100'; do
  if printf '%s\n' "$ENVDUMP" | grep -qx "$kv"; then ok "$kv"; else bad "falta o difiere: $kv"; fi
done

echo "== I. Memoria compartida dimensionada =="
if docker exec "$C" df -h /dev/shm | awk 'NR==2{print $2}' | grep -q '2.0G'; then
  ok "/dev/shm son 2.0G"
else
  bad "/dev/shm no son 2.0G (el renderer casca bajo carga)"
fi

echo "== J. Display virtual vivo con la geometria esperada (R-09) =="
if docker exec "$C" xdpyinfo -display :100 2>/dev/null | grep -q 'dimensions:.*[0-9]\+x[0-9]\+'; then
  ok ":100 acepta conexiones ($(docker exec "$C" xdpyinfo -display :100 2>/dev/null | awk '/dimensions:/{print $2}'))"
else
  bad ":100 ausente o no acepta conexiones"
fi

echo "== K. ANGLE atado a Mesa llvmpipe, no a SwiftShader =="
if docker exec "$C" sh -lc 'LIBGL_ALWAYS_SOFTWARE=1 DISPLAY=:100 glxinfo 2>/dev/null' \
     | grep -i 'OpenGL renderer' | grep -qi 'llvmpipe'; then
  ok "el renderer GL reporta llvmpipe"
else
  bad "el renderer GL no es llvmpipe (revisar --use-angle=gl / GALLIUM_DRIVER)"
fi

echo "== L. Endpoint HTML5 solo en loopback =="
if curl -fsS --max-time 3 "http://127.0.0.1:${P}/" >/dev/null; then
  ok "cliente HTML5 servido en 127.0.0.1:${P}"
else
  bad "cliente HTML5 inalcanzable en 127.0.0.1:${P}"
fi

echo "== M. Sin intentos de conexion a sockets de portal (traza de 30 s) =="
HITS=$(docker exec "$C" sh -lc \
  'timeout 30 strace -f -qq -e trace=connect -p $(pgrep -n -f chromium) 2>&1 \
   | grep -c "run/user\|dbus" || true' 2>/dev/null | tr -d "[:space:]")
if [ "${HITS:-0}" -eq 0 ] 2>/dev/null; then
  ok "cero intentos de conexion a bus"
else
  bad "${HITS} intentos de conexion a bus observados"
fi

echo "== N. El puerto CDP no es alcanzable por un contenedor hermano (R-05) =="
NET=$(docker inspect "$C" --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}')
if [ "$NET" = "bridge" ]; then
  bad "el contenedor esta en el bridge por defecto: cualquier hermano alcanza CDP"
else
  CIP=$(docker inspect "$C" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')
  if docker run --rm --network bridge curlimages/curl:latest \
       -s --max-time 4 "http://${CIP}:9222/json/version" >/dev/null 2>&1; then
    bad "un contenedor del bridge por defecto alcanzo el CDP del tenant"
  else
    ok "red propia '${NET}': CDP inalcanzable desde el bridge por defecto"
  fi
fi

echo
[ "$FAIL" -eq 0 ] && echo "CUARENTENA VERIFICADA — cero fugas al Display :1" \
                  || echo "BRECHA DE CUARENTENA — ver las lineas [FAIL]"
exit "$FAIL"
```

Captura de la linea base, **una vez y antes de cualquier tenant** (INV-1 e INV-2):

```bash
xwininfo -root -children -display :1 > /tmp/display1-baseline.txt
export AW_BASELINE=$(DISPLAY=:1 xdotool getactivewindow)
```

## 12 · Almacenamiento, higiene del perfil y escritor unico

```
<staging>/superficies/<instancia>/
├── perfil/          -> /data/profile (rw)
│   ├── persistent/  -> sesion autenticada: Default/{Cookies,Local Storage,IndexedDB,Login Data,
│   │                   Preferences} mas Local State. Sobrevive a reinicios
│   ├── scratch/<run_id>/  -> efimero, destruido en EXIT
│   └── .orchestrator/     -> profile.flock y last-pid. Chromium NUNCA lo lee
├── uploads/         -> /uploads (rw)   adjuntos deterministas
├── cosecha/         -> /cosecha (rw)   salida markdown mas sha256
└── (host) /tmp/xpra-surface-<instancia>/   surface.env, docker.cid
```


La garantia real **no** es el `SingletonLock` de Chromium sino un `flock -n 9` advisory sostenido
por **PID 1 del contenedor**. Lo que cierra es la cascada de `process_singleton_posix.cc` [CITED]:
el segundo proceso encuentra `SingletonLock`, delega la URL por `SingletonSocket` y **muere en
silencio** si el socket contesta; sobre bind mounts solapados eso se ve como un contenedor que
arranca, no expone nada util y no deja log legible.

| escenario | que pasa | codigo |
|---|---|---|
| segundo contenedor sobre el mismo perfil | `flock -n` falla, PID 1 aborta antes de tocar nada | `69` |
| el CLI del host detecta 69 en los logs | `iniciar` reporta instancia ocupada | `5` |
| SIGKILL u OOM previo | `purge_locks` limpia y arranca normalmente | `0` |

`evict_cache` dispara cuando `du -sm` del perfil supera `CACHE_BUDGET_MB=512` [CITED]. Que se
evicta y que se preserva SIEMPRE esta enumerado literalmente en el paso 5 del `entrypoint.sh` de
§6, y esa lista es el contrato: caches, shader caches y almacenes de modelo fuera; cookies,
almacenamiento local y de sesion, IndexedDB, `Local State`, `Login Data` y `Preferences` intactos.

La cache caliente vive en tmpfs (`--disk-cache-dir=/tmp/chromium-cache`) y **jamas** engorda el bind
mount del perfil.

## 13 · Postura de cumplimiento (vinculante)

Esta campana no construye ninguna forma de evasion de controles antifraude de terceros: ni scripts
de sigilo, ni parcheo de las propiedades de automatizacion que el navegador expone, ni falsificacion
de la huella de renderizado, ni humanizacion sintetica de trayectorias, ni resolucion automatica de
desafios. La unica via sancionada ante un desafio es el **Hot Intervention Switch**: lo resuelve el
operador a mano y el motor sella `rc=7 needs_human`, sin reintentar y sin rodear.

⛔ **D-F0-01 declarada:** el invariante INV-7 se audita con un censo textual sobre este arbol, de
modo que los tres terminos que el censo busca **no se escriben en ningun fichero bajo
OpenSuperficies**, ni siquiera para documentar la prohibicion. Por eso este parrafo los describe en
vez de nombrarlos. Registrado como `BLQ-U00-03`.

## 14 · Anclaje

Todo literal y toda cifra de este paquete proceden del plano arquitectonico sellado
(`2f99ca40...`), del PLAN de campana (`bed63504...`) y del sustrato medido del host el 2026-09-10.
Ninguna cifra procede de la memoria del emisor: cada una lleva `[MEASURED]`, `[CITED]` o `[TARGET]`.
Lo que no esta aqui, no se ha medido: **AUSENTE — no inventar**.
