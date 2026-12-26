B=/home/OPERATOR/Documentos/construct-rescate/build/rp4; L=$B/out/RP4/lanes
until [ "$(date +%H%M)" -ge 0850 ] && [ "$(date +%H%M)" -lt 2300 ]; do sleep 120; done
until [ $(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo) -ge 30 ]; do sleep 120; done
cd $B; mv $L/REV-studio-next/view-u3 $L/REV-studio-next/view-u3.night 2>/dev/null
out=$(WALL=2400 RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/astra_review3.sh studio-next/view-u3 2>&1 | tail -1); echo "U3 morning review: $out" | tee -a $B/w_visible/view_u3.out
until [ $(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo) -ge 30 ]; do sleep 120; done
cd $L/studio-next/view-neg && python3 scope.py render ../view-u1b/take.blend --python render.py > $B/w_visible/view_neg_render.log 2>&1; echo "NEG render rc=$?" >> $B/w_visible/view_neg.out
cd $B; mv $L/REV-studio-next/view-neg $L/REV-studio-next/view-neg.night 2>/dev/null
out=$(WALL=2400 RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/astra_review3.sh studio-next/view-neg 2>&1 | tail -1); echo "NEG morning review: $out" | tee -a $B/w_visible/view_neg.out
