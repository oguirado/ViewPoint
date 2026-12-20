# Sourced by every kit shell script: loads kit.env (or the example defaults) and exports VPKIT_*.
# Grammar: KEY=value per line; "#" starts a comment; only $HOME is expanded; no shell code is ever run.
KIT_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
_cfg="$KIT_ROOT/kit.env"; [ -f "$_cfg" ] || _cfg="$KIT_ROOT/kit.env.example"
while IFS= read -r _l || [ -n "$_l" ]; do
  _l=${_l%%#*}; _l="${_l%"${_l##*[![:space:]]}"}"; [[ "$_l" == *=* ]] || continue
  _k=${_l%%=*}; _v=${_l#*=}
  [[ "$_k" =~ ^VPKIT_[A-Z0-9_]+$ ]] || continue
  [ -n "${!_k:-}" ] && continue                      # the caller's environment wins
  _v=${_v//\$HOME/$HOME}
  export "$_k=$_v"
done < "$_cfg"
export KIT_ROOT
mkdir -p -m 700 "$VPKIT_RUN" 2>/dev/null; chmod 700 "$VPKIT_RUN" 2>/dev/null   # frames and logs: owner only
