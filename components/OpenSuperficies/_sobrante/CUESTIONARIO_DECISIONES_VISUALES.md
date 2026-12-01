# VISUAL DESIGN DECISION QUESTIONNAIRE
<!-- CUESTIONARIO DE DECISIONES DE DISEÑO VISUAL PARA EL OPERADOR Y ARTISTA VISUAL -->

**Harness Reference:** `OpenDesign`  
**Pipeline Stage:** `01_DISCOVERY_AND_QUESTIONNAIRE`  
**Output Destination:** `CUESTIONARIO_DECISIONES_VISUALES.md`  
**Normative Spec Reference:** `/home/OPERATOR/Vídeos/OpenDesign/00_CORE_BUNDLE/01_STITCH_CANONICAL_SPEC.md`  
**Baseline Template:** `/home/OPERATOR/Vídeos/OpenDesign/00_CORE_BUNDLE/02_GOLDEN_MASTER_TEMPLATE.md`  
**Target Project:** `/home/OPERATOR/Documentos/OpenSuperficies`  

---

## Instructions for the Operator / Instrucciones para el Operador

> **¡Bienvenido a la fase de descubrimiento visual para OpenSuperficies!**  
> Este cuestionario captura tus preferencias estéticas, ergonomía operativa y prioridades visuales para sintetizar la especificación `DESIGN.md` y los paquetes de vista para Google Stitch.  
>
> - **Cómo elegir:** Marca tu selección con `[x]` entre los corchetes, o escribe valores personalizados en los campos provistos.  
> - **Sin jerga técnica de backend:** Enfócate en cómo se ve, se siente y guía la mirada del operador en el cockpit de hipervisor.

---

## Part 1: Color Palette & Atmospheric Mood
<!-- PARTE 1: PALETA DE COLOR Y AMBIENTACIÓN VISUAL -->

Selecciona la personalidad visual que definirá el lienzo y la jerarquía de superficies en OpenSuperficies.

### Palette Options (Selecciona Una):

- [ ] **Option A: Cyberpunk Obsidian (Deep Night Telemetry)** *(Recomendado para cockpits de telemetría)*  
  *Lienzo negro ultra-profundo con cian eléctrico de alto contraste e indicadores de estado neón.*  
  - Canvas Void: `#07090E` (Vacío ultra-profundo)  
  - Surface Base: `#0E131F` (Azul medianoche oscuro)  
  - Surface Raised: `#161D2E` (Elevación modular de tarjetas)  
  - Border Subtle: `#222D42` (Borde estructural limpio)  
  - Accent Action: `#00E5FF` (Cian eléctrico de alta visibilidad)  
  - Status Indicators: `#00E676` (Esmeralda nominal), `#FFB000` (Ámbar aviso), `#FF3355` (Coral crítico)  
  - *Atmósfera:* Centro de control de misión, pantallas de radar, cero fatiga visual en entornos oscuros.

- [ ] **Option B: Aviation Monospace / Tactical Flight Deck**  
  *Instrumental táctico estilo cabina de avión militar, con avisos ámbar de alto contraste y lecturas nítidas.*  
  - Canvas Void: `#0A0E17` (Antracita de cabina táctica)  
  - Surface Base: `#121926` (Panel de instrumentos de aviónica)  
  - Surface Raised: `#1B2436` (Bisel de instrumentación)  
  - Border Subtle: `#2A364F` (Borde de aluminio mecanizado)  
  - Accent Action: `#FFB000` (Ámbar táctico de aviónica)  
  - Status Indicators: `#10B981` (Verde radar), `#F59E0B` (Ámbar precaución), `#EF4444` (Rojo alarma maestra)  
  - *Atmósfera:* Cabina aeroespacial, operaciones de defensa, instrumental físico táctil de alta fiabilidad.

- [ ] **Option C: Minimal Swiss Monochrome (Pure Bauhaus / Architectural)**  
  *Lienzo oscuro disciplinado y monocromático con tipografía quirúrgica y un único acento enérgico.*  
  - Canvas Void: `#121212` (Gris oscuro neutro puro)  
  - Surface Base: `#1E1E1E` (Superficie mate de estudio)  
  - Surface Raised: `#2A2A2A` (Elevación modular)  
  - Border Subtle: `#383838` (Divisor milimétrico)  
  - Accent Action: `#FF4400` (Naranja de seguridad internacional)  
  - Status Indicators: `#22C55E` (Verde nominal), `#EAB308` (Amarillo aviso), `#DC2626` (Rojo peligro)  
  - *Atmósfera:* Elegancia Dieter Rams, estudio de diseño arquitectónico, cero distracciones.

- [ ] **Option D: Cybernetic Emerald / Bioluminescent Abyssal**  
  *Lienzo abisal oceánico con tonos verde esmeralda fosforescente, cian bioluminiscente y violeta profundo.*  
  - Canvas Void: `#030B14` (Vacío de fosa abisal)  
  - Surface Base: `#071828` (Azul casco sumergido)  
  - Surface Raised: `#0E273F` (Cápsula de presión)  
  - Border Subtle: `#1A3B5C` (Línea de contorno luminiscente)  
  - Accent Action: `#00F5D4` (Turquesa fosforescente)  
  - Status Indicators: `#70E000` (Verde alga), `#FFD166` (Oro luz solar), `#F72585` (Magenta abisal)  
  - *Atmósfera:* Monitor biológico neural, estación de investigación subacuática.

- [ ] **Option E: Custom Color Palette / Paleta Personalizada**  
  *Especifica los códigos hexadecimales (deben cumplir WCAG 2.2 AA/AAA con contraste $\ge 4.5:1$):*  
  - Canvas Void (Fondo): `__________`  
  - Surface Base: `__________`  
  - Surface Raised: `__________`  
  - Border Subtle: `__________`  
  - Text Primary: `__________`  
  - Text Secondary: `__________`  
  - Accent Action Primary: `__________`  
  - Status Critical / Alert: `__________`  

### Lighting & Surface Depth Style:
- [ ] **Pure Flat & Hairline Borders:** Bordes de 1px (`#222D42`), cero sombras paralelas, geometría plana ultra-nítida.
- [ ] **Subtle Phosphor Glow:** Suave resplandor luminoso (bloom exterior de 1-2px) en conmutadores activos y alertas.
- [ ] **Deep Elevation Layers:** Sombras proyectadas visibles (`rgba(0,0,0,0.6)`) separando cajones y modales del lienzo base.

---

## Part 2: Typography Personality & Reading Rhythm
<!-- PARTE 2: PERSONALIDAD TIPOGRÁFICA Y RITMO DE LECTURA -->

### Typographic Persona (Selecciona Una):

- [ ] **Option A: Clean Industrial (Inter + JetBrains Mono)** *(Recomendado)*  
  *Sans-serif neutra y ultra-legible para etiquetas y cabeceras, junto a monospace tabular para telemetría.*  
  - Etiquetas UI y Cabeceras: **Inter**  
  - Telemetría y Métricas: **JetBrains Mono** (`tnum`, `zero`)  
  - *Sensación:* Cockpit profesional de nivel corporativo, absorción visual instantánea de datos.

- [ ] **Option B: Futuristic Geometric (Space Grotesk / Plus Jakarta Sans + Fira Code)**  
  *Personalidad tecnológica angular y marcada, con cortes geométricos modernos.*  
  - Etiquetas UI y Cabeceras: **Space Grotesk** o **Plus Jakarta Sans**  
  - Telemetría y Métricas: **Fira Code**  
  - *Sensación:* Consola de IA de nueva generación, instrumental de hardware de vanguardia.

- [ ] **Option C: Pure Technical Monospace (All JetBrains Mono)**  
  *100% tipografía de ancho fijo en toda la interfaz (menús, etiquetas, métricas y registros).*  
  - Etiquetas UI y Cabeceras: **JetBrains Mono Bold**  
  - Telemetría y Métricas: **JetBrains Mono Regular**  
  - *Sensación:* Terminal retro-futurista, consola hacker sobria, alineación tabular estricta.

- [ ] **Option D: Custom Typography Pairing:**  
  - Tipografía Principal UI: `__________`  
  - Tipografía Telemetría / Números: `__________`  

### Numeric Telemetry Formatting:
- [x] **Enforce Tabular Figures:** Cifras numéricas de ancho fijo obligatorias (`font-feature-settings: 'tnum' 1, 'zero' 1`) para evitar baile de dígitos en tiempo real.

---

## Part 3: Information Density & Spatial Scale
<!-- PARTE 3: DENSIDAD DE INFORMACIÓN Y ESCALA ESPACIAL -->

### Spatial Density Profile (Selecciona Una):

- [ ] **Option A: Ultra-Dense Cockpit (High-Telemetry Maximum Throughput)**  
  *Diseñado para supervisión técnica intensiva de múltiples cápsulas y microVMs concurrentes.*  
  - Paso de espaciado base: **4px / 8px**  
  - Altura de controles principales: **28px – 32px**  
  - Tamaño de texto corporal: **11px – 12px**  
  - Relleno: Minimalista (4px padding, 8px gutters)  
  - *Experiencia:* Cero espacio desaprovechado. Todo visible sin scroll innecesario.

- [ ] **Option B: Balanced Operational (Mission Control Standard)** *(Recomendado)*  
  *Equilibrio óptimo entre densidad de telemetría y descanso visual.*  
  - Paso de espaciado base: **8px / 16px**  
  - Altura de controles principales: **32px – 36px**  
  - Tamaño de texto corporal: **13px**  
  - Relleno: Confortable (8px – 12px padding, 16px gutters)  
  - *Experiencia:* Ergonomía profesional, escaneo visual cognitivo rápido y sin fatiga.

- [ ] **Option C: Spacious Dashboard (Executive & Monitoring Overview)**  
  *Márgenes generosos, tarjetas métricas grandes y postura visual relajada.*  
  - Paso de espaciado base: **12px / 24px**  
  - Altura de controles principales: **40px – 44px**  
  - Tamaño de texto corporal: **14px – 15px**  
  - Relleno: Amplio (16px – 24px padding, 24px gutters)  

### Spatial Rule Compliance:
- [x] **16-Pixel Macroblock Discipline:** Límites espaciales ajustados a múltiplos de 16 ($W, H \equiv 0 \pmod{16}$) con $\text{CLS} = 0.000$ medido en WebKitGTK.

---

## Part 4: Corner Radii & Geometry (Shapes & Silhouettes)
<!-- PARTE 4: RADIO DE ESQUINAS Y GEOMETRÍA -->

### Corner Geometry (Selecciona Una):

- [ ] **Option A: Sharp Technical (0px - 90-degree Hard Angles)**  
  *Geometría rectangular pura sin redondeos.*  
  - Radio de controles: `0px` | Tarjetas/Paneles: `0px` | Insignias: `0px`  
  - *Sensación:* Equipo militar en rack, monitor industrial de precisión.

- [ ] **Option B: Subtly Precision-Chamfered (2px – 4px Rounded)** *(Recomendado)*  
  *Redondeo sutil de ingeniería que suaviza los píxeles sin caer en burbujas.*  
  - Radio de controles: `4px` | Tarjetas/Paneles: `4px` | Overlays/Modales: `8px` | Insignias: `2px`  
  - *Sensación:* Herramienta de aluminio maquinado CNC, cockpit aeroespacial.

- [ ] **Option C: Modern Pill & Rounded Curves (6px – 12px + Full Pill Badges)**  
  *Estética contemporánea con esquinas redondeadas suaves.*  
  - Radio de controles: `8px` | Tarjetas/Paneles: `12px` | Insignias: `9999px` (Píldora completa)  

---

## Part 5: Interaction Dynamics & Feedback Feel
<!-- PARTE 5: DINÁMICA DE INTERACCIÓN Y SENSACIÓN TÁCTIL -->

### Interaction Speeds:
- [ ] **Instantaneous & Tactile ($\le 50\text{ ms}$):** Transiciones inmediatas sin retardos.
- [ ] **Snappy Precision ($100\text{ ms} - 150\text{ ms}$):** Micro-transiciones con aceleración ultra-rápida.
- [ ] **Smooth Organic ($200\text{ ms} - 250\text{ ms}$):** Suaves curvas de entrada y salida fluidas.

### Critical Action Confirmation Pattern (Detención o Destrucción de Cápsula):
- [ ] **Two-Step Physical Arming Switch:** Interruptor previo de "ARMADO" antes de pulsar Detener o Reset.
- [ ] **Inline Hold-to-Confirm (Long Press):** Mantener presionado el botón 1.5 segundos con indicador de progreso circular.
- [ ] **Modal Dialog Confirmation:** Ventana modal de alto contraste con atajo de teclado (`Enter` confirmar, `Esc` cancelar).

---

## Part 6: Discovered Views Catalog & View-by-View Decisions
<!-- PARTE 6: CATÁLOGO DE VISTAS DESCUBIERTAS Y DECISIONES POR VISTA -->

<!-- DISCOVERED_VIEWS_BEGIN -->
### View 1: VIEW-01 · Cockpit Multi-Capsule Viewport & Master Canvas
- **Route / Component Path:** `/` (`cockpit/frontend/src/App.svelte`, `PilaMultislot.svelte`, `MasterCanvas.svelte`, `CapsuleCard.svelte`)
- **What the Operator Sees & Decides (Plain Language):**  
  > El operador visualiza la rejilla o pila vertical de cápsulas activas (MicroVMs, contenedores systemd-nspawn y escritorios remotos Xpra). Desde aquí supervisa el estado de vida de cada superficie, controla el foco operativo (solo lectura vs control interactivo), gestiona el tamaño 1/6 o 1/3, y decide qué contenedor adjuntar o liberar.

#### Operator Decisions for View 1:
1. **Hero Component / Visual Centerpiece:**
   - [ ] Live visual telemetry canvas / master viewport scissoring (Lienzo WebGL2 central scissored)
   - [ ] High-density operational data table / matrix with real-time status indicators
   - [ ] Multi-card grid showing operational units / capsules
   - [ ] Split workstation: Left capsule switcher + Right interactive viewport
   - [ ] Other / Custom: `___________________________________________________`

2. **Visual Hierarchy Priority:**
   - [ ] **Zone I (Top Bar / Primacy):** Barra global de 40px con identidad del slot, estado srfd, alerta de salud y paginador.
   - [ ] **Zone II (Central Valley):** Superficie remota interactiva de 1264x1024px con recorte macrobloque 16px.
   - [ ] **Zone III (Bottom Bar / Recency):** Tira de telemetría de cápsula y disparador del cajón de terminales.

3. **Dynamic Metrics & Sensor Style:**
   - [ ] Compact numeric pill badges (`[ 1.2% CPU ]`, `[ 342 MiB ]`, `[ LIVE: 4 ]`)
   - [ ] Real-time sparkline trend curves (minigráficas de actividad de CPU y red de los últimos 60s)
   - [ ] Circular radial progress dials / medidores VU
   - [ ] Glowing status LEDs (Verde `●` Nominal, Ámbar `▲` Degradado, Rojo `■` Brecha)

4. **Empty State Behavior (Sin cápsulas adjuntas):**
   - [ ] Blueprint técnico con esquema de rejilla y botón prominente "INICIAR CÁPSULA"
   - [ ] Radar scan sweep animado aguardando conexión con srfd UDS
   - [ ] Diagnóstico de terminal minimalista con guía de comandos CLI

---

### View 2: VIEW-02 · Telemetry Strip & Hardware Isolation Gauges
- **Route / Component Path:** `/telemetry` (`cockpit/frontend/src/lib/cards/TelemetryStrip.svelte`, `CapsuleBadge.svelte`, `visor.ts`)
- **What the Operator Sees & Decides (Plain Language):**  
  > Barra o panel de telemetría en tiempo real que reporta consumo de CPU, memoria RAM reservada vs soberana, tráfico de red Rx/Tx, estado de las 9 compuertas de seguridad MicroVM (A-I), leasing de extensiones PBX (300-699) y testigo de grabación de sesión de auditoría forense. El operador evalúa fugas de recursos o degradaciones de rendimiento antes de autorizar nuevas cargas.

#### Operator Decisions for View 2:
1. **Hero Component / Visual Centerpiece:**
   - [ ] Cluster de indicadores métricos numéricos de alta densidad con barras de saturación
   - [ ] Matriz de compuertas lógicas MicroVM (Gating A-I) con leds de autorización
   - [ ] Gráfica en tiempo real de ancho de banda y carga de CPU
   - [ ] Inspector lateral desplegable con desglose de consumo por slot

2. **Visual Hierarchy Priority:**
   - [ ] **Zone I (Top Bar / Primacy):** Cifra global agregada de consumo del host (121 GiB / GB10)
   - [ ] **Zone II (Central Valley):** Desglose detallado por cápsula individual
   - [ ] **Zone III (Bottom Bar / Recency):** Estado del socket srfd y latencia de ciclo

3. **Dynamic Metrics & Sensor Style:**
   - [ ] Píldoras numéricas tabulares con código de color dinámico
   - [ ] Micro-sparklines integrados en cada métrica
   - [ ] Tacómetros semicirculares compactos

---

### View 3: VIEW-03 · Collapsible Terminal Drawer & PTY Agent Console
- **Route / Component Path:** `/terminal-drawer` (`cockpit/frontend/src/lib/terminal/CajonAgentes.svelte`, `TerminalPanel.svelte`, `termguard.ts`)
- **What the Operator Sees & Decides (Plain Language):**  
  > Cajón inferior colapsable de 240px que aloja terminales de control y consolas de agentes autónomos (Claude Code, Gemini CLI, shells bash enjaulados). El operador interactúa con la línea de comandos de las cápsulas, supervisa ejecuciones autónomas y conmuta entre agentes sin abandonar la visualización gráfica de la superficie.

#### Operator Decisions for View 3:
1. **Hero Component / Visual Centerpiece:**
   - [ ] Pestañas de agentes con terminal xterm.js blindada (Termguard activo, sin canvas addons)
   - [ ] Vista dividida terminal dual (Consola del Agente a la izquierda, Shell del Sistema a la derecha)
   - [ ] Consola flotante minimizable con monitor de eventos en tiempo real

2. **Visual Hierarchy Priority:**
   - [ ] **Zone I (Top Bar / Primacy):** Selector de agente activo y estado de conexión WebSocket
   - [ ] **Zone II (Central Valley):** Buffer de salida de terminal con tipografía JetBrains Mono
   - [ ] **Zone III (Bottom Bar / Recency):** Línea de comandos interactiva y botón de colapso rápido

3. **Empty State Behavior (Sin sesión de agente):**
   - [ ] Prompt minimalista con sugerencias de inicio rápido (`srf conectar`, `claude`)
   - [ ] Estado de espera pasiva con cursor intermitente discreto

---

### View 4: VIEW-04 · Multi-Screen Virtual Workspace Selector & Slot Relocation Matrix
- **Route / Component Path:** `/workspace-matrix` (`cockpit/frontend/src/lib/stack/pantallas.ts`, `fenwick.ts`)
- **What the Operator Sees & Decides (Plain Language):**  
  > Selector de espacios de trabajo y pantallas virtuales que permite redistribuir cápsulas entre monitores o slots, gestionar la migración de superficies huérfanas (`PANTALLA_PRIMERA`) y calcular la disposición geométrica de tarjetas mediante árbol prefix-sum de Fenwick. El operador organiza visualmente su entorno de trabajo de alta resolución.

#### Operator Decisions for View 4:
1. **Hero Component / Visual Centerpiece:**
   - [ ] Matriz visual de pantallas en miniatura con arrastre y recolocación de cápsulas
   - [ ] Selector tipo pestañas de pantalla superior con contador de cápsulas vivas
   - [ ] Lista compacta de espacios de trabajo con acceso directo numérico (F1..F6)

2. **Visual Hierarchy Priority:**
   - [ ] **Zone I (Top Bar / Primacy):** Identificador del monitor activo y modo de ventana (1/6 o 1/3)
   - [ ] **Zone II (Central Valley):** Previsualización en cuadrícula de los escritorios asignados
   - [ ] **Zone III (Bottom Bar / Recency):** Acciones de crear/cerrar pantalla y migración de slots
<!-- DISCOVERED_VIEWS_END -->

---

## Part 7: Operator Approval & Execution Seal
<!-- PARTE 7: APROBACIÓN DEL OPERADOR Y SELLO DE EJECUCIÓN -->

Una vez completadas tus selecciones, confirma tus elecciones para autorizar la síntesis del `DESIGN.md` definitivo y la generación de los paquetes de trabajo en la Etapa 3.

- [ ] **AUTHORIZATION GRANTED:** Las selecciones estéticas y prioridades de vista anteriores representan la dirección visual aprobada para OpenSuperficies. Antigravity 2 queda autorizado para generar el paquete de trabajo de la Etapa 3 (`PROMPT_NUEVA_VENTANA_ANTIGRAVITY2_WORKER_STAGE3_STITCH.xml`).

**Operator Callsign / Name:** `___________________________`  
**Date / Timestamp:** `___________________________`  
**Target Project Directory:** `/home/OPERATOR/Documentos/OpenSuperficies`  
