#!/usr/bin/env bash
# ARMSTRONG installer for Linux. Run:  bash install.sh
set -e
G=$'\033[38;2;51;255;102m'; D=$'\033[38;2;15;92;34m'; Y=$'\033[38;2;255;204;51m'; R=$'\033[0m'
type_out() { local s="$1"; for ((i=0;i<${#s};i++)); do printf '%s' "${s:$i:1}"; sleep 0.004; done; printf '\n'; }
step() { printf "  ${D}[....]${G} %s" "$1"; }
ok() { printf "\r  ${G}[ OK ]${D} %s${R}\n" "$1"; }
warn() { printf "\r  ${Y}[ !! ] %s${R}\n" "$1"; }
fail() { printf "\n  \033[31m[FAIL] %s${R}\n" "$1"; exit 1; }
ask() { read -r -p "  $1 [Y/n] " a; [[ -z "$a" || "$a" =~ ^[Yy] ]]; }
printf '\033[2J\033[H%s' "$G"
cat <<'BANNER'

     _    ____  __  __ ____ _____ ____   ___  _   _  ____
    / \  |  _ \|  \/  / ___|_   _|  _ \ / _ \| \ | |/ ___|
   / _ \ | |_) | |\/| \___ \ | | | |_) | | | |  \| | |  _
  / ___ \|  _ <| |  | |___) || | |  _ <| |_| | |\  | |_| |
 /_/   \_\_| \_\_|  |_|____/ |_| |_| \_\\___/|_| \_|\____|

BANNER
type_out "  >> SYSTEM INSTALLER   ::   LOCAL AI TERMINAL HUB"
printf "${D}"; type_out "  >> Nothing you set up leaves this computer."; printf "${G}\n"

SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="${ARMSTRONG_APP:-$HOME/.local/share/armstrong-app}"
if [ -z "$ARMSTRONG_NONINTERACTIVE" ]; then
  printf "\n  ${G}INSTALL LOCATION${R}\n  ${G}ARMSTRONG  ${D}%s  (about 60 MB, %s free)${R}\n" "$DEST" "$(df -h "$HOME" 2>/dev/null | awk 'NR==2{print $4}')"
  read -r -p "  Press Enter to install here, or type another folder: " NEWDEST
  if [ -n "$NEWDEST" ]; then NEWDEST="${NEWDEST/#\~/$HOME}"; DEST="$NEWDEST"; [ "$(basename "$DEST")" = "armstrong-app" ] || [ "$(basename "$DEST")" = "ARMSTRONG" ] || DEST="$DEST/ARMSTRONG"; fi
  mkdir -p "$DEST" 2>/dev/null && [ -w "$DEST" ] || fail "Can't write to $DEST."
  printf "\n"
fi

step "Looking for Python 3.10 or newer..."
PY=""
for c in python3.12 python3.11 python3.13 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3,10))' 2>/dev/null; then PY="$(command -v "$c")"; break; fi
done
[ -n "$PY" ] || fail "Install Python 3.10+ (e.g. 'sudo pacman -S python' or 'sudo apt install python3 python3-venv'), then run this again."
"$PY" -c 'import venv, ensurepip' 2>/dev/null || fail "Python's venv module is missing (Debian/Ubuntu: sudo apt install python3-venv)."
ok "$PY"

step "Looking for Ollama (it runs the AI)..."
if command -v ollama >/dev/null; then ok "found"; else
  warn "Ollama isn't installed."
  if [ -z "$ARMSTRONG_NONINTERACTIVE" ] && ask "Install Ollama now (official script from ollama.com)?"; then curl -fsSL https://ollama.com/install.sh | sh && ok "Ollama installed"; else warn "Skipped. Commands and music work; the AI needs Ollama."; fi
fi

step "Installing ARMSTRONG to $DEST..."
mkdir -p "$DEST"; rm -rf "$DEST/armstrong"; cp -r "$SRC/armstrong" "$DEST/armstrong"
for f in requirements.txt armstrong.sh README.txt distribution.json; do [ -f "$SRC/$f" ] && cp "$SRC/$f" "$DEST/$f"; done
find "$DEST/armstrong" -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
ok

step "Setting up ARMSTRONG's own Python environment..."
[ -x "$DEST/venv/bin/python" ] || "$PY" -m venv "$DEST/venv" || fail "Couldn't create the Python environment."
printf "\n"; "$DEST/venv/bin/python" -m pip install --disable-pip-version-check --progress-bar on -r "$DEST/requirements.txt" 2>&1 | grep -E "^Downloading .*(whl|tar\.gz) \(|━|^ERROR" | sed -E 's/^Downloading ([^ -]+-[^-]+)-.*\((.*)\)/    get  \1  (\2)/' || true
"$DEST/venv/bin/python" -c "import textual, pyfiglet" 2>/dev/null || fail "Couldn't download ARMSTRONG's packages."
ok

command -v parec >/dev/null || warn "For the visualizer install 'parec' (Arch: libpulse, Debian/Ubuntu: pulseaudio-utils)."

step "Creating the 'armstrong' command and menu entry..."
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
cat > "$HOME/.local/bin/armstrong" <<EOF
#!/usr/bin/env bash
cd "$DEST" && PYTHONPATH="$DEST" exec "$DEST/venv/bin/python" -m armstrong "\$@"
EOF
chmod +x "$HOME/.local/bin/armstrong"
cat > "$HOME/.local/share/applications/armstrong.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=ARMSTRONG
Comment=Local AI terminal hub
Exec=$HOME/.local/bin/armstrong --launched
Terminal=true
Icon=$DEST/armstrong/assets/armstrong.png
Categories=Utility;
EOF
ok "run it with: armstrong"

printf "\n"; type_out "  >> INSTALL COMPLETE. STARTING SETUP..."; printf "${R}"
[ -n "$ARMSTRONG_NONINTERACTIVE" ] && exit 0
exec "$HOME/.local/bin/armstrong" setup
