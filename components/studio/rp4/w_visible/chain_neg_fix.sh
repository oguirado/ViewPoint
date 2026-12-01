#!/bin/bash
cd /home/OPERATOR/Documentos/construct-rescate/build/rp4 && SEAT=sol-read EFFORT=xhigh RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/unit_chain2.sh SN-VIEW-NEG /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-neg "" /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_visible/goal_view_neg_fix.md "" > /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_visible/view_neg_fix.out 2>&1
echo "NEG fix chain rc=$?" >> /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_visible/view_neg_fix.out
