# Braggly — protokół BRA-001 (dystrybucja z GitHuba)

Ten katalog zawiera kompletną implementację protokołu komunikacyjnego
Braggly BRA-001, wersjonowaną w repozytorium `kielak1/braggly` na istniejącej
gałęzi `lai-control`:

- `install.py` — instalator i aktualizator protokołu pobierający snapshot z
  GitHuba (biblioteka standardowa Pythona, bez tokenów i sekretów),
- `workspace/` — pliki instalowane w katalogu workspace Braggly:
  `AGENTS.md`, `AGENTS.opencode.md`, `config/braggly-protocol.json`,
  `scripts/braggly-*.py` (m.in. wyzwalacz `braggly-bra-trigger.py` dla
  działającego agenta Codexa/codex-ds oraz mechanizm synchronizacji
  `braggly-sync.py`), instalator aliasu `brao`, weryfikator
  integracji `bra` (bez modyfikacji aliasu/RC), dokumentacja `docs/`, testy
  offline `tests/`, plugin OpenCode `.opencode/plugins/braggly-dispatch/` oraz
  raporty w `reports/`,
- szablony Issue GitHub UI w `.github/ISSUE_TEMPLATE/`
  (`braggly-dispatch-bra.md`, `braggly-dispatch-brao.md`).

## Instalacja / aktualizacja

```bash
# Mac (Codex / codex-ds, bra): ROOT="$HOME/projekty/braggly"
# VM (OpenCode, brao):          ROOT="$HOME/projekty-opencode/braggly"
ROOT="${BRAGGLY_ROOT:-$HOME/projekty/braggly}"
curl -fsSL https://raw.githubusercontent.com/kielak1/braggly/lai-control/braggly-protocol/install.py \
  | python3 - --root "$ROOT" --ref lai-control
```

Przepływ pracy z Codexem (`bra`): istniejący alias użytkownika
`alias bra='tmux new-session -A -s bra -c "$HOME/projekty/braggly"'`
pozostaje bez zmian i otwiera tylko sesję tmux. Użytkownik samodzielnie
uruchamia `codex` albo `codex-ds` i wpisuje w agencie `bra`; wtedy `AGENTS.md`
wskazuje wyzwalacz `scripts/braggly-bra-trigger.py`, który pobiera i przejmuje
dyspozycję. Protokół nie zmienia konfiguracji dostawców modeli. OpenCode
(`brao`) działa jak dotychczas: alias `brao` z wrapperem auto-pull oraz plugin
promptu `brao`.

Kolejne aktualizacje (lokalny instalator pobrany przy pierwszej instalacji):

```bash
python3 "$ROOT/scripts/braggly-protocol-install.py" --root "$ROOT" --dry-run
python3 "$ROOT/scripts/braggly-protocol-install.py" --root "$ROOT"
```

Instalator podmienia wyłącznie pliki protokołu, zapisuje kopie zmienianych
plików w `.braggly/backups/protocol-<timestamp>/` i metadane wersji (SHA
commita źródła) w `.braggly/protocol-version.json`. Nie modyfikuje kodu
aplikacji (`backend/`, `frontend/`), plików `.env*`, `dev-secrets/*`,
`frontend/next.config.mjs`, `frontend/src/styles/globals.css`, stashy Git ani
plików RC powłok.

Synchronizacja zaakceptowanego kodu aplikacji (`scripts/braggly-sync.py`) jest
oddzielona od protokołu: źródła to backend `origin/prod` i frontend
`origin/main`, a protokół pozostaje w `braggly-protocol/` na gałęzi `lai-control`.
Skrypt domyślnie tylko planuje (odczytowo), blokuje konflikty, nieznany lokalny
kod, zmiany sekretów/plików chronionych i rozbieżne historie bez utraty danych,
nie pushuje i nie wdraża. PROD wymaga osobnej zgody właściciela
(`--mode prod --owner-consent-prod BRA-...`; `--apply` w PROD jest zabronione).
Każdy wykonawca synchronizuje samodzielnie własne kopie robocze i raportuje
własne DEV URL/SHA.

## Dokumentacja

- [`workspace/docs/INSTALL-FROM-GITHUB.md`](workspace/docs/INSTALL-FROM-GITHUB.md)
  — instalacja, aktualizacja, weryfikacja i uzasadnienie wyboru gałęzi `lai-control`,
- [`workspace/docs/BRA-001-protocol.md`](workspace/docs/BRA-001-protocol.md)
  — kontrakt Issue, CLI, claim, raporty i ograniczenia gwarancji,
- [`workspace/docs/operations.md`](workspace/docs/operations.md) — obsługa
  codzienna dla właściciela, `brao` (OpenCode, VM) i `bra` (Codex, Mac),
- [`workspace/docs/mac-codex-install.md`](workspace/docs/mac-codex-install.md)
  — instalacja i weryfikacja wykonawcy `bra` na macOS,
- [`workspace/reports/2026-12-25-braggly-protocol-wdrozenie.md`](workspace/reports/2026-12-25-braggly-protocol-wdrozenie.md)
  — raport wdrożeniowy,
- [`workspace/reports/2026-12-25-braggly-codex-trigger-fix.md`](workspace/reports/2026-12-25-braggly-codex-trigger-fix.md)
  — raport korekty uruchamiania Codexa (`bra` — alias użytkownika + wyzwalacz
  `bra` w agencie).

## Bezpieczeństwo

Repozytorium jest publiczne; nie umieszczaj w nim sekretów, wartości `.env*`
ani plików `dev-secrets/*`. Instalator odrzuca niedozwolone ścieżki i wymaga
obecności wszystkich plików protokołu. Instalator i weryfikator `bra` nie
zmieniają aliasu powłoki `bra`, plików RC ani konfiguracji dostawców modeli.
