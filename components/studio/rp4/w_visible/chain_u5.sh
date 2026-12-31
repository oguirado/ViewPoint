#!/bin/bash
B=/home/OPERATOR/Documentos/construct-rescate/build/rp4
cd $B && SEAT=sol-read EFFORT=xhigh RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/unit_chain2.sh SN-VIEW-U5 $B/out/RP4/lanes/studio-next/view-u5 "" $B/w_visible/goal_view_u5.md "" > $B/w_visible/view_u5.out 2>&1
R=$(grep VERDICT $B/w_visible/view_u5.out | tail -1); echo "U5 review: $R" >> $B/w_visible/view_u5.out
if ! echo "$R" | grep -q ACCEPT && [ ! -s $B/out/RP4/lanes/studio-next/view-u5/take.mp4 ]; then : > $B/w_visible/u5_resume.out; $B/w_visible/u5_resume.sh; fi
tail -1 $B/w_visible/view_u5.out; tail -1 $B/w_visible/u5_resume.out 2>/dev/null
