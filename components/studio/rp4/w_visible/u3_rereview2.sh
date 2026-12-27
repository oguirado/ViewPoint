#!/bin/bash
B=/home/OPERATOR/Documentos/construct-rescate/build/rp4
until grep -q "NEG fix chain rc=" $B/w_visible/view_neg_fix.out 2>/dev/null; do sleep 120; done
until [ $(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo) -ge 30 ]; do sleep 120; done
L=$B/out/RP4/lanes/REV-studio-next; [ -d $L/view-u3 ] && mv $L/view-u3 $L/view-u3.$(date +%H%M)
$B/w_visible/u3_rereview.sh
