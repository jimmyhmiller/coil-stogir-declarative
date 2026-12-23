#!/bin/sh
# Builds what the explorer records with: this checkout's backend in the CIR reader, the C
# compiler and the Coil compiler, and the explorer itself. All of it goes in out/. Run it
# again after changing the backend; the explorer needs nothing else to know what is new.
#
#   explorer/compilers.sh [cir] [c] [coil] [ask] [app]      without any, all but the one of the
#                                                           last two that the other makes needless
#
# app is explorer, for macOS; ask is explorer-ask, its commands without the window, for Linux.
#
# STOGIR_C and COIL_SOURCE name the checkouts of those compilers, if they are not beside
# this project's. Neither is written to.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
main=$(cd "$(dirname "$(git -C "$here" rev-parse --path-format=absolute --git-common-dir)")" && pwd)
c=${STOGIR_C:-$(dirname "$main")/stogir-c}
coil=${COIL_SOURCE:-$(dirname "$main")/coil}
out=$here/out
mkdir -p "$out"

# The dependency on the backend, whatever it was, made this checkout.
point_here() { sed "s|^native-backend = {.*|native-backend = { path = \"$here\" }|" "$1" > "$2.new" && mv "$2.new" "$2"; grep -qF "path = \"$here\"" "$2" || { echo "$1 names no native-backend" >&2; exit 1; }; }

# A front end has to say which line each value is from: front-ends/NAME.patch makes it, in the
# copy of its sources in out/NAME, unless it does already (`file` then speaks of rt/trace.coil).
tells_places() {
  if grep -q 'native-backend.rt.trace' "$out/$1/$2"; then return; fi
  patch -p1 -s -N -d "$out/$1" < "$here/explorer/front-ends/$1.patch" || { echo "front-ends/$1.patch does not fit $1's sources any more: make its change there anew" >&2; exit 1; }
}

build_cir() { cd "$here" && coil build adapter/cir-cli.coil -O1 -o "$out/cir"; }
build_ask() { cd "$here/explorer/ask" && coil build -O1; }
build_app() { cd "$here/explorer/app" && coil build -O1; }
build_c() {
  [ -f "$c/Coil.toml" ] || { echo "no C compiler at $c: name it with STOGIR_C" >&2; exit 1; }
  mkdir -p "$out/c/out/bin"
  # A project of its own with that one's sources, so its checkout stays as it is.
  for d in include runtime; do ln -sfn "$c/$d" "$out/c/$d"; done
  for d in compiler src; do rm -rf "$out/c/$d"; cp -Rp "$c/$d" "$out/c/$d"; done
  tells_places c compiler/bridge/backend.coil
  point_here "$c/Coil.toml" "$out/c/Coil.toml"
  cd "$here"
  [ "$(uname)" != Darwin ] || export DEVELOPER_DIR="${DEVELOPER_DIR:-/Library/Developer/CommandLineTools}"
  coil build "$out/c" --meta-opt=2 -O1 -o "$out/c/out/bin/stogir-cc"
}
build_coil() {
  if [ ! -d "$out/coil" ]; then
    [ -d "$coil/.git" ] || { echo "no Coil checkout at $coil: name it with COIL_SOURCE" >&2; exit 1; }
    git clone --quiet --shared "$coil" "$out/coil"
  fi
  for t in Coil.toml src/compiler/Coil.toml; do point_here "$out/coil/$t" "$out/coil/$t"; done
  tells_places coil src/compiler/src/lower.loom
  cd "$out/coil" && python3 scripts/dev.py build candidate
}

if [ $# = 0 ]; then case $(uname) in Darwin) set -- cir c coil app ;; *) set -- cir c coil ask ;; esac; fi
for what in "$@"; do
  case $what in cir|c|coil|ask|app) ;; *) echo "there is no $what: cir, c, coil, ask or app" >&2; exit 2 ;; esac
done
running=
for what in "$@"; do
  ( "build_$what" > "$out/$what.log" 2>&1 ) &
  running="$running $what:$!"
done
failed=0
for r in $running; do
  if wait "${r#*:}"; then echo "built ${r%%:*}"; else echo "${r%%:*} failed:" >&2; tail -20 "$out/${r%%:*}.log" >&2; failed=1; fi
done
exit $failed
