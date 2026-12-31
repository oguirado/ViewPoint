#!/bin/bash
B=/home/OPERATOR/Documentos/construct-rescate/build/rp4
cd $B && SEAT=sol-read EFFORT=xhigh RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/unit_chain2.sh SN-VIEW-U4 $B/out/RP4/lanes/studio-next/view-u4 "" $B/w_visible/goal_view_u4_fix.md "" > $B/w_visible/view_u4_fix.out 2>&1
R=$(grep VERDICT $B/w_visible/view_u4_fix.out | tail -1); echo "U4 fix review: $R" >> $B/w_visible/view_u4_fix.out
if ! echo "$R" | grep -q ACCEPT && [ ! -s $B/out/RP4/lanes/studio-next/view-u4/take.mp4 ]; then : > $B/w_visible/u4_resume.out; $B/w_visible/u4_resume.sh; fi
tail -1 $B/w_visible/view_u4_fix.out; tail -1 $B/w_visible/u4_resume.out 2>/dev/null
