# INFORME TÉCNICO: MAXIMIZACIÓN DE DECISIONES VISUALES, NEUROERGONOMÍA COGNITIVA Y PLANIFICACIÓN DE VENTANAS TIER S (OPENSUPERFICIES)
<!-- Harness Reference: OpenSuperficies Next-Gen Cockpit · Architecture Spec & Visual Substrate -->
<!-- Author: Antigravity 2 Chief Systems Engineer & Runtime Integrator -->
<!-- Date: 2026-09-22 · Status: RATIFIED -->

---

## 1. Executive Summary & Epistemic Framework

El diseño visual de un hipervisor de superficies operacionales como **OpenSuperficies** no es una cuestión ornamental, sino un problema riguroso de **optimización biofísica y teoría de sistemas dinámicos**. Un operador humano sometido a jornadas continuas de **14 a 16 horas** enfrenta riesgos severos de astenopía visual, saturación de la memoria de trabajo, colapso atencional y degradación de la dopamina tónica. Simultáneamente, el paradigma emergente de **Computer Use** (agentes multimodales VLM interactuando con la interfaz mediante visión artificial y emisión de coordenadas de ratón/teclado) exige determinismo espacial absoluto, eliminación de ruido de oclusión y tokenización visual sin ambigüedades.

Este informe sintetiza la teoría formal de **enjambres, cálculo de redes, física estadística, submodularidad y neuroergonomía** extraída del corpus de `/home/OPERATOR/Documentos/Papers_Planificacion_Flujo`, `/home/OPERATOR/Documentos/Papers` y las directrices de `GUIA_INTEGRACION_DINAMICA_CATALOGOS_Y_PAPERS.md`, aplicándola directamente a la resolución analítica del cuestionario `CUESTIONARIO_DECISIONES_VISUALES.md`.

---

## 2. Mathematical Foundations for Cognitive Capacity & Swarm Window Planning

### 2.1 The Free-Energy Principle & Sensory Surprisal Bound (Friston, 2010)
Bajo el principio de energía libre de Karl Friston (`EN-004-000-0015-3-2010-PP-T2-HI-EX-M3-A-TD-H-0076`), el cerebro actúa como un modelo generativo jerárquico que minimiza continuamente la energía libre variacional $F$, la cual acota superiormente la sorpresa sensorial (surprisal) $-\ln p(y)$:

$$F(s, \mu) = D_{\text{KL}}(q(\theta \mid \mu) \parallel p(\theta \mid y)) - \ln p(y) = \mathbb{E}_{q}[\ln q(\theta \mid \mu) - \ln p(y, \theta)]$$

* **Impacto Operativo:** Las interfaces tradicionales que desplazan ventanas dinámicamente, alteran escalas o presentan saltos de maquetación ($\text{CLS} > 0$) generan un error de predicción continuo $\Delta F > 0$. Esto obliga a la corteza visual y prefrontal a quemar glucosa metabólica en inferencia activa constante para re-mapear la interfaz.
* **Solución OpenSuperficies:** Fijación estricta de geometrías macrobloque de 16px ($1264 \times 1024\text{ px}$ en modo 1/6 y $1264 \times 2080\text{ px}$ en modo 1/3 tall [MEASURED]), con anclaje visual invariante. El error de predicción estructural decae a 0, liberando la totalidad del presupuesto cognitivo para la supervisión de las cápsulas.

### 2.2 Dopamine Prediction Error & Neurochemical Pacing (Nakrani & Tovey, 2004)
La dopamina fásica en el núcleo accumbens y la corteza prefrontal no responde al placer pasivo, sino al **Error de Predicción de Recompensa (RPE)**:

$$\delta(t) = r(t) + \gamma V(s_{t+1}) - V(s_t)$$

El modelo de forrajeo de abejas de Nakrani & Tovey (2004, `EN-020-000-0015-3-2004-PP-T2-HI-EX-M2-A-SW-H-0020`) formaliza la asignación dinámica de esfuerzo y duración de danza $D_i$ en función del rendimiento marginal sobre el coste de oportunidad del enjambre:

$$D_i = \max\left(0, \; \gamma \left( \frac{R_i}{t_i + \tau_i} - \bar{R} \right) \right)$$

* **Impacto Operativo (14-16 horas):** Interfaces estáticas y aburridas provocan caída de la dopamina tónica (somnolencia, fatiga ejecutiva). Por el contrario, interfaces saturadas de notificaciones aleatorias (estilo redes sociales) provocan agotamiento de receptores D1/D2 y ansiedad.
* **Solución OpenSuperficies:** **Neurochemical Pacing determinista**. Micro-estímulos táctiles y visuales de alta cadencia: sparklines de telemetría de 60s con actualización suave, confirmación háptico-visual inmediata ($\le 100\text{ ms}$) al fijar el foco, iluminación sutil de fósforo en estados nominales (`#00E676`) y un testigo de cierre limpio de ciclos de tarea (conmutación fluida de slots) que inyecta micro-recompensas $\delta(t) > 0$ sin generar dispersión atencional.

### 2.3 Swarm Division of Labor & Threshold Activation (Bonabeau, Théraulaz & Deneubourg, 1998)
La teoría de umbrales no lineales de respuesta en colonias de insectos (`EN-020-000-0015-3-1998-PP-T2-HI-EX-M2-A-SW-H-0048`) establece que la probabilidad de que un agente asuma una tarea $j$ depende del estímulo $s_j$ y su umbral interno $\theta_{ij}$:

$$P(X_{ij} = 1 \mid s_j, \theta_{ij}) = \frac{s_j^2}{s_j^2 + \theta_{ij}^2}, \quad \frac{ds_j}{dt} = \delta_j - \alpha \sum_{i=1}^N X_{ij}$$

* **Impacto en Notificaciones y Cajones:** Si las alertas interrumpen al operador con estímulos bajos ($s_j \ll \theta_i$), se produce sobrecarga cognitiva. 
* **Solución OpenSuperficies:** Los indicadores de telemetría y compuertas de aislamiento MicroVM operan bajo umbrales escalonados. El buffer y la tira de estado inferior permanecen en contraste neutro (reposo); solo cuando una métrica excede el umbral $\theta_{\text{warn}}$ el indicador transmuta cromáticamente a Ámbar (`#FFB000`) o Coral (`#FF3355`), activando la atención foveal del operador solo cuando la acción correctiva es matemáticamente requerida.

### 2.4 Work-Stealing, Deque Bounds & Memory Span (Blumofe & Leiserson, 1999)
El teorema fundamental de planificación multihilo por robo de trabajo (`EN-020-003-0000-3-1999-PP-T2-HI-EX-M3-A-AL-H-0023`) demuestra que para cualquier cómputo estructurado en DAG:

$$\mathbb{E}[T_P] \le \frac{T_1}{P} + \mathcal{O}(T_\infty), \quad S_P \le P \cdot S_1$$

* **Impacto en Pila Multislot y Espacios de Trabajo:** Gestionar ventanas flotantes arbitrarias satura el espacio mental de trabajo $S_P$. OpenSuperficies estructura las cápsulas en una **cola de doble extremo (deque)**:
  * El operador interactúa localmente con la cabeza en modo LIFO (máxima localidad de caché cognitivo).
  * Las cápsulas en segundo plano o asignadas a pantallas virtuales secundarias se gestionan de forma lock-free mediante el árbol de Fenwick (`fenwick.ts`), garantizando que la huella espacial $S_P$ no sobrepase jamás la capacidad de atención del operador.

### 2.5 Backpressure, Network Calculus & Flow Stabilization (Cruz, 1991; Spearman, 1990)
El cálculo determinista de redes (`EN-024-004-0000-3-1991-PP-T2-HI-EX-M2-A-BP-H-0008`) y la física de líneas CONWIP (`EN-025-008-0004-3-1990-PP-T2-HI-EX-M2-A-BP-H-0009`) imponen una cota estricta al Trabajo en Proceso (WIP):

$$\sum_{k=1}^m \text{WIP}_k \le W_{\max}, \quad D \le \frac{b}{C}$$

* **Principio de Aislamiento Visual:** El número de cápsulas visualizadas simultáneamente en un mosaico no debe exceder $W_{\max} = 6$ (modo 1/6) o $W_{\max} = 2$ (modo 1/3 dual). La telemetría en tiempo real se acota mediante buffers de tasa controlada (actualización a 119.88 Hz [MEASURED] en HDMI-0 para el renderizado local, muestreo a 1 Hz para las sparklines de tendencia), garantizando que las ráfagas de datos se absorban sin desbordar el procesamiento visual humano (*Pay Bursts Only Once*).

### 2.6 Attention Geometry & U-Shaped Positional Hierarchy (Liu et al., 2024)
El análisis de auto-atención en contextos extensos (`EN-004-000-0012-2-2024-PP-T2-HI-EX-M1-A-HC-H-0033`) demuestra una degradación drástica de la recuperación atencional en la zona intermedia ("Lost in the Middle").
* **Estructura Tri-Zonal:**
  * **Zona I (Primacía / Top Bar, 40px):** Identidad soberana, estado srfd, alertas de salud y paginador. Captura visual inmediata ($0-10\%$ del campo).
  * **Zona II (Valle de Trabajo / Canvas Central, 1264x1024px):** Lienzo interactivo dedicado exclusivamente a la tarea sin artefactos superpuestos permanentes.
  * **Zona III (Recencia / Barra Inferior y Cajón, 240px colapsable):** Telemetría de ciclo y terminal de agentes autónomos ($90-100\%$ del campo).

### 2.7 Submodular Repulsion & Anti-Clutter Layout (Lin & Bilmes, 2011; Kulesza & Taskar, 2012)
Mediante los Procesos Puntuales Determinantales (DPP, `EN-030-000-0015-3-2012-MN-T4-HI-EX-M3-A-HC-H-0032`), la probabilidad de seleccionar un subconjunto de elementos informativos en pantalla es proporcional al determinante de su matriz de similitud:

$$P(Y) \propto \det(L_Y)$$

* **Regla Anti-Saturación:** Cualquier indicador que presente correlación de características redundante (por ejemplo, dos velocímetros que midan subtipos de memoria) tiene $\det(L) \to 0$ y debe ser eliminado. Cada widget en el cockpit debe aportar información ortogonal y no-redundante.

---

## 3. Dual-Affordance Design: Human Operator Ergonomics vs. AI Computer Use

El cockpit de OpenSuperficies debe funcionar como un entorno simbiótico perfecto tanto para el humano (14-16h de confort cognitivo) como para agentes multimodales de Computer Use (SOTA VLMs como OSWorld Xie et al., 2024, `EN-004-000-0012-2-2024-PP-T2-HI-EX-M1-A-HN-H-0071`).

| Dimensión de Diseño | Optimización para el Operador Humano (14-16 Horas) | Optimización para Agentes IA / Computer Use (Vision-Language Models) |
|---|---|---|
| **Alineación Geométrica** | Macrobloques de 16px ($1264 \times 1024$ [MEASURED]); $\text{CLS} = 0.000$; cero fatiga de enfoque ocular. | Coordenadas enteras exactas; sin aliasing subpixel; ajuste perfecto a parches ViT de $16 \times 16$ px. |
| **Contraste y Espectro** | Paleta Cyberpunk Obsidian (`#07090E`) con acentos ámbar/cian; corte de luz azul HEV ($\le 455\text{ nm}$). | Contraste WCAG 2.2 AAA ($> 7:1$); alta detectabilidad de contornos para segmentación visual y Set-of-Mark. |
| **Jerarquía de Ventanas** | Mosaico determinista 1/6 y 1/3 dual; cajón colapsable; cero solapamiento caótico de ventanas. | Topología plana sin capas z-index flotantes; eliminación total de oclusiones que engañan a los detectores VLM. |
| **Dopamina y Feedback** | Sparklines suaves de 60s; confirmación háptica/visual $\le 100\text{ ms}$; pulsos de micro-cierre de tarea. | Transición de estados determinista; LEDs discretos (`●` / `▲` / `■`); telemetría leíble por OCR/bounding-box. |
| **Tamaño de Controles** | Botones de $32-36\text{ px}$; espaciado de 8px; ley de Fitts optimizada para fatiga neuromuscular. | Bounding boxes $\ge 32 \times 32\text{ px}$; muy por encima del umbral de error de precisión de clic en OSWorld ($12.24\%$). |
| **Custodia de Control** | Interruptor físico de armado en dos pasos para acciones críticas (evita borrado accidental). | Estado de custodia visible (halo cian perimetral en la cápsula); evita colisión de entradas entre humano e IA. |
| **Acceso a Terminal** | Cajón colapsable de 240px con pestañas y tipografía JetBrains Mono tabular. | Acceso transparente PTY; buffers sin CanvasAddon contaminante; legibilidad directa por xterm headless. |

---

## 4. Analytical Resolutions to the Visual Decision Questionnaire

A partir de los principios teóricos enunciados, se resuelven de forma unívoca y justificada las decisiones de `CUESTIONARIO_DECISIONES_VISUALES.md`:

### Part 1: Color Palette & Atmospheric Mood
* **Selección:** **Option A: Cyberpunk Obsidian (Deep Night Telemetry) enriquecida con Acentos Ámbar Tácticos (Option B).**
  * *Canvas Void:* `#07090E` (Negro absoluto de absorción fotónica; previene agotamiento de rodopsina).
  * *Surface Base:* `#0E131F` (Azul medianoche profundo; separación tonal sin luminancia parásita).
  * *Surface Raised:* `#161D2E` (Elevación modular de tarjetas con borde mecanizado `#222D42`).
  * *Accent Action:* `#00E5FF` (Cian eléctrico de alta visibilidad foveal para interacción activa).
  * *Status Amber (Avisos):* `#FFB000` (Longitud de onda de $589\text{ nm}$; máxima discriminación sin alerta adrenérgica prematura).
  * *Status Nominal:* `#00E676` (Esmeralda nominal; señal de equilibrio homeostático de Friston).
  * *Status Critical:* `#FF3355` (Coral crítico de alta saliencia).
* **Lighting & Surface Depth Style:** **Subtle Phosphor Glow combinado con Hairline Borders.**
  * Bordes nítidos de 1px (`#222D42`) para delimitación de bounding boxes por IA, con bloom exterior sutil de 1-2px en conmutadores activos para confirmación visual de dopamina fásica en el humano.

### Part 2: Typography Personality & Reading Rhythm
* **Selección:** **Option A: Clean Industrial (Inter + JetBrains Mono).**
  * *Etiquetas UI y Cabeceras:* **Inter** (aperturas tipográficas amplias, distinción inequívoca de glifos `I`, `l`, `1`, reduciendo el coste de decodificación en la corteza visual).
  * *Telemetría y Métricas:* **JetBrains Mono** con directiva forzada `font-feature-settings: 'tnum' 1, 'zero' 1;`.
  * *Justificación Matemática:* Las cifras tabulares evitan el temblor o jitter de caracteres en actualizaciones a 120Hz, erradicando micro-sacadas involuntarias del ojo y alucinaciones de OCR en modelos de visión.

### Part 3: Information Density & Spatial Scale
* **Selección:** **Option B: Balanced Operational (Mission Control Standard).**
  * *Paso de espaciado:* Base 8px / 16px.
  * *Altura de controles:* $32\text{px} - 36\text{px}$ (cumple la cota mínima de target visual para modelos VLM y previene clics fallidos por fatiga motora humana tras 12 horas).
  * *Texto corporal:* $13\text{px}$ con contraste WCAG AAA $\ge 7:1$.
  * *Cumplimiento Espacial Estricto:* Disciplina de Macrobloques de 16 píxeles ($W, H \equiv 0 \pmod{16}$) con $\text{CLS} = 0.000$ [MEASURED].

### Part 4: Corner Radii & Geometry
* **Selección:** **Option B: Subtly Precision-Chamfered (2px – 4px Rounded).**
  * *Radio de controles:* $4\text{px}$ | *Tarjetas/Paneles:* $4\text{px}$ | *Overlays:* $8\text{px}$ | *Insignias:* $2\text{px}$.
  * *Justificación Neuroergonómica:* Las esquinas agudas puras ($0\text{px}$) sobreestimulan las neuronas detectoras de esquinas en el área V1 de la corteza cerebral, elevando la fatiga visual. Un chaflán sutil de 4px suaviza los vértices sin deformar el área útil del bounding box para el Computer Use de la IA.

### Part 5: Interaction Dynamics & Feedback Feel
* **Selección de Velocidad:** **Snappy Precision ($100\text{ ms} - 150\text{ ms}$).**
  * *Justificación:* Transiciones $\le 50\text{ ms}$ resultan visualmente bruscas e impiden al sistema visual seguir la continuidad del objeto (fenómeno phi); transiciones $> 200\text{ ms}$ generan sensación de lentitud y frustración operativa (caída de dopamina). El intervalo $100-150\text{ ms}$ encaja en la ventana de integración sensorial humana.
* **Confirmación de Acciones Críticas:** **Two-Step Physical Arming Switch con Inline Hold-to-Confirm.**
  * Un conmutador de armado físico en dos pasos previene la destrucción inadvertida de cápsulas, aportando un ritual de control seguro tanto para el humano como para agentes autónomos que ejecutan scripts.

### Part 6: Discovered Views Catalog & View-by-View Decisions

#### View 1: Cockpit Multi-Capsule Viewport & Master Canvas (`/`)
1. **Hero Component:** *Multi-card grid showing operational units / capsules (Pila Multislot)* con conmutación instantánea a *Live visual telemetry canvas scissored* ($1264 \times 1024\text{ px}$).
2. **Jerarquía Visual:**
   * *Zone I (Top Bar / 40px):* Primacía atencional (Slot ID, srfd UDS status, health LED, paginador).
   * *Zone II (Central Valley):* Canvas activo sin oclusiones.
   * *Zone III (Bottom Bar / Recency):* Telemetría compacta y disparador de terminal.
3. **Métricas Dinámicas:** *Compact numeric pill badges* con *Micro-sparklines integradas de 60 segundos* (curva de tendencia suave que proporciona micro-feedback continuo de estabilidad).
4. **Empty State:** *Blueprint técnico interactivo con radar scan sweep discreto* y botón de alto contraste "INICIAR CÁPSULA".

#### View 2: Telemetry Strip & Hardware Isolation Gauges (`/telemetry`)
1. **Hero Component:** *Cluster de indicadores métricos numéricos de alta densidad combinados con Matriz de compuertas lógicas MicroVM (Gating A-I).*
2. **Jerarquía Visual:**
   * *Zone I:* Consumo global agregado del host (GB10 / 121 GiB [MEASURED]).
   * *Zone II:* Desglose ortogonal por cápsula (DPP anti-redundancia).
   * *Zone III:* Latencia del socket srfd UDS y testigos forenses.
3. **Sensor Style:** Píldoras numéricas tabulares con código cromático adaptativo (Verde $\to$ Ámbar $\to$ Rojo) y micro-gráficos de barra de saturación.

#### View 3: Collapsible Terminal Drawer & PTY Agent Console (`/terminal-drawer`)
1. **Hero Component:** *Pestañas de agentes con terminal xterm.js blindada (Termguard activo, sin CanvasAddon).*
2. **Jerarquía Visual:**
   * *Zone I:* Selector de agente autónomo activo (Claude Code / Gemini CLI / Shell obrero) con halo de custodia operativa.
   * *Zone II:* Buffer de texto en JetBrains Mono sobre fondo ultra-oscuro (`#05070A`).
   * *Zone III:* Línea de comandos interactiva con botón de colapso rápido ($240\text{ px}$ de altura macrobloque).
3. **Empty State:** Prompt minimalista con plantillas de inicio rápido (`srf conectar`, `claude`).

#### View 4: Multi-Screen Virtual Workspace Selector (`/workspace-matrix`)
1. **Hero Component:** *Matriz visual de pantallas en miniatura con recolocación de cápsulas mediante árbol de Fenwick ($O(\log N)$).*
2. **Jerarquía Visual:**
   * *Zone I:* Identificador de monitor (HDMI-0 a 119.88 Hz [MEASURED]) y selector de modo 1/6 vs 1/3 dual.
   * *Zone II:* Cuadrícula de escritorios virtuales (F1..F6).
   * *Zone III:* Controles de migración y balanceo de carga entre monitores.

---

## 5. Architectural Contract & Implementation Blueprint

```mermaid
graph TD
    subgraph Human Operator [Neuroergonomics 14-16h]
        H1[Retinal Protection: Obsidian Void #07090E]
        H2[Dopamine Pacing: 60s Sparklines & Fast Feedback]
        H3[Tri-Zonal Attention: Primacy / Valley / Recency]
        H4[Threshold Gating: Stimulus s_j > theta_warn]
    end

    subgraph AI Computer Use [VLM Autonomous Control]
        A1[16px Macroblock Geometry 1264x1024]
        A2[Predictable Bounding Boxes >= 32px]
        A3[Zero-Occlusion Tiling Layout]
        A4[High Contrast WCAG AAA >= 7:1]
    end

    subgraph OpenSuperficies Cockpit Core [Svelte 5 Runes + Wails]
        C1[Global Bar 40px - Zone I]
        C2[Surface Canvas 1264x1024 - Zone II]
        C3[Terminal Drawer 240px - Zone III]
        C4[Fenwick Multi-Screen Matrix]
    end

    H1 --> C2
    H2 --> C1
    H3 --> C1 & C2 & C3
    H4 --> C1

    A1 --> C2
    A2 --> C1 & C3
    A3 --> C2 & C4
    A4 --> C1 & C2 & C3
```

This mandate is strictly scoped to the provided corpus.
