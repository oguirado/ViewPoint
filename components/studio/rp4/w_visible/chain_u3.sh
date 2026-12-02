until grep -q '^chain end' /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_visible/view_u1b.out 2>/dev/null; do sleep 120; done
grep -q 'VERDICT ACCEPT' /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_visible/view_u1b.out || { echo "U1B not accepted; U3 not launched"; exit 0; }
cd /home/OPERATOR/Documentos/construct-rescate/build/rp4 && RSEAT=carbon-high-read RNAME="Gemini Carbon high" bash tools/unit_chain2.sh SN-VIEW-U3 /home/OPERATOR/Documentos/construct-rescate/build/rp4/out/RP4/lanes/studio-next/view-u3 "" /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_visible/goal_view_u3.md "" > /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_visible/view_u3.out 2>&1
tail -2 /home/OPERATOR/Documentos/construct-rescate/build/rp4/w_visible/view_u3.out
