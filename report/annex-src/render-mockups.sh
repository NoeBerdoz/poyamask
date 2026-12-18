#!/usr/bin/env bash
# Renders the Annex A mockups: each capture of captures/ framed by mockup.html,
# written as a PNG into ../figures/annex/, plus boxes.json with the position of
# each frame inside its PNG (the white margin around it holds the shadow).
# annex-app.typ reads boxes.json to line the frames, not the margins, up with the text.
#
# Needs python3 (a local web server, so the page can load the report fonts)
# and Google Chrome, run headless. Set CHROME to use another Chrome binary.
# Run from anywhere:
#   bash report/annex-src/render-mockups.sh
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/.." && pwd)"             # report/, served as the web root
out="$(cd "$here/.." && pwd)/figures/annex"
chrome="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
mkdir -p "$out"

port="$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"
python3 -m http.server "$port" --bind 127.0.0.1 --directory "$root" >/dev/null 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
sleep 0.5

work="$(mktemp -d)"                       # a throwaway Chrome profile and the frame boxes
headless() {
  "$chrome" --headless=new --user-data-dir="$work/profile" --disable-gpu --hide-scrollbars \
    --virtual-time-budget=8000 "$@" 2>/dev/null
}

# name | kind | capture | device scale | magnified detail: x,y,w,h | zoom | at x,y
# The detail is optional. Its numbers are CSS pixels of the capture (1440 x 900 on desktop).
mockups=(
  "desktop-conversation|browser|captures/desktop-03-conversation-masked-restored.png|2|||"
  "desktop-install|browser|captures/desktop-01-installing-model.png|2|||"
  "desktop-file|browser|captures/desktop-05-attached-pdf-letter.png|2|||"
  "mobile-conversation|phone|captures/mobile-02-conversation-top.png|3|||"
  "mobile-masking|phone|captures/mobile-03-masking-sheet.png|3|||"
  "mobile-sent|phone|captures/mobile-05-text-sent-to-llm.png|3|||"
)

for m in "${mockups[@]}"; do
  IFS='|' read -r name kind src scale detail zoom at <<<"$m"
  url="http://127.0.0.1:$port/annex-src/mockup.html?kind=$kind&src=$src"
  if [ -n "$detail" ]; then url="$url&detail=$detail&zoom=$zoom&at=$at"; fi

  # First pass: read the size of the rendered area from the page.
  headless --dump-dom "$url" | python3 -I -c '
import html, re, sys
box = html.unescape(re.search(r"data-box=\"([^\"]*)\"", sys.stdin.read()).group(1))
print(box)' >"$work/$name.json"
  size="$(python3 -I -c 'import json, sys; b = json.load(open(sys.argv[1])); print("%d,%d" % tuple(round(v) for v in b["shot"]))' "$work/$name.json")"

  # Second pass: a screenshot exactly that size, at the capture's own device scale.
  headless --force-device-scale-factor="$scale" --window-size="$size" --screenshot="$out/$name.png" "$url" >/dev/null
  echo "rendered $name.png ($size CSS px at scale $scale)"
done

# Collect the frame boxes (CSS pixels) into one JSON file keyed by mockup name.
python3 -I - "$work" "$out/boxes.json" <<'PY'
import json, pathlib, sys
src, dst = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
boxes = {f.stem: json.loads(f.read_text()) for f in sorted(src.glob("*.json"))}
dst.write_text(json.dumps(boxes, indent=2) + "\n")
print(f"wrote {dst}")
PY
