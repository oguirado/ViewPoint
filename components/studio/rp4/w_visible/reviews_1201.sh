#!/bin/bash
B=/home/OPERATOR/Documentos/construct-rescate/build/rp4; L=$B/out/RP4/lanes/REV-studio-next; cd $B
for lane in view-neg view-u3; do
  until [ $(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo) -ge 30 ]; do sleep 120; done
  [ -d $L/$lane ] && mv $L/$lane $L/$lane.$(date +%H%M%S)
  RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/astra_review3.sh studio-next/$lane > w_visible/rev_$lane.out 2>&1
  echo "$lane: $(tail -1 w_visible/rev_$lane.out)"
done
