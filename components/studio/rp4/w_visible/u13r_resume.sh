#!/bin/bash
B=/home/OPERATOR/Documentos/construct-rescate/build/rp4; W=$B/out/RP4/lanes/studio-next/view-u13r; O=$B/w_visible/u13r_resume.out
for i in 1 2 3 4 5 6 7 8; do
  until [ $(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo) -ge 31 ] && [ "$(TZ=Europe/Madrid date +%H%M)" -ge 0845 ]; do sleep 120; done
  echo "$(date +%H:%M) run.sh attempt $i" >> $O
  (cd $W && ./run.sh >> $O 2>&1); rc=$?; echo "$(date +%H:%M) run.sh rc=$rc" >> $O
  [ $rc -eq 0 ] && break
  [ -s $W/take.mp4 ] && [ -s $W/RESULT.md ] && break
  sleep 300
done
L=$B/out/RP4/lanes/REV-studio-next; [ -d $L/view-u13r ] && mv $L/view-u13r $L/view-u13r.$(date +%H%M%S)
cd $B && RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/astra_review3.sh studio-next/view-u13r >> $O 2>&1
echo "U13R resume review: $(grep VERDICT $O | tail -1)" >> $O; tail -1 $O
