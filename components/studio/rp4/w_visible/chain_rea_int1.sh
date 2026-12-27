#!/bin/bash
B=/home/OPERATOR/Documentos/construct-rescate/build/rp4
cd $B && SEAT=sol-read EFFORT=xhigh RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/unit_chain2.sh SN-REA-INT1 $B/out/RP4/lanes/studio-next/rea-int1 "" $B/w_visible/goal_rea_int1.md "" > $B/w_visible/rea_int1.out 2>&1
grep VERDICT $B/w_visible/rea_int1.out | tail -1; true
