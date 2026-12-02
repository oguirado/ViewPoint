#!/bin/bash
B=/home/OPERATOR/Documentos/construct-rescate/build/rp4
cd $B && SEAT=sol-read EFFORT=xhigh RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/unit_chain2.sh SN-VIEW-U12 $B/out/RP4/lanes/studio-next/view-u12 "" $B/w_visible/goal_view_u12.md "" > $B/w_visible/view_u12.out 2>&1
R=$(grep VERDICT $B/w_visible/view_u12.out | tail -1); echo "U12 review: $R" >> $B/w_visible/view_u12.out
if ! echo "$R" | grep -q ACCEPT && [ ! -s $B/out/RP4/lanes/studio-next/view-u12/take.mp4 ]; then : > $B/w_visible/u12_resume.out; $B/w_visible/u12_resume.sh; fi
tail -1 $B/w_visible/view_u12.out; tail -1 $B/w_visible/u12_resume.out 2>/dev/null; true
