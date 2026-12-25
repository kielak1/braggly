#!/bin/sh
# Instalacja aliasu bra (Codex na Mac Studio) dla protokołu Braggly BRA-001.
# Uruchamiaj na Macu w skopiowanym workspace Braggly. Nie modyfikuje konfiguracji
# Codexa ani usług; zarządza wyłącznie własnym blokiem markera w pliku RC.
set -eu

ROOT=""
RC_FILE="${ZDOTDIR:-$HOME}/.zshrc"
SESSION="bra"
PYTHON="python3"
CODEX_BIN=""
DRY_RUN=0
ALLOW_NON_MAC=0

usage() {
  cat <<'EOF'
Użycie: braggly-install-bra.sh [opcje]
  --root DIR      katalog workspace Braggly (domyślnie katalog nadrzędny skryptu)
  --rc FILE       plik RC (domyślnie ${ZDOTDIR:-$HOME}/.zshrc)
  --session NAME  nazwa sesji tmux (domyślnie bra)
  --python PATH   interpreter Python z modułem json/urllib (domyślnie python3)
  --codex PATH    ścieżka do Codex CLI (domyślnie codex z PATH)
  --dry-run       tylko pokaż blok, nie zapisuj
  --allow-non-mac opcja testowa: pozwól na instalację poza Darwin
  -h, --help      ta pomoc

Instaluje funkcję powłoki bra, która otwiera/wznawia sesję tmux bra i uruchamia
scripts/braggly-start.py --executor bra (preflight + pobranie dyspozycji + Codex).
EOF
}

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)

while [ $# -gt 0 ]; do
  case "$1" in
    --root) [ $# -ge 2 ] || { echo "Brak wartości --root" >&2; exit 2; }; ROOT="$2"; shift 2 ;;
    --rc) [ $# -ge 2 ] || { echo "Brak wartości --rc" >&2; exit 2; }; RC_FILE="$2"; shift 2 ;;
    --session) [ $# -ge 2 ] || { echo "Brak wartości --session" >&2; exit 2; }; SESSION="$2"; shift 2 ;;
    --python) [ $# -ge 2 ] || { echo "Brak wartości --python" >&2; exit 2; }; PYTHON="$2"; shift 2 ;;
    --codex) [ $# -ge 2 ] || { echo "Brak wartości --codex" >&2; exit 2; }; CODEX_BIN="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    --allow-non-mac) ALLOW_NON_MAC=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Nieznana opcja: $1" >&2; exit 2 ;;
  esac
done

[ -d "$ROOT" ] || { echo "ERROR: katalog workspace nie istnieje: $ROOT" >&2; exit 1; }
ROOT=$(CDPATH= cd -- "$ROOT" && pwd)
case "$ROOT" in
  *"
"*|*"$(printf '\r')"*) echo "ERROR: ścieżka workspace zawiera znak nowej linii" >&2; exit 1 ;;
esac
printf '%s' "$SESSION" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9._-]*$' || { echo "ERROR: nieprawidłowa nazwa sesji: $SESSION" >&2; exit 1; }

if [ "$DRY_RUN" -eq 0 ] && [ "$ALLOW_NON_MAC" -eq 0 ]; then
  if [ "$(uname -s)" != "Darwin" ]; then
    echo "ERROR: instalator bra jest przeznaczony dla macOS (Darwin). Użyj --dry-run do podglądu." >&2
    exit 1
  fi
fi

if [ "$DRY_RUN" -eq 0 ]; then
  for required in \
    "$ROOT/scripts/braggly-dispatch.py" \
    "$ROOT/scripts/braggly-start.py" \
    "$ROOT/AGENTS.md" \
    "$ROOT/AGENTS.opencode.md" \
    "$ROOT/config/braggly-protocol.json"; do
    [ -f "$required" ] || { echo "ERROR: brak wymaganego pliku: $required" >&2; exit 1; }
  done
  if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "ERROR: nie znaleziono interpretera $PYTHON; podaj --python." >&2
    exit 1
  fi
  if ! command -v tmux >/dev/null 2>&1; then
    echo "ERROR: nie znaleziono tmux; zainstaluj tmux (np. brew install tmux)." >&2
    exit 1
  fi
  if [ -z "$CODEX_BIN" ] && ! command -v codex >/dev/null 2>&1; then
    echo "UWAGA: nie znaleziono codex w PATH; alias użyje 'codex' i wymaga go w PATH przy uruchomieniu." >&2
  fi
fi

sq() {
  _value=$1
  _escaped=$(printf '%s' "$_value" | sed "s/'/'\\\\''/g")
  printf "'%s'" "$_escaped"
}

ENV_PREFIX=""
if [ -n "$CODEX_BIN" ]; then
  ENV_PREFIX="BRAGGLY_CODEX_BIN=$(sq "$CODEX_BIN") "
fi
PANE_COMMAND="exec env ${ENV_PREFIX}$(sq "$PYTHON") $(sq "$ROOT/scripts/braggly-start.py") --executor bra --hold-on-error"
BEGIN_MARKER="# >>> Braggly Codex alias $SESSION (BRA-001) >>>"
END_MARKER="# <<< Braggly Codex alias $SESSION (BRA-001) <<<"
SNIPPET="$BEGIN_MARKER
$SESSION() {
  if [ -n \"\${TMUX:-}\" ]; then
    if command tmux has-session -t $SESSION 2>/dev/null; then
      command tmux switch-client -t $SESSION
    else
      command tmux new-session -d -s $SESSION -c $(sq "$ROOT") $(sq "$PANE_COMMAND")
      command tmux switch-client -t $SESSION
    fi
    return
  fi
  command tmux new-session -A -s $SESSION -c $(sq "$ROOT") $(sq "$PANE_COMMAND")
}
$END_MARKER"

if [ "$DRY_RUN" -eq 1 ]; then
  printf '%s\n' "$SNIPPET"
  exit 0
fi

case "$RC_FILE" in
  "~/"*) RC_FILE="$HOME/${RC_FILE#\~/}" ;;
esac
RC_DIR=$(dirname "$RC_FILE")
mkdir -p "$RC_DIR"
if [ -e "$RC_FILE" ]; then
  HAS_BEGIN=0
  HAS_END=0
  grep -Fq "$BEGIN_MARKER" "$RC_FILE" && HAS_BEGIN=1 || true
  grep -Fq "$END_MARKER" "$RC_FILE" && HAS_END=1 || true
  if [ "$HAS_BEGIN" -ne "$HAS_END" ]; then
    echo "ERROR: niekompletny istniejący blok markera w $RC_FILE" >&2
    exit 1
  fi
else
  : > "$RC_FILE"
fi
TMP_FILE="${RC_FILE}.tmp.$$"
trap 'rm -f "$TMP_FILE"' EXIT HUP INT TERM
awk -v begin="$BEGIN_MARKER" -v end="$END_MARKER" '
  $0 == begin { skip=1; next }
  $0 == end { skip=0; next }
  !skip { print }
' "$RC_FILE" > "$TMP_FILE"
if [ -s "$TMP_FILE" ]; then
  last_byte=$(tail -c 1 "$TMP_FILE" | wc -l | tr -d ' ')
  if [ "$last_byte" -eq 0 ]; then
    printf '\n' >> "$TMP_FILE"
  fi
fi
printf '%s\n' "$SNIPPET" >> "$TMP_FILE"
if cmp -s "$RC_FILE" "$TMP_FILE"; then
  echo "Alias $SESSION już aktualny w $RC_FILE (bez zmian)."
else
  if [ -s "$RC_FILE" ]; then
    BACKUP="${RC_FILE}.bak.$(date +%Y%m%d%H%M%S)"
    cp -p "$RC_FILE" "$BACKUP"
    echo "Kopia zapasowa: $BACKUP"
  fi
  cat "$TMP_FILE" > "$RC_FILE"
  echo "Zainstalowano alias $SESSION w $RC_FILE."
fi
rm -f "$TMP_FILE"
trap - EXIT HUP INT TERM

cat <<EOF
Aktywacja: source "$RC_FILE"; następnie sprawdź: type $SESSION
Weryfikacja środowiska na Macu: python3 "$ROOT/scripts/braggly-dispatch.py" doctor --executor bra
Uruchomienie: $SESSION (preflight + pobranie aktywnej dyspozycji + Codex)
EOF
