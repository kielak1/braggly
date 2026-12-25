#!/bin/sh
# Instalacja lokalnego aliasu brao (OpenCode w VM) dla protokołu Braggly BRA-001.
# Zarządza wyłącznie własnym blokiem markera w plikach RC; nie zmienia innych wpisów.
set -eu

ROOT=""
RC_FILES=""
DRY_RUN=0

usage() {
  cat <<'EOF'
Użycie: braggly-install-brao-alias.sh [opcje]
  --root DIR     katalog workspace Braggly (domyślnie katalog nadrzędny skryptu)
  --rc FILE      plik RC do aktualizacji (można podać kilka razy; domyślnie ~/.bashrc i ~/.zshrc)
  --dry-run      tylko pokaż blok, nie zapisuj
  -h, --help     ta pomoc

Instaluje funkcję powłoki brao, która otwiera/wznawia sesję tmux brao i uruchamia
scripts/braggly-start.py --executor brao (preflight + pobranie dyspozycji + OpenCode).
EOF
}

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)

while [ $# -gt 0 ]; do
  case "$1" in
    --root) [ $# -ge 2 ] || { echo "Brak wartości --root" >&2; exit 2; }; ROOT="$2"; shift 2 ;;
    --rc) [ $# -ge 2 ] || { echo "Brak wartości --rc" >&2; exit 2; }; RC_FILES="${RC_FILES}${RC_FILES:+:}$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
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

for required in \
  "$ROOT/scripts/braggly-dispatch.py" \
  "$ROOT/scripts/braggly-start.py" \
  "$ROOT/scripts/braggly-brao-trigger.py" \
  "$ROOT/AGENTS.md" \
  "$ROOT/AGENTS.opencode.md" \
  "$ROOT/config/braggly-protocol.json" \
  "$ROOT/.opencode/plugins/braggly-dispatch/index.ts"; do
  [ -f "$required" ] || { echo "ERROR: brak wymaganego pliku: $required" >&2; exit 1; }
done
if ! grep -Fq "$ROOT/.opencode/plugins/braggly-dispatch" "$ROOT/.opencode/opencode.jsonc" 2>/dev/null; then
  echo "ERROR: $ROOT/.opencode/opencode.jsonc nie rejestruje pluginu $ROOT/.opencode/plugins/braggly-dispatch" >&2
  exit 1
fi

sq() {
  _value=$1
  _escaped=$(printf '%s' "$_value" | sed "s/'/'\\\\''/g")
  printf "'%s'" "$_escaped"
}

PANE_COMMAND="exec env OPENCODE_CONFIG=\"\$HOME/.config/lai-native-dev/opencode.json\" OPENCODE_DISABLE_AUTOUPDATE=true SHELL=/bin/bash python3 $(sq "$ROOT/scripts/braggly-start.py") --executor brao --hold-on-error"
BEGIN_MARKER="# >>> Braggly OpenCode alias brao (BRA-001) >>>"
END_MARKER="# <<< Braggly OpenCode alias brao (BRA-001) <<<"
SNIPPET="$BEGIN_MARKER
brao() {
  if [ -n \"\${TMUX:-}\" ]; then
    if command tmux has-session -t brao 2>/dev/null; then
      command tmux switch-client -t brao
    else
      command tmux new-session -d -s brao -c $(sq "$ROOT") $(sq "$PANE_COMMAND")
      command tmux switch-client -t brao
    fi
    return
  fi
  command tmux new-session -A -s brao -c $(sq "$ROOT") $(sq "$PANE_COMMAND")
}
$END_MARKER"

if [ -z "$RC_FILES" ]; then
  for candidate in "$HOME/.bashrc" "$HOME/.zshrc"; do
    if [ -e "$candidate" ]; then
      RC_FILES="${RC_FILES}${RC_FILES:+:}$candidate"
    fi
  done
  if [ -z "$RC_FILES" ]; then
    RC_FILES="$HOME/.bashrc"
  fi
fi

if [ "$DRY_RUN" -eq 1 ]; then
  printf '%s\n' "$SNIPPET"
  exit 0
fi

OLD_IFS=$IFS
IFS=:
for RC_FILE in $RC_FILES; do
  IFS=$OLD_IFS
  [ -n "$RC_FILE" ] || continue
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
    rm -f "$TMP_FILE"
    echo "Alias brao już aktualny w $RC_FILE (bez zmian)."
  else
    if [ -s "$RC_FILE" ]; then
      BACKUP="${RC_FILE}.bak.$(date +%Y%m%d%H%M%S)"
      cp -p "$RC_FILE" "$BACKUP"
      echo "Kopia zapasowa: $BACKUP"
    fi
    cat "$TMP_FILE" > "$RC_FILE"
    rm -f "$TMP_FILE"
    echo "Zainstalowano alias brao w $RC_FILE."
  fi
  IFS=:
done
IFS=$OLD_IFS

cat <<EOF
Aktywacja: source ~/.bashrc  (bash) lub source ~/.zshrc  (zsh); następnie uruchom: brao
Uwaga: istniejąca sesja tmux brao utworzona przed instalacją nie uruchomi wrappera
startowego automatycznie; zamknij ją świadomie, aby nowa sesja korzystała z auto-pull.
EOF
