#!/bin/bash
B=/home/OPERATOR/Documentos/construct-rescate/build/rp4
cd $B && SEAT=sol-read EFFORT=xhigh RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/unit_chain2.sh SN-VIEW-U13R $B/out/RP4/lanes/studio-next/view-u13r "" $B/w_visible/goal_view_u13r.md "" > $B/w_visible/view_u13r.out 2>&1
R=$(grep VERDICT $B/w_visible/view_u13r.out | tail -1); echo "U13R review: $R" >> $B/w_visible/view_u13r.out
if ! echo "$R" | grep -q ACCEPT && [ ! -s $B/out/RP4/lanes/studio-next/view-u13r/take.mp4 ]; then : > $B/w_visible/u13r_resume.out; $B/w_visible/u13r_resume.sh; fi
tail -1 $B/w_visible/view_u13r.out; tail -1 $B/w_visible/u13r_resume.out 2>/dev/null; true
