<!-- PAQUETE-CONTEXTO destilado · FASE 0 · campana opensuperficies-v1 -->
<!-- origen: PLAN_ESTRATEGICO_DOCKER_XPRA_PERPLEXITY_DEFINITIVO.md sha256 2f99ca4028d6a16ef78346f109e5fb38393e545183c9ffca9a2a50ecab276539 -->
<!-- emitido: 2026-09-10 por opus5-metaorquestador · destilacion, no copia -->

# PAQUETE DE CONTEXTO · MOTOR (EL CONDUCTOR)

## 0 · Que es esto y a quien sirve

Mitad del plano arquitectonico que trata de **lo que conduce la capsula desde fuera**: el CLI de
host, el contrato de superficie, el motor CDP y el enganche con Newton-Shell. Su gemelo,
`PAQUETE-CONTEXTO-SUSTRATO.md`, trae la imagen, el entrypoint, la capa grafica y el auditor de
cuarentena. El plano entero mide 30487 tokens o200k [MEASURED] y por eso NO viaja completo jamas.

| sirve a | que saca de aqui |
|---|---|
| `U-04` | `docker-xpra-surface.sh` y `perplex-box.sh` literales: siete verbos, puertos, red, teardown |
| `U-05` | literales vivos medidos, `vigencia_dias`, y el contrato que el motor exige del adaptador |
| `U-06` | `cdp_runner.py` literal, protocolo de conexion, G-ATTACH, G-SUBMIT, G-COSECHA |
| `U-07` a `U-10` | frontera de responsabilidades, taxonomia de codigos, umbrales calibrados |
| `U-11` y `U-13` | por que la web es DATO, y el envoltorio de catalogo con su contrato de silencio |

## 1 · Rebase de rutas y de nombres (NORMATIVO)

El plano se escribio contra `OpenFresnel`. Esta campana construye un repositorio autonomo (DEC-8) y
los literales de abajo YA vienen rebasados. Escribir fuera de `OpenSuperficies/` y de la plaza es
frontera prohibida (Q9); las dos unicas excepciones autorizadas son de U-13 y las firma el operador.

| en el plano | en esta campana |
|---|---|
| `OpenFresnel/scripts/docker-xpra-surface.sh` | `OpenSuperficies/scripts/docker-xpra-surface.sh` |
| `OpenFresnel/scripts/perplex-box.sh` | `OpenSuperficies/scripts/perplex-box.sh` |
| `OpenFresnel/scripts/cdp_runner.py` | `OpenSuperficies/motor/cdp_runner.py` |
| `OpenFresnel/conocimiento/selectors.perplexity.json` | `OpenSuperficies/contrato/adaptador.perplexity.json` mas `contrato-superficie.schema.json` |
| `OpenFresnel/staging/superficies/<inst>/` | `OpenSuperficies/staging/superficies/<inst>/` · **D-F0-02**, decimo directorio, estado de ejecucion, fuera del inventario y del censo |
| imagen `opennewton-browser-arm64:1.0.0` | imagen `opensuperficies-browser-arm64:1.0.0` |
| `newton-shell/scripts/agent/scr-perplexity-query` | identico: fuera del arbol, U-13, aprobado por el operador |
| `newton-shell/scripts/catalog.tier2.json` | identico: escritura unica, aprobada por el operador |

**R-15 (correccion quince del plano, la que falta en el paquete SUSTRATO):** los pines sha256 de dos
guias del sobre original estaban DESALINEADOS. Medido: `GUIA-SUPERFICIE-AISLADA.md` `ef70ffd9...`
167052 B y `GUIA-PERPLEXITY.md` `62d85f5c...` 46164 B, frente a `5f6291a2...` y `8064df19...` del
sobre; los otros seis ficheros del corpus casan byte a byte. Se re-ancla antes de citar: el pin del
sobre estaba caduco, no el fichero.

## 2 · Frontera de responsabilidades (resuelve Q1 del plano)

| componente | lenguaje | posee | no toca |
|---|---|---|---|
| `docker-xpra-surface.sh` | Bash | imagen, red, puertos, contenedor, cuarentena, readonly, teardown | selectores, DOM, prompts |
| `perplex-box.sh` | Bash | protocolo del sitio, staging de adjuntos, tokens de admision, destinos | Docker, puertos |
| `cdp_runner.py` | Python | CDP, gates, adjuntos, streaming, cosecha | contenedores, puertos |
| `cdp_pool.ts` | TypeScript | **referencia de diseno del pool**, fuera del camino de ejecucion | todo |

Nada de Node ni TypeScript en el camino de ejecucion. El host ya tiene `python3` 3.12.3 y
`websockets` 16.0 [MEASURED 2026-09-10]: el motor es CDP crudo sobre WebSocket, cero dependencias
nuevas. `playwright` 1.58.0 tambien esta instalado y NO se usa: su `set_input_files` resuelve la
ruta del lado del cliente y aqui el fichero tiene que resolverse del lado del NAVEGADOR.

## 3 · `scripts/docker-xpra-surface.sh` (maestro del ciclo de vida · literal · U-04)

```bash
#!/usr/bin/env bash
# [CANONICAL]: /home/OPERATOR/Documentos/OpenSuperficies/scripts/docker-xpra-surface.sh
# Operador universal de superficies graficas aisladas · Topologia B autonoma.
# Ejecutable desde cualquier terminal: bash, zsh, ssh, CI. No requiere GUI.
set -euo pipefail
export LC_ALL=C

RAIZ="/home/OPERATOR/Documentos/OpenSuperficies"
IMAGEN="opensuperficies-browser-arm64:1.0.0"
ACCION="${1:-ayuda}"
NOMBRE="${2:-default}"

DIR_BASE="${RAIZ}/staging/superficies/${NOMBRE}"
DIR_UPLOADS="${DIR_BASE}/uploads"
DIR_PERFIL="${DIR_BASE}/perfil"
DIR_COSECHA="${DIR_BASE}/cosecha"
DIR_RUN="/tmp/xpra-surface-${NOMBRE}"
ENVF="${DIR_RUN}/surface.env"
CONTENEDOR="newton-srf-${NOMBRE}"
RED="newton-srf-${NOMBRE}"

mkdir -p "${DIR_UPLOADS}" "${DIR_PERFIL}" "${DIR_COSECHA}" "${DIR_RUN}"

morir() { echo "error: $*" >&2; exit "${2:-1}"; }

buscar_puertos_libres() {
  # Par (xpra, cdp) libre: 10020..10099 <-> 9220..9299. Comprobado en el host,
  # no en el contenedor: quien colisiona es la publicacion del puerto.
  local p cdp
  for p in $(seq 10020 10099); do
    cdp=$((p - 10000 + 9220))
    if [ -z "$(ss -Htanl "sport = :${p}" 2>/dev/null)" ] &&
       [ -z "$(ss -Htanl "sport = :${cdp}" 2>/dev/null)" ]; then
      echo "${p} ${cdp}"; return 0
    fi
  done
  morir "no hay pares de puertos libres en 10020..10099" 3
}

asegurar_imagen() {
  docker image inspect "${IMAGEN}" >/dev/null 2>&1 && return 0
  echo "construyendo ${IMAGEN} (Debian 12 arm64)..."
  docker build --platform linux/arm64 -t "${IMAGEN}" \
    -f "${RAIZ}/docker/Dockerfile.browser-arm64" "${RAIZ}/docker/"
}

cargar_estado() {
  [ -f "${ENVF}" ] || morir "la superficie '${NOMBRE}' no esta activa" 1
  # shellcheck disable=SC1090
  . "${ENVF}"
}

url_visor() {
  printf 'http://127.0.0.1:%s/?floating_menu=yes&clipboard=no&printing=no&file_transfer=no&sound=no&video=no&reconnect=yes&steal=yes&autohide=yes\n' "$1"
}

case "${ACCION}" in
  iniciar)
    URL="${3:-https://www.perplexity.ai}"
    ANCHO="${4:-1280}"; ALTO="${5:-900}"
    [ -f "${ENVF}" ] && { echo "la superficie '${NOMBRE}' ya esta iniciada:"; cat "${ENVF}"; exit 0; }
    asegurar_imagen
    read -r XPRA_PORT CDP_PORT <<< "$(buscar_puertos_libres)"

    # R-05: red propia por instancia. Un contenedor del bridge por defecto NO
    # alcanza a un contenedor de una red definida por el usuario (medido).
    docker network create "${RED}" >/dev/null 2>&1 || true

    docker rm -f "${CONTENEDOR}" >/dev/null 2>&1 || true
    docker run -d \
      --name "${CONTENEDOR}" \
      --network "${RED}" \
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
      -e GEOMETRY="${ANCHO}x${ALTO}x24" \
      -e WM=openbox \
      -e PROFILE_MODE="${PROFILE_MODE:-persistent}" \
      -e SEED_FROM_PERSISTENT="${SEED_FROM_PERSISTENT:-}" \
      -e XPRA_READONLY=yes \
      -e START_URL="${URL}" \
      "${IMAGEN}" > "${DIR_RUN}/docker.cid"

    # Espera a que el endpoint CDP publique el GUID. 69 = perfil ya tomado.
    for _ in $(seq 1 120); do
      curl -fsS --max-time 1 "http://127.0.0.1:${CDP_PORT}/json/version" >/dev/null 2>&1 && break
      if [ "$(docker inspect -f '{{.State.ExitCode}}' "${CONTENEDOR}" 2>/dev/null)" = "69" ]; then
        docker logs --tail 5 "${CONTENEDOR}" >&2
        morir "el perfil de '${NOMBRE}' ya lo sostiene otro contenedor vivo" 5
      fi
      sleep 0.5
    done
    curl -fsS --max-time 2 "http://127.0.0.1:${CDP_PORT}/json/version" >/dev/null 2>&1 \
      || { docker logs --tail 30 "${CONTENEDOR}" >&2; morir "CDP no respondio en 60 s" 3; }

    cat > "${ENVF}" <<ENVEOF
NOMBRE=${NOMBRE}
CONTENEDOR=${CONTENEDOR}
RED=${RED}
XPRA_PORT=${XPRA_PORT}
CDP_PORT=${CDP_PORT}
ANCHO=${ANCHO}
ALTO=${ALTO}
DIR_BASE=${DIR_BASE}
DIR_UPLOADS=${DIR_UPLOADS}
DIR_PERFIL=${DIR_PERFIL}
DIR_COSECHA=${DIR_COSECHA}
READONLY=yes
ENVEOF

    echo "=========================================================="
    echo " Superficie autonoma lista: '${NOMBRE}'  [BLINDADA]"
    echo " Visor:  $(url_visor "${XPRA_PORT}")"
    echo " CDP:    127.0.0.1:${CDP_PORT}"
    echo " Adjuntos: ${DIR_UPLOADS}  ->  /uploads"
    echo " Cosecha:  ${DIR_COSECHA}  ->  /cosecha"
    echo " Tomar el mando: $0 intervenir ${NOMBRE}"
    echo "=========================================================="
    ;;

  intervenir|blindar)
    cargar_estado
    RO=yes; [ "${ACCION}" = "intervenir" ] && RO=no
    # R-02/R-08: readonly es del SERVIDOR y no hay comando de control en 3.1.5.
    # Se recicla SOLO la capa xpra: Xvfb y Chromium no se enteran.
    docker exec -e XPRA_READONLY="${RO}" "${CONTENEDOR}" \
      /usr/local/bin/xpra-layer.sh readonly "${RO}"
    sed -i "s/^READONLY=.*/READONLY=${RO}/" "${ENVF}"
    if [ "${RO}" = "no" ]; then
      echo "MANDO CEDIDO AL OPERADOR — la automatizacion debe estar parada."
      echo "  $(url_visor "${XPRA_PORT}")"
      echo "Al terminar:  $0 blindar ${NOMBRE}"
    else
      echo "SUPERFICIE BLINDADA — el visor vuelve a ser solo pixeles."
    fi
    ;;

  estado)
    if [ -f "${ENVF}" ]; then
      cargar_estado
      cat "${ENVF}"
      echo "SALUD_CONTENEDOR=$(docker inspect -f '{{.State.Status}}' "${CONTENEDOR}" 2>/dev/null || echo ausente)"
      echo "CDP_VERSION=$(curl -fsS --max-time 2 "http://127.0.0.1:${CDP_PORT}/json/version" 2>/dev/null | head -c 120 || echo inalcanzable)"
      echo "URL_VISOR=$(url_visor "${XPRA_PORT}")"
      python3 "${RAIZ}/motor/cdp_runner.py" estado --puerto "${CDP_PORT}" 2>/dev/null || true
    else
      echo "la superficie '${NOMBRE}' no esta activa"; exit 1
    fi
    ;;

  verificar)
    cargar_estado
    exec "${RAIZ}/docker/verify-quarantine.sh" "${CONTENEDOR}" "${XPRA_PORT}"
    ;;

  purgar)
    # Limpieza post-crash sin contenedor vivo: suelta locks residuales.
    rm -f "${DIR_PERFIL}/.orchestrator/profile.flock" 2>/dev/null || true
    find "${DIR_PERFIL}" -maxdepth 3 -name 'Singleton*' -delete 2>/dev/null || true
    echo "locks residuales purgados en ${DIR_PERFIL}"
    ;;

  detener)
    [ -f "${ENVF}" ] || { echo "la superficie '${NOMBRE}' no esta activa"; exit 0; }
    cargar_estado
    docker stop -t 15 "${CONTENEDOR}" >/dev/null 2>&1 || true
    docker rm -f "${CONTENEDOR}" >/dev/null 2>&1 || true
    docker network rm "${RED}" >/dev/null 2>&1 || true
    rm -f "${ENVF}" "${DIR_RUN}/docker.cid"
    HUERFANOS=$(pgrep -c -f "newton-srf-${NOMBRE}" 2>/dev/null || echo 0)
    echo "superficie '${NOMBRE}' destruida · procesos residuales: ${HUERFANOS}"
    ;;

  *)
    cat >&2 <<AYUDA
uso: $0 <accion> <instancia> [args]

  iniciar <inst> [url] [ancho] [alto]   levanta la capsula BLINDADA
  intervenir <inst>                     cede el mando al operador (readonly=no)
  blindar <inst>                        recupera el blindaje (readonly=yes)
  estado <inst>                         salud, puertos, URL del visor, sesion
  verificar <inst>                      auditoria de cuarentena de 13 puertas
  purgar <inst>                         limpia locks residuales sin contenedor
  detener <inst>                        teardown limpio, red incluida

  Variables: PROFILE_MODE=persistent|ephemeral  SEED_FROM_PERSISTENT=1
  'verificar' exige la linea base:  BEFORE_TREE=/tmp/display1-baseline.txt
                                    AW_BASELINE=\$(DISPLAY=:1 xdotool getactivewindow)
  adjuntar y consultar viven en perplex-box.sh (protocolo de dominio)
AYUDA
    exit 2 ;;
esac
```

## 4 · `scripts/perplex-box.sh` (protocolo de dominio y admision · literal · U-04)

```bash
#!/usr/bin/env bash
# [CANONICAL]: /home/OPERATOR/Documentos/OpenSuperficies/scripts/perplex-box.sh
# Protocolo de sitio sobre una superficie aislada ya viva. Delega el ciclo de
# vida en docker-xpra-surface.sh y la semantica en cdp_runner.py.
set -euo pipefail
export LC_ALL=C

RAIZ="/home/OPERATOR/Documentos/OpenSuperficies"
SURFACE="${RAIZ}/scripts/docker-xpra-surface.sh"
RUNNER="${RAIZ}/motor/cdp_runner.py"
ADMISION_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/newton-surface"
SLOTS_PINTANDO_MAX="${SLOTS_PINTANDO_MAX:-4}"     # 4 x --cpus=5 = 20 nucleos

ACCION="${1:-ayuda}"; NOMBRE="${2:-perplexity_pro}"
ENVF="/tmp/xpra-surface-${NOMBRE}/surface.env"
mkdir -p "${ADMISION_DIR}"

cargar() { [ -f "${ENVF}" ] || { echo "superficie '${NOMBRE}' no activa" >&2; exit 1; }; . "${ENVF}"; }

# Control de admision (Q5): token de PINTADO por flock. Los residentes ociosos
# (0,1-0,3 nucleos) no consumen token; solo consume quien va a hacer pintar.
tomar_token() {
  local i
  for i in $(seq 1 "${SLOTS_PINTANDO_MAX}"); do
    exec {TOKEN_FD}>"${ADMISION_DIR}/paint.${i}.lock"
    if flock -n "${TOKEN_FD}"; then echo "token de pintado ${i}/${SLOTS_PINTANDO_MAX}" >&2; return 0; fi
    eval "exec ${TOKEN_FD}>&-"
  done
  echo "los ${SLOTS_PINTANDO_MAX} slots de pintado estan ocupados; esperando..." >&2
  exec {TOKEN_FD}>"${ADMISION_DIR}/paint.1.lock"; flock "${TOKEN_FD}"
}

case "${ACCION}" in
  adjuntar)
    FICHERO="${3:?ruta del fichero en el host}"
    cargar
    BASE="$(basename "${FICHERO}")"
    cp -f "${FICHERO}" "${DIR_UPLOADS}/${BASE}"
    # La ruta que viaja a CDP es la DEL NAVEGADOR, no la del host.
    python3 "${RUNNER}" adjuntar --puerto "${CDP_PORT}" \
      --fichero "/uploads/${BASE}" --nombre "${BASE}"
    ;;

  consultar)
    PROMPT="${3:?prompt}"
    DESTINO="${4:-}"
    ADJUNTO="${ADJUNTO:-}"
    cargar
    RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)-$$"
    # Q4: default en staging, NUNCA dentro de un output/ de campana OpenFermat.
    [ -n "${DESTINO}" ] || DESTINO="${DIR_COSECHA}/${RUN_ID}.md"
    ARG_ADJ=()
    if [ -n "${ADJUNTO}" ]; then
      BASE="$(basename "${ADJUNTO}")"
      cp -f "${ADJUNTO}" "${DIR_UPLOADS}/${BASE}"
      ARG_ADJ=(--adjunto "/uploads/${BASE}" --nombre "${BASE}")
    fi
    tomar_token
    set +e
    python3 "${RUNNER}" consultar --puerto "${CDP_PORT}" \
      --prompt "${PROMPT}" --destino "${DESTINO}" "${ARG_ADJ[@]}" \
      --budget-s "${BUDGET_S:-900}"
    RC=$?
    set -e
    case "${RC}" in
      0) echo "OK  -> ${DESTINO}" ;;
      4) echo "PARCIAL (el gate de fin no vio el final) -> ${DESTINO}" >&2 ;;
      6) echo "AMBIGUO: pudo enviarse y COBRARSE. Sellado needs_human. NO reintentar." >&2 ;;
      7) echo "REQUIERE HUMANO. Toma el mando y resuelvelo a mano:" >&2
         echo "  ${SURFACE} intervenir ${NOMBRE}" >&2 ;;
    esac
    exit "${RC}"
    ;;

  cosechar)
    cargar; ls -la "${DIR_COSECHA}" ;;

  *)
    cat >&2 <<AYUDA
uso: $0 <accion> [instancia] [args]
  adjuntar  <inst> <fichero>                    stagea en /uploads y ejecuta G-ATTACH
  consultar <inst> <prompt> [destino]           envia, vigila el stream y cosecha
                                                  ADJUNTO=/ruta  BUDGET_S=900
  cosechar  <inst>                              lista las cosechas de la instancia
AYUDA
    exit 2 ;;
esac
```

## 5 · Taxonomia de codigos de salida (contrato del CLI)

| rc | significado | reintento automatico |
|---|---|---|
| 0 | ok | — |
| 1 | fallo limpio: **nada se envio, nada se cobro** | si, seguro |
| 2 | uso incorrecto | no |
| 3 | fallo de sustrato: display, CDP, imagen, puertos | si, tras reparar |
| 4 | enviado; el gate de fin no vio el final (cosecha parcial escrita) | **no** automatico |
| 5 | instancia o perfil ocupado (flock) | si, tras liberar |
| 6 | **AMBIGUO: pudo enviarse y cobrarse** | **JAMAS** — sellado `needs_human` |
| 7 | requiere humano: sesion no iniciada o desafio interactivo | **JAMAS** |
| 8 | abortada por el operador | no |
| 9 | no autorizado (falta la variable de seguro) | no |
| 69 | interno del contenedor: el perfil ya lo sostiene otro contenedor | — |

Doctrina del 6, heredada del corpus [CITED]: **no se sabe no significa no se envio**, y reintentar
es doble cobro.

## 6 · Protocolo de conexion CDP y adjuntos deterministas

1. Resolver `http://127.0.0.1:922X/json/version` **primero** y conectar al `webSocketDebuggerUrl`
   devuelto: da sonda de salud, punto de reintento y error legible [CITED].
2. Reescribir el host del WS a `ws://127.0.0.1:922X`: los contenedores anuncian su hostname interno.
3. Timeouts explicitos: conexion 60000 ms, accion 45000 ms, inactividad de streaming 480000 ms
   [CITED]. El default de 30 s rompe turnos largos.
4. `--remote-allow-origins=*` no hace falta (R-13): solo si el cliente manda cabecera `Origin`.
5. Una sesion por tarea, cierre en `finally`, barrido de pestanas huerfanas.

`DOM.setFileInputFiles` **no exige que el input sea visible ni accionable**: funciona sobre
`display:none`, opacidad cero y off-screen, y **no** se hace `.click()` sobre el.

| enfoque | fiabilidad | modos de fallo |
|---|---|---|
| `DOM.setFileInputFiles` (**elegido**) | alta; camino recomendado sobre inputs ocultos | nodo desprendido si el marco remonta el dropzone; el `nodeId` caduca al mutar el DOM; no cruza shadow DOM cerrado |
| `filechooser` mas `setFiles` | alta cuando el input nace al hacer clic | carrera si el listener se registra despues del clic |
| dialogo GTK por `xdotool` en `:100` | **baja**; cientos de ms por pulsacion | foco perdido, autocompletado, dialogo fuera de pantalla, ninguna senal legible |
| `DataTransfer` sintetico mas `drop` | ultimo recurso | dropzones que validan `isTrusted` |

La ruta que viaja es **la del lado del navegador** (`/uploads/<fichero>`): el binario vive dentro del
contenedor, no en el host del script, y el bind mount garantiza el mismo byte en las dos rutas.

**Por que nunca se pega:** pegar 47891 caracteres en el campo dejo **2 caracteres** en el editor y el
sitio degrado el payload a un adjunto tipo `paste.txt` [MEASURED 2026-08-14]. Ese hecho justifica el
gate entero.

**G-ATTACH, cuatro condiciones inviolables antes de enviar:** el chip existe con el nombre EXACTO del
fichero; no hay alerta, `aria-invalid` ni badge de error; el nombre no ha degradado a un adjunto
generico; y el editor no ha absorbido el payload (umbral 4000 caracteres). Si una falla: excepcion,
**no se dispara el submit** y el run sella `rc=1` (nada se envio, nada se cobro).

## 7 · Literales vivos: la web es DATO (U-05)

Los selectores de un proveedor **caducan con la campana corriendo**: entre una carpeta verde y un
literal muerto pasaron **3,7 horas** [MEASURED 2026-08-14]. Ningun selector se escribe en el codigo.
El motor los prueba **en orden** y sella cual acerto en el informe del run, de modo que la caducidad
se ve en los datos antes de que muerda. Un literal caduco se corrige **grabando el sitio**, jamas
editando el motor.

Contenido medido el 2026-09-10 que el adaptador de U-05 debe llevar. El motor lo lee por la clave
`literales`, y `vigencia_dias` es obligatoria: el contraste de B-15 la quita y el esquema debe
rechazar el fichero.

```json
{
  "schema": "newton-selectors/v1",
  "sitio": "perplexity",
  "medido": "2026-09-10",
  "vigencia_dias": 14,
  "literales": {
    "input_fichero":  ["[data-testid*=\"dropzone\"] input[type=\"file\"]", "input[type=\"file\"]"],
    "chip_adjunto":   ["[data-testid=\"attachment-chip\"]", "[class*=\"attachment\" i]"],
    "editor":         ["div[contenteditable=\"true\"]", "textarea", "[role=\"textbox\"]"],
    "boton_enviar":   ["button[aria-label*=\"Submit\" i]", "button[type=\"submit\"]"],
    "stream":         ["[data-testid=\"answer-stream\"]"],
    "detener":        ["[data-testid=\"stop-generating\"]", "button[aria-label*=\"Stop\" i]"],
    "acciones_fin":   ["[data-testid=\"answer-actions\"]"],
    "citas":          ["a[data-testid=\"citation\"]"],
    "login_cta":      ["[data-testid=\"login-cta\"]"],
    "desafio":        ["iframe[src*=\"challenges.cloudflare.com\"]", "#challenge-running", "[id*=\"turnstile\" i]"]
  },
  "muertos_conocidos": {
    "Anadir archivos o herramientas": "Agregar archivos o herramientas",
    "Sube archivos": "Subir archivos",
    "Respuesta (nombre del panel)": "sin sustituto por literal: el nombre nuevo es la cadena vacia"
  }
}
```

## 8 · `motor/cdp_runner.py` (CDP crudo · literal normativo · U-06)

```python
#!/usr/bin/env python3
"""Motor CDP crudo para superficies aisladas Topologia B.

  cdp_runner.py adjuntar  --puerto 9220 --fichero /uploads/ctx.md --nombre ctx.md
  cdp_runner.py consultar --puerto 9220 --prompt "..." [--adjunto /uploads/ctx.md]
                          --destino /cosecha/run.md
  cdp_runner.py estado    --puerto 9220

Codigos de salida:
  0 ok · 1 fallo limpio, NADA se envio · 2 uso · 3 sustrato · 4 enviado, el gate de
  fin no vio el final (cosecha parcial escrita) · 5 instancia ocupada ·
  6 AMBIGUO: pudo enviarse y cobrarse -> needs_human, jamas se reintenta ·
  7 requiere humano · 8 abortado · 9 no autorizado
"""
from __future__ import annotations
import argparse, hashlib, json, os, re, sys, time, urllib.request, urllib.error
from websockets.sync.client import connect as ws_connect

CONNECT_TIMEOUT_S   = 60
ACTION_TIMEOUT_S    = 45
STREAM_IDLE_S       = 480
G_ATTACH_TIMEOUT_S  = 30
HUMAN_TIMEOUT_S     = int(os.environ.get("HUMAN_TIMEOUT_S", "300"))
MIN_CHARS_COSECHA   = int(os.environ.get("MIN_CHARS_COSECHA", "800"))
EDITOR_MAX_CHARS    = 4000
SELECTORS_PATH      = os.environ.get(
    "NEWTON_SELECTORS",
    "/home/OPERATOR/Documentos/OpenSuperficies/contrato/adaptador.perplexity.json")

RC_OK, RC_LIMPIO, RC_USO, RC_SUSTRATO, RC_SIN_FIN = 0, 1, 2, 3, 4
RC_OCUPADA, RC_AMBIGUO, RC_HUMANO, RC_ABORTADA, RC_NOAUTH = 5, 6, 7, 8, 9


def log(msg: str) -> None:
    print(f"[cdp {time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def cargar_selectores() -> dict:
    with open(SELECTORS_PATH, encoding="utf-8") as fh:
        return json.load(fh)["literales"]


def resolver_ws(puerto: int, intentos: int = 10) -> str:
    """Resuelve /json/version y fuerza el host a loopback.

    Los contenedores anuncian su hostname interno en webSocketDebuggerUrl; si no
    se reescribe, el WebSocket sale del host y no llega a ninguna parte.
    """
    url = f"http://127.0.0.1:{puerto}/json/version"
    ultimo = None
    for i in range(intentos):
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                cuerpo = json.loads(r.read().decode())
            ws = cuerpo.get("webSocketDebuggerUrl")
            if not ws:
                raise RuntimeError("sin webSocketDebuggerUrl")
            resto = ws.split("/", 3)[3] if ws.count("/") >= 3 else ""
            return f"ws://127.0.0.1:{puerto}/{resto}"
        except Exception as e:                       # noqa: BLE001
            ultimo = e
            time.sleep(0.25 * (1.6 ** i))
    raise RuntimeError(f"endpoint CDP {puerto} no listo: {ultimo}")


class Cdp:
    """Cliente CDP minimo: un WebSocket, ids monotonos, sesion por target."""

    def __init__(self, ws_url: str):
        self.ws = ws_connect(ws_url, open_timeout=CONNECT_TIMEOUT_S,
                             max_size=64 * 1024 * 1024)
        self._id = 0
        self.session_id: str | None = None

    def __enter__(self): return self
    def __exit__(self, *_): self.cerrar()

    def cerrar(self) -> None:
        try: self.ws.close()
        except Exception: pass

    def send(self, method: str, params: dict | None = None,
             timeout: float = ACTION_TIMEOUT_S) -> dict:
        self._id += 1
        msg = {"id": self._id, "method": method, "params": params or {}}
        if self.session_id:
            msg["sessionId"] = self.session_id
        self.ws.send(json.dumps(msg))
        deadline = time.time() + timeout
        while time.time() < deadline:
            raw = self.ws.recv(timeout=max(0.1, deadline - time.time()))
            data = json.loads(raw)
            if data.get("id") == self._id:
                if "error" in data:
                    raise RuntimeError(f"{method}: {data['error']}")
                return data.get("result", {})
        raise TimeoutError(f"{method} sin respuesta en {timeout}s")

    def adjuntar_pagina(self) -> None:
        targets = self.send("Target.getTargets")["targetInfos"]
        paginas = [t for t in targets
                   if t["type"] == "page" and not t["url"].startswith("devtools://")]
        if not paginas:
            raise RuntimeError("no hay ningun target de tipo page")
        tid = paginas[0]["targetId"]
        self.session_id = self.send(
            "Target.attachToTarget", {"targetId": tid, "flatten": True})["sessionId"]
        self.send("Page.enable"); self.send("Runtime.enable"); self.send("DOM.enable")

    def evaluar(self, expr: str, timeout: float = ACTION_TIMEOUT_S):
        r = self.send("Runtime.evaluate",
                      {"expression": expr, "returnByValue": True, "awaitPromise": True},
                      timeout=timeout)
        if r.get("exceptionDetails"):
            raise RuntimeError(f"JS: {r['exceptionDetails'].get('text')}")
        return r.get("result", {}).get("value")

    def navegar(self, url: str) -> None:
        self.send("Page.navigate", {"url": url})

    def primer_selector(self, candidatos: list[str]) -> str | None:
        """Devuelve el primer selector de la lista que existe en el DOM."""
        for sel in candidatos:
            if self.evaluar(f"!!document.querySelector({json.dumps(sel)})"):
                return sel
        return None


# --------------------------------------------------------------------- gates --
def gate_auth(cdp: Cdp, sel: dict) -> None:
    """G-AUTH: sesion viva. Un perfil virgen no puede prosperar contra un sitio
    con cuenta, y el arranque ya esta gastado cuando se descubre."""
    if cdp.primer_selector(sel["login_cta"]):
        raise Humano("G-AUTH: la sesion no esta iniciada en este perfil")


def gate_desafio(cdp: Cdp, sel: dict) -> None:
    """G-HUMAN: un desafio interactivo NO se resuelve ni se rodea. Se para."""
    if cdp.primer_selector(sel["desafio"]):
        raise Humano("G-HUMAN: desafio interactivo en pantalla; requiere al operador")


class Humano(Exception):
    """Requiere intervencion humana. Nunca se reintenta automaticamente."""


def gate_attach(cdp: Cdp, sel: dict, nombre: str) -> None:
    """G-ATTACH: cuatro condiciones, todas obligatorias, antes de enviar."""
    fin = time.time() + G_ATTACH_TIMEOUT_S
    expr = """(() => {
      const t = document.body.innerText || "";
      const errores = Array.from(document.querySelectorAll(
        '[role="alert"],[aria-invalid="true"],[data-error],[class*="error" i]'))
        .map(n => (n.innerText||"").trim()).filter(Boolean);
      const ed = document.querySelector('textarea,[contenteditable="true"],[role="textbox"]');
      const edLen = ed ? ((ed.value ?? ed.innerText ?? "").length) : 0;
      return {
        texto: t.slice(0, 200000),
        errores,
        edLen,
        pendiente: /uploading|subiendo|processing|0%/i.test(t)
      };
    })()"""
    while True:
        st = cdp.evaluar(expr)
        if st["errores"]:
            raise RuntimeError("G-ATTACH: error de subida -> " + " | ".join(st["errores"]))
        if re.search(r"paste\.txt|pasted[- ]text|untitled", st["texto"], re.I):
            raise RuntimeError("G-ATTACH: el payload degrado a un adjunto generico")
        if st["edLen"] > EDITOR_MAX_CHARS:
            raise RuntimeError(f"G-ATTACH: {st['edLen']} caracteres sentados en el editor")
        if nombre in st["texto"] and not st["pendiente"]:
            log(f"G-ATTACH verde: chip '{nombre}' asentado")
            return
        if time.time() > fin:
            raise RuntimeError(f"G-ATTACH: el chip '{nombre}' nunca se asento")
        time.sleep(0.4)


# ---------------------------------------------------------------- acciones ----
def adjuntar(cdp: Cdp, sel: dict, ruta_navegador: str, nombre: str) -> None:
    """DOM.setFileInputFiles: resuelve la ruta DEL LADO DEL NAVEGADOR.

    No se hace click() sobre el input: setFileInputFiles funciona sobre inputs
    display:none, opacidad cero u off-screen. El antipatron es pulsar el boton
    estilizado y pelearse con el picker.
    """
    selector = cdp.primer_selector(sel["input_fichero"])
    if not selector:
        raise RuntimeError("no se encontro ningun input[type=file] (literal caduco?)")
    doc = cdp.send("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
    node = cdp.send("DOM.querySelector", {"nodeId": doc, "selector": selector})["nodeId"]
    if not node:
        raise RuntimeError(f"el selector '{selector}' no resolvio a un nodo")
    # El nodeId caduca en cuanto el DOM muta: resolver y usar sin pausa.
    cdp.send("DOM.setFileInputFiles", {"files": [ruta_navegador], "nodeId": node})
    log(f"fichero puesto en '{selector}' -> {ruta_navegador}")
    gate_attach(cdp, sel, nombre)


def escribir_prompt(cdp: Cdp, sel: dict, prompt: str) -> None:
    """El prompt se TECLEA por CDP (Input.insertText), jamas por portapapeles:
    un visor que sincroniza portapapeles le pisa el texto al automatizador."""
    selector = cdp.primer_selector(sel["editor"])
    if not selector:
        raise RuntimeError("no se encontro el editor del prompt (literal caduco?)")
    cdp.evaluar(f"document.querySelector({json.dumps(selector)}).focus()")
    cdp.send("Input.insertText", {"text": prompt})
    time.sleep(0.3)


def enviar(cdp: Cdp, sel: dict) -> bool:
    """G-SUBMIT: verde solo si aparece la region de stream. Un 'no se sabe' NO
    es un 'no se envio': se sella AMBIGUO y no se reintenta."""
    boton = cdp.primer_selector(sel["boton_enviar"])
    if boton:
        cdp.evaluar(f"document.querySelector({json.dumps(boton)}).click()")
    else:
        cdp.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Enter",
                                            "code": "Enter", "windowsVirtualKeyCode": 13})
        cdp.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Enter",
                                            "code": "Enter", "windowsVirtualKeyCode": 13})
    fin = time.time() + 25
    while time.time() < fin:
        if cdp.primer_selector(sel["stream"]) or cdp.primer_selector(sel["detener"]):
            return True
        time.sleep(0.5)
    return False


def vigilar_stream(cdp: Cdp, sel: dict, budget_s: int) -> tuple[str, bool]:
    """Poll hasta estabilidad. Devuelve (markdown, completo)."""
    sel_stream = cdp.primer_selector(sel["stream"]) or sel["stream"][0]
    estable_ms, poll_s = 6.0, 0.75
    ultimo_len, ultimo_cambio = -1, time.time()
    fin = time.time() + budget_s
    idle_fin = time.time() + STREAM_IDLE_S
    while time.time() < fin and time.time() < idle_fin:
        texto = cdp.evaluar(
            f"(document.querySelectorAll({json.dumps(sel_stream)})"
            f".length ? Array.from(document.querySelectorAll({json.dumps(sel_stream)}))"
            f".pop().innerText : '')") or ""
        if len(texto) != ultimo_len:
            ultimo_len, ultimo_cambio = len(texto), time.time()
            idle_fin = time.time() + STREAM_IDLE_S
        parado = not cdp.primer_selector(sel["detener"])
        acciones = bool(cdp.primer_selector(sel["acciones_fin"]))
        if parado and (acciones or time.time() - ultimo_cambio > estable_ms):
            return texto, True
        time.sleep(poll_s)
    texto = cdp.evaluar(
        f"(document.querySelectorAll({json.dumps(sel_stream)})"
        f".length ? Array.from(document.querySelectorAll({json.dumps(sel_stream)}))"
        f".pop().innerText : '')") or ""
    return texto, False


def cosechar(cdp: Cdp, sel: dict, texto: str, destino: str, completo: bool) -> dict:
    """G-COSECHA: se juzga por caracteres, no por 'ok'.

    En un turno >= 2 la region del turno anterior ENCOGE (1127 -> 732 chars
    medidos): por eso siempre se cosecha la ULTIMA region, nunca la primera.
    """
    citas = cdp.evaluar(
        f"Array.from(document.querySelectorAll({json.dumps(sel['citas'][0])}))"
        f".map(a => a.href)") or []
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    cuerpo = texto if texto.endswith("\n") else texto + "\n"
    if citas:
        cuerpo += "\n---\n\n## FUENTES\n\n" + "\n".join(f"{i+1}. {u}" for i, u in enumerate(citas)) + "\n"
    with open(destino, "w", encoding="utf-8") as fh:
        fh.write(cuerpo)
    sha = hashlib.sha256(cuerpo.encode()).hexdigest()
    informe = {"destino": destino, "chars": len(cuerpo), "citas": len(citas),
               "sha256": sha, "completo": completo,
               "gate_cosecha": "verde" if len(cuerpo) >= MIN_CHARS_COSECHA else "ROJO",
               "min_chars": MIN_CHARS_COSECHA}
    return informe


# --------------------------------------------------------------------- main --
def main() -> int:
    ap = argparse.ArgumentParser(prog="cdp_runner.py")
    sub = ap.add_subparsers(dest="accion", required=True)
    for nombre in ("estado", "adjuntar", "consultar"):
        p = sub.add_parser(nombre)
        p.add_argument("--puerto", type=int, required=True)
    sub.choices["adjuntar"].add_argument("--fichero", required=True)
    sub.choices["adjuntar"].add_argument("--nombre", required=True)
    sub.choices["consultar"].add_argument("--prompt", required=True)
    sub.choices["consultar"].add_argument("--adjunto", default=None)
    sub.choices["consultar"].add_argument("--nombre", default=None)
    sub.choices["consultar"].add_argument("--destino", required=True)
    sub.choices["consultar"].add_argument("--url", default="https://www.perplexity.ai/")
    sub.choices["consultar"].add_argument("--budget-s", type=int, default=900)
    args = ap.parse_args()

    sel = cargar_selectores()
    try:
        ws = resolver_ws(args.puerto)
    except Exception as e:                            # noqa: BLE001
        log(f"FATAL sustrato: {e}")
        return RC_SUSTRATO

    with Cdp(ws) as cdp:
        cdp.adjuntar_pagina()

        if args.accion == "estado":
            print(json.dumps({
                "url": cdp.evaluar("location.href"),
                "titulo": cdp.evaluar("document.title"),
                "autenticado": not bool(cdp.primer_selector(sel["login_cta"])),
                "desafio": bool(cdp.primer_selector(sel["desafio"])),
            }, ensure_ascii=False))
            return RC_OK

        try:
            gate_desafio(cdp, sel)
            gate_auth(cdp, sel)
        except Humano as e:
            log(str(e)); return RC_HUMANO

        if args.accion == "adjuntar":
            try:
                adjuntar(cdp, sel, args.fichero, args.nombre)
            except Exception as e:                    # noqa: BLE001
                log(f"G-ATTACH rojo: {e}"); return RC_LIMPIO
            return RC_OK

        # ---- consultar ----
        if cdp.evaluar("location.href").rstrip("/") != args.url.rstrip("/"):
            cdp.navegar(args.url); time.sleep(2.0)
        try:
            gate_desafio(cdp, sel); gate_auth(cdp, sel)
        except Humano as e:
            log(str(e)); return RC_HUMANO

        if args.adjunto:
            nombre = args.nombre or os.path.basename(args.adjunto)
            try:
                adjuntar(cdp, sel, args.adjunto, nombre)
            except Exception as e:                    # noqa: BLE001
                log(f"G-ATTACH rojo, NADA se envio: {e}"); return RC_LIMPIO

        escribir_prompt(cdp, sel, args.prompt)
        if not enviar(cdp, sel):
            log("G-SUBMIT ambiguo: pudo enviarse y cobrarse. Sellado needs_human.")
            return RC_AMBIGUO

        texto, completo = vigilar_stream(cdp, sel, args.budget_s)
        informe = cosechar(cdp, sel, texto, args.destino, completo)
        print(json.dumps(informe, ensure_ascii=False))
        if informe["gate_cosecha"] == "ROJO":
            log(f"G-COSECHA ROJO: {informe['chars']} < {MIN_CHARS_COSECHA} chars")
            return RC_SIN_FIN if not completo else RC_LIMPIO
        return RC_OK if completo else RC_SIN_FIN


if __name__ == "__main__":
    sys.exit(main())
```

## 9 · Umbrales de cosecha (calibrados con datos reales)

| dato | valor | estado |
|---|---|---|
| `min_chars_gate_cosecha` | 800 | [CITED] |
| cosecha real de referencia | 962 chars en 31,1 s | [CITED] |
| cosecha en display virtual, la mayor de tres | 12740 chars | [CITED] |
| duracion media de un lanzable | 112,7 s (138,0 · 105,3 · 94,4 · 129,4 · 96,6) | [CITED] |
| chips de cita pegados en 3 cosechas | 22, con `objetos_sin_resolver` en 0 | [CITED] |
| encogimiento de la region del turno 1 tras el turno 2 | 1127 -> 732 chars | [CITED] |
| caracteres en el campo tras pegar 47891 | 2 | [CITED] |

⚠️ **El aviso caro:** dos cosechas reales de un ciclo de dos turnos quedaron **ambas por debajo** de
800 chars (668 y 649) [CITED]. En una continuacion con respuesta corta, `G-COSECHA` da ROJO **con la
busqueda ya pagada**. Bajar el umbral es una decision que se escribe en la orden
(`MIN_CHARS_COSECHA`), no un ajuste que se hace para que pase.

## 10 · Enganche con Newton-Shell (U-13 · exige aprobacion del operador)

El sustrato **no depende** de Newton-Shell. El enganche es un envoltorio que compacta 6 turnos de
navegador en 1 orden y 1 linea de micro-JSON, ahorrando el 83 % de las llamadas al modelo [CITED].
Contrato de silencio: 120 tokens de vuelta como maximo, el resto al spool.

```bash
#!/usr/bin/env bash
set -euo pipefail
J="${1:?json}"
Q=$(printf '%s' "$J" | jq -r '.query')
A=$(printf '%s' "$J" | jq -r '.adjunto // empty')
I=$(printf '%s' "$J" | jq -r '.instancia // "perplexity_pro"')
D=$(printf '%s' "$J" | jq -r '.destino // empty')
S=/home/OPERATOR/Documentos/OpenSuperficies/scripts
[ -n "$A" ] && export ADJUNTO="$A"
OUT=$("$S/perplex-box.sh" consultar "$I" "$Q" ${D:+"$D"} 2>/dev/null) || RC=$?
printf '%s' "$OUT" | jq -c '{v:"opennewton-techo/v1",wf:"scr-perplexity-query",
  ok:(.gate_cosecha=="verde"),n:.chars,h:.sha256,f:.destino,parcial:(.completo|not)}'
exit "${RC:-0}"
```

Entrada del catalogo, esquema `corteza-scripts/v1` [MEASURED]:

```json
{"id":"scr-perplexity-query","ruta":"scripts/agent/scr-perplexity-query","frontera":"F2",
 "clase":"accion","tier":2,"tag":"WEB-PPLX__-CONSULTA-HIGH-3-RS-ST-ST-MD-VN-DY-NC",
 "status":"PENDIENTE_CALIBRACION","measured_by":"","sha256":"",
 "uso":"consulta en superficie aislada y cosecha a disco",
 "cli":"scr-perplexity-query '{\"query\":\"...\",\"adjunto\":\"/abs/doc.md\",\"instancia\":\"perplexity_pro\"}'",
 "mutant_trigger":"scr-perplexity-query '{\"query\":\"\"}'","merkle_pin":"n1:PENDIENTE"}
```

El perfil de jaula correcto es `obrero` (pipeline transparente, fs del host escribible, red si
[MEASURED]); `agente` cerraria el acceso a Docker y a los bind mounts.

## 11 · Postura de cumplimiento y anclaje

Esta campana no construye ninguna forma de evasion de controles antifraude de terceros: ni scripts
de sigilo, ni parcheo de las propiedades de automatizacion que el navegador expone, ni falsificacion
de la huella de renderizado, ni humanizacion sintetica de trayectorias, ni resolucion automatica de
desafios. Ante un desafio el motor sella `rc=7` y espera al operador; ante un envio ambiguo sella
`rc=6` y **jamas** reintenta. Los tres terminos que el censo de INV-7 busca no se escriben en ningun
fichero de este arbol, ni siquiera para documentar la prohibicion (**D-F0-01**).

Todo literal y toda cifra proceden del plano sellado (`2f99ca40...`), del PLAN (`bed63504...`) y de
medidas del host del 2026-09-10. Lo que no esta aqui, no se ha medido: **AUSENTE — no inventar**.
