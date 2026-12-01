# ESPECIFICACIÓN TÉCNICA: VISTA ÚNICA COCKPIT HYPERVISOR (STITCH + OPENNEWTON)

**Estado**: Aprobado para empaquetado de contexto downstream  
**Destinatario**: Meta-Orquestador OpenSuperficies / Claude Design / Claude Code  
**Fecha de corte**: 2026-09-23  
**Substrato**: Linux aarch64, NVIDIA GB10 (20 núcleos ARM, 121 GiB RAM total, 78 GiB disponible [MEASURED])  
**Artefactos visuales base**:
- Mockup HTML Stitch: [`pipeline/stitch_export_view_single/view_single.html`](file:///home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_single/view_single.html) (62,047 bytes, SHA-256: `4a628b512c951ece2150a91f4497fb08c4059a89041ba57e74d2c7f080dd058d` [MEASURED])
- Mockup Imagen Stitch: [`pipeline/stitch_export_view_single/view_single_mockup.png`](file:///home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_single/view_single_mockup.png) (314,953 bytes, SHA-256: `6aa71410c0368770d46a83d8fd721431b56540feff8700f18c572a2664f3f1ae` [MEASURED])
- Referencia de Substrato Operativo: `/home/OPERATOR/Documentos/OpenNewton`

---

## 1. VISIÓN DEL OPERADOR Y ALCANCE FUNCIONAL

El operador ha establecido la unificación del Hypervisor Cockpit de OpenSuperficies en un único lienzo de alta densidad operativa (**Single-View Cockpit**), eliminando la navegación fragmentada entre 4 vistas desconectadas y adoptando las lecciones críticas de ergonomía e ingeniería de **OpenNewton**.

### Requisitos Funcionales Declarados por el Operador:
1. **Gestión de Terminales IA (Columna Izquierda / Multi-Slot)**:
   - Contenedor con ancho ajustable (resizable) o plegable (collapsible) para terminales interactivas PTY.
   - Ranuras (*slots*) dinámicas para desplegar nuevas IAs en caliente.
   - Inventario segmentado por proveedor o rol (Claude, Gemini, Perplexity, Llama-3, Terminal Host).
2. **Conmutación de Espacios de Trabajo (Workspaces / Virtual Desktops)**:
   - Barra superior/lateral para saltar instantáneamente entre escritorios virtuales (`1:DEV`, `2:PROD`, `3:AI-MESH`, `4:STG`, `5:TERMINALES`).
   - Posibilidad de abrir nuevos workspaces según la demanda operativa.
3. **Malla Dinámica Docker + Xpra (Main Stage Grid)**:
   - Soporte nativo para distribuciones en cuadrícula: 1x1 (foco total), 1x2 (comparación dual), 2x2 (supervisión cuádruple) y layouts N-slot.
   - Capacidad de redimensionar dinámicamente cada ranura gráfica Docker + Xpra en tiempo real.
   - Capacidad de ocultar/plegar temporalmente superficies Xpra individuales sin destruirlas.
4. **Grabación y Captura Inmediata**:
   - Botón maestro y por slot de grabación de sesión (`REC`) con temporizador, indicador luminoso pulsante e integración con el backend.
   - Botón de captura de pantalla directa al portapapeles del sistema operativo ("Snap to Clipboard"), permitiendo pegar instantáneamente la vista gráfica en prompts de IAs multimodales o chat de supervisión.
5. **Telemetría y Contexto Técnico para Agentes IA ("Copiar Slot")**:
   - HUD de telemetría visible en cada contenedor: CPU%, RAM (PSS), RTT de red/display, códec de vídeo (VP9 Profile 0), framerate real (FPS), display X11 (`:10001`), cgroup de aislamiento y PID.
   - Botón prominente **"Copiar datos del Slot"**: genera y copia al portapapeles un JSON canónico estructurado con el estado exacto del contenedor, zócalo Xpra, socket IPC y métricas, permitiendo transferir la telemetría a una IA en 1 clic.
6. **Arbitraje de Custodia y Seguridad**:
   - Conmutador de custodia por slot: **Operador (Manual Override)** vs **IA Autónoma (Agent Custody)**.
   - Botón de aborto de emergencia (`1.5s Hold-to-Actuate`): retención física de 1500 ms con barra de progreso reactiva antes de ejecutar la desconexión total de sockets y corte de energía de los cgroups.

---

## 2. ANÁLISIS ARQUITECTÓNICO COMPARATIVO: STITCH VS. OPENNEWTON

La maqueta generada por Google Stitch propone una barra lateral izquierda fija como cajón de terminales IA. Sin embargo, el análisis del código de producción de **OpenNewton** (`/home/OPERATOR/Documentos/OpenNewton`) demuestra que el enfoque de **MultiSlot Vertical Integrado** y **Pantallas Hermanas** ofrece una densidad de trabajo, ergonomía y fiabilidad técnica sustancialmente superiores.

| Dimensión Técnica | Enfoque Stitch (Drawer Lateral Izquierdo) | Enfoque OpenNewton (MultiSlot & Columna Supervisión) | Veredicto para OpenSuperficies |
| :--- | :--- | :--- | :--- |
| **Relación Superficie/Terminal** | Desacoplada: terminal en drawer izquierdo, superficie gráfica en grid central. Obliga a cruzar la mirada horizontalmente. | **Par Atado Canónico**: Cada slot integra verticalmente la superficie Xpra arriba y su terminal PTY apareada abajo (`MultiSlotCanonico.svelte`). | **Adoptar OpenNewton**: Elimina la desorientación espacial; la terminal que controla el contenedor vive visualmente en su propio slot. |
| **Aprovechamiento del Lienzo** | Rígido: el drawer izquierdo consume de 280 a 480 px continuos de ancho, reduciendo el área gráfica disponible. | **Plegado Selectivo**: Cada superficie o terminal puede ocultarse individualmente (`superficieOculta`, `terminalOculta`, `BotonPlegarSupervision`). | **Adoptar OpenNewton**: Permite maximizar el área gráfica al 100% manteniendo las IAs activas en background. |
| **Conmutación de Espacios** | Cambio reactivo simple (destrucción o desmonte DOM). | **Preservación Invariante L-6**: Ocultación con clase CSS `display:none`. Jamás destruye el componente con `{#if}`. | **Adoptar OpenNewton**: Mandato crítico; un `{#if}` reinicia el iframe y causa 16.2 s de pantalla negra [MEDIDO]. |
| **Redimensionamiento Xpra** | Simulación CSS pura (canvas stretch). | **RandR Dinámico con Cola Latest-Wins**: `RedimensionarArea(display, w, h)` en Go + debounce con límite mínimo >= 200x200 px. | **Adoptar OpenNewton**: Redimensiona el framebuffer virtual de Xvfb en tiempo real sin reiniciar el stream. |
| **Arbitraje de Foco Teclado** | No resuelto: clics dentro de iframe de otro origen se pierden. | **Triple Capa de Foco**: Censo compartido en módulo + DOM `frameRef.focus()` + X11 `EnfocarSuperficieArea(display)`. | **Adoptar OpenNewton**: Única solución que garantiza que las teclas lleguen al contenedor sin perderse en el vacío del host. |
| **Protección contra Robo de Foco** | Botones estándar del navegador que roban el foco al pulsar. | **Velo con Captura Segura**: `.velo-tag` con `onpointerdown` y `onmousedown` con `preventDefault()`. | **Adoptar OpenNewton**: Previene que hacer clic en los controles del slot desactive la entrada del teclado en el inquilino. |

---

## 3. COMPONENTES Y PATRONES CRÍTICOS EXTRAÍDOS DE OPENNEWTON

El diseño final que Claude construirá debe consumir e implementar los contratos ya resueltos en OpenNewton:

### 3.1. Invariante de Ocultación sin Destrucción (`PantallasSupervision.svelte`)
- **Regla de Oro**: La barra de pantallas virtuales (`PantallasSupervision.svelte`) conmuta la propiedad `activa` entre grupos (`1:DEV`, `2:PROD`, etc.).
- **Mecanismo**: El renderizador anfitrión oculta las superficies no activas mediante la clase CSS `display:none;`.
- **Justificación Medida**: Destruir el componente con un bloque condicional `{#if}` desmonta el `<iframe>` y corta el WebSocket con Xpra. Reconectar exige una renegociación completa que genera **16.2 s de pantalla negra** [MEDIDO en `02-ARQUITECTURA-VISUAL/ARQ-00-TOPOLOGIA.md:258`] y destruye el foco del teclado del inquilino (U-FOCO-1..3). Con `display:none`, el socket permanece vivo, el frame buffer sigue sincronizado y la conmutación ocurre en **0 ms** [TARGET].

### 3.2. Redimensionamiento Dinámico RandR (`ContenedorSuperficie.svelte` y `areas.Manager`)
- **Frontend**: Observador de tamaño (`ResizeObserver` sobre `rect`).
  - Umbral de corte: ancho >= 200 px y alto >= 200 px para evitar resoluciones degeneradas.
  - Cola *latest-wins*: Variables `resolucionEnVuelo` y `resolucionPendiente`. Si entra un nuevo evento de redimensionamiento mientras una llamada RPC está en tránsito, se almacena la última resolución y se despacha secuencialmente al terminar la anterior, evitando saturar el backend durante arrastres de ratón continuos.
- **Backend Go**: `RedimensionarArea(ctx context.Context, display string, ancho, alto int) (*Area, error)`
  - Ejecuta `xrandr --screen 0 --fb <ancho>x<alto>` y ajusta la geometría del contenedor sin reiniciar el proceso.

### 3.3. Triple Capa de Foco y Custodia de Entrada (`ContenedorSuperficie.svelte` y `visor_bindings.go`)
- **Problema Medido**: Un clic dentro de un `<iframe>` de otro origen (como el cliente HTML5 de Xpra en `http://127.0.0.1:10001`) no propaga eventos de puntero al documento anfitrión (WebKitGTK / Wails), dejando el teclado desorientado.
- **Solución Canónica (D-38 / C18)**:
  1. **Censo Compartido en Módulo**: Registro global en `<script module>` (`claveConMando`, `enfoquePorId`) que mantiene la identidad de la superficie activa.
  2. **Enfoque en 3 Pasadas**: Al activar o tomar control ("TOMAR CONTROL"), el frontend ejecuta tres llamadas consecutivas (`requestAnimationFrame`, microtask y timeout a 120 ms) para asegurar que la retirada del velo CSS no capture las teclas.
  3. **Inyección X11 Nativa**: El backend invoca `EnfocarSuperficieArea(display)`, llamando internamente a `areas.EnfocarVentanaInquilino` con `xdotool windowfocus --sync` sobre el XID del inquilino.
  4. **Protección del Velo**: El elemento `.velo-tag` enlaza `onpointerdown` y `onmousedown` con `e.preventDefault()`, evitando que pulsar la superficie desplace `document.activeElement` fuera del iframe.

### 3.4. Arquitectura de Par Atado (`MultiSlotCanonico.svelte`)
- Cada ranura operativa integra:
  - **Cabecera**: Título, identificador de contenedor Docker, XID, Display X11, badge de estado, selector de mando (Operador vs IA).
  - **Cuerpo Gráfico Superior**: Superficie Xpra interactiva (`SuperficieAutenticada` / `ContenedorSuperficie`).
  - **Cuerpo Inferior**: Terminal PTY apareada con selector de agente IA (Claude, Gemini, Host).
  - **Barra de Herramientas de Slot**: Botón "Snap" (captura al portapapeles), botón "REC" (grabación de vídeo del slot), botón "Copiar Slot" (payload JSON para IAs), y conmutadores para colapsar independientemente la superficie o la terminal.

---

## 4. ESPECIFICACIÓN DEL PAYLOAD "COPIAR SLOT" PARA AGENTES IA

Cuando el operador pulsa el botón **"Copiar datos del Slot"**, el sistema genera y deposita en el portapapeles un JSON estandarizado para que cualquier agente IA (sea local en el PTY o externo) entienda el estado operacional exacto:

```json
{
  "$schema": "https://opensuperficies.dev/schema/slot_telemetry_v1.json",
  "hypervisor": "OPENSUPERFICIES-COCKPIT-V1",
  "workspace_id": "WS-01-DEV",
  "slot_id": "SLOT-01-ALPHA",
  "cgroup": "slice/docker-884b00192e.scope",
  "docker": {
    "container_id": "884b00192e",
    "image": "opensuperficies/agent-node:v3.2",
    "status": "RUNNING",
    "uptime_seconds": 3842,
    "cpu_percent": 4.2,
    "memory_pss_mb": 2048,
    "memory_limit_mb": 4096
  },
  "xpra": {
    "display": ":10001",
    "port": 10001,
    "protocol": "ws",
    "codec": "VP9 profile 0",
    "framerate_target": 60,
    "current_fps": 58.4,
    "resolution": "1264x1024",
    "lossless": true,
    "rtt_latency_ms": 0.4
  },
  "ia_custody": {
    "mode": "operator_override",
    "assigned_agent": "claude-3-7-sonnet",
    "pty_session_id": 4,
    "ipc_socket": "/tmp/opensuperficies-slot-01.sock"
  },
  "timestamp_utc": "2026-09-23T06:05:00.000Z"
}
```

---

## 5. CAPTURA AL PORTAPAPELES Y GRABACIÓN (PIPELINE MULTIMODAL)

### 5.1. Captura Instantánea ("Snap to Clipboard")
- **Flujo**:
  1. El operador pulsa el botón con icono de cámara en la cabecera del slot (o utiliza el atajo `Alt+S`).
  2. El frontend solicita al backend el frame actual del framebuffer X11 del display (usando `xwd`, `import` o captura directa del stream Xpra).
  3. El backend devuelve la imagen en formato PNG y el frontend la escribe directamente en el portapapeles del sistema operativo mediante la API `navigator.clipboard.write([new ClipboardItem({'image/png': blob})])`.
  4. La interfaz genera un destello visual blanco de 80 ms (`opacity: 0.5 -> 1.0`) y un toast confirmando: *"Captura copiada al portapapeles (lista para pegar a la IA)"*.

### 5.2. Grabación de Sesión ("REC")
- **Flujo**:
  1. Activación con el botón "Grabar" en el header maestro o en el slot individual.
  2. El backend vincula el stream del display con el motor de grabación (`surfacebook/grabador`) generando un contenedor Matroska/MP4 ligero con códec VP9 o H.264.
  3. La UI activa el badge rojo parpadeante con animación de pulso de 800 ms (`animate-pulse`) y arranca el contador de tiempo transcurrido `HH:MM:SS`.
  4. Al detener la grabación, se persiste el archivo en `/home/OPERATOR/Documentos/OpenSuperficies/evidencia/recordings/` y se expone la ruta absoluta en la terminal PTY para descarga o análisis.

---

## 6. MAPEO DE BINDINGS ENTRE FRONTEND (SVELTE 5) Y BACKEND (GO / WAILS)

| Función Frontend | Binding Go (OpenNewton / OpenSuperficies) | Paquete / Módulo Go | Acción en el Sistema |
| :--- | :--- | :--- | :--- |
| `CrearAreaParaSlot(slotId, obrero, cmd, args)` | `App.CrearAreaParaSlot` | `internal/app/visor_bindings.go` / `areas.Manager` | Arranca Xvfb, Xpra shadow con autenticación de ticket único, lanza proceso inquilino. |
| `DestruirArea(areaId)` | `App.DestruirArea` | `internal/app/visor_bindings.go` / `areas.Manager` | Mata el árbol de procesos, limpia cgroups y libera el display X11. |
| `RedimensionarArea(display, w, h)` | `App.RedimensionarArea` | `internal/app/visor_bindings.go` / `areas.Manager` | Invoca XRandR para ajustar la geometría del área sin reiniciar conexión. |
| `EnfocarSuperficieArea(display)` | `App.EnfocarSuperficieArea` | `internal/app/visor_bindings.go` / `areas.EnfocarVentanaInquilino` | Devuelve el foco X11 al inquilino (`windowfocus --sync`). |
| `OpenTerminal(terminalId)` | `App.OpenTerminal` | `internal/app/terminal_bindings.go` / `kernelbook/pty` | Abre un pseudoterminal PTY emparejado para el agente IA. |
| `CloseTerminal(terminalId)` | `App.CloseTerminal` | `internal/app/terminal_bindings.go` / `kernelbook/pty` | Cierra la sesión PTY y libera descriptores. |
| `CapturarFrame(display)` | `App.CapturarFramePortapapeles` | `surfacebook/grabador` | Vuelca el frame a PNG y lo inyecta en el portapapeles del host. |

---

## 7. CRITERIOS DE ACEPTACIÓN PARA LA GENERACIÓN DEL PROMPT DOWNSTREAM

1. **Bypass Definitivo de Google Stitch**: No se ejecutarán más rondas de Google Stitch. La base visual de `view_single.html` y `view_single_mockup.png` sirve como referencia de partida y Claude Design completará la integración arquitectónica con OpenNewton.
2. **Paquete de Contexto Unificado**: Se debe emitir un paquete de contexto destilado (`PAQUETE_CONTEXTO_DESTILADO_VISTA_UNICA_CLAUDE.md`) con las especificaciones visuales de Stitch, la taxonomía de tokens Obsidian y los componentes probados de OpenNewton.
3. **Prompt Constructor para Claude**: Generar un sobre XML puro (`PROMPT_CONSTRUCTOR_CLAUDE_DESIGN_VISTA_UNICA.xml`) listo para entregar a Claude Design / Claude Code para la codificación del componente maestro en Svelte 5.
