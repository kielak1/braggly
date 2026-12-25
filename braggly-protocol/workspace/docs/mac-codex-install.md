# Braggly — instalacja i weryfikacja wykonawcy `bra` (Codex na Mac Studio)

**Uwaga:** VM `lai-agent`, na której utworzono protokół, nie ma dostępu do Maca
(brak `/Users`, brak `limactl`, brak SSH do hosta). Poniższa procedura jest
przygotowana do wykonania na Macu przez właściciela; jej uruchomienie na Macu
jest oznaczone w raporcie jako `NOT RUN`.

Nie modyfikuj `local-ai-platform` ani centralnego mechanizmu LAI. Nie zmieniaj
usług OpenCode na VM (`braggly-lai-*`) ani sesji `brao`. Nie ingeruj w PROD.

## 1. Wymagania na Macu

- Workspace Braggly na Macu z katalogami `backend/` i `frontend/` (domyślnie
  `~/projekty-opencode/braggly`; potwierdź rzeczywistą ścieżkę przez `pwd`).
- Pliki protokołu są wersjonowane w `kielak1/braggly` na gałęzi `testy`
  (`braggly-protocol/`) i instalowane na Macu z GitHuba — bez ręcznego
  kopiowania z VM:
  ```bash
  ROOT="${BRAGGLY_ROOT:-$HOME/projekty-opencode/braggly}"
  curl -fsSL https://raw.githubusercontent.com/kielak1/braggly/testy/braggly-protocol/install.py \
    | python3 - --root "$ROOT" --ref testy
  ```
  Instalator zapisuje `AGENTS.md`, `AGENTS.opencode.md`,
  `config/braggly-protocol.json`, `scripts/braggly-*.py`,
  `scripts/braggly-install-bra.sh`, `docs/`, `tests/`, `reports/`, plugin
  `.opencode/plugins/braggly-dispatch/index.ts` i generuje lokalny
  `.opencode/opencode.jsonc` z absolutną ścieżką workspace Maca. Szczegóły:
  [`INSTALL-FROM-GITHUB.md`](INSTALL-FROM-GITHUB.md).
- Aktualizacja protokołu w przyszłości:
  `python3 "$ROOT/scripts/braggly-protocol-install.py" --root "$ROOT"`.
- `python3` (z modułami standardowymi), `git`, `gh` zalogowany z dostępem do
  `kielak1/braggly`, `tmux`, `codex` w `PATH` (albo ścieżka podana przez
  `--codex`).
- Istniejące lokalne gałęzie robocze w `backend/` i `frontend/`; nie twórz
  nowych gałęzi. `branch` dla `bra` w config jest `null` — protokół nie wymusza
  nazwy gałęzi, ale zapisze ją w komentarzu przejęcia i raporcie. Jeśli
  właściciel chce sztywnej walidacji gałęzi, może ustawić `branch` w config po
  potwierdzeniu nazwy (decyzja właściciela).

Instalator z GitHuba **nie nadpisuje** lokalnych plików DEV Maca:
`frontend/next.config.mjs`, `frontend/.env.local`, plików `backend/.env*`,
`dev-secrets/*` ani żadnych lokalnych konfiguracji. Nie kopiuj z VM żadnych
sekretów ani plików `.env*`. Instalator nie wymaga tokenów (repo jest publiczne).

## 2. Weryfikacja środowiska

Na Macu w katalogu workspace:

```bash
cd ~/projekty-opencode/braggly   # lub rzeczywista ścieżka workspace
pwd

python3 --version
gh auth status
tmux -V
codex --help       # potwierdź dostępność i składnię CLI Codex

python3 scripts/braggly-dispatch.py doctor --executor bra --offline
python3 scripts/braggly-dispatch.py repos --executor bra
```

Oczekiwane:

- `doctor --executor bra --offline`: `ok: true` (executor/environment/
  instructions/repositories PASS); środowisko Darwin, host Maca.
- `repos --executor bra`: oba repozytoria z właściwym `origin`
  (`kielak1/braggly`, `kielak1/braggly-frontend`), bieżącymi gałęziami i SHA.

Pełny `doctor --executor bra` (bez `--offline`) sprawdzi dodatkowo `gh auth
status`. Nie wypisuj tokenów w raportach.

## 3. Test składni uruchomienia Codexa

Wrapper `scripts/braggly-start.py` buduje polecenie:

```
codex --cd <workspace> <prompt>
```

(bez `--prompt`, gdy brak aktywnej dyspozycji: `codex --cd <workspace>`).
Ponieważ w VM nie ma `codex`, ta składnia nie została zweryfikowana na Macu.
Przed pierwszym użyciem sprawdź `codex --help`:

- jeśli `codex` przyjmuje pozycyjny prompt i `--cd <DIR>` (oczekiwane w
  standardowym CLI Codex), wrapper działa bez zmian;
- jeśli Twoja wersja `codex` wymaga innej składni, nie zgaduj — zgłoś blokadę i
  dostosuj `build_agent_command` w `scripts/braggly-start.py` (tylko w ramach
  zatwierdzonej dyspozycji organizacyjnej) lub ustaw `BRAGGLY_CODEX_BIN` na
  kompatybilny wrapper.

## 4. Instalacja aliasu `bra`

```bash
sh scripts/braggly-install-bra.sh --dry-run
# sprawdź wyświetlony blok markera i ścieżki

sh scripts/braggly-install-bra.sh
# domyślnie aktualizuje ~/.zshrc (albo plik z $ZDOTDIR)
# opcjonalnie: --rc <plik> --session bra --python python3 --codex <ścieżka>

source ~/.zshrc     # lub wskaż plik RC podany w --rc
type bra
```

Instalator:

- dopuszcza uruchomienie poza Maciem tylko z `--dry-run` (albo testowo z
  `--allow-non-mac`); właściwa instalacja wymaga `Darwin`,
- tworzy kopię zapasową istniejącego pliku RC (`*.bak.RRRRMMDDHHMMSS`),
- zarządza wyłącznie blokiem
  `# >>> Braggly Codex alias bra (BRA-001) >>>` … `# <<< ... <<<`,
- jest idempotentny i nie modyfikuje cudzych wpisów.

Funkcja `bra` w tmux przełącza do sesji `bra` (tworzy ją odłączoną i przełącza,
gdy jesteś w tmux, a sesji nie ma) albo poza tmux tworzy/dołącza sesję. W sesji
uruchamia:

```
python3 <workspace>/scripts/braggly-start.py --executor bra --hold-on-error
```

z opcjonalnym `BRAGGLY_CODEX_BIN`, jeśli podano `--codex`.

## 5. Weryfikacja aliasu bez angażowania zadania

1. Sprawdź, że nie ma aktywnej dyspozycji dla `bra` (tylko odczyt):
   `python3 scripts/braggly-dispatch.py status --executor bra`.
2. Uruchom `bra`. Oczekiwane: `Braggly: Brak aktywnej dyspozycji ... Otwieram
   agenta bez dyspozycji.` i zwykły Codex w sesji tmux `bra`. Zamknij Codexa
   (nie zostawiaj niepotrzebnej sesji).
3. Gdy właściciel utworzy zatwierdzony Issue z `executor:bra`, ponowne `bra`
   powinno wypisać `Braggly: pobrano dyspozycję ... Uruchamiam bra.` i otworzyć
   Codex z promptem handoffu. Sprawdź, że w `status --issue N` pojawił się
   komentarz przejęcia (`claim_id`, host Maca), etykieta `status:in-progress`, a
   Issue pozostało otwarte.

Jeżeli `codex --cd ... <prompt>` nie startuje lub nie przyjmuje promptu, sesja
pozostanie otwarta w powłoce (`--hold-on-error`), a Issue pozostanie
`in-progress` z claimem. Nie twórz nowego `claim_id`; zgłoś blokadę
właścicielowi. Po naprawie ponowne uruchomienie `bra` wznowi ten sam claim
(deterministyczny względem hosta).

## 6. DEV Codexa

DEV Codexa to `https://bragglydev.kielak.com` i
`https://bragglybackenddev.kielak.com`. Aktualizuj wyłącznie własne środowisko
DEV Maca według lokalnej procedury (bez ingerencji w PROD i bez dotykania usług
VM `braggly-lai-*`). W raporcie podaj użyte polecenia, wyniki testów oraz
health-checki HTTP; jeśli zmiana nie dotyczy DEV, wpisz jawnie
`NOT APPLICABLE` z powodem.

## 7. Ograniczenia i bezpieczeństwo

- Nie ujawniaj w Issue, raportach, logach ani promptach wartości `.env*`,
  `dev-secrets/*`, kluczy API ani tokenów. W raportach podawaj tylko nazwy
  plików i status.
- Nie commituj plików sekretów ani lokalnej konfiguracji DEV (`frontend/next.config.mjs`,
  `frontend/.env.local`).
- Nie wykonuj `git push`, `git rebase`, `git reset --hard`, `git clean`,
  `git stash` ani `git checkout` na inne gałęzie. Nie twórz PR ani nowych gałęzi.
- Issue zamyka wyłącznie właściciel po akceptacji.
- Testy protokołu wykonuj offline (`python3 -m unittest discover -s tests -v`);
  nie twórz testowych Issue na zdalnym repo bez zgody właściciela.
