#!/bin/bash
cd /home/OPERATOR/Documentos/construct-rescate/build/rp4 && SEAT=sol-read EFFORT=xhigh RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/unit_chain2.sh SN-VIEW-U4 /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u4 "" /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_visible/goal_view_u4.md "" > /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_visible/view_u4.out 2>&1
echo "U4 chain rc=$?" >> /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_visible/view_u4.out
