#!/bin/bash
B=/home/OPERATOR/Documentos/construct-rescate/build/rp4
cd $B && SEAT=sol-read EFFORT=xhigh RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/unit_chain2.sh SN-VIEW-U8 $B/out/RP4/lanes/studio-next/view-u8 "" $B/w_visible/goal_view_u8.md "" > $B/w_visible/view_u8.out 2>&1
R=$(grep VERDICT $B/w_visible/view_u8.out | tail -1); echo "U8 review: $R" >> $B/w_visible/view_u8.out
if ! echo "$R" | grep -q ACCEPT && [ ! -s $B/out/RP4/lanes/studio-next/view-u8/take.mp4 ]; then : > $B/w_visible/u8_resume.out; $B/w_visible/u8_resume.sh; fi
tail -1 $B/w_visible/view_u8.out; tail -1 $B/w_visible/u8_resume.out 2>/dev/null; true
