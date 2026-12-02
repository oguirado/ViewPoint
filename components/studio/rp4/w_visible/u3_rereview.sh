#!/bin/bash
cd /home/OPERATOR/Documentos/construct-rescate/build/rp4 && RSEAT=muse-wonder RNAME="Muse Wonder Full high" bash tools/astra_review3.sh studio-next/view-u3 > w_visible/u3_rereview.out 2>&1; echo "U3 rereview rc=$?" >> w_visible/u3_rereview.out; tail -2 w_visible/u3_rereview.out
