#!/bin/bash
W=/home/OPERATOR/Documentos/construct-rescate/build/rp4/w_visible
$W/chain_u8b.sh
until [ "$(TZ=Europe/Madrid date +%H%M)" -lt 2230 ] && [ "$(TZ=Europe/Madrid date +%H%M)" -ge 0845 ]; do sleep 300; done
$W/chain_u9.sh; true
