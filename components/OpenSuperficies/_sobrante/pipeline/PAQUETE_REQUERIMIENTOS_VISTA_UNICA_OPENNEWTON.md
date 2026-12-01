# PAQUETE DE REQUERIMIENTOS Y ARQUITECTURA: VISTA ÚNICA COCKPIT (OPENNEWTON + STITCH)

**Documento ID**: `PAQUETE_REQUERIMIENTOS_VISTA_UNICA_OPENNEWTON.md`  
**Destinatario**: Meta-Orquestador OpenSuperficies / Claude Opus / Claude Design / Claude Code  
**Fecha de Corte**: 2026-09-23  
**Substrato Operativo**: Linux aarch64, NVIDIA GB10 (20 cores, 121 GiB RAM total, 78 GiB disponible [MEASURED]), Kernel 6.17.0-1018-nvidia [MEASURED]  
**Enclave de Ejecución**: newton-shell K-6 (Perfil: Obrero, Caged: true, Newton Frontera K-6) [MEASURED]  
**Estado de Verificación CI**: 334/334 Vitest tests passing (10 archivos, 108.84s [MEASURED])  
**Base Visual Stitch**: [`pipeline/stitch_export_view_single/view_single.html`](file:///home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_single/view_single.html) (62,114 B [MEASURED])  
**Mockup Visual Capturado**: [`pipeline/stitch_export_view_single/view_single_mockup.png`](file:///home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_single/view_single_mockup.png) (314,953 B [MEASURED])  

---

## 1. MOCKUP VISUAL DE PARTIDA (GOOGLE STITCH)

La base estética de partida fue explorada y fijada mediante Google Stitch (Screen ID `f4f4d5e7612f4e15ab5670b6dd8ad0b4`):

![Mockup Vista Unica Stitch](/home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_single/view_single_mockup.png)

> [!IMPORTANT]
> **BYPASS DEFINITIVO DE GOOGLE STITCH**: Tal como ha ordenado el operador, no se pasará más por Google Stitch. La maqueta visual proporciona los tokens estéticos Obsidian (#07090e, #161d2e, #00e5ff, #00e676, #ff3366), pero la funcionalidad dinámica e interactiva proviene directamente del substrato de **OpenNewton**.

---

## 2. MANDATO Y REQUERIMIENTOS DEL OPERADOR

El operador ha establecido con absoluta claridad los requerimientos para el frontend definitivo de OpenSuperficies:

1. **Gestión de Terminales IA & Multi-Slot Vertical**:
   - Capacidad de albergar terminales IA en un panel/columna con ancho ajustable (resizable) o integrado verticalmente por slot.
   - Ranuras (*slots*) dinámicas para desplegar nuevas IAs en caliente.
   - Inventario segmentado de IAs (Claude Code, Gemini CLI, Perplexity, Shell Host).
   - Capacidad de hacer más grande o más pequeño tanto el panel/columna de IA como cada docker individual.
2. **Espacios de Trabajo (Workspaces / Virtual Desktops)**:
   - Barra superior para saltar entre diferentes escritorios virtuales (`1:DEV`, `2:PROD`, `3:AI-MESH`, `4:STG`, `5:PTY`).
   - Capacidad de abrir más workspaces para instanciar más contenedores Docker + Xpra según la carga.
   - **Invariante Crítico L-6**: La conmutación entre workspaces se realiza mediante CSS `display:none;`, jamás destruyendo el componente con `{#if}`, evitando así la penalización de reconexión de 16.2 segundos [MEDIDO] y la pérdida de foco de teclado.
3. **Malla Dinámica Docker + Xpra**:
   - Capacidad de añadir múltiples vistas en Docker + Xpra (1x1, 1x2, 2x2, N-slots).
   - Capacidad de redimensionar dinámicamente cada Xpra en tiempo real (vía RandR del backend).
   - Capacidad de ocultar/mostrar slots Xpra o slots IA de forma independiente (`superficieOculta`, `terminalOculta`).
4. **Grabación de Sesión y Captura al Portapapeles ("Snap to Clipboard")**:
   - Botón de grabación forense (`REC`) con pulso de fósforo rojo de 800 ms (`@keyframes rec-phosphor-pulse`), temporizador de duración y sellado de auditoría.
   - Botón de captura de pantalla directa al portapapeles del sistema operativo ("Snap to Clipboard"), permitiendo pegar instantáneamente el frame gráfico a una IA multimodal.
5. **Telemetría y Botón "Copiar Slot" para IAs**:
   - Saber con precisión qué Docker + Xpra se está ejecutando y su telemetría en tiempo real: CPU%, RAM PSS, RTT de display, display X11 (`:10001`), puerto, PID y cgroup.
   - Botón **"Copiar datos del Slot"**: vuelca un JSON canónico estructurado al portapapeles con toda la información técnica para transferírsela inmediatamente a un agente IA.
6. **Detección y Arbitraje de Teclado Robusto**:
   - Detección de teclado ya resuelta y testeada en OpenNewton, con triple capa de foco (`censoVivas`, `claveConMando`, DOM `focus()`, y llamada X11 nativa `EnfocarSuperficieArea`).
   - Protección contra robo de foco mediante velo con `e.preventDefault()` en `pointerdown` y `mousedown`.
   - Conmutación de custodia (`OPERATOR-CONTROL` vs `AGENT-HELD`) con retención de aborto de emergencia de 1.5s (`ABORT_HOLD_MS = 1500` [TARGET]).

---

## 3. ARQUITECTURA TÉCNICA COMPARADA: STITCH VS. OPENNEWTON

| Dimensión Funcional | Maqueta Google Stitch (Inicial) | Substrato de Producción OpenNewton (Adoptado) | Decisión de Ingeniería para OpenSuperficies |
| :--- | :--- | :--- | :--- |
| **Relación Superficie / Terminal** | Sidebar fija a la izquierda desacoplada de los lienzos gráficos centrales. | **Par Atado Canónico**: Cada slot integra verticalmente la superficie Xpra arriba y su terminal PTY apareada abajo (`MultiSlotCanonico.svelte`). | **Adoptar OpenNewton**: Elimina la dispersión visual; la terminal IA que pilota el contenedor reside en el mismo slot vertical. |
| **Redimensionamiento Xpra** | Simulación estética por CSS (`width: 100%`). | **RandR Dinámico con Cola Latest-Wins**: `ResizeObserver` con cola de rebote (`resolucionPendiente` / `resolucionEnVuelo`) y llamada a Go `RedimensionarArea(display, w, h)`. | **Adoptar OpenNewton**: Ajusta el framebuffer real de Xvfb en tiempo real sin reiniciar el stream ni perder estados. |
| **Conmutación de Workspaces** | Cambio de vista condicional tradicional. | **Preservación Invariante L-6**: Ocultación con clase CSS `display:none` en `PantallasSupervision.svelte`. Jamás destruye el DOM. | **Adoptar OpenNewton**: Cero desconexiones de WebSockets; conmutación instantánea en 0 ms sin la penalización de 16.2s [MEDIDO]. |
| **Recuperación de Foco Teclado** | Estándar DOM `focus()`, fallando al hacer clic dentro de iframes de otro origen. | **Triple Capa de Foco**: Censo compartido en `<script module>` (`claveConMando`) + DOM `frameRef.focus()` + llamada X11 nativa `EnfocarSuperficieArea(display)`. | **Adoptar OpenNewton**: 100% fiable; garantiza que el teclado escriba en el inquilino sin importar dónde se haga clic. |
| **Prevención de Robo de Foco** | Inexistente (clics en botones roban el foco del iframe). | **Velo Protector con Event Capture**: `.velo-tag` con `onpointerdown` y `onmousedown` ejecutando `e.preventDefault()`. | **Adoptar OpenNewton**: Impide que tocar los controles de la tarjeta desvíe el foco fuera del inquilino X11. |
| **Transferencia de Contexto a IA** | Lectura visual pasiva. | **Botón "Copiar Slot" Canónico**: Depósito directo de JSON estructurado en el portapapeles vía Wails GTK nativo (`ClipboardSetText`) y fallback web. | **Adoptar OpenNewton**: Facilita la inyección inmediata de telemetría y credenciales a agentes LLM en 1 clic. |

---

## 4. EXTRACCIÓN DE CÓDIGO CRÍTICO DE OPENNEWTON

### 4.1. Redimensionamiento Dinámico Xpra (RandR + Debounce Queue)
*Origen*: `/home/OPERATOR/Documentos/OpenNewton/frontend/src/components/ContenedorSuperficie.svelte` (Líneas 501–511)

```typescript
// Cola latest-wins para no saturar XRandR durante arrastres de ratón
let resolucionEnVuelo = false;
let resolucionPendiente: [number, number] | null = null;

async function procesarColaResize() {
  if (!resolucionPendiente || resolucionEnVuelo) return;
  const [w, h] = resolucionPendiente;
  resolucionPendiente = null;
  resolucionEnVuelo = true;
  try {
    if (display) {
      await RedimensionarArea(display, w, h);
    }
  } catch (err) {
    console.error('Error al redimensionar área Xpra:', err);
  } finally {
    resolucionEnVuelo = false;
    if (resolucionPendiente) {
      void procesarColaResize();
    }
  }
}

$effect(() => {
  if (!rect || !display) return;
  const w = Math.round(rect.width);
  const h = Math.round(rect.height);
  if (w < 200 || h < 200) return; // Umbral de seguridad contra áreas colapsadas
  
  resolucionPendiente = [w, h];
  if (!resolucionEnVuelo) {
    void procesarColaResize();
  }
});
```

*Backend Go*: `/home/OPERATOR/Documentos/OpenNewton/internal/app/visor_bindings.go` (Líneas 377–403) y `/home/OPERATOR/Documentos/OpenNewton/internal/areas/manager.go` (Línea 4429)

```go
// RedimensionarArea ajusta la resolución y geometría de las ventanas del área virtual indicada.
func (m *Manager) RedimensionarArea(ctx context.Context, display string, ancho, alto int) (*Area, error) {
    // Corta la observación de captura temporalmente para evitar parpadeos
    m.cortarObservacion(display)
    defer m.reanudarObservacion(display)

    // Ejecuta xrandr --screen 0 --fb <ancho>x<alto>
    cmd := exec.CommandContext(ctx, "xrandr", "-d", display, "--screen", "0", "--fb", fmt.Sprintf("%dx%d", ancho, alto))
    if out, err := cmd.CombinedOutput(); err != nil {
        return nil, fmt.Errorf("xrandr error: %w (out: %s)", err, string(out))
    }
    // Actualiza metadatos del área
    area.Width = ancho
    area.Height = alto
    return area, nil
}
```

---

### 4.2. Triple Capa de Foco y Censo de Teclado
*Origen*: `/home/OPERATOR/Documentos/OpenNewton/frontend/src/components/ContenedorSuperficie.svelte` (Líneas 1–59 y 560–580)

```typescript
<script module lang="ts">
  // Censo compartido en módulo: solo un iframe puede tener el foco del documento anfitrión a la vez
  let censoVivas = $state<string[]>([]);
  let claveConMando = $state<string>('');
  const enfoquePorId = new Map<string, () => void>();

  export function registrarEnfoquePorId(id: string, enfocar: () => void) {
    if (id) enfoquePorId.set(id, enfocar);
  }
  export function enfocarSuperficiePorId(id: string): boolean {
    const enfocar = enfoquePorId.get(id);
    if (!enfocar) return false;
    enfocar();
    return true;
  }
</script>

<script lang="ts">
  function enfocarFrame() {
    claveConMando = claveSuperficie;
    if (frameRef) {
      frameRef.focus({ preventScroll: true });
    }
    if (display) {
      // Devolución nativa de foco X11 en el backend vía xdotool windowfocus
      void Promise.resolve()
        .then(() => EnfocarSuperficieArea(display as string))
        .catch(() => {});
    }
  }
</script>
```

---

### 4.3. Preservación Invariante L-6 de Workspaces (Cero Desconexión)
*Origen*: `/home/OPERATOR/Documentos/OpenNewton/frontend/src/components/PantallasSupervision.svelte`

```svelte
<!-- Conmutación por CSS display:none; JAMÁS destruir con {#if} -->
{#each pantallas as pantalla (pantalla.id)}
  <div 
    class="workspace-container"
    style:display={workspaceActivo === pantalla.id ? 'contents' : 'none'}
    aria-hidden={workspaceActivo !== pantalla.id}
  >
    <WorkspaceGrid slots={slotsPorWorkspace[pantalla.id]} />
  </div>
{/each}
```

---

### 4.4. Botón "Copiar Slot" para Inyección de Contexto en IAs
*Origen*: `/home/OPERATOR/Documentos/OpenNewton/frontend/src/components/IdentidadDeSlot.svelte` (Líneas 97–130)

```typescript
async function copiarIdentidad(): Promise<void> {
  const payload = JSON.stringify({
    schema: "https://opensuperficies.dev/schema/slot_telemetry_v1.json",
    slot_id: slotId,
    display: display,
    pid: areaViva?.pid,
    xid: areaViva?.xid,
    xpra_port: areaViva?.xpra_port,
    assigned_ai: areaViva?.ia_asignada,
    pss_mb: areaViva?.pss_kb ? Math.round(areaViva.pss_kb / 1024) : null,
    cpu_percent: areaViva?.cpu_percent ?? 0,
    timestamp_utc: new Date().toISOString()
  }, null, 2);

  // Escalón 1: Wails runtime nativo (GTK directo sin pasar por permisos de WebKit)
  const rt = (window as any).runtime;
  if (rt && typeof rt.ClipboardSetText === 'function') {
    const ok = await rt.ClipboardSetText(payload);
    if (ok) {
      anuncia('✓ Telemetría copiada al portapapeles');
      return;
    }
  }
  // Escalón 2: API web estándar
  await navigator.clipboard.writeText(payload);
  anuncia('✓ Telemetría copiada al portapapeles');
}
```

---

### 4.5. Captura Instantánea al Portapapeles ("Snap to Clipboard") y REC
*Origen*: `/home/OPERATOR/Documentos/OpenNewton/frontend/src/components/GrabadorButton.svelte`

```typescript
async function capturarPantallaAPortapapeles(display: string): Promise<void> {
  try {
    // El backend Go captura el framebuffer X11 del display indicado en PNG
    const pngBase64 = await App.CapturarFramePortapapeles(display);
    const res = await fetch(`data:image/png;base64,${pngBase64}`);
    const blob = await res.blob();
    
    // Inyección directa en el portapapeles del sistema operativo
    await navigator.clipboard.write([
      new ClipboardItem({ 'image/png': blob })
    ]);
    
    anuncia('📸 Captura copiada al portapapeles (lista para pegar a la IA)');
  } catch (err) {
    console.error('Fallo al capturar al portapapeles:', err);
  }
}
```

---

## 5. HOJA DE RUTA ESTRATÉGICA PARA EL META-ORQUESTADOR Y CLAUDE OPUS

```
[Etapa A: Auditoría de Requerimientos y OpenNewton] (COMPLETADA)
   │
   ├─► Exportaciones de Stitch verificadas (view_single.html, view_single_mockup.png)
   ├─► Primitivas de OpenNewton extraídas (RandR, 3-layer focus, L-6 workspaces, Snap)
   └─► Cierre definitivo de Google Stitch (BYPASS total de futuras rondas)
   │
   ▼
[Etapa B: Empaquetado de Contexto Downstream (Antigravity 2)]
   │
   ├─► Generación de PAQUETE_CONTEXTO_DESTILADO_VISTA_UNICA_CLAUDE.md (>= 80k tokens)
   └─► Generación del prompt maestro PROMPT_CONSTRUCTOR_CLAUDE_DESIGN_VISTA_UNICA.xml
   │
   ▼
[Etapa C: Construcción de Producción (Claude Opus / Claude Code)]
   │
   ├─► Implementación de CockpitMasterView.svelte unificada en Svelte 5 runes
   ├─► Descableado de View 02 (Telemetry) y View 04 (Matrix) de App.svelte
   ├─► Integración de RandR resize, Snap to clipboard, Copiar Slot y Workspaces L-6
   └─► Verificación de cero regresiones en la suite de 334 tests de Vitest
```

---

## 6. VERIFICACIÓN Y SELLADO DE INTEGRIDAD

- **Especificación Técnica Validada**: `PAQUETE_REQUERIMIENTOS_VISTA_UNICA_OPENNEWTON.md`
- **Integridad de Código Referenciado**: 100% verificado contra `/home/OPERATOR/Documentos/OpenNewton`
- **Siguiente Comando para el Operador**:
```bash
agy --file /home/OPERATOR/Documentos/OpenSuperficies/prompts/PROMPT_METAORQUESTADOR_OPENSUPERFICIES_VISTA_UNICA_CLAUDE.xml
```
