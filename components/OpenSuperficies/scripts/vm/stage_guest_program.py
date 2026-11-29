"""Adapt the GTK desktop entrypoint and Xpra path for the VM guest."""

from pathlib import Path
import sys


def stage(repo, output):
    entry = (repo / 'docker/program/entrypoint.sh').read_text()
    anchor = "\nexec python3 -I - <<'PYTHON'\n"
    if entry.count(anchor) != 1 or '/srfview' not in entry:
        raise ValueError('program entrypoint does not match guest recipe')
    # The VM ID names its runtime. The guest runs the standard GTK editor.
    # Translate the ID before the desktop entrypoint chooses the editor argv.
    alias = """
if [ "${SRF_PROGRAM:-}" = notepad-vm ]; then
    export SRF_PROGRAM=notepad
fi
"""
    xpra = (repo / 'docker/identity/xpra-layer.sh').read_text()
    if xpra.count('XPRA_SOCKET=/srfview/xpra.sock\n') != 1:
        raise ValueError('xpra socket anchor missing')
    (output / 'identity-entrypoint.sh').write_text(
        entry.replace(anchor, alias + anchor).replace('/srfview', '/run/srfview'))
    (output / 'identity-xpra-layer.sh').write_text(xpra.replace('/srfview', '/run/srfview'))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit('AUSENTE — expected repository and staging directory')
    try:
        stage(*map(Path, sys.argv[1:]))
    except (OSError, ValueError) as exc:
        sys.exit(f'AUSENTE — {exc}')
