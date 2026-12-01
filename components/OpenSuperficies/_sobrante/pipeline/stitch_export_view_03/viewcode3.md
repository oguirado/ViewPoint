<!DOCTYPE html>

<html class="dark" lang="en"><head>
<meta charset="utf-8"/>
<title>OPENSUPERFICIES // VIEW-03</title>
<link href="https://fonts.googleapis.com" rel="preconnect"/>
<link crossorigin="" href="https://fonts.gstatic.com" rel="preconnect"/>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap" rel="stylesheet"/>
<link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap" rel="stylesheet"/>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@100..900&display=swap" rel="stylesheet"/>
<script src="https://cdn.tailwindcss.com?plugins=forms,container-queries"></script>
<script id="tailwind-config">
    tailwind.config = {
      darkMode: "class",
      theme: {
        extend: {
          "colors": {
            "on-secondary-fixed": "#141b2c",
            "on-tertiary-fixed": "#00210b",
            "on-primary-fixed": "#001f24",
            "status-healthy": "#00E676",
            "surface-dim": "#0e131f",
            "surface-bright": "#343946",
            "outline-variant": "#3b494c",
            "on-error-container": "#ffdad6",
            "surface-tint": "#00daf3",
            "surface-overlay": "#1C263B",
            "status-warning": "#FFB000",
            "text-disabled": "#7F8DA3",
            "surface-container-low": "#161b28",
            "accent-cyan": "#00E5FF",
            "primary-container": "#00e5ff",
            "action-destructive-hover": "#7F1D1D",
            "surface-base": "#0E131F",
            "error": "#ffb4ab",
            "on-primary-fixed-variant": "#004f58",
            "on-tertiary-fixed-variant": "#005226",
            "border-subtle": "#222D42",
            "surface-container-lowest": "#090e1a",
            "on-error": "#690005",
            "telemetry-stale": "#7F8DA3",
            "inverse-surface": "#dee2f3",
            "text-secondary": "#AAB6C8",
            "surface-container-highest": "#303542",
            "accent-magenta": "#FF0055",
            "surface-variant": "#303542",
            "on-primary-container": "#00626e",
            "border-focus": "#00E5FF",
            "on-secondary-fixed-variant": "#404659",
            "action-destructive-active": "#7F1D1D",
            "secondary-fixed-dim": "#bfc6dd",
            "error-container": "#93000a",
            "tertiary-fixed": "#62ff96",
            "surface-container-high": "#252a37",
            "outline": "#849396",
            "accent-crimson": "#FF3355",
            "background": "#0e131f",
            "on-secondary": "#293042",
            "tertiary": "#b1ffbf",
            "on-surface-variant": "#bac9cc",
            "on-tertiary-container": "#006731",
            "border-strong": "#334155",
            "surface-container": "#1a1f2c",
            "accent-emerald": "#00E676",
            "secondary-container": "#42495c",
            "inverse-on-surface": "#2b303d",
            "primary-fixed-dim": "#00daf3",
            "canvas-void": "#07090E",
            "action-destructive": "#991B1B",
            "primary": "#c3f5ff",
            "inverse-primary": "#006875",
            "on-secondary-container": "#b1b8cf",
            "secondary": "#bfc6dd",
            "on-primary": "#00363d",
            "action-hover": "#33EBFF",
            "secondary-fixed": "#dbe2fa",
            "surface": "#0e131f",
            "accent-amber": "#FFB000",
            "on-tertiary": "#003918",
            "action-active": "#00B8CC",
            "text-primary": "#F4F6FC",
            "on-background": "#dee2f3",
            "status-offline": "#7F8DA3",
            "status-critical": "#FF3355",
            "on-surface": "#dee2f3",
            "surface-raised": "#161D2E",
            "primary-fixed": "#9cf0ff",
            "action-primary": "#00E5FF",
            "tertiary-container": "#22ef7e",
            "tertiary-fixed-dim": "#00e475"
          },
          "borderRadius": {
            "DEFAULT": "0.125rem",
            "lg": "0.25rem",
            "xl": "0.5rem",
            "full": "0.75rem"
          },
          "spacing": {
            "space-xl": "1.5rem",
            "space-md": "0.75rem",
            "margin": "1rem",
            "space-lg": "1rem",
            "gutter": "1rem",
            "space-sm": "0.5rem",
            "space-xs": "0.25rem"
          },
          "fontFamily": {
            "control-label": ["Inter"],
            "subheading": ["Inter"],
            "data": ["JetBrains Mono"],
            "display": ["Inter"],
            "heading": ["Inter"],
            "micro-data": ["JetBrains Mono"],
            "body": ["Inter"]
          },
          "fontSize": {
            "control-label": ["12px", { "lineHeight": "15.6px", "letterSpacing": "0.02em", "fontWeight": "500" }],
            "subheading": ["14px", { "lineHeight": "19.6px", "letterSpacing": "0.01em", "fontWeight": "500" }],
            "data": ["12px", { "lineHeight": "15.6px", "letterSpacing": "0em", "fontWeight": "500" }],
            "display": ["24px", { "lineHeight": "28.8px", "letterSpacing": "-0.01em", "fontWeight": "600" }],
            "heading": ["16px", { "lineHeight": "21.6px", "letterSpacing": "0em", "fontWeight": "600" }],
            "micro-data": ["10px", { "lineHeight": "14px", "letterSpacing": "0.03em", "fontWeight": "500" }],
            "body": ["13px", { "lineHeight": "19.5px", "letterSpacing": "0em", "fontWeight": "400" }]
          }
        },
      },
    }
  </script>
<style>
    .tnum { font-feature-settings: "tnum" 1; }
    ::selection { background: #00E5FF; color: #07090E; }
  </style>
</head>
<body class="bg-canvas-void text-text-primary m-0 p-0 overflow-hidden flex items-center justify-center min-h-screen select-none font-body">
<!-- VIEW-03 Terminal Drawer Root: Fixed Geometry 1264px x 240px (16x79 by 16x15 macroblocks) -->
<div class="w-[1264px] h-[240px] max-w-[1264px] max-h-[240px] bg-surface-base border border-border-subtle flex flex-col box-border overflow-hidden">
<!-- 1. TOP CONTROL / TAB HEADER BAR (Height: exactly 32px) -->
<header class="h-8 max-h-8 min-h-[32px] w-full px-2.5 bg-surface-raised border-b border-border-subtle flex items-center justify-between box-border">
<!-- Left Tabs & Shell Anchors -->
<div class="flex items-center h-full gap-1">
<!-- Structural Grab Affordance -->
<div class="flex items-center justify-center w-4 h-full text-text-disabled cursor-grab active:cursor-grabbing mr-1">
<span class="material-symbols-outlined text-sm leading-none select-none">drag_indicator</span>
</div>
<!-- System Identification Tag -->
<span class="font-subheading text-[11px] font-bold text-text-primary tracking-tight mr-2 hidden md:inline-block">
          OPENSUPERFICIES // VIEW-03
        </span>
<!-- Agent Tabs Container -->
<nav class="flex items-center h-full space-x-0.5">
<!-- Active Tab: Claude Code ▸ srf-ng-0 -->
<button class="bg-surface-base text-action-primary border-b-2 border-border-focus font-data text-data px-3 h-8 flex items-center gap-1.5 focus:outline-none">
<span class="w-1.5 h-1.5 bg-action-primary rounded-none inline-block"></span>
<span class="text-[11px] text-text-primary font-medium tracking-tight">Claude Code ▸ srf-ng-0</span>
</button>
<!-- Inactive Tab: Gemini CLI ▸ srf-ng-1 -->
<button class="text-text-secondary font-data text-data px-3 h-8 flex items-center gap-1.5 hover:bg-surface-overlay hover:text-text-primary transition-none focus:outline-none">
<span class="text-[11px] tracking-tight">Gemini CLI ▸ srf-ng-1</span>
</button>
<!-- Inactive Tab: bash ▸ host -->
<button class="text-text-secondary font-data text-data px-3 h-8 flex items-center gap-1.5 hover:bg-surface-overlay hover:text-text-primary transition-none focus:outline-none">
<span class="text-[11px] tracking-tight">bash ▸ host</span>
</button>
<!-- Provision Trigger Button [+] -->
<button class="w-8 h-8 flex items-center justify-center text-text-secondary hover:bg-surface-overlay hover:text-text-primary focus:outline-none transition-none" title="Provision Agent Surface">
<span class="material-symbols-outlined text-base leading-none">add</span>
</button>
</nav>
</div>
<!-- Right Telemetry Cluster -->
<div class="flex items-center h-full gap-2">
<!-- WebSocket Liveness Beacon -->
<div class="flex items-center gap-1 px-1.5 h-6 bg-surface-base border border-border-subtle rounded-none font-micro-data text-micro-data">
<span class="text-status-healthy font-data text-xs leading-none">●</span>
<span class="text-status-healthy font-semibold tracking-wider">CONN</span>
</div>
<!-- Prompt Dispatch Latency Chip -->
<div class="flex items-center px-1.5 h-6 bg-surface-base border border-border-subtle rounded-none font-data text-micro-data text-text-secondary tnum">
<span class="text-text-disabled mr-1 font-sans text-[9px] uppercase tracking-wider">RTT</span>
<span class="text-text-primary font-semibold">1.2 ms</span>
</div>
<!-- Terminal Mode Badge -->
<div class="flex items-center px-2 h-6 bg-surface-base border border-border-subtle rounded-none font-data text-micro-data text-action-primary tracking-wide">
<span class="font-bold">PTY: ACTIVE</span>
</div>
<!-- Separation Divider -->
<div class="h-4 w-[1px] bg-border-subtle mx-0.5"></div>
<!-- Collapse Action Button -->
<button class="w-7 h-7 flex items-center justify-center text-text-secondary hover:bg-surface-overlay hover:text-text-primary rounded-none focus:outline-none transition-none" data-plegar="" title="Collapse Terminal Drawer">
<span class="font-data text-xs font-bold leading-none select-none">[ _ ]</span>
</button>
</div>
</header>
<!-- 2. CENTRAL TERMINAL VALLEY BUFFER (Height: exactly 176px) -->
<main class="h-[176px] max-h-[176px] min-h-[176px] w-full bg-canvas-void p-2 font-data text-[12px] leading-[1.3] text-text-primary overflow-hidden select-text border-b border-border-subtle box-border relative flex flex-col justify-between">
<!-- Emulated DOM Terminal Stream -->
<div class="flex flex-col space-y-0.5 font-data tracking-normal text-text-primary whitespace-pre overflow-hidden">
<div class="text-text-disabled">[2026-09-22T13:07:46Z] Connected to PTY cage srf-ng-0 (Claude Code v0.24.0)</div>
<div><span class="text-status-healthy font-semibold">admin@open-superficies</span><span class="text-text-secondary">:</span><span class="text-action-primary">~</span><span class="text-text-secondary">$</span> claude --dangerously-skip-permissions</div>
<div class="text-border-strong select-none">╭─── Claude Code ─────────────────────────────────────────────────────────────╮</div>
<div class="text-border-strong select-none">│ <span class="text-text-secondary">Agent initialized: Subagent 4 active</span>                                        │</div>
<div class="text-border-strong select-none">│ <span class="text-text-secondary">Worktree: /home/OPERATOR/Documentos/OpenSuperficies</span>                            │</div>
<div class="text-border-strong select-none">│ <span class="text-text-secondary">Telemetry: UDS stream nominal (/run/srfd/srfd.sock)</span>                         │</div>
<div class="text-border-strong select-none">╰─────────────────────────────────────────────────────────────────────────────╯</div>
<div><span class="text-action-primary font-semibold">claude></span> Ingesting DESIGN.md tokens: Cyberpunk Obsidian palette loaded.</div>
<div><span class="text-action-primary font-semibold">claude></span> Termguard verification passed: DOM renderer active, 0 canvas layers.</div>
<div><span class="text-action-primary font-semibold">claude></span> Current viewport geometry: 1264x240px (snapped to 16px macroblocks).</div>
<div><span class="text-action-primary font-semibold">claude></span> Ready for supervisory directives.</div>
</div>
<!-- Watermark / Diagnostic Counters Docked in Lower Terminal Margin -->
<div class="w-full flex items-center justify-between text-text-disabled font-micro-data text-[10px] tracking-wider pt-1 select-none pointer-events-none">
<span class="tnum">SCROLLBACK: 420/2000</span>
<span class="tracking-widest">TERMGUARD: DOM-RENDERER [0 CANVAS]</span>
</div>
</main>
<!-- 3. BOTTOM COMMAND / PROMPT LINE (Height: exactly 32px) -->
<footer class="h-8 max-h-8 min-h-[32px] w-full px-3 bg-surface-base flex items-center justify-between box-border">
<!-- Interactive Prompt Input Line -->
<div class="flex items-center flex-1 h-full gap-1 overflow-hidden">
<span class="text-action-primary font-data text-data font-bold select-none tracking-tight">claude></span>
<span class="text-action-primary font-data text-data font-bold select-none leading-none -ml-0.5">|</span>
<input autocomplete="off" class="flex-1 bg-transparent border-0 p-0 m-0 text-text-primary placeholder:text-text-disabled font-data text-[12px] focus:ring-0 focus:outline-none tracking-tight h-full" placeholder="input agent directive (Ctrl+` to stash)..." spellcheck="false" type="text"/>
</div>
<!-- Quick Subagent Action Pills -->
<div class="flex items-center gap-1.5 ml-4 select-none shrink-0">
<button class="bg-surface-raised text-text-secondary hover:text-text-primary hover:border-border-strong text-[10px] font-data px-2 py-0.5 rounded-[2px] border border-border-subtle focus:outline-none transition-none">
          [srf conectar]
        </button>
<button class="bg-surface-raised text-text-secondary hover:text-text-primary hover:border-border-strong text-[10px] font-data px-2 py-0.5 rounded-[2px] border border-border-subtle focus:outline-none transition-none">
          [claude]
        </button>
<button class="bg-surface-raised text-text-secondary hover:text-text-primary hover:border-border-strong text-[10px] font-data px-2 py-0.5 rounded-[2px] border border-border-subtle focus:outline-none transition-none">
          [gemini]
        </button>
</div>
</footer>
</div>
</body></html>
