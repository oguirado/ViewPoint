#!/bin/sh
set -eu
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
cd -- "$(dirname -- "$0")"
mkdir -p evidence .runtime
python3 scope.py build-delivery --python build_cine.py -- 12
python3 scope.py delivery take.blend --python render_cine.py -- delivery
python3 scope.py dark take.blend --python render_cine.py -- dark
python3 scope.py package
python3 finalize_cine.py
