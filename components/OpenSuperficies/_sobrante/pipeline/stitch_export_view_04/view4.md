<!DOCTYPE html>

<html class="dark" lang="en"><head>
<meta charset="utf-8"/>
<title>OPENSUPERFICIES // VIEW-04 Matrix Relocation</title>
<!-- Material Symbols Outlined -->
<link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&amp;display=swap" rel="stylesheet"/>
<!-- Google Fonts: Inter & JetBrains Mono -->
<link href="https://fonts.googleapis.com" rel="preconnect"/>
<link crossorigin="" href="https://fonts.gstatic.com" rel="preconnect"/>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&amp;family=JetBrains+Mono:wght@400;500;600&amp;display=swap" rel="stylesheet"/>
<link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&amp;display=swap" rel="stylesheet"/>
<!-- Tailwind CSS -->
<script src="https://cdn.tailwindcss.com?plugins=forms,container-queries"></script>
<script id="tailwind-config">
    tailwind.config = {
      darkMode: "class",
      theme: {
        extend: {
          "colors": {
            "outline": "#849396",
            "status-healthy": "#00E676",
            "canvas-void": "#07090E",
            "surface-container": "#1a1f2c",
            "on-tertiary": "#003918",
            "on-secondary-container": "#b1b8cf",
            "text-primary": "#F4F6FC",
            "on-background": "#dee2f3",
            "action-active": "#00B8CC",
            "action-destructive-hover": "#7F1D1D",
            "on-error": "#690005",
            "secondary-fixed-dim": "#bfc6dd",
            "accent-emerald": "#00E676",
            "inverse-primary": "#006875",
            "background": "#0e131f",
            "status-offline": "#7F8DA3",
            "primary-fixed-dim": "#00daf3",
            "inverse-surface": "#dee2f3",
            "accent-cyan": "#00E5FF",
            "error-container": "#93000a",
            "surface-dim": "#0e131f",
            "accent-amber": "#FFB000",
            "on-secondary-fixed": "#141b2c",
            "tertiary-container": "#22ef7e",
            "surface-raised": "#161D2E",
            "action-destructive-active": "#7F1D1D",
            "surface-container-high": "#252a37",
            "text-disabled": "#7F8DA3",
            "surface-overlay": "#1C263B",
            "action-primary": "#00E5FF",
            "status-critical": "#FF3355",
            "inverse-on-surface": "#2b303d",
            "border-subtle": "#222D42",
            "primary-fixed": "#9cf0ff",
            "outline-variant": "#3b494c",
            "on-tertiary-fixed": "#00210b",
            "accent-magenta": "#FF0055",
            "surface-variant": "#303542",
            "error": "#ffb4ab",
            "primary-container": "#00e5ff",
            "on-surface": "#dee2f3",
            "on-tertiary-container": "#006731",
            "surface-container-highest": "#303542",
            "on-primary-fixed": "#001f24",
            "on-secondary-fixed-variant": "#404659",
            "telemetry-stale": "#7F8DA3",
            "action-hover": "#33EBFF",
            "secondary": "#bfc6dd",
            "surface-container-lowest": "#090e1a",
            "status-warning": "#FFB000",
            "tertiary-fixed": "#62ff96",
            "on-primary": "#00363d",
            "secondary-container": "#42495c",
            "on-secondary": "#293042",
            "tertiary": "#b1ffbf",
            "on-error-container": "#ffdad6",
            "on-primary-container": "#00626e",
            "surface-bright": "#343946",
            "border-strong": "#334155",
            "text-secondary": "#AAB6C8",
            "surface-tint": "#00daf3",
            "surface-container-low": "#161b28",
            "secondary-fixed": "#dbe2fa",
            "on-surface-variant": "#bac9cc",
            "on-primary-fixed-variant": "#004f58",
            "on-tertiary-fixed-variant": "#005226",
            "surface": "#0e131f",
            "action-destructive": "#991B1B",
            "accent-crimson": "#FF3355",
            "surface-base": "#0E131F",
            "border-focus": "#00E5FF",
            "primary": "#c3f5ff",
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
            "margin": "1rem",
            "space-lg": "1rem",
            "space-md": "0.75rem",
            "gutter": "1rem",
            "space-sm": "0.5rem",
            "space-xs": "0.25rem"
          },
          "fontFamily": {
            "body": ["Inter"],
            "subheading": ["Inter"],
            "heading": ["Inter"],
            "data": ["JetBrains Mono"],
            "control-label": ["Inter"],
            "display": ["Inter"],
            "micro-data": ["JetBrains Mono"]
          },
          "fontSize": {
            "body": ["13px", {"lineHeight": "19.5px", "letterSpacing": "0em", "fontWeight": "400"}],
            "subheading": ["14px", {"lineHeight": "19.6px", "letterSpacing": "0.01em", "fontWeight": "500"}],
            "heading": ["16px", {"lineHeight": "21.6px", "letterSpacing": "0em", "fontWeight": "600"}],
            "data": ["12px", {"lineHeight": "15.6px", "letterSpacing": "0em", "fontWeight": "500"}],
            "control-label": ["12px", {"lineHeight": "15.6px", "letterSpacing": "0.02em", "fontWeight": "500"}],
            "display": ["24px", {"lineHeight": "28.8px", "letterSpacing": "-0.01em", "fontWeight": "600"}],
            "micro-data": ["10px", {"lineHeight": "14px", "letterSpacing": "0.03em", "fontWeight": "500"}]
          }
        }
      }
    }
  </script>
<style>
    /* Strictly flat tabular figures, zero CLS */
    * {
      box-sizing: border-box;
      font-feature-settings: 'tnum' 1, 'zero' 1;
      -webkit-font-smoothing: antialiased;
      user-select: none;
    }
    body {
      margin: 0;
      padding: 0;
      background-color: #07090E;
      color: #F4F6FC;
      overflow: hidden;
      display: flex;
      justify-content: center;
      align-items: center;
      height: 100vh;
      width: 100vw;
    }
    .material-symbols-outlined {
      font-size: 16px;
      line-height: 1;
      display: inline-block;
      vertical-align: middle;
    }
    /* Fixed 1264x1024 strict frame */
    #viewport-root {
      width: 1264px;
      height: 1024px;
      min-width: 1264px;
      max-width: 1264px;
      min-height: 1024px;
      max-height: 1024px;
      position: relative;
      background-color: #0E131F;
      overflow: hidden;
    }
    /* Hold to confirm radial countdown */
    .radial-hold {
      transition: stroke-dashoffset 1.5s linear;
    }
  </style>
</head>
<body class="dark bg-canvas-void">
<!-- Root Bounding Geometry: exactly 1264px x 1024px -->
<div class="flex flex-col bg-surface-base text-text-primary border border-border-subtle" id="viewport-root">
<!-- 1. COMPACT HEADER BAR (40px) [TopNavBar Component Mapping] -->
<header class="fixed top-0 left-0 w-full z-20 flex justify-between items-center px-4 h-10 border-b border-border-subtle bg-surface-base select-none">
<div class="flex items-center space-x-3">
<span class="text-heading font-heading tracking-tight text-action-primary uppercase font-bold flex items-center gap-1.5">
<span class="material-symbols-outlined text-action-primary" data-icon="grid_view">grid_view</span>
          OPENSUPERFICIES // VIEW-04
        </span>
<span class="h-3.5 w-px bg-border-strong"></span>
<!-- Density Telemetry -->
<span class="h-6 px-2 bg-surface-raised font-data text-micro-data flex items-center border border-border-subtle rounded-none text-text-secondary">
<span class="text-status-healthy mr-1 font-bold">●</span> DENS: <span class="text-text-primary ml-1">3 CAPS / 3 SCR</span>
</span>
<!-- Fenwick Real-time Tree Height -->
<span class="h-6 px-2 bg-surface-raised font-data text-micro-data flex items-center border border-border-subtle rounded-none text-text-secondary">
<span class="text-action-primary mr-1">▲</span> TREE_H: <span class="text-action-primary ml-1 font-bold">O(log 3) [4096px]</span>
</span>
</div>
<!-- Navigation Screen Links (JSON Anchor Mapping) -->
<nav class="flex items-center h-full space-x-1">
<a class="px-3 h-full flex items-center text-action-primary border-b-2 border-action-primary font-heading text-control-label font-control-label transition-none" href="#">
          p1 DEV
        </a>
<a class="px-3 h-full flex items-center text-text-secondary font-control-label text-control-label hover:bg-surface-raised hover:text-text-primary transition-none" href="#">
          p2 MONITOR
        </a>
<a class="px-3 h-full flex items-center text-text-secondary font-control-label text-control-label hover:bg-surface-raised hover:text-text-primary transition-none" href="#">
          p3 STAGING
        </a>
<button class="px-2.5 h-6 bg-surface-raised border border-border-subtle text-action-primary text-micro-data font-data ml-2 hover:bg-surface-overlay flex items-center gap-1">
<span class="material-symbols-outlined text-[13px]" data-icon="add">add</span> PROVISION
        </button>
</nav>
<!-- Trailing Controls + UTC Telemetry -->
<div class="flex items-center space-x-2.5">
<div class="flex items-center bg-surface-raised px-2 py-0.5 border border-border-subtle text-micro-data font-data text-text-secondary">
<span class="text-status-healthy mr-1.5">●</span>
<span>14:38:09.112 UTC</span>
</div>
<div class="flex items-center space-x-1">
<button class="w-6 h-6 flex items-center justify-center text-text-secondary hover:text-text-primary hover:bg-surface-raised" title="Grid View">
<span class="material-symbols-outlined" data-icon="grid_view">grid_view</span>
</button>
<button class="w-6 h-6 flex items-center justify-center text-text-secondary hover:text-text-primary hover:bg-surface-raised" title="View Column">
<span class="material-symbols-outlined" data-icon="view_column">view_column</span>
</button>
<button class="w-6 h-6 flex items-center justify-center text-action-primary hover:bg-surface-raised" title="Terminal Console">
<span class="material-symbols-outlined" data-icon="terminal">terminal</span>
</button>
<button class="w-6 h-6 flex items-center justify-center text-text-secondary hover:text-text-primary hover:bg-surface-raised" title="Settings">
<span class="material-symbols-outlined" data-icon="settings">settings</span>
</button>
</div>
</div>
</header>
<!-- 2. MAIN CONTAINER: FIXED WORKSPACE (920px height = 1024 - 40 - 64) -->
<main class="flex w-full mt-10 h-[920px] overflow-hidden">
<!-- 2A. LEFT MASTER VIRTUAL DESKTOP MATRIX (800px width) -->
<section class="w-[800px] h-full flex flex-col border-r border-border-subtle bg-surface-base">
<!-- Screen Allocation Tabs Bar -->
<div class="h-8 bg-surface-raised border-b border-border-subtle flex items-center justify-between px-3">
<div class="flex items-center space-x-1 h-full">
<div class="flex items-center px-2.5 h-full bg-surface-base border-t border-l border-r border-border-strong text-action-primary font-control-label text-control-label text-micro-data">
<span class="inline-block w-1.5 h-1.5 bg-action-primary mr-1.5"></span>
              SCREEN p1 [DEV] • 2 CAPS • 1.48 GB
            </div>
<div class="flex items-center px-2.5 h-full text-text-secondary font-control-label text-micro-data hover:text-text-primary cursor-pointer">
              SCREEN p2 [MONITOR] • 1 CAP • 512 MB
            </div>
<div class="flex items-center px-2.5 h-full text-text-secondary font-control-label text-micro-data hover:text-text-primary cursor-pointer">
              SCREEN p3 [STAGING] • CAD VEC • 2.10 GB
            </div>
</div>
<div class="text-micro-data font-data text-text-secondary flex items-center gap-2">
<span>BIT GEN: <strong class="text-text-primary">#14</strong></span>
<span class="text-status-healthy">SYNCED O(log N)</span>
</div>
</div>
<!-- Matrix Workspace Thumbnail Grid (800px viewport, scroll-locked) -->
<div class="p-3 flex-1 grid grid-cols-2 gap-3 overflow-hidden bg-canvas-void">
<!-- Virtual Desktop Tile 1: Screen p1 [DEV] Active -->
<div class="col-span-1 h-[426px] bg-surface-base border-2 border-action-primary flex flex-col relative">
<!-- Tile Header -->
<div class="h-7 bg-surface-raised border-b border-border-subtle px-2 flex items-center justify-between">
<div class="flex items-center space-x-1.5 font-data text-micro-data">
<span class="text-action-primary font-bold">p1</span>
<span class="text-text-secondary">/</span>
<span class="text-text-primary font-heading font-semibold text-control-label">DEV-CONTAINER</span>
</div>
<div class="flex items-center space-x-1">
<span class="bg-action-primary text-canvas-void px-1 text-[9px] font-data font-bold">ACTIVE FOCUS</span>
<span class="text-micro-data font-data text-text-secondary">#0</span>
</div>
</div>
<!-- In-Tile Micro-Metrics Bar -->
<div class="h-6 bg-surface-base border-b border-border-subtle px-2 flex items-center justify-between text-micro-data font-data text-text-secondary">
<div class="flex items-center gap-2">
<span>FENWICK: <span class="text-text-primary">0px..1024px</span></span>
<span>LAYOUT: <span class="text-action-primary">COL_DUAL</span></span>
</div>
<div>RAM: <span class="text-status-healthy font-bold">1482 MB</span></div>
</div>
<!-- Nested Slot Representation (2 Capsules docked) -->
<div class="flex-1 p-2 grid grid-rows-2 gap-2 bg-canvas-void overflow-hidden">
<!-- Slot srf-ng-0 -->
<div class="border border-border-strong bg-surface-base p-2 flex flex-col justify-between">
<div class="flex justify-between items-center text-micro-data font-data">
<div class="flex items-center gap-1.5">
<span class="text-status-healthy font-bold">●</span>
<span class="text-text-primary font-bold">srf-ng-0</span>
<span class="text-text-secondary text-[9px]">[L3-ISOLATED]</span>
</div>
<span class="bg-surface-raised border border-border-subtle px-1 text-text-secondary text-[9px]">HEIR: p2</span>
</div>
<!-- Simulated Dev Terminal Stream -->
<div class="bg-canvas-void border border-border-subtle p-1 font-data text-[9px] text-action-primary overflow-hidden leading-tight h-14">
<div>&gt; kernel::spawn_capsule(srf-ng-0, slot=0)</div>
<div class="text-text-secondary">&gt; [OK] fenwick_prefix_sum(0) == 0px</div>
<div class="text-status-healthy">&gt; link: node_0 ready [0.12ms]</div>
</div>
<div class="flex justify-between items-center text-micro-data font-data text-text-secondary">
<span>OFFSET: 0px (H: 1024)</span>
<span class="text-action-primary cursor-grab">⋮⋮ RELOCATE</span>
</div>
</div>
<!-- Slot srf-ng-1 -->
<div class="border border-border-strong bg-surface-base p-2 flex flex-col justify-between">
<div class="flex justify-between items-center text-micro-data font-data">
<div class="flex items-center gap-1.5">
<span class="text-status-healthy font-bold">●</span>
<span class="text-text-primary font-bold">srf-ng-1</span>
<span class="text-text-secondary text-[9px]">[DEV-REPL]</span>
</div>
<span class="bg-surface-raised border border-border-subtle px-1 text-text-secondary text-[9px]">HEIR: p2</span>
</div>
<div class="bg-canvas-void border border-border-subtle p-1 font-data text-[9px] text-text-primary overflow-hidden leading-tight h-14">
<div class="text-accent-amber">&gt; cargo watch --telemetry --port=9092</div>
<div class="text-text-secondary">&gt; compiled 148 targets in 0.44s</div>
<div class="text-action-primary">&gt; binary trees: prefix_eval(1) == 1024px</div>
</div>
<div class="flex justify-between items-center text-micro-data font-data text-text-secondary">
<span>OFFSET: 1024px (H: 1024)</span>
<span class="text-action-primary cursor-grab">⋮⋮ RELOCATE</span>
</div>
</div>
</div>
<!-- Dynamic Drop Zone Notice -->
<div class="h-6 bg-surface-raised border-t border-border-subtle px-2 flex items-center justify-between text-micro-data font-data">
<span class="text-text-secondary">CAPACITY: 2 / 4 SLOTS</span>
<span class="text-action-primary">DROP ZONE VALID • O(1) SPLIT</span>
</div>
</div>
<!-- Virtual Desktop Tile 2: Screen p2 [MONITOR] -->
<div class="col-span-1 h-[426px] bg-surface-base border border-border-subtle flex flex-col relative">
<div class="h-7 bg-surface-raised border-b border-border-subtle px-2 flex items-center justify-between">
<div class="flex items-center space-x-1.5 font-data text-micro-data">
<span class="text-text-primary font-bold">p2</span>
<span class="text-text-secondary">/</span>
<span class="text-text-primary font-heading font-semibold text-control-label">MONITOR_TELEMETRY</span>
</div>
<span class="text-micro-data font-data text-text-secondary">#1</span>
</div>
<div class="h-6 bg-surface-base border-b border-border-subtle px-2 flex items-center justify-between text-micro-data font-data text-text-secondary">
<div class="flex items-center gap-2">
<span>FENWICK: <span class="text-text-primary">1024px..2048px</span></span>
<span>LAYOUT: <span class="text-text-primary">TALL_1</span></span>
</div>
<div>RAM: <span class="text-status-healthy">512 MB</span></div>
</div>
<!-- Nested Slot (1 Capsule) -->
<div class="flex-1 p-2 flex flex-col space-y-2 bg-canvas-void">
<div class="h-44 border border-border-subtle bg-surface-base p-2 flex flex-col justify-between">
<div class="flex justify-between items-center text-micro-data font-data">
<div class="flex items-center gap-1.5">
<span class="text-status-healthy font-bold">●</span>
<span class="text-text-primary font-bold">srf-ng-2</span>
<span class="text-text-secondary text-[9px]">[PROMETHEUS]</span>
</div>
<span class="bg-surface-raised border border-border-subtle px-1 text-text-secondary text-[9px]">HEIR: p1</span>
</div>
<!-- Real-time Sparkline Grid -->
<div class="h-24 bg-canvas-void border border-border-subtle p-1.5 flex flex-col justify-between font-data text-[8px]">
<div class="flex justify-between text-text-secondary">
<span>VEC_STREAM // BUS_0</span>
<span class="text-status-healthy">99.98% UP</span>
</div>
<div class="h-12 w-full flex items-end gap-1 px-1">
<div class="w-1/12 bg-action-primary h-[35%]"></div>
<div class="w-1/12 bg-action-primary h-[45%]"></div>
<div class="w-1/12 bg-action-primary h-[60%]"></div>
<div class="w-1/12 bg-action-primary h-[50%]"></div>
<div class="w-1/12 bg-action-primary h-[80%]"></div>
<div class="w-1/12 bg-action-primary h-[70%]"></div>
<div class="w-1/12 bg-status-warning h-[90%]"></div>
<div class="w-1/12 bg-action-primary h-[65%]"></div>
<div class="w-1/12 bg-action-primary h-[40%]"></div>
<div class="w-1/12 bg-action-primary h-[55%]"></div>
<div class="w-1/12 bg-action-primary h-[75%]"></div>
<div class="w-1/12 bg-action-primary h-[60%]"></div>
</div>
<div class="flex justify-between text-text-secondary">
<span>QPS: 42,910</span>
<span>LATENCY: 0.18ms</span>
</div>
</div>
<div class="flex justify-between items-center text-micro-data font-data text-text-secondary">
<span>OFFSET: 2048px (H: 0px)</span>
<span class="text-action-primary cursor-grab">⋮⋮ RELOCATE</span>
</div>
</div>
<!-- Empty Droppable Slot Target -->
<div class="flex-1 border border-dashed border-border-strong bg-surface-base/50 flex flex-col items-center justify-center text-micro-data font-data text-text-secondary hover:border-action-primary cursor-pointer">
<span class="material-symbols-outlined text-action-primary mb-1" data-icon="swap_horiz">swap_horiz</span>
<span>DRAG CAPSULE HERE TO DETACH / RETARGET</span>
<span class="text-[9px] text-text-disabled">SLOT_ID: p2::slot_1 [FREE]</span>
</div>
</div>
<div class="h-6 bg-surface-raised border-t border-border-subtle px-2 flex items-center justify-between text-micro-data font-data">
<span class="text-text-secondary">CAPACITY: 1 / 2 SLOTS</span>
<span class="text-status-healthy">NOMINAL // READY</span>
</div>
</div>
<!-- Virtual Desktop Tile 3: Screen p3 [STAGING] (CAD Vector Schematic) -->
<div class="col-span-2 h-[410px] bg-surface-base border border-border-subtle flex flex-col">
<div class="h-7 bg-surface-raised border-b border-border-subtle px-2 flex items-center justify-between">
<div class="flex items-center space-x-2 font-data text-micro-data">
<span class="text-text-primary font-bold">p3</span>
<span class="text-text-secondary">/</span>
<span class="text-text-primary font-heading font-semibold text-control-label">STAGING_CAD_VECTOR // SCHEMATIC ENGINE</span>
<span class="bg-surface-base border border-border-subtle px-1 text-text-secondary">HEIR: p2</span>
</div>
<div class="flex items-center space-x-3 text-micro-data font-data">
<span>LAYOUT: <strong class="text-text-primary">FULL_CANVAS</strong></span>
<span>FENWICK_OFFSET: <strong class="text-text-primary">2048px</strong></span>
<span class="text-status-warning">▲ WARN: HIGH_VRAM (2150 MB)</span>
</div>
</div>
<!-- CAD Vector Interactive Canvas Preview -->
<div class="flex-1 p-2 bg-canvas-void relative flex">
<div class="w-full h-full border border-border-subtle bg-surface-base relative overflow-hidden flex items-center justify-center">
<!-- Vector Grid Overlay -->
<div class="absolute inset-0 opacity-10" style="background-image: radial-gradient(#00E5FF 1px, transparent 1px); background-size: 16px 16px;"></div>
<!-- CAD Blueprint Wireframe SVG -->
<svg class="w-full h-full max-h-[310px]" fill="none" viewbox="0 0 760 300" xmlns="http://www.w3.org/2000/svg">
<!-- Bus backbone -->
<line stroke="#334155" stroke-dasharray="4 4" stroke-width="2" x1="40" x2="720" y1="150" y2="150"></line>
<line stroke="#222D42" stroke-width="1" x1="40" x2="720" y1="70" y2="70"></line>
<line stroke="#222D42" stroke-width="1" x1="40" x2="720" y1="230" y2="230"></line>
<!-- Screen Node p1 DEV -->
<rect fill="#0E131F" height="220" stroke="#00E5FF" stroke-width="1.5" width="180" x="70" y="40"></rect>
<text fill="#00E5FF" font-family="JetBrains Mono" font-size="11" font-weight="600" x="85" y="65">SCREEN p1 [DEV]</text>
<rect fill="#161D2E" height="70" stroke="#222D42" width="150" x="85" y="80"></rect>
<text fill="#F4F6FC" font-family="JetBrains Mono" font-size="9" x="95" y="105">CAP 0: srf-ng-0</text>
<text fill="#00E676" font-family="JetBrains Mono" font-size="9" x="95" y="125">● OFFSET: 0px</text>
<rect fill="#161D2E" height="70" stroke="#222D42" width="150" x="85" y="165"></rect>
<text fill="#F4F6FC" font-family="JetBrains Mono" font-size="9" x="95" y="190">CAP 1: srf-ng-1</text>
<text fill="#00E676" font-family="JetBrains Mono" font-size="9" x="95" y="210">● OFFSET: 1024px</text>
<!-- Relocation Vectors (Animated Arrow representations) -->
<path d="M 250 115 L 360 115" stroke="#00E5FF" stroke-dasharray="3 3" stroke-width="1.5"></path>
<polygon fill="#00E5FF" points="365,115 357,111 357,119"></polygon>
<text fill="#00E5FF" font-family="JetBrains Mono" font-size="8" x="270" y="105">RELOC(O(log N))</text>
<!-- Screen Node p2 MONITOR -->
<rect fill="#0E131F" height="220" stroke="#334155" stroke-width="1.5" width="160" x="370" y="40"></rect>
<text fill="#F4F6FC" font-family="JetBrains Mono" font-size="11" font-weight="600" x="385" y="65">SCREEN p2 [MON]</text>
<rect fill="#161D2E" height="70" stroke="#222D42" width="130" x="385" y="80"></rect>
<text fill="#F4F6FC" font-family="JetBrains Mono" font-size="9" x="395" y="105">CAP 2: srf-ng-2</text>
<text fill="#00E676" font-family="JetBrains Mono" font-size="9" x="395" y="125">● OFFSET: 2048px</text>
<rect fill="#07090E" height="70" stroke="#334155" stroke-dasharray="2 2" width="130" x="385" y="165"></rect>
<text fill="#7F8DA3" font-family="JetBrains Mono" font-size="8" x="395" y="205">[SPARE SLOT]</text>
<!-- Inheritance Arrow to p2 -->
<path d="M 530 150 Q 560 150 560 115 L 560 80 L 535 80" fill="none" stroke="#FFB000" stroke-dasharray="2 2" stroke-width="1"></path>
<text fill="#FFB000" font-family="JetBrains Mono" font-size="8" x="565" y="120">HEIR INHERIT</text>
<!-- Screen Node p3 STAGING -->
<rect fill="#0E131F" height="220" stroke="#334155" stroke-width="1.5" width="130" x="600" y="40"></rect>
<text fill="#AAB6C8" font-family="JetBrains Mono" font-size="10" font-weight="600" x="612" y="65">SCREEN p3 [STG]</text>
<rect fill="#161D2E" height="155" stroke="#334155" width="105" x="612" y="80"></rect>
<text fill="#00E5FF" font-family="JetBrains Mono" font-size="9" x="620" y="115">CAD RENDER</text>
<text fill="#7F8DA3" font-family="JetBrains Mono" font-size="8" x="620" y="135">VEC COORDS:</text>
<text fill="#F4F6FC" font-family="JetBrains Mono" font-size="8" x="620" y="150">X: 2048 Y: 0</text>
<text fill="#F4F6FC" font-family="JetBrains Mono" font-size="8" x="620" y="165">W: 1024 H: 1024</text>
<text fill="#FFB000" font-family="JetBrains Mono" font-size="8" x="620" y="210">HEIR =&gt; p2</text>
</svg>
<div class="absolute bottom-2 left-2 bg-surface-raised border border-border-subtle px-2 py-1 flex items-center gap-3 text-micro-data font-data">
<span class="text-text-secondary">TOPOLOGY: <span class="text-text-primary">INV-PANTALLA-04</span></span>
<span class="text-text-secondary">SCISSOR CLIPPING: <span class="text-status-healthy">ENABLED [0ms LATENCY]</span></span>
</div>
</div>
</div>
<div class="h-6 bg-surface-raised border-t border-border-subtle px-2 flex items-center justify-between text-micro-data font-data">
<span class="text-text-secondary">BOUNDS: 1024 x 1024 @ (2048, 0)</span>
<span class="text-action-primary">READY FOR IMMUTABLE TREE PROMOTION</span>
</div>
</div>
</div>
</section>
<!-- 2B. RIGHT RELOCATION & TOPOLOGY INSPECTOR (464px width) -->
<section class="w-[464px] h-full flex flex-col bg-surface-base overflow-hidden">
<!-- Inspector Title Header -->
<div class="h-8 bg-surface-raised border-b border-border-subtle px-3 flex items-center justify-between">
<div class="flex items-center space-x-1.5 font-heading text-control-label font-semibold text-text-primary">
<span class="material-symbols-outlined text-action-primary" data-icon="account_tree">account_tree</span>
<span>RELOCATION &amp; TOPOLOGY INSPECTOR</span>
</div>
<span class="text-micro-data font-data text-action-primary border border-action-primary/30 px-1">FENWICK BIT</span>
</div>
<div class="flex-1 p-3 flex flex-col space-y-3 overflow-y-auto bg-surface-base">
<!-- SUB-MODULE 1: Capsule Reassignment Switchboard (Matrix Table) -->
<div class="border border-border-subtle bg-surface-base p-2.5">
<div class="flex justify-between items-center mb-2">
<span class="font-data text-micro-data text-text-secondary flex items-center gap-1 font-bold">
<span class="material-symbols-outlined text-sm text-action-primary" data-icon="swap_horiz">swap_horiz</span>
                CAPSULE REASSIGNMENT SWITCHBOARD
              </span>
<span class="text-micro-data font-data text-status-healthy">3 ACTIVE // 0 STALE</span>
</div>
<!-- Table of all capsules -->
<div class="border border-border-subtle overflow-hidden">
<table class="w-full text-left font-data text-micro-data border-collapse">
<thead class="bg-surface-raised border-b border-border-subtle text-text-secondary">
<tr>
<th class="p-1.5 font-medium">CAPSULE</th>
<th class="p-1.5 font-medium">SRC</th>
<th class="p-1.5 font-medium">DEST SEL</th>
<th class="p-1.5 font-medium">CPU%</th>
<th class="p-1.5 font-medium">RAM</th>
<th class="p-1.5 font-medium">HEIR</th>
</tr>
</thead>
<tbody class="divide-y divide-border-subtle bg-surface-base text-text-primary">
<!-- Row 1: srf-ng-0 -->
<tr class="hover:bg-surface-raised">
<td class="p-1.5 font-bold text-action-primary flex items-center gap-1">
<span class="text-status-healthy">●</span> srf-ng-0
                    </td>
<td class="p-1.5 text-text-secondary">p1</td>
<td class="p-1.5">
<select class="bg-surface-raised border border-border-strong text-text-primary font-data text-[10px] py-0 px-1 h-5 focus:border-action-primary focus:outline-none rounded-none">
<option selected="">p1 (CUR)</option>
<option>p2 [MON]</option>
<option>p3 [STG]</option>
</select>
</td>
<td class="p-1.5 text-text-secondary">14.2%</td>
<td class="p-1.5 text-text-secondary">920 MB</td>
<td class="p-1.5 text-accent-amber font-bold">p2</td>
</tr>
<!-- Row 2: srf-ng-1 -->
<tr class="hover:bg-surface-raised">
<td class="p-1.5 font-bold text-action-primary flex items-center gap-1">
<span class="text-status-healthy">●</span> srf-ng-1
                    </td>
<td class="p-1.5 text-text-secondary">p1</td>
<td class="p-1.5">
<select class="bg-surface-raised border border-border-strong text-text-primary font-data text-[10px] py-0 px-1 h-5 focus:border-action-primary focus:outline-none rounded-none">
<option selected="">p1 (CUR)</option>
<option>p2 [MON]</option>
<option>p3 [STG]</option>
</select>
</td>
<td class="p-1.5 text-text-secondary">8.9%</td>
<td class="p-1.5 text-text-secondary">562 MB</td>
<td class="p-1.5 text-accent-amber font-bold">p2</td>
</tr>
<!-- Row 3: srf-ng-2 -->
<tr class="hover:bg-surface-raised">
<td class="p-1.5 font-bold text-action-primary flex items-center gap-1">
<span class="text-status-healthy">●</span> srf-ng-2
                    </td>
<td class="p-1.5 text-text-secondary">p2</td>
<td class="p-1.5">
<select class="bg-surface-raised border border-border-strong text-text-primary font-data text-[10px] py-0 px-1 h-5 focus:border-action-primary focus:outline-none rounded-none">
<option>p1 [DEV]</option>
<option selected="">p2 (CUR)</option>
<option>p3 [STG]</option>
</select>
</td>
<td class="p-1.5 text-text-secondary">2.1%</td>
<td class="p-1.5 text-text-secondary">512 MB</td>
<td class="p-1.5 text-accent-amber font-bold">p1</td>
</tr>
</tbody>
</table>
</div>
<!-- Instant commit action -->
<div class="mt-2 flex justify-between items-center text-micro-data font-data">
<span class="text-text-secondary">ISOLATION TIER: <strong class="text-text-primary">L3 HARD-RING</strong></span>
<button class="px-2 py-1 bg-action-primary text-canvas-void font-bold hover:bg-action-hover transition-none">
                EXECUTE IMMEDIATE RELOC
              </button>
</div>
</div>
<!-- SUB-MODULE 2: Real-time Fenwick Binary Indexed Tree Inspector -->
<div class="border border-border-subtle bg-surface-base p-2.5 flex flex-col">
<div class="flex justify-between items-center mb-1.5">
<span class="font-data text-micro-data text-text-secondary flex items-center gap-1 font-bold">
<span class="material-symbols-outlined text-sm text-action-primary" data-icon="terminal">terminal</span>
                FENWICK BINARY INDEXED TREE (BIT) // GEN 14
              </span>
<span class="text-micro-data font-data text-action-primary">O(log N) UPDATE</span>
</div>
<!-- BIT Array Structure Visualization -->
<div class="space-y-1.5 bg-canvas-void p-2 border border-border-subtle font-data text-micro-data">
<div class="text-[9px] text-text-secondary flex justify-between border-b border-border-subtle pb-1">
<span>INDEX [i]</span>
<span>NODE DELTA (h_i)</span>
<span>PREFIX SUM (offset)</span>
<span>TREE BOUND</span>
</div>
<!-- Node 1 (srf-ng-0) -->
<div class="flex items-center justify-between text-text-primary bg-surface-raised px-1.5 py-1 border-l-2 border-action-primary">
<div class="flex items-center space-x-2">
<span class="text-action-primary font-bold">0x01</span>
<span>srf-ng-0</span>
</div>
<div class="text-text-secondary">1024px</div>
<div class="text-status-healthy font-bold">@ 0px</div>
<span class="text-[9px] text-text-secondary">[0..1024]</span>
</div>
<!-- Node 2 (srf-ng-1) -->
<div class="flex items-center justify-between text-text-primary bg-surface-raised px-1.5 py-1 border-l-2 border-action-primary">
<div class="flex items-center space-x-2">
<span class="text-action-primary font-bold">0x02</span>
<span>srf-ng-1</span>
</div>
<div class="text-text-secondary">1024px</div>
<div class="text-status-healthy font-bold">@ 1024px</div>
<span class="text-[9px] text-text-secondary">[1024..2048]</span>
</div>
<!-- Node 3 (srf-ng-2) -->
<div class="flex items-center justify-between text-text-primary bg-surface-raised px-1.5 py-1 border-l-2 border-action-primary">
<div class="flex items-center space-x-2">
<span class="text-action-primary font-bold">0x03</span>
<span>srf-ng-2</span>
</div>
<div class="text-text-secondary">0px (CAD)</div>
<div class="text-status-healthy font-bold">@ 2048px</div>
<span class="text-[9px] text-text-secondary">[2048..2048]</span>
</div>
<!-- Aggregation Row -->
<div class="flex justify-between items-center pt-1 text-[9px] text-text-secondary border-t border-border-subtle">
<span>TOTAL VIRTUAL SPAN: <strong class="text-text-primary">4096px</strong></span>
<span>QUERY COMPLEXITY: <strong class="text-action-primary">3 TICKS</strong></span>
</div>
</div>
<!-- Mathematical Verification Monospace Tag -->
<div class="mt-2 p-1.5 bg-surface-raised border border-border-subtle text-[9px] font-data text-text-secondary leading-tight">
<code>fenwick_query(i): sum += tree[i]; i -= i &amp; (-i); return sum;</code>
<div class="text-action-primary mt-0.5">&gt; Deterministic re-index validated across 3 nodes.</div>
</div>
</div>
<!-- SUB-MODULE 3: Deterministic Heir Screen Migration Table (INV-PANTALLA-04) -->
<div class="border border-border-subtle bg-surface-base p-2.5 flex flex-col">
<div class="flex justify-between items-center mb-1.5">
<span class="font-data text-micro-data text-text-secondary flex items-center gap-1 font-bold">
<span class="material-symbols-outlined text-sm text-status-warning" data-icon="memory">memory</span>
                HEIR SCREEN MIGRATION POLICY (INV-PANTALLA-04)
              </span>
<span class="text-micro-data font-data text-accent-amber">FAILSAFE</span>
</div>
<!-- Strict Rule Definition Cards -->
<div class="space-y-1.5 font-data text-micro-data">
<!-- Rule p1 closes -->
<div class="p-1.5 bg-surface-raised border border-border-subtle flex items-center justify-between">
<div class="flex items-center gap-2">
<span class="text-status-critical font-bold">IF [p1] TERMINATES</span>
<span class="text-text-secondary">→</span>
</div>
<div class="flex items-center gap-1.5">
<span class="text-text-secondary">INHERIT TO:</span>
<span class="px-1.5 py-0.5 bg-canvas-void border border-action-primary text-action-primary font-bold">p2 [MONITOR]</span>
</div>
</div>
<!-- Rule p2 closes -->
<div class="p-1.5 bg-surface-raised border border-border-subtle flex items-center justify-between">
<div class="flex items-center gap-2">
<span class="text-status-critical font-bold">IF [p2] TERMINATES</span>
<span class="text-text-secondary">→</span>
</div>
<div class="flex items-center gap-1.5">
<span class="text-text-secondary">INHERIT TO:</span>
<span class="px-1.5 py-0.5 bg-canvas-void border border-action-primary text-action-primary font-bold">p1 [DEV]</span>
</div>
</div>
<!-- Rule p3 closes -->
<div class="p-1.5 bg-surface-raised border border-border-subtle flex items-center justify-between">
<div class="flex items-center gap-2">
<span class="text-status-critical font-bold">IF [p3] TERMINATES</span>
<span class="text-text-secondary">→</span>
</div>
<div class="flex items-center gap-1.5">
<span class="text-text-secondary">INHERIT TO:</span>
<span class="px-1.5 py-0.5 bg-canvas-void border border-action-primary text-action-primary font-bold">p2 [MONITOR]</span>
</div>
</div>
</div>
<div class="mt-2 text-[9px] font-data text-text-secondary">
              * Involuntary ejection triggers instant slot re-parenting with zero process restart.
            </div>
</div>
</div>
<!-- Right Sub-footer Diagnostics Summary -->
<div class="h-9 bg-surface-raised border-t border-border-subtle px-3 flex items-center justify-between text-micro-data font-data">
<div class="flex items-center space-x-2 text-text-secondary">
<span>SOCKET: <strong class="text-status-healthy">ONLINE</strong></span>
<span>DRAWER: <strong class="text-text-primary">DOCKED</strong></span>
</div>
<span class="text-action-primary">LATENCY: 0.04ms</span>
</div>
</section>
</main>
<!-- 3. BOTTOM OPERATIONAL CONTROLS (64px) -->
<footer class="fixed bottom-0 left-0 w-full h-16 bg-surface-base border-t border-border-subtle px-4 flex items-center justify-between z-20 select-none">
<!-- Left: Window Layout Mode Segmented Selector -->
<div class="flex items-center space-x-3">
<span class="font-data text-micro-data text-text-secondary uppercase">WINDOW MODE:</span>
<div class="inline-flex border border-border-strong bg-surface-raised p-0.5">
<button class="px-2.5 py-1 text-micro-data font-data text-text-secondary hover:text-text-primary flex items-center gap-1 transition-none">
<span class="material-symbols-outlined text-[13px]" data-icon="dashboard">dashboard</span>
            tile_1_6
          </button>
<button class="px-2.5 py-1 text-micro-data font-data bg-action-primary text-canvas-void font-bold flex items-center gap-1 transition-none">
<span class="material-symbols-outlined text-[13px]" data-icon="view_column">view_column</span>
            column_1_3_dual
          </button>
<button class="px-2.5 py-1 text-micro-data font-data text-text-secondary hover:text-text-primary flex items-center gap-1 transition-none">
<span class="material-symbols-outlined text-[13px]" data-icon="table_rows">table_rows</span>
            column_1_3_tall
          </button>
</div>
<!-- Topology Sync Badge -->
<span class="h-6 px-2 bg-surface-raised font-data text-micro-data flex items-center border border-border-subtle text-status-healthy">
          ● TOPOLOGY LOCKED
        </span>
</div>
<!-- Center: Macro Status Telemetry Summary -->
<div class="flex items-center space-x-4 text-micro-data font-data text-text-secondary">
<div>ORCHESTRATOR: <span class="text-text-primary">SYS-NODE-04</span></div>
<div>VRAM UTIL: <span class="text-action-primary">4.10 / 16.0 GB</span></div>
<div>DISPATCH JITTER: <span class="text-status-healthy">±0.002ms</span></div>
</div>
<!-- Right: Primary Operational Action Triggers -->
<div class="flex items-center space-x-3">
<!-- Action 1: Provision Screen Trigger (button-primary standard) -->
<button class="h-8 px-3 bg-action-primary text-canvas-void font-control-label text-control-label font-bold flex items-center gap-1.5 hover:bg-action-hover active:bg-action-active rounded-none transition-none">
<span class="material-symbols-outlined text-[14px]" data-icon="add_box">add_box</span>
          + PROVISION SCREEN
        </button>
<!-- Action 2: Hold-to-Actuate 1.5s Close Screen Button (button-destructive with Radial Timer) -->
<div class="relative group">
<button class="h-8 px-3 bg-action-destructive text-text-primary font-control-label text-control-label font-medium flex items-center gap-2 hover:bg-action-destructive-hover active:bg-action-destructive-active rounded-none transition-none cursor-pointer" id="close-screen-btn">
<span class="material-symbols-outlined text-[14px]" data-icon="cancel">cancel</span>
<span>CLOSE ACTIVE SCREEN</span>
<!-- Radial Progress Badge (1.5s Countdown) -->
<div class="relative w-4 h-4 flex items-center justify-center ml-0.5">
<svg class="w-4 h-4 transform -rotate-90" viewbox="0 0 32 32">
<circle cx="16" cy="16" fill="none" r="13" stroke="#7F1D1D" stroke-width="4"></circle>
<circle class="radial-hold" cx="16" cy="16" fill="none" id="radial-bar" r="13" stroke="#F4F6FC" stroke-dasharray="81.68" stroke-dashoffset="81.68" stroke-width="4"></circle>
</svg>
</div>
<span class="text-[10px] font-data text-text-primary opacity-80">(1.5s)</span>
</button>
</div>
</div>
</footer>
</div>
<!-- Inline Micro-Interactions: Hold to actuate 1.5s logic & Tab Switchers -->
<script>
    document.addEventListener('DOMContentLoaded', () => {
      const closeBtn = document.getElementById('close-screen-btn');
      const radialBar = document.getElementById('radial-bar');
      let holdTimer = null;

      if (closeBtn && radialBar) {
        const startHold = (e) => {
          e.preventDefault();
          radialBar.style.strokeDashoffset = '0';
          holdTimer = setTimeout(() => {
            alert('CRITICAL EVENT: SCREEN p1 [DEV] INVOLUNTARY TERMINATION INITIATED.\nHeir migration applied: Relocating capsules to p2 [MONITOR].');
            radialBar.style.strokeDashoffset = '81.68';
          }, 1500);
        };

        const cancelHold = () => {
          if (holdTimer) {
            clearTimeout(holdTimer);
            holdTimer = null;
          }
          radialBar.style.strokeDashoffset = '81.68';
        };

        closeBtn.addEventListener('mousedown', startHold);
        closeBtn.addEventListener('mouseup', cancelHold);
        closeBtn.addEventListener('mouseleave', cancelHold);
        closeBtn.addEventListener('touchstart', startHold);
        closeBtn.addEventListener('touchend', cancelHold);
      }
    });
  </script>
</body></html>
