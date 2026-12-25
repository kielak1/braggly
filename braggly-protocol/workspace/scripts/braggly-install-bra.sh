#!/bin/sh
# Weryfikacja integracji wykonawcy bra (Codex / codex-ds) dla BRA-001.
#
# Skrypt NIE instaluje ani NIE modyfikuje aliasu powłoki `bra`, plików RC,
# konfiguracji tmux ani konfiguracji dostawców modeli (codex/codex-ds).
# Alias `bra` pozostaje zarządzany przez użytkownika:
#   alias bra='tmux new-session -A -s bra -c "$HOME/projekty/braggly"'
set -eu

ROOT=""
DRY_RUN=0

usage() {
  cat <<'EOF'
Użycie: braggly-install-bra.sh [opcje]
  --root DIR   katalog workspace Braggly (domyślnie katalog nadrzędny skryptu;
               na Macu workspace Codexa to ~/projekty/braggly)
  --dry-run    zgodność z wcześniejszą składnią; skrypt i tak nic nie zapisuje
  -h, --help   ta pomoc

Skrypt weryfikuje wyłącznie obecność plików protokołu i wyzwalacza
scripts/braggly-bra-trigger.py. NIE zastępuje ani nie modyfikuje aliasu `bra`,
plików RC ani konfiguracji dostawców modeli. Alias `bra` użytkownika pozostaje
bez zmian:
  alias bra='tmux new-session -A -s bra -c "$HOME/projekty/braggly"'
EOF
}

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)

while [ $# -gt 0 ]; do
  case "$1" in
    --root) [ $# -ge 2 ] || { echo "Brak wartości --root" >&2; exit 2; }; ROOT="$2"; shift 2 ;;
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
  "$ROOT/scripts/braggly-bra-trigger.py" \
  "$ROOT/AGENTS.md" \
  "$ROOT/AGENTS.opencode.md" \
  "$ROOT/config/braggly-protocol.json"; do
  [ -f "$required" ] || { echo "ERROR: brak wymaganego pliku: $required" >&2; exit 1; }
done
if ! grep -Fq "braggly-bra-trigger.py" "$ROOT/AGENTS.md"; then
  echo "ERROR: $ROOT/AGENTS.md nie zawiera instrukcji wyzwalacza braggly-bra-trigger.py" >&2
  exit 1
fi

# Skrypt celowo nie otwiera, nie tworzy ani nie modyfikuje żadnego pliku RC,
# aliasu powłoki ani konfiguracji dostawców modeli.
if [ "$DRY_RUN" -eq 1 ]; then
  echo "TRYB WERYFIKACJI (dry-run): brak zapisów, alias bra pozostaje bez zmian."
fi
cat <<EOF
Weryfikacja integracji bra (Codex / codex-ds) — bez zmian w powłoce, RC i konfiguracji dostawców modeli.
Workspace: $ROOT
Pliki protokołu i wyzwalacz scripts/braggly-bra-trigger.py: OK
Alias użytkownika (pozostaje niezmieniony):
  alias bra='tmux new-session -A -s bra -c "\$HOME/projekty/braggly"'
Przepływ pracy:
  1. bra                    # wejście do sesji tmux w ~/projekty/braggly
  2. codex  albo  codex-ds  # ręczny wybór agenta/dostawcy modelu
  3. bra                    # prompt w agencie: pobierz i wykonaj dyspozycję
Protokół nie uruchamia Codexa i nie modyfikuje konfiguracji dostawców modeli.
EOF
