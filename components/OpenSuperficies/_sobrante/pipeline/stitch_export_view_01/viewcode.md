<!DOCTYPE html>

<html class="dark" lang="en"><head>
<meta charset="utf-8"/>
<meta content="width=device-width, initial-scale=1.0" name="viewport"/>
<title>OpenSuperficies VIEW-01: Cockpit Multi-Capsule Viewport</title>
<!-- Google Fonts: Inter & JetBrains Mono -->
<link href="https://fonts.googleapis.com" rel="preconnect"/>
<link crossorigin="" href="https://fonts.gstatic.com" rel="preconnect"/>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&amp;family=JetBrains+Mono:wght@400;500;600;700&amp;display=swap" rel="stylesheet"/>
<!-- Material Symbols Outlined -->
<link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&amp;display=swap" rel="stylesheet"/>
<link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&amp;display=swap" rel="stylesheet"/>
<!-- Tailwind CSS v3 with form & container query plugins -->
<script src="https://cdn.tailwindcss.com?plugins=forms,container-queries"></script>
<script id="tailwind-config">
    tailwind.config = {
      darkMode: "class",
      theme: {
        extend: {
          "colors": {
            "on-primary-fixed-variant": "#004f58",
            "on-error": "#690005",
            "on-primary-fixed": "#001f24",
            "border-subtle": "#222D42",
            "surface-variant": "#303542",
            "on-tertiary-fixed-variant": "#005226",
            "on-secondary": "#293042",
            "secondary-container": "#42495c",
            "tertiary-container": "#22ef7e",
            "action-destructive": "#991B1B",
            "status-offline": "#7F8DA3",
            "status-healthy": "#00E676",
            "accent-cyan": "#00E5FF",
            "surface-base": "#0E131F",
            "accent-amber": "#FFB000",
            "surface-dim": "#0e131f",
            "inverse-on-surface": "#2b303d",
            "on-secondary-fixed": "#141b2c",
            "error-container": "#93000a",
            "on-primary": "#00363d",
            "primary-fixed": "#9cf0ff",
            "secondary-fixed": "#dbe2fa",
            "surface-container-highest": "#303542",
            "on-surface-variant": "#bac9cc",
            "border-focus": "#00E5FF",
            "text-primary": "#F4F6FC",
            "primary-fixed-dim": "#00daf3",
            "action-destructive-hover": "#7F1D1D",
            "error": "#ffb4ab",
            "surface": "#0e131f",
            "action-destructive-active": "#7F1D1D",
            "border-strong": "#334155",
            "accent-emerald": "#00E676",
            "surface-container": "#1a1f2c",
            "surface-bright": "#343946",
            "tertiary": "#b1ffbf",
            "tertiary-fixed-dim": "#00e475",
            "inverse-primary": "#006875",
            "outline-variant": "#3b494c",
            "on-tertiary-fixed": "#00210b",
            "on-surface": "#dee2f3",
            "on-background": "#dee2f3",
            "on-secondary-fixed-variant": "#404659",
            "inverse-surface": "#dee2f3",
            "on-secondary-container": "#b1b8cf",
            "on-primary-container": "#00626e",
            "text-secondary": "#AAB6C8",
            "on-error-container": "#ffdad6",
            "canvas-void": "#07090E",
            "text-disabled": "#7F8DA3",
            "accent-magenta": "#FF0055",
            "accent-crimson": "#FF3355",
            "surface-tint": "#00daf3",
            "background": "#0e131f",
            "on-tertiary-container": "#006731",
            "telemetry-stale": "#7F8DA3",
            "on-tertiary": "#003918",
            "surface-raised": "#161D2E",
            "status-critical": "#FF3355",
            "action-hover": "#33EBFF",
            "surface-container-lowest": "#090e1a",
            "action-active": "#00B8CC",
            "primary": "#c3f5ff",
            "status-warning": "#FFB000",
            "secondary-fixed-dim": "#bfc6dd",
            "surface-container-low": "#161b28",
            "secondary": "#bfc6dd",
            "surface-overlay": "#1C263B",
            "primary-container": "#00e5ff",
            "outline": "#849396",
            "tertiary-fixed": "#62ff96",
            "surface-container-high": "#252a37",
            "action-primary": "#00E5FF"
          },
          "borderRadius": {
            "DEFAULT": "0.125rem",
            "lg": "0.25rem",
            "xl": "0.5rem",
            "full": "0.75rem"
          },
          "spacing": {
            "space-md": "0.75rem",
            "space-xl": "1.5rem",
            "space-xs": "0.25rem",
            "space-sm": "0.5rem",
            "space-lg": "1rem",
            "gutter": "1rem",
            "margin": "1rem"
          },
          "fontFamily": {
            "data": ["JetBrains Mono"],
            "subheading": ["Inter"],
            "display": ["Inter"],
            "body": ["Inter"],
            "control-label": ["Inter"],
            "heading": ["Inter"],
            "micro-data": ["JetBrains Mono"]
          },
          "fontSize": {
            "data": ["12px", { "lineHeight": "15.6px", "letterSpacing": "0em", "fontWeight": "500" }],
            "subheading": ["14px", { "lineHeight": "19.6px", "letterSpacing": "0.01em", "fontWeight": "500" }],
            "display": ["24px", { "lineHeight": "28.8px", "letterSpacing": "-0.01em", "fontWeight": "600" }],
            "body": ["13px", { "lineHeight": "19.5px", "letterSpacing": "0em", "fontWeight": "400" }],
            "control-label": ["12px", { "lineHeight": "15.6px", "letterSpacing": "0.02em", "fontWeight": "500" }],
            "heading": ["16px", { "lineHeight": "21.6px", "letterSpacing": "0em", "fontWeight": "600" }],
            "micro-data": ["10px", { "lineHeight": "14px", "letterSpacing": "0.03em", "fontWeight": "500" }]
          }
        },
      },
    }
  </script>
<style>
    /* Strict Pure Flat Invariant & Tabular Numeral Enforcement */
    * {
      box-shadow: none !important;
      font-feature-settings: 'tnum' 1, 'zero' 1;
    }
    .material-symbols-outlined {
      font-variation-settings: 'FILL' 0, 'wght' 400, 'GRAD' 0, 'opsz' 20;
      font-size: 16px;
      line-height: 1;
      display: inline-block;
      vertical-align: middle;
    }
    /* Hardware Engineering Grid overlay for Xpra canvas */
    .bg-grid-hardware {
      background-size: 32px 32px;
      background-image: 
        linear-gradient(to right, rgba(34, 45, 66, 0.45) 1px, transparent 1px),
        linear-gradient(to bottom, rgba(34, 45, 66, 0.45) 1px, transparent 1px);
    }
    /* Zero-lag blinking cursor */
    @keyframes cursor-blink {
      0%, 49% { opacity: 1; }
      50%, 100% { opacity: 0; }
    }
    .term-cursor {
      animation: cursor-blink 1s steps(1) infinite;
    }
  </style>
</head>
<body class="bg-canvas-void text-text-primary overflow-hidden w-screen h-screen flex flex-col select-none antialiased">
<!-- ========================================================================= -->
<!-- 1. TOP GLOBAL WORKSPACE BAR (HDR-GLOBAL-BAR, height: 40px)                -->
<!-- ========================================================================= -->
<header class="flex justify-between items-center w-full px-space-md h-10 border-b border-border-subtle bg-surface-base select-none z-30 shrink-0">
<!-- Left Cluster: Brand, Capsule Identity & Tier -->
<div class="flex items-center gap-space-sm h-full">
<div class="flex items-center gap-space-xs pr-space-sm border-r border-border-subtle">
<span class="text-accent-cyan font-data text-subheading font-bold">●</span>
<span class="text-subheading font-heading font-semibold text-text-primary tracking-tight">OpenSuperficies</span>
<span class="font-data text-micro-data text-text-disabled tracking-widest pl-1">v2.4-STABLE</span>
</div>
<div class="flex items-center gap-space-xs px-space-sm">
<span class="font-control-label text-control-label text-text-secondary">CAPSULE:</span>
<span class="font-heading text-control-label text-text-primary font-semibold">srf-ng-0</span>
<span class="font-data text-micro-data text-accent-cyan bg-surface-raised px-1 py-0.5 border border-border-subtle rounded-sm">Perplexity Core</span>
</div>
<div class="h-6 px-2 bg-surface-raised border border-border-subtle flex items-center gap-1 rounded-sm">
<span class="font-data text-micro-data text-accent-cyan">■</span>
<span class="font-data text-micro-data text-text-secondary">DOCKER L2</span>
</div>
</div>
<!-- Center Cluster: Stack Pager & Pipeline Metrics -->
<div class="flex items-center gap-space-md h-full">
<!-- 5-Slot Pager (Slot 2 Active) -->
<div class="flex items-center bg-surface-raised border border-border-subtle rounded-sm h-8 px-1 gap-1">
<button class="w-6 h-6 flex items-center justify-center text-text-secondary hover:text-text-primary hover:bg-surface-base" title="Previous Capsule">◀</button>
<div class="flex items-center gap-1 px-1">
<span class="w-2.5 h-3 bg-surface-base border border-border-subtle inline-block" title="Capsule 01: idle"></span>
<span class="w-2.5 h-3 bg-accent-cyan inline-block" title="Capsule 02: ACTIVE"></span>
<span class="w-2.5 h-3 bg-surface-base border border-border-subtle inline-block" title="Capsule 03: idle"></span>
<span class="w-2.5 h-3 bg-surface-base border border-border-subtle inline-block" title="Capsule 04: queued"></span>
<span class="w-2.5 h-3 bg-surface-base border border-border-subtle inline-block" title="Capsule 05: idle"></span>
</div>
<span class="font-data text-data text-text-primary px-1">2/5</span>
<button class="w-6 h-6 flex items-center justify-center text-text-secondary hover:text-text-primary hover:bg-surface-base" title="Next Capsule">▶</button>
</div>
<!-- Littles Law Backlog & Clock -->
<div class="flex items-center gap-space-sm">
<div class="h-6 px-2 bg-surface-raised border border-border-subtle flex items-center gap-1.5 rounded-sm">
<span class="font-data text-micro-data text-accent-emerald">Q: 3 msgs</span>
<span class="font-data text-micro-data text-text-disabled">|</span>
<span class="font-data text-micro-data text-text-secondary">Wq: 1.2ms</span>
</div>
<div class="h-6 px-2 bg-surface-raised border border-border-subtle flex items-center gap-1 rounded-sm">
<span class="font-data text-micro-data text-text-disabled">LATENCY:</span>
<span class="font-data text-micro-data text-accent-emerald font-semibold">0.8ms</span>
</div>
</div>
</div>
<!-- Right Cluster: Custody Toggle, Health, PTY & Emergency Abort -->
<div class="flex items-center gap-space-sm h-full">
<!-- Input Custody Switch -->
<div class="flex items-center border border-border-focus bg-surface-base px-2 h-8 rounded-sm gap-1.5">
<span class="w-2 h-2 rounded-full bg-accent-cyan"></span>
<span class="font-data text-data text-accent-cyan font-bold tracking-tight">OPERATOR-CONTROL</span>
</div>
<!-- Multimodal Health Heartbeat -->
<div class="h-6 px-2 bg-surface-raised border border-border-subtle flex items-center gap-1.5 rounded-sm">
<span class="text-status-healthy font-data text-micro-data">●</span>
<span class="font-data text-data text-status-healthy font-medium">HEALTHY</span>
</div>
<!-- Quick Drawer Toggle -->
<button class="h-8 px-2.5 bg-surface-raised border border-border-subtle text-text-secondary hover:text-text-primary hover:border-border-strong flex items-center gap-1.5 rounded-sm" id="toggleDrawerBtn" title="Toggle Terminal Drawer [Ctrl+`]">
<span class="material-symbols-outlined text-text-secondary">terminal</span>
<span class="font-data text-data">PTY [Ctrl+`]</span>
</button>
<!-- Hold-to-Confirm Emergency Abort Button (Hold 1.5s simulated) -->
<button class="h-8 px-3 bg-action-destructive hover:bg-action-destructive-hover active:bg-action-destructive-active text-text-primary font-control-label text-control-label font-bold flex items-center gap-1.5 rounded-sm transition-none relative overflow-hidden" id="abortBtn" title="Hold for 1.5s to trigger Safety Abort">
<span class="material-symbols-outlined text-text-primary text-sm">emergency_home</span>
<span>SAFETY ABORT</span>
<div class="absolute bottom-0 left-0 h-1 bg-accent-cyan w-0" id="abortProgress"></div>
</button>
</div>
</header>
<!-- ========================================================================= -->
<!-- MAIN WORKSPACE: SIDE RAIL + CANVAS VIEWPORT + FLOATING OVERLAYS          -->
<!-- ========================================================================= -->
<div class="flex-1 flex overflow-hidden relative">
<!-- VERTICAL SWITCHBOARD RAIL (SideNavBar) -->
<nav class="w-16 flex flex-col justify-between items-center py-space-sm border-r border-border-subtle bg-canvas-void z-20 shrink-0">
<!-- Kernel Node Icon Header -->
<div class="flex flex-col items-center gap-1 pb-2 border-b border-border-subtle w-full">
<div class="w-10 h-10 bg-surface-raised border border-border-subtle flex flex-col items-center justify-center text-text-primary rounded-sm cursor-pointer" title="Node Master Kernel: srf-ng-0 (Perplexity Core)">
<span class="font-data text-micro-data font-bold text-accent-cyan">SRF</span>
<span class="font-data text-[9px] text-text-disabled">NG-0</span>
</div>
</div>
<!-- Navigation Tabs (5 Tabs - Tab 1 Active) -->
<div class="flex flex-col items-center gap-2 w-full my-auto">
<!-- 1. Cockpit Frame (Active) -->
<button class="w-full h-11 border-l-2 border-action-primary bg-surface-raised text-action-primary flex flex-col items-center justify-center cursor-pointer" title="Cockpit Frame">
<span class="material-symbols-outlined text-accent-cyan">desktop_windows</span>
<span class="font-data text-[9px] tracking-tighter mt-0.5">FRAME</span>
</button>
<!-- 2. Telemetry Strip -->
<button class="w-full h-11 border-l-2 border-transparent text-text-secondary hover:text-text-primary hover:bg-surface-raised flex flex-col items-center justify-center cursor-pointer transition-none" title="Telemetry Strip">
<span class="material-symbols-outlined">monitoring</span>
<span class="font-data text-[9px] tracking-tighter mt-0.5">TELEM</span>
</button>
<!-- 3. Agent Switchboard -->
<button class="w-full h-11 border-l-2 border-transparent text-text-secondary hover:text-text-primary hover:bg-surface-raised flex flex-col items-center justify-center cursor-pointer transition-none" title="Agent Switchboard">
<span class="material-symbols-outlined">hub</span>
<span class="font-data text-[9px] tracking-tighter mt-0.5">AGENTS</span>
</button>
<!-- 4. PTY Terminal -->
<button class="w-full h-11 border-l-2 border-transparent text-text-secondary hover:text-text-primary hover:bg-surface-raised flex flex-col items-center justify-center cursor-pointer transition-none" title="PTY Terminal">
<span class="material-symbols-outlined">terminal</span>
<span class="font-data text-[9px] tracking-tighter mt-0.5">PTY</span>
</button>
<!-- 5. System Logs -->
<button class="w-full h-11 border-l-2 border-transparent text-text-secondary hover:text-text-primary hover:bg-surface-raised flex flex-col items-center justify-center cursor-pointer transition-none" title="System Logs">
<span class="material-symbols-outlined">receipt_long</span>
<span class="font-data text-[9px] tracking-tighter mt-0.5">LOGS</span>
</button>
</div>
<!-- Footer Action & System Diagnostics -->
<div class="flex flex-col items-center gap-2 pt-2 border-t border-border-subtle w-full">
<button class="w-10 h-10 text-text-secondary hover:text-text-primary hover:bg-surface-raised flex items-center justify-center rounded-sm" title="Diagnostics">
<span class="material-symbols-outlined">stethoscope</span>
</button>
<button class="w-10 h-10 text-text-secondary hover:text-text-primary hover:bg-surface-raised flex items-center justify-center rounded-sm" title="Settings">
<span class="material-symbols-outlined">settings</span>
</button>
<div class="w-3 h-3 rounded-full bg-status-healthy mt-1" title="Core Switchboard Online"></div>
</div>
</nav>
<!-- 2. CENTRAL REMOTE FRAMEBUFFER VIEWPORT (CANVAS-VIEWPORT) -->
<main class="flex-1 flex flex-col relative bg-canvas-void overflow-hidden">
<!-- Top Auto-Hide Overlay Header (CANVAS-OVERLAY-HEAD, height: 28px) -->
<div class="h-7 w-full bg-surface-raised border-b border-border-subtle px-3 flex items-center justify-between text-data text-micro-data z-10 shrink-0 select-none">
<div class="flex items-center gap-3">
<div class="flex items-center gap-1.5">
<span class="text-status-healthy font-data">●</span>
<span class="font-data font-semibold text-text-primary">CAPSULE-02 // DISPLAY :102.0</span>
<span class="text-accent-cyan">[RUNNING]</span>
</div>
<span class="text-border-strong font-data">|</span>
<div class="text-text-secondary font-data">
            RES: <span class="text-text-primary font-medium">1264 x 1024 @ 119.88Hz</span> · <span class="text-accent-amber">Xpra VP9 (Zero-Copy memfd)</span>
</div>
</div>
<div class="flex items-center gap-2">
<button class="px-2 py-0.5 bg-surface-base border border-border-subtle text-text-secondary hover:text-text-primary hover:border-border-strong font-data text-micro-data">DETACH</button>
<button class="px-2 py-0.5 bg-surface-base border border-border-subtle text-text-secondary hover:text-text-primary hover:border-border-strong font-data text-micro-data">SNAPSHOT</button>
<button class="px-2 py-0.5 bg-surface-base border border-border-subtle text-text-secondary hover:text-text-primary hover:border-border-strong font-data text-micro-data">RELOAD (k&lt;3)</button>
<button class="p-0.5 text-text-secondary hover:text-text-primary" title="Toggle Fullscreen">
<span class="material-symbols-outlined text-xs">fullscreen</span>
</button>
</div>
</div>
<!-- Active Remote Linux Desktop Framebuffer Canvas (1264px x 1024px coordinate envelope) -->
<div class="flex-1 relative bg-grid-hardware overflow-hidden p-3 flex flex-col justify-between">
<!-- Electric Cyan Custody Halo signifying operator lease on slot -->
<div class="absolute inset-1.5 border-2 border-accent-cyan pointer-events-none z-10 opacity-75"></div>
<div class="absolute top-3 right-3 bg-surface-base border border-accent-cyan px-2 py-0.5 font-data text-micro-data text-accent-cyan font-bold z-20 pointer-events-none">
          OPERATOR CUSTODY ACTIVE
        </div>
<!-- Simulated Linux Remote Desktop Surface Panels (Bento Architecture) -->
<div class="grid grid-cols-12 grid-rows-6 gap-2 w-full h-full relative z-0">
<!-- Node Visualizer Pipeline & WebKitGTK 4.1 Process Surface (Span 8 cols, 4 rows) -->
<div class="col-span-8 row-span-4 bg-surface-base border border-border-subtle flex flex-col overflow-hidden">
<!-- Window Bar -->
<div class="h-6 bg-surface-raised border-b border-border-subtle px-2 flex items-center justify-between text-micro-data font-data text-text-secondary">
<div class="flex items-center gap-2">
<span class="text-accent-cyan">■</span>
<span class="text-text-primary font-medium">proc/webkit-dom-host [pid: 84912] - WebKitGTK 4.1 Accelerated Viewport</span>
</div>
<div class="flex items-center gap-2 text-micro-data">
<span class="text-accent-emerald">VBO: 24.8MB</span>
<span>DRAW_CALLS: 142</span>
</div>
</div>
<!-- Pipeline Visual Canvas Surface -->
<div class="flex-1 p-3 flex flex-col justify-between relative bg-canvas-void">
<!-- Visual Coordinate Crosshairs & Set-of-Mark Agent Focus Target -->
<div class="absolute top-12 left-28 border border-accent-cyan bg-accent-cyan/10 p-2 w-48 text-micro-data font-data z-10">
<div class="flex justify-between text-accent-cyan font-bold">
<span>MARK [0x4A]</span>
<span>(124, 88)</span>
</div>
<div class="text-text-secondary mt-1">Target: Claude Code Action Loop</div>
<div class="text-status-healthy text-[9px] mt-0.5">● DISPATCHED OK</div>
</div>
<!-- Secondary Agent Pointer Indicator -->
<div class="absolute bottom-16 right-32 border border-accent-amber bg-accent-amber/10 p-2 w-44 text-micro-data font-data z-10">
<div class="flex justify-between text-accent-amber font-bold">
<span>MARK [0x4B]</span>
<span>(892, 610)</span>
</div>
<div class="text-text-secondary mt-1">Target: Kernel Ring Buffer probe</div>
<div class="text-status-warning text-[9px] mt-0.5">▲ PENDING SYSCALL</div>
</div>
<!-- High-Density Telemetry Topology Matrix -->
<div class="grid grid-cols-3 gap-2">
<div class="p-2 bg-surface-base border border-border-subtle">
<div class="text-text-secondary font-control-label text-micro-data">FRAME LATENCY JITTER</div>
<div class="text-heading font-data text-accent-cyan font-bold mt-1">0.14 ms</div>
<div class="font-data text-[9px] text-accent-emerald mt-1">99.9th percentile &lt; 0.40ms</div>
</div>
<div class="p-2 bg-surface-base border border-border-subtle">
<div class="text-text-secondary font-control-label text-micro-data">MEMFD RING CAPACITY</div>
<div class="text-heading font-data text-text-primary font-bold mt-1">2,048 MiB</div>
<div class="font-data text-[9px] text-accent-cyan mt-1">Zero-copy shared DMA active</div>
</div>
<div class="p-2 bg-surface-base border border-border-subtle">
<div class="text-text-secondary font-control-label text-micro-data">GPU BACKEND PIPELINE</div>
<div class="text-heading font-data text-status-healthy font-bold mt-1">VULKAN-ACCEL</div>
<div class="font-data text-[9px] text-text-secondary mt-1">NVIDIA Grace-Hopper L2</div>
</div>
</div>
<!-- Mid Area: Node Visual State Flow Diagram -->
<div class="my-auto py-2 border-y border-border-subtle flex items-center justify-around font-data text-micro-data">
<div class="flex flex-col items-center">
<div class="p-2 bg-surface-raised border border-accent-cyan text-text-primary font-bold">
                    HOST_SOCKET (Wails v2)
                  </div>
<span class="text-accent-cyan text-[10px] mt-1">IPC: 1.4 GB/s</span>
</div>
<span class="text-text-disabled">━━━━▶</span>
<div class="flex flex-col items-center">
<div class="p-2 bg-surface-raised border border-border-strong text-text-primary">
                    SHM MEMFD TUNNEL
                  </div>
<span class="text-status-healthy text-[10px] mt-1">ZERO-COPY</span>
</div>
<span class="text-text-disabled">━━━━▶</span>
<div class="flex flex-col items-center">
<div class="p-2 bg-surface-raised border border-status-healthy text-text-primary font-bold">
                    XPRA ENCODER (VP9)
                  </div>
<span class="text-accent-emerald text-[10px] mt-1">119.88 FPS</span>
</div>
</div>
<!-- Bottom Status Trace in Remote Surface -->
<div class="flex justify-between items-center text-micro-data font-data text-text-secondary pt-1">
<span>EPOCH: 1741512800</span>
<span>PAGE_FAULTS: 0</span>
<span>SCHED_DEADLINE: ENFORCED</span>
</div>
</div>
</div>
<!-- Right Telemetry Strip & Trunk Switchboard Unit (Span 4 cols, 4 rows) -->
<div class="col-span-4 row-span-4 bg-surface-base border border-border-subtle flex flex-col justify-between overflow-hidden">
<!-- Header -->
<div class="h-6 bg-surface-raised border-b border-border-subtle px-2 flex items-center justify-between text-micro-data font-data">
<span class="text-text-primary font-semibold">TRUNK SWITCHBOARD // L2</span>
<span class="text-status-healthy font-data">● DOCKER ISOLATION</span>
</div>
<!-- Switchboard Unit Modules (trunk-room height 72px each) -->
<div class="p-2 flex-1 flex flex-col gap-2 overflow-y-auto">
<!-- Trunk 01: Claude Code Subprocess -->
<div class="h-[72px] bg-surface-raised border border-border-subtle p-2 flex flex-col justify-between rounded-sm">
<div class="flex items-center justify-between">
<div class="flex items-center gap-1.5 font-data text-micro-data">
<span class="text-accent-cyan font-bold">TRUNK-01</span>
<span class="text-text-primary font-semibold">Claude Code 3.7</span>
</div>
<span class="font-data text-[10px] text-accent-emerald bg-canvas-void px-1 border border-border-subtle">LINK: UP</span>
</div>
<div class="w-full bg-canvas-void h-1.5 border border-border-subtle">
<div class="bg-accent-cyan h-full w-[68%]"></div>
</div>
<div class="flex items-center justify-between font-data text-[10px] text-text-secondary">
<span>THROUGHPUT: 48.2 tok/s</span>
<span>BURST: NOMINAL</span>
</div>
</div>
<!-- Trunk 02: Gemini Agent Sub-Process -->
<div class="h-[72px] bg-surface-raised border border-border-subtle p-2 flex flex-col justify-between rounded-sm">
<div class="flex items-center justify-between">
<div class="flex items-center gap-1.5 font-data text-micro-data">
<span class="text-accent-amber font-bold">TRUNK-02</span>
<span class="text-text-primary font-semibold">Gemini Flash Fast</span>
</div>
<span class="font-data text-[10px] text-accent-amber bg-canvas-void px-1 border border-border-subtle">STANDBY</span>
</div>
<div class="w-full bg-canvas-void h-1.5 border border-border-subtle">
<div class="bg-accent-amber h-full w-[24%]"></div>
</div>
<div class="flex items-center justify-between font-data text-[10px] text-text-secondary">
<span>THROUGHPUT: 12.0 tok/s</span>
<span>WAIT: 0.2ms</span>
</div>
</div>
<!-- Trunk 03: Linux Kernel KVM Sandbox -->
<div class="h-[72px] bg-surface-raised border border-border-subtle p-2 flex flex-col justify-between rounded-sm">
<div class="flex items-center justify-between">
<div class="flex items-center gap-1.5 font-data text-micro-data">
<span class="text-status-healthy font-bold">TRUNK-03</span>
<span class="text-text-primary font-semibold">KVM Kernel Hypervisor</span>
</div>
<span class="font-data text-[10px] text-status-healthy bg-canvas-void px-1 border border-border-subtle">SYNCHRONIZED</span>
</div>
<div class="w-full bg-canvas-void h-1.5 border border-border-subtle">
<div class="bg-status-healthy h-full w-[91%]"></div>
</div>
<div class="flex items-center justify-between font-data text-[10px] text-text-secondary">
<span>RING USAGE: 91% (182KB)</span>
<span>0 FAULTS</span>
</div>
</div>
</div>
<!-- Trunk Control Footer -->
<div class="h-8 bg-surface-raised border-t border-border-subtle px-2 flex items-center justify-between font-data text-micro-data">
<span class="text-text-secondary">BUS: POSIX memfd</span>
<button class="px-2 py-1 bg-surface-base border border-border-subtle text-accent-cyan hover:border-accent-cyan">RE-SYNC BUS</button>
</div>
</div>
<!-- Bottom Telemetry Metric Slots (Span 12 cols, 2 rows) -->
<div class="col-span-12 row-span-2 grid grid-cols-6 gap-2">
<!-- Slot 1: CPU Grace Hopper -->
<div class="bg-surface-base border border-border-subtle p-2 flex flex-col justify-between">
<div class="flex justify-between items-center">
<span class="font-control-label text-micro-data text-text-secondary">HOST CPU</span>
<span class="font-data text-micro-data text-accent-emerald">● 18.4%</span>
</div>
<div class="font-data text-heading text-text-primary font-bold">20 Cores</div>
<div class="font-data text-[10px] text-text-disabled">Grace-Arm64 @ 3.4GHz</div>
</div>
<!-- Slot 2: RAM Real Estate -->
<div class="bg-surface-base border border-border-subtle p-2 flex flex-col justify-between">
<div class="flex justify-between items-center">
<span class="font-control-label text-micro-data text-text-secondary">SYSTEM RAM</span>
<span class="font-data text-micro-data text-accent-cyan">3.47%</span>
</div>
<div class="font-data text-heading text-text-primary font-bold">4.2 / 121 GiB</div>
<div class="font-data text-[10px] text-text-disabled">ECC LPDDR5X Tier-0</div>
</div>
<!-- Slot 3: IPC Socket Rate -->
<div class="bg-surface-base border border-border-subtle p-2 flex flex-col justify-between">
<div class="flex justify-between items-center">
<span class="font-control-label text-micro-data text-text-secondary">SOCKET TUNNEL</span>
<span class="font-data text-micro-data text-accent-emerald">srfd.sock</span>
</div>
<div class="font-data text-heading text-text-primary font-bold">0-COPY</div>
<div class="font-data text-[10px] text-text-disabled">memfd_create pinned</div>
</div>
<!-- Slot 4: Gate Verification -->
<div class="bg-surface-base border border-border-subtle p-2 flex flex-col justify-between">
<div class="flex justify-between items-center">
<span class="font-control-label text-micro-data text-text-secondary">SECURITY GATE</span>
<span class="font-data text-micro-data text-status-healthy">PASS</span>
</div>
<div class="font-data text-heading text-status-healthy font-bold">VERIFIED</div>
<div class="font-data text-[10px] text-text-disabled">V-A Model Policy #9</div>
</div>
<!-- Slot 5: Little's Law CONWIP -->
<div class="bg-surface-base border border-border-subtle p-2 flex flex-col justify-between">
<div class="flex justify-between items-center">
<span class="font-control-label text-micro-data text-text-secondary">CONWIP LEASE</span>
<span class="font-data text-micro-data text-accent-cyan">m = 1</span>
</div>
<div class="font-data text-heading text-text-primary font-bold">LOCKED</div>
<div class="font-data text-[10px] text-text-disabled">Single-agent custody</div>
</div>
<!-- Slot 6: Frame Pipeline Delay -->
<div class="bg-surface-base border border-border-subtle p-2 flex flex-col justify-between">
<div class="flex justify-between items-center">
<span class="font-control-label text-micro-data text-text-secondary">RENDER DELAY</span>
<span class="font-data text-micro-data text-accent-emerald">&lt;1.0ms</span>
</div>
<div class="font-data text-heading text-accent-emerald font-bold">0.9 ms</div>
<div class="font-data text-[10px] text-text-disabled">VSync: 119.88 Hz sync</div>
</div>
</div>
</div>
<!-- Floating Auto-Hide Telemetry Strip (CANVAS-OVERLAY-TELEM, height: 28px) -->
<div class="h-7 w-full bg-surface-raised border border-border-subtle px-3 flex items-center justify-between text-micro-data font-data z-10 shrink-0 mt-2 select-none">
<div class="flex items-center gap-3">
<span class="text-text-secondary">TELEMETRY HARNESS:</span>
<span class="text-text-primary font-semibold">CPU: 18.4% (20c Grace)</span>
<span class="text-border-strong">|</span>
<span class="text-text-primary">RAM: 4.2 / 121 GiB</span>
<span class="text-border-strong">|</span>
<span class="text-accent-cyan">IPC: srfd.sock [0-COPY]</span>
<span class="text-border-strong">|</span>
<span class="text-status-healthy font-semibold">GATE: V-A (VERIFIED)</span>
</div>
<div class="flex items-center gap-3">
<span class="text-text-secondary">CONWIP: <strong class="text-accent-cyan">m=1</strong></span>
<span class="text-border-strong">|</span>
<span class="text-accent-emerald font-bold">FRAME DELAY: 0.9ms</span>
</div>
</div>
</div>
</main>
</div>
<!-- ========================================================================= -->
<!-- 3. COLLAPSIBLE BOTTOM TERMINAL DRAWER (DRAWER-TERMINAL, height: 240px)    -->
<!-- ========================================================================= -->
<section class="h-[240px] w-full bg-surface-base border-t border-border-strong flex flex-col z-30 shrink-0 transition-none" id="terminalDrawer">
<!-- Terminal Tab Bar (height 32px) -->
<div class="h-8 bg-surface-raised border-b border-border-subtle px-2 flex items-center justify-between select-none shrink-0">
<!-- Left Tabs -->
<div class="flex items-center h-full gap-1">
<!-- Active Tab: Claude Code -->
<div class="h-full px-3 bg-surface-base border-t-2 border-accent-cyan flex items-center gap-2 cursor-pointer font-data text-data text-text-primary">
<span class="text-status-healthy text-micro-data">●</span>
<span class="font-medium">Claude Code ▸ srf-ng-0</span>
<span class="text-text-disabled text-[10px] ml-1">#ptmx/4</span>
</div>
<!-- Inactive Tab: Gemini Agent -->
<div class="h-full px-3 hover:bg-surface-base/50 flex items-center gap-2 cursor-pointer font-data text-data text-text-secondary">
<span class="text-status-offline text-micro-data">○</span>
<span>Gemini Agent Sub-Process</span>
</div>
<!-- Inactive Tab: Kernel dmesg -->
<div class="h-full px-3 hover:bg-surface-base/50 flex items-center gap-2 cursor-pointer font-data text-data text-text-secondary">
<span class="text-status-offline text-micro-data">○</span>
<span>Kernel Ring Buffer dmesg</span>
</div>
<!-- New PTY Action -->
<button class="h-6 px-2 ml-1 bg-surface-base border border-border-subtle text-text-secondary hover:text-text-primary font-data text-micro-data flex items-center gap-1 rounded-sm" title="Spawn New PTY Session">
<span>+ NEW PTY</span>
</button>
</div>
<!-- Right Actions -->
<div class="flex items-center gap-2 font-data text-micro-data">
<button class="px-2 py-1 text-text-secondary hover:text-text-primary">CLEAR BUFFER</button>
<button class="px-2 py-1 text-text-secondary hover:text-text-primary">FILTER (0)</button>
<button class="px-2 py-1 text-text-secondary hover:text-text-primary flex items-center gap-1" id="minimizeDrawerBtn">
<span class="material-symbols-outlined text-xs">south</span>
<span>DOCK BOTTOM</span>
</button>
</div>
</div>
<!-- Terminal Shell Frame (xterm.js Monospace Viewport) -->
<div class="flex-1 bg-canvas-void p-3 font-data text-data overflow-y-auto leading-relaxed text-text-primary select-text space-y-1">
<div class="text-text-disabled">[srfd-core] System initialization: Linux 6.8.0-45-generic #45-Ubuntu SMP PREEMPT_DYNAMIC x86_64</div>
<div class="text-text-disabled">[srfd-core] Connected to Wails v2 bridge via Unix domain transport /run/user/1000/opensuperficies.sock</div>
<div class="text-status-healthy font-semibold">[srfd-memfd] Zero-copy 2048MB backing store created: /dev/shm/srfd-fb-k6.dma (O_RDWR|O_CLOEXEC)</div>
<div class="text-text-secondary">[srfd-agent] Session verified: Agent lease acquired by Operator &lt;operator@srf-ng-0&gt; under CONWIP lease [m=1]</div>
<div class="text-accent-cyan">[webkitgtk-4.1] Compositor initialized with hardware acceleration: EGL_MESA_platform_surfaceless</div>
<!-- Interactive Terminal Prompt and Input Trace -->
<div class="pt-1 flex items-center gap-2">
<span class="text-accent-cyan font-bold">operator@srf-ng-0:~$</span>
<span class="text-text-primary">srfdctl --status --session=k6 --stream-rate=119.88Hz</span>
</div>
<div class="text-text-secondary pl-4">
        NODE: srf-ng-0 | STATE: RUNNING | LEASE: OPERATOR-CONTROL | LATENCY: 0.8ms | MEM_PRESSURE: 0.00%
      </div>
<!-- Live Input Line with Blinking Cursor -->
<div class="pt-1 flex items-center gap-2">
<span class="text-accent-cyan font-bold">operator@srf-ng-0:~$</span>
<span class="text-text-primary">claude-code run --target=mark:0x4A --assert-isolation=L2</span>
<span class="w-2 h-4 bg-accent-cyan inline-block term-cursor"></span>
</div>
</div>
</section>
<!-- ========================================================================= -->
<!-- LIGHTWEIGHT INTERACTION LOGIC (PTY Drawer Toggle & Abort Hold)            -->
<!-- ========================================================================= -->
<script>
    // PTY Drawer Toggle Logic
    const drawer = document.getElementById('terminalDrawer');
    const toggleBtn = document.getElementById('toggleDrawerBtn');
    const dockBottomBtn = document.getElementById('minimizeDrawerBtn');
    let drawerOpen = true;

    function toggleDrawer() {
      drawerOpen = !drawerOpen;
      if (drawerOpen) {
        drawer.style.height = '240px';
        drawer.style.display = 'flex';
      } else {
        drawer.style.height = '0px';
        drawer.style.display = 'none';
      }
    }

    toggleBtn.addEventListener('click', toggleDrawer);
    dockBottomBtn.addEventListener('click', toggleDrawer);

    // Keyboard Shortcut Ctrl+` for terminal drawer
    window.addEventListener('keydown', (e) => {
      if (e.ctrlKey && e.key === '`') {
        e.preventDefault();
        toggleDrawer();
      }
    });

    // Hold-to-Confirm Emergency Abort (1.5s hold requirement)
    const abortBtn = document.getElementById('abortBtn');
    const abortProgress = document.getElementById('abortProgress');
    let abortTimer = null;
    let progressInterval = null;
    let holdStart = 0;

    abortBtn.addEventListener('mousedown', () => {
      holdStart = Date.now();
      abortProgress.style.width = '0%';
      progressInterval = setInterval(() => {
        const elapsed = Date.now() - holdStart;
        const pct = Math.min((elapsed / 1500) * 100, 100);
        abortProgress.style.width = pct + '%';
      }, 30);

      abortTimer = setTimeout(() => {
        clearInterval(progressInterval);
        abortProgress.style.width = '100%';
        alert('EMERGENCY SAFETY ABORT TRIGGERED: All subprocess leases terminated. Pipeline halted.');
      }, 1500);
    });

    const cancelAbort = () => {
      clearTimeout(abortTimer);
      clearInterval(progressInterval);
      abortProgress.style.width = '0%';
    };

    abortBtn.addEventListener('mouseup', cancelAbort);
    abortBtn.addEventListener('mouseleave', cancelAbort);
  </script>
</body></html>
