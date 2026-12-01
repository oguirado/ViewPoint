# Dossier de cierre · campaña `opensuperficies-v1`

**Fecha**: 2026-09-13 · **Diario**: `LOG-CAMPANA.md`, turnos 1..60, más la línea 61 de cierre que cita este dossier ·
**Plan**: `OpenNewton/docs/PLAN-CAMPANA-DOCKER-XPRA-PERPLEXITY.md` · **Plaza**: `~/.openfresnel/plaza/sala-docker-xpra/` ·
**Constructor**: Antigravity 2 · **Metaorquestador y verificador**: Claude Opus 5 (fable51-auditor) · **Director soberano**: operador humano

## 1 · Veredicto

**14 de 14 unidades cerradas, más la cirugía del turno 20. Campaña CERRADA CON RESERVAS.**

La tesis está demostrada con medida:
- **La web es dato**: se dio de alta Wikipedia sin tocar el motor (B-21 VERDE).
- **Una consulta de pago real atraviesa la cadena completa**: cápsula blindada, adaptador, motor CDP y envoltorio de
  Newton-Shell, hasta devolver una cosecha sellada. Se gastó **una sola consulta** en toda la campaña.

La reserva: en `bloqueos.jsonl` quedan **10 bloqueos abiertos y 2 parciales** (§7). Son discrepancias entre el PLAN y lo
construido que ninguna unidad resolvió por escrito. Resolverlos corresponde al operador o al estratega, no al verificador.

## 2 · Unidades

| unidad | ola | gate | turnos | cierre |
|---|---|---|---|---|
| U-00 imagen | 0 | B-01, B-02 | 1 | CERRADA |
| U-01 perfil y flock | 1 | B-09..B-11 | 2 | CERRADA |
| U-02 capas y reciclado | 2 | B-03..B-06, B-12 | 3, 4 | CERRADA |
| U-03 auditor de cuarentena | 2 | B-07, B-08 | 5, 6 | CERRADA |
| U-04 CLI `srf` | 3 | B-13, B-14 | 7..9 | CERRADA |
| U-05 adaptador y selectores | 4 | B-15 | 21..24 | CERRADA |
| U-06 motor CDP | 4 | B-16..B-19 | 10, 11 | CERRADA |
| U-07 guía de alta | 5 | L3 · C-U07 | 25..28 | CERRADA |
| U-08 guía de operación | 5 | B-23 | 12 (+59: §6 HAL-U13-37) | CERRADA |
| U-09 guía de capacidad | 5 | INV-6 | 13, 15, 16 | CERRADA |
| U-10 runbook e inventario | 5 | B-24 | 14 | CERRADA |
| U-11 alta a ciegas (Wikipedia) | 6 | B-21 G-ONBOARD-DIFF-0 | 31..39, 41, 54 | CERRADA · firma del operador en la línea 54 |
| U-12 concurrencia | 6 | B-22 | 17..19 | CERRADA |
| U-13 integración con Newton-Shell y consulta sellada | 6 | aceptación de Q7 + INV-5, INV-8 | 40..60 | CERRADA · firma de la cosecha en la línea 60 |
| Cirugía R-23/R-24 | 6 | CIR-1, CIR-2 | 20 | CERRADA |

## 3 · U-13 contra su aceptación en el PLAN

| exigencia del PLAN (Q7 U-13) | medida | evidencia |
|---|---|---|
| consulta real con adjunto, rc 0 | rc=0, G-ATTACH verde, turno 58 | `evidencia/u13/consulta.json`, `motor-vivo-t58.log` |
| cosecha > 800 caracteres con sha256 verificable | 17 104 caracteres (`wc -m` = `chars` del motor), sha `5a31d7d2…` recomputado | `cosecha-vivo-t58.md`, `cosecha-medidas-t58.txt` |
| salida al agente ≤ 120 tokens | 73 con tiktoken o200k = 73 con `newton-verbo tok` | `tokens-vivo-t58.txt` |
| rama sin sesión con rc 7 | `sin_sesion` rc=7 y `desafio` rc=7 (fase 1) | `needs-human.txt` |
| contraste negativo: adjunto degradado, rc 1 sin enviar | rc=1, enviados=0 (fase 1, fixture) | `contraste-adjunto.txt` |
| sin registro en catálogo sin sha256 ni calibración | fila 24, `clase efecto`, sha `b4402409…`, CALIBRATED tok=71 flakes=0/300 (turno 59) | rama NS `os-u13-scr-perplexity-query` `d5bbef5`, `calibracion-t59.json` |
| INV-5, cuarentena | `verificar srf-u13`: todas las puertas OK, rc=0 | `inv5-sonda-t59.txt` |
| INV-8, umbral de cosecha | gate verde con 800 | informe del motor |
| autorización ANTES | línea 55 (formato R17) | `LOG-CAMPANA.md` |
| firma de la cosecha DESPUÉS | línea 60 | `LOG-CAMPANA.md` |
| verificación independiente | `VERIFICACION_INDEPENDIENTE_T58`, antigravity2-orquestador, 12:34:47 | `antigravity.jsonl` |

**La consulta de pago, intento a intento** (`evidencia/u13/libro-lote.jsonl`):

| turno | adjunto | rc | consumida | por qué |
|---|---|---|---|---|
| 57 | `especificacion_aislamiento_sustrato.txt` | 1 | false | Perplexity recorta el nombre del chip en el texto visible y G-ATTACH lo busca completo (HAL-U13-37) |
| 58 | `aislamiento.txt` (mismo sha `05b436b7…`) | 0 | **true** | cosecha completa: cuerpo de 16 391 caracteres frente a 16 390 del `.prose` de la página; 10 citas, las 10 externas (kernel.org, pubs.opengroup.org) |

## 4 · Integridad al cierre (medido el 2026-09-13 a las 12:47)

| objeto | valor |
|---|---|
| `motor/` · `scripts/` · `contrato/` (instrumento `(cd DIR && find . -type f -print0 \| sort -z \| xargs -0 sha256sum \| sha256sum)`) | `6130e453…` · `f2a887da…` · `a82c0c8a…` |
| `__pycache__` bajo motor y scripts | 0 |
| checkpoint de `evidencia/u13` | `d33f69d05ecb7e11c3292f1c26b86aa0b6654b469800308445462c07e261378a` (`checkpoint-t59.sha256`) |
| sidecars `.sha256` | 356 OK, 0 fallos |
| `INVENTARIO-ARTEFACTOS.json` | `34febb47…`, 26 artefactos, con reverso ejecutable |
| `guias/GUIA-OPERACION-SUPERFICIES.md` | `ae4983f0…`; reverso en `evidencia/u07/copia_guias/`; versión anterior en `evidencia/u13/guia-operacion-antes-t59.md` |
| residuos en el host | 0 contenedores, 0 redes, 0 puertos, 0 `surface.env`, 0 procesos |
| Newton-Shell | rama `os-u13-scr-perplexity-query` en `d5bbef5`, **sin fusionar** por decisión del operador; `main` en `4eff672`, que pertenece a otra campaña |
| consultas de pago gastadas | **1** |

## 5 · Hallazgos de la fase 2 de U-13

| id | grav. | estado | qué |
|---|---|---|---|
| HAL-U13-31 | ALTA | cerrado (línea 55 en formato R17) | la línea de autorización propuesta no traía `id`/`autoriza`/`cantidad`/`ligadura_modelo`: rc=9 |
| HAL-U13-32 | ALTA | cerrado (turno 59) | la sonda de prevuelo hacía clic en «Collapse sidebar»; devuelta a `2951a2f5`, de solo lectura |
| HAL-U13-33 | ALTA | cerrado (línea 55: ancho 1271) | `ancho` es `innerWidth` (1271), no la geometría de la cápsula (1280) |
| HAL-U13-34 | MEDIA | cerrado (turno 59) | sonda fuera del pin del MUTANT_PROOF |
| HAL-U13-35 | BAJA | declarado | ts tecleado en el turno 52 |
| HAL-U13-36 | BAJA | cerrado | directorio vacío en `/tmp/xpra-surface-srf-u13` |
| HAL-U13-37 | ALTA | **mitigado en la guía §6; el motor sigue expuesto** | G-ATTACH busca el nombre completo en `innerText` y Perplexity lo recorta |
| HAL-U13-38 | BAJA | abierto | FUENTES trae 10 entradas pero solo 5 URL únicas |
| HAL-U13-39 | BAJA | abierto | el cuerpo arrastra las marcas «cite» y el dominio de los chips de cita |
| GOB-03 | MEDIA | abierto | `antigravity2-orquestador` no figura entre los roles del PLAN; hizo de verificador de oráculo en el T58 |
| D-AUD-12 | propio | declarado | el sobre del T52 salió con el rol del auditor y sin ORDEN_DE_TRABAJO en la plaza |

## 6 · Gobierno

- **DEC-U13-05** (operador, 2026-09-13): cuota de Perplexity sin veto. En los turnos 57-59 ejecutó Opus con firma honesta
  (autor = verificador), y la verificación independiente del T58 la hizo Antigravity 2.
- **Líneas del operador escritas por Opus por orden expresa**: 54, 55 y 60. Cada una lleva `anexado_por`.
- **Fusión de la rama en Newton-Shell**: no se fusiona; se decide en la fase OpenNewton.

## 7 · Bloqueos al cierre (`bloqueos.jsonl`, último estado por id)

| id | estado | asunto |
|---|---|---|
| BLQ-U00-01 | PARCIAL | FASE 0 y señal de parada |
| BLQ-U00-02 | ABIERTO | trece frente a catorce variables de cuarentena |
| BLQ-U00-03 | ABIERTO | censo INV-7/B-20 frente a las guías que documentan la prohibición |
| BLQ-U00-04 | ABIERTO | el censo INV-7/B-20 da 1 antes de construir (el fichero es el adaptador sellado) |
| BLQ-U00-05 | ABIERTO | la BARRERA 0 pide «arranque blindado», que no existe en la ola 0 |
| BLQ-U02-02 | ABIERTO | la regla de veredicto de Q8 supone que el contraste siempre falla con rc ≠ 0 |
| BLQ-INV-01 | ABIERTO | INV-1/INV-2 exigen diff cero del árbol de ventanas de `:1` al terminar |
| BLQ-U03-03 | ABIERTO | la rama de contención R-19 de la puerta A imprime «idéntico» cuando `:1` cambió |
| BLQ-U04-01 | PARCIAL | relay TCP de CDP necesario y declarado (D-U04-04) |
| BLQ-U04-02 | ABIERTO | `--remote-debugging-address=0.0.0.0` sin efecto y registro falso en `entrypoint.sh:48` |
| BLQ-U05-01 | ABIERTO | Q7 pide diez familias en vivo; a cuota cero solo se miden seis |
| BLQ-U05-02 | ABIERTO | el censo B-20/INV-7 sobre todo el árbol vale 7 y el PLAN exige 0 |
| BLQ-U02-01, BLQ-U03-01, BLQ-U03-02, BLQ-U13-01, BLQ-U13-02 | RESUELTO | — |

## 8 · Lo que se aprendió midiendo (vale para la campaña siguiente)

1. **El instrumento entra en su propia medida**: `ps` que se encuentra a sí mismo, `lsof` que cuenta al propio `bash`, un
   censo que se cuenta y un grep que encuentra el texto que acaba de escribir. Antes de publicar una cifra, comprobar si el
   contador se cuenta a sí mismo.
2. **Todo verde se recomputa**: hubo cuatro cifras tecleadas del constructor (MATCH, sha de sonda, árboles, ts) y dos del
   auditor. Toda cifra va por `tee` y sale del instrumento publicado.
3. **La forma de la ruta cambia el checkpoint**: `(cd DIR && find .)` no da lo mismo que `find DIR`. Se publica la orden
   exacta junto al valor.
4. **`python3 -B` al importar el motor**: un `.pyc` basta para cambiar el árbol de B-21.
5. **En `citas` se exigen tres medidas**: `n > 0`, `con_href = n` y externos **por dominio**. «Resuelve pero apunta al
   sitio equivocado» apareció cuatro veces.
6. **Una línea para firmar se pasa por el script, en copia, antes de dársela al operador** (HAL-U13-31/33).
7. **Al cambiar el entorno (ancho) se vuelven a medir todos los invariantes** con los candidatos de la propuesta, no con
   los del contrato viejo.
8. **Lo que el proveedor muestra no es lo que el DOM guarda**: nombre recortado en `innerText`, completo en
   `aria-label` (HAL-U13-37).
9. **`git status --short -uno` no ve ficheros sin seguimiento**: para comprobar un repositorio compartido, `git status
   --short` completo.
10. **Antes de declarar que algo exige tocar un artefacto sellado, hay que intentarlo sin tocarlo** (el enganche con
    `NEWTON_SELECTORS`).

## 9 · Lo que pasa a la fase siguiente (OpenNewton, VMs, hiperlibros)

| pendiente | origen | nota |
|---|---|---|
| que G-ATTACH lea `title`/`aria-label` además de `innerText` | HAL-U13-37 | exige descongelar el motor; en Go, dentro del futuro SurfaceProtocolBook |
| deduplicar FUENTES y quitar las marcas «cite» de la cosecha | HAL-U13-38/39 | cosecha |
| fusionar la rama `os-u13-scr-perplexity-query` | decisión del operador | el `catalog-check` de `main` ya está rojo por omisión (1663 > 1573) |
| resolver o archivar los 12 bloqueos de §7 | PLAN | operador o estratega |
| inscribir el rol `antigravity2-orquestador` o retirarlo | GOB-03 | gobierno del taller |
| medir las cifras del documento de arquitectura (≈150 ms por subproceso, 74 ns/op, puerta de 14 en < 5 ms) | `AaArquitectura/ARQUITECTURA_OPENSUPERFICIES_…md` | hoy AUSENTES como medida |
