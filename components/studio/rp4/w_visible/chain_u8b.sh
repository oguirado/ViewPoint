#!/bin/bash
B=/home/OPERATOR/Documentos/construct-rescate/build/rp4
cd $B && SEAT=sol-read EFFORT=xhigh RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/unit_chain2.sh SN-VIEW-U8B $B/out/RP4/lanes/studio-next/view-u8b "" $B/w_visible/goal_view_u8bb.md "" > $B/w_visible/view_u8b.out 2>&1
R=$(grep VERDICT $B/w_visible/view_u8b.out | tail -1); echo "U8B review: $R" >> $B/w_visible/view_u8b.out
if ! echo "$R" | grep -q ACCEPT && [ ! -s $B/out/RP4/lanes/studio-next/view-u8b/take.mp4 ]; then : > $B/w_visible/u8b_resume.out; $B/w_visible/u8b_resume.sh; fi
tail -1 $B/w_visible/view_u8b.out; tail -1 $B/w_visible/u8b_resume.out 2>/dev/null; true
