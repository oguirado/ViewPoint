# VIGÍA NOCTURNO · orquestadores OpenFresnel
<!-- destilado operativo de G-NUC-NOCTURNA-01 v6 §3.3 / §3.4 / §3.5 / §3.6 — para el Sonnet que
     lanza modelos y/o scripts de modelos (deepseek, gemini flash, u otro) por la TERMINAL de
     OpenFresnel y se queda con la ventana abierta esperando a que terminen. -->

## El fallo que esto corrige
Quedarte con la ventana abierta sondeando ("¿ya terminó?") gasta PRESUPUESTO B (tu propia
ventana de conversación) sin producir nada. No es tu trabajo esperar: es del vigía.

## Regla de oro
1. Emite el spawn como **one-shot**: un verbo, spawnea, sales. Nunca un bucle con gate propio
   en tu propia terminal.
2. Cede el turno / sal.
3. Un **VIGÍA DE DISCO** — observador PURO, lanzado como **tarea background del harness**
   (jamás `&` de shell, eso muere al terminar el comando) — hace la espera por ti: lee disco y
   censo de terminales, nunca decide ni produce.
4. Al ver la ola cerrada (todas las unidades en `done` / `failed` / `cancelled`), el vigía
   **sale con un exit-code-veredicto**. Esa salida te **REINVOCA**: un orquestador nuevo arranca
   contra el PLAN y el ESTADO en disco. Tú no vuelves a existir mientras se espera: naces de
   nuevo cuando hay algo que hacer.

## Qué NO hace nunca un vigía
- No spawnea, no mata, no cancela runs, no escribe a terminales ajenas.
- No decide ni produce — sólo lee y sale con veredicto.
- Única excepción: el **vigía de ventana** (abajo), que escribe exactamente DOS cosas.

## Primitivas del catálogo — úsalas en vez de un bucle a mano

| primitiva | reemplaza | qué hace |
|---|---|---|
| `CADENCIA` | bucle de spawns espaciados a mano | ola escalonada entera —intervalo, rampa, jitter, concurrencia máxima— en un solo verbo. ⚠️ exige `source` NO VACÍO: es el campo que ningún carril del contrato documenta y sin el que la campaña muere al nacer |
| `MONITOR` | mirar cada terminal a mano | distingue `running` / `done` / `failed` / `cancelled` |
| `COLA CON CURSOR` | releer el log entero cada vez | lee sólo lo nuevo por cursor de bytes (con cursor a 0 sobre un fichero grande devuelve el FINAL, no el principio) |
| `CANCELAR RUN` | matar procesos a mano | cierra el árbol por el programa — L-2 prohíbe `sudo`/`systemctl`/`pkill`/`apt` |
| `CENSO` | preguntarle al SO | "ninguna terminal viva creada por mí"; sin filtro también trae las terminadas |

El literal exacto de cada verbo (nombre, JSON de invocación) vive en tu `CONTRATO=` (lane
`paths`) y en la guía de familia del modelo que lanzaste — `G-IA-CLAUDE-01` / `G-IA-GEMINI-01` /
`G-IA-GEMINIDATOS-01`, §3.6/§3.7 según caso. **AUSENTE aquí a propósito — no lo inventes**: un
literal copiado de memoria es la forma barata de meter un gate defectuoso.

Si el modelo es DeepSeek vía **Newton-shell** (obrero enjaulado, no OpenFresnel), el vigía
equivalente es `scr-obrero-gate --dir <ola> --n N` (rc 0 = verificado). Es una pieza de OTRO
catálogo — no la mezcles con los verbos de OpenFresnel de la tabla de arriba.

## Gatea por disco, nunca por telemetría
El TABLERO es telemetría con pérdidas. La verdad son los artefactos en disco. El **ESTADO DE
CAMPAÑA** lo escribes tú —y sólo tú— al **cerrar cada unidad**, no al relevarte: así una muerte
súbita cuesta un arranque, no la noche.

## Antes de lanzar la ola: la reserva
Tú y los obreros de tu MISMO ARNÉS comparten la misma bolsa de cuota corta. Si la ola la agota,
**mueres con ellos** — y contigo el relevo, el temporizador y el aviso. Descuenta la reserva
(cifra publicada en la cabecera del plan) ANTES de dimensionar la ola: lo que cuesta cerrar la
ola en vuelo, emitir el sellador, escribir el relevo, armar el temporizador. Dimensiona por
unidades que quepan ENTERAS — una unidad al 70 % vale CERO.

## El vigía de ventana — releva TU propia conversación, no las unidades lanzadas
- Umbral de relevo: **45 %** de ocupación [CITED — política del operador]. Al cruzarlo: es una
  **ORDEN** de cerrar, no un aviso de cuánto queda.
- Tope duro: **55 %** [CITED]. Cruzarlo es FALLO reportable, no una opción de juicio.
- El vigía pregunta la ocupación al HARNESS escribiéndote el comando de ocupación a tu propia
  terminal (receta literal en `G-IA-CLAUDE-01` §3.6), con un segundo envío para que se ejecute.
  Requiere que tu ventana tenga PTY registrada en el censo — compruébalo antes de montarlo.
- Al cruzar 45 %: deja de admitir trabajo nuevo → drena lo vivo → confirma el relevo (ya en
  disco por la escritura continua) → sale. El entrante arranca por el arranque completo de
  contrato + guías de familia + índice, no por el resumen de nadie.
- Si el drenaje se come la banda y llegas al 55 % sin haber salido: escribe el relevo YA,
  marcado **INCOMPLETO**, y sal. Mejor un relevo pobre a tiempo que uno bueno que la
  compactación se lleva por delante.

## Kill-switch
Un fichero, ruta absoluta declarada en la cabecera del plan, con UNA palabra: `PARADA` o
`LIBRE`, con sello y hora. Se **escribe**, nunca se borra (L-1 NO-DELETE). Si el fichero no
existe: se lee como `PARADA` — fail-closed. Todo vigía lo comprueba antes de emitir veredicto.

## Checklist antes de montar el vigía nocturno
- [ ] El spawn salió como one-shot vía `CADENCIA`, con `source` no vacío
- [ ] El vigía corre como tarea background del harness — nunca `&`
- [ ] El vigía sólo lee disco + censo; no decide, no produce, no escribe a terminales ajenas
- [ ] El ESTADO DE CAMPAÑA se escribe al cerrar cada unidad, no al relevarte
- [ ] La reserva de cuota del propio arnés está descontada antes de dimensionar la ola
- [ ] El kill-switch tiene ruta absoluta declarada y se comprueba antes de cada veredicto

---
Fuente: `G-NUC-NOCTURNA-01` v6, §3.3 / §3.4 / §3.5 / §3.6. `ultima_medida` 2026-08-09,
`vigencia_dias` 30 → **vencida desde 2026-09-08** [MEASURED]. Antes de operar con esta destilación,
re-verifica contra la fuente si algo no cuadra: esta copia no se re-midió hoy.
