# INFORME DE CONSTRUCCIÓN: CLAUDE DESIGN WEB → PRODUCCIÓN (COCKPIT SHELL SVELTE 5)

Envelope: `prompts/PROMPT_CONSTRUCTOR_CLAUDE_DESIGN_WEB_A_PRODUCCION.xml` (PROMPT-CONSTRUCTOR-CLAUDE-DESIGN-WEB-A-PRODUCCION-2026-09-22)
Builder: BUILDER_A (Claude Fable 5.1, Claude Code CLI) · Fecha: 2026-09-22 · Host: Linux aarch64 6.17.0-1018-nvidia [MEASURED]

## 1. Veredicto

| Puerta | Antes [MEASURED] | Después [MEASURED] | Umbral [TARGET] |
| :--- | :--- | :--- | :--- |
| Vitest `npm test -- --run` | 334/334 · 10 ficheros · 109.36 s | 334/334 · 10 ficheros · 109.88 s | 334/334 |
| `npm run build` (vite 5.4.21) | 1.24 s (cifra del corpus) | 1.34 s · 0 errores · 0 avisos | ≤ 1.5 s |
| CLS (`scripts/ng/medir-cls.mjs --modo 1/6`, dist nuevo) | 0.000018 (cifra del corpus) | 0 (observer) · 0 (traza Chromium) | ≤ 0.000018 |
| Contextos WebGL2 (misma sonda, reinos + servicio GPU) | 1 | 1 | 1 |
| `<canvas>` dentro de `[data-cajon]` | 0 | 0 | 0 |

**VEREDICTO: APPROVED (ruta de respaldo).** Cero regresiones. El artefacto primario `OpenSuperficies Cockpit.dc.html` está **AUSENTE — no inventar** (ver §2); la construcción se ejecutó por la ruta de respaldo que el propio corpus define (§2.5.1 punto 2 del paquete de contexto).

## 2. Ingesta del artefacto de diseño

| Fuente candidata | Resultado |
| :--- | :--- |
| `pipeline/claude_design_export/OpenSuperficies Cockpit.dc.html` | AUSENTE (directorio vacío) |
| `/home/OPERATOR/Descargas/OpenSuperficies Cockpit.dc.html` | AUSENTE |
| `OpenSuperficies Cockpit.dc.html` (raíz del proyecto) | AUSENTE |
| `https://claude.ai/design/p/3d132b31-…` (navegador integrado) | Pantalla de inicio de sesión; introducir credenciales está prohibido al agente |
| `https://claude.ai/design/p/3d132b31-…` (Claude in Chrome) | Extensión no conectada |
| Herramienta Artifact `read` | Rechazado: no es URL de artefacto |

Baseline visual empleado (corpus): registro de tokens §2.1.1–2.1.4 del `PAQUETE_CONTEXTO_CLAUDE_DESIGN_Y_STITCH.md`, exportaciones Stitch `pipeline/stitch_export_view_0{1,2,3}/` + `view4.md`, y directivas DEF-01…DEF-04 de los cuatro informes de auditoría pre-flight.

## 3. Ficheros modificados (solo bloques `<style>` y marcado; ningún `<script>` tocado)

| Fichero | Cambio | sha256 tras el cambio |
| :--- | :--- | :--- |
| `cockpit/frontend/src/app.css` | +8 tokens del registro §2.1.1/§2.1.2: `--r-compact`, `--r-control`, `--surface-overlay`, `--border-strong`, `--text-off`, `--accent-cyan-hover`, `--accent-cyan-active`, `--accent-destructive` | `314b3c1af8795cd368fee8b403aaa3b3adba3d663c04d33036ef800b24797ae4` |
| `fixture/ng/tokens/degradados.css` | Espejo literal de los 8 tokens (el fixture se define como copia verbatim de app.css con un solo cambio; `tests/cards.test.ts` exige paridad de claves) | `2bb59919f8e313285ffdfa5a0a7515aa1867961a5346e84a55cd00a3917e5f27` |
| `src/lib/components/CockpitMasterView.svelte` | 18 alias `--c-*` ligados a tokens canónicos con el hex como fallback; `data-rec={recEstado}` en el botón REC | `53c15ef47bbdccb6a529649387de26319b6fc5605dbdfa46cae46136d21b9cb2` |
| `src/lib/components/TelemetryMasterView.svelte` | 16 alias ligados | `e555ec9c44368b580b2cc8bc80b10c541ac3a55901b0d8a180f71ff9f7e52c89` |
| `src/lib/workspace/WorkspaceMatrix.svelte` | 16 alias ligados | `017036cef07be48436de48912253659bf9380f367fbc3602b6cd80c726f9c62e` |
| `src/lib/terminal/CajonAgentes.svelte` | 6 alias restantes ligados; `data-terminal-host` en `[data-valle]` | `098db7045f4b8e554cfea579a2a9f4482c744307cfbfac8dd16cf49411cfaa83` |
| `src/lib/cards/CapsuleCard.svelte` | `data-rec="recording|idle"` en `[data-accion="grabar"]` | `85342e2e9fe60c7cff5fc99f489daeeb80941de66cee253e33a71117ca776a70` |

Patrón aplicado (DEF-01, token canónico manda, literal conservado como fallback y como ancla de los tests de fuente):

```css
--c-crimson: var(--accent-crimson, #ff3355);   /* efectivo: #ff3366 canónico; #FF3355 (prohibido por la auditoría V01) deja de ser efectivo */
--c-amber:   var(--accent-amber,   #ffb000);   /* efectivo: #ffb300 */
--c-text-2:  var(--text-silver,    #aab6c8);   /* efectivo: #94a3b8 (7.24:1 AAA); alto-contraste: #cbd5e6 */
```

## 4. Paridad visual medida (dev server, Chromium headless swiftshader, 1271×1064)

| Valor computado en `[data-testid="cockpit-master-view"]` | Antes | Después (oscuro) | Después (alto-contraste) |
| :--- | :--- | :--- | :--- |
| `--c-crimson` | `#ff3355` | `#ff3366` | `#ff3366` |
| `--c-amber` | `#ffb000` | `#ffb300` | `#ffb300` |
| `--c-text-2` | `#aab6c8` | `#94a3b8` | `#cbd5e6` |
| `--c-raised` | `#161d2e` | `#161d2e` | `#1c2640` |
| `--c-border` | `#222d42` | `#222d42` | `#5a6d99` |

Antes del cambio, el tema `alto-contraste` no llegaba a VIEW-01/02/04 (paletas locales opacas); ahora las cuatro vistas lo heredan [MEASURED en las cuatro raíces]. Capturas: `evidencia/claude_design_web_a_produccion/view0{1,2,3,4}_*_{oscuro,alto-contraste}.png` (8 PNG).

## 5. Contrato INV-01 de atributos `data-*`

Verificado por conteo en fuente tras la edición: todos los atributos listados en INV-01 presentes en su componente. Los dos que faltaban en el componente nombrado por el envelope se añadieron sin lógica nueva: `data-terminal-host` (ya existía en CockpitMasterView L910; ahora también en el valle del cajón) y `data-rec` (ya existía en App.svelte; ahora también en el botón REC de VIEW-01 y en la acción `grabar` de CapsuleCard).

## 6. Residuo y siguiente paso

- Literales no ligados por no existir token canónico en el registro §2.1.2: `--c-destructive-hover: #7f1d1d` (proviene del tailwind config de Stitch `action-destructive-hover`), `--c-error-bg: #2d0a14` (VIEW-02), y los `fill`/`stroke` del SVG CAD de VIEW-04 (marcado). No se inventaron tokens para ellos.
- Para la pasada de paridad con el artefacto de Claude Design: exportar `OpenSuperficies Cockpit.dc.html` a `pipeline/claude_design_export/` y relanzar el envelope; los cambios de esta pasada son compatibles (mismos nombres de alias `--c-*`).
