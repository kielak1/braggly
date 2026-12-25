# Braggly — instalacja i weryfikacja wykonawcy `bra` (Codex / codex-ds na Mac Studio)

**Uwaga:** VM `lai-agent`, na której utworzono protokół, nie ma dostępu do Maca
(brak `/Users`, brak `limactl`, brak SSH do hosta). Poniższa procedura jest
przygotowana do wykonania na Macu przez właściciela; jej uruchomienie na Macu
jest oznaczone w raporcie jako `NOT RUN`.

Nie modyfikuj `local-ai-platform` ani centralnego mechanizmu LAI. Nie zmieniaj
usług OpenCode na VM (`braggly-lai-*`) ani sesji `brao`. Nie ingeruj w PROD.

## 1. Sposób pracy z Codexem na Macu

Na Macu obowiązuje istniejący, zarządzany przez właściciela alias powłoki:

```bash
alias bra='tmux new-session -A -s bra -c "$HOME/projekty/braggly"'
```

**Alias `bra` pozostaje niezmieniony.** Protokół BRA-001 nie zastępuje go, nie
tworzy własnej funkcji `bra`, nie modyfikuje plików RC ani konfiguracji tmux.
Alias służy wyłącznie do wejścia lub wznowienia sesji tmux w rzeczywistym
workspace Codexa `~/projekty/braggly`.

Przepływ pracy:

1. W powłoce wpisz `bra` — wejdziesz do sesji tmux `bra` w katalogu
   `~/projekty/braggly`.
2. W sesji **samodzielnie** uruchom `codex` albo `codex-ds` (zależnie od
   wybranego dostawcy modelu). Protokół nie narzuca binarki, nie uruchamia
   agenta za użytkownika i nie modyfikuje konfiguracji dostawców modeli.
3. W uruchomionym agencie wpisz jako całą wiadomość dokładnie `bra`. Agent
   stosuje `AGENTS.md` i uruchamia wyzwalacz:

   ```bash
   python3 scripts/braggly-bra-trigger.py --root "$PWD" --message bra
   ```

   Wyzwalacz pobiera jedyną aktywną dyspozycję `executor:bra` z GitHub Issues,
   przejmuje ją (lub wznawia własny claim) i zwraca zweryfikowany handoff.
   Agent wykonuje wyłącznie tę dyspozycję, a po pracy publikuje raport przez
   `scripts/braggly-dispatch.py report`.

Protokół działa niezależnie od dostawcy modelu: wyzwalacz jest zwykłym
skryptem Pythona wywoływanym przez agenta, bez zależności od `codex`,
`codex-ds`, ich profili, kluczy API ani dostawcy modelu.

## 2. Wymagania na Macu

- Workspace Braggly na Macu: `~/projekty/braggly` (z katalogami `backend/` i
  `frontend/`). Potwierdź przez `pwd` po wejściu aliasem `bra`.
- Pliki protokołu są wersjonowane w `kielak1/braggly` na gałęzi `testy`
  (`braggly-protocol/`) i instalowane na Macu z GitHuba — bez ręcznego
  kopiowania z VM:
  ```bash
  ROOT="${BRAGGLY_ROOT:-$HOME/projekty/braggly}"
  curl -fsSL https://raw.githubusercontent.com/kielak1/braggly/testy/braggly-protocol/install.py \
    | python3 - --root "$ROOT" --ref testy
  ```
  Domyślny workspace instalatora na macOS to `~/projekty/braggly`; można też
  jawnie ustawić `BRAGGLY_ROOT` lub `--root`. Instalator zapisuje `AGENTS.md`,
  `AGENTS.opencode.md`, `config/braggly-protocol.json`,
  `scripts/braggly-*.py` (w tym wyzwalacz `scripts/braggly-bra-trigger.py`),
  `scripts/braggly-install-bra.sh`, `docs/`, `tests/`, `reports/` i plugin
  OpenCode. Szczegóły: [`INSTALL-FROM-GITHUB.md`](INSTALL-FROM-GITHUB.md).
- Aktualizacja protokołu w przyszłości:
  `python3 "$ROOT/scripts/braggly-protocol-install.py" --root "$ROOT"`.
- `python3` (z modułami standardowymi), `git`, `gh` zalogowany z dostępem do
  `kielak1/braggly`, `tmux` oraz wybrany przez użytkownika agent `codex` albo
  `codex-ds` w `PATH` (protokół nie wymaga konkretnego z nich).
- Istniejące lokalne gałęzie robocze w `backend/` i `frontend/`; nie twórz
  nowych gałęzi. `branch` dla `bra` w config jest `null` — protokół nie wymusza
  nazwy gałęzi, ale zapisze ją w komentarzu przejęcia i raporcie. Jeśli
  właściciel chce sztywnej walidacji gałęzi, może ustawić `branch` w config po
  potwierdzeniu nazwy (decyzja właściciela).

Instalator z GitHuba **nie nadpisuje** lokalnych plików DEV Maca:
`frontend/next.config.mjs`, `frontend/.env.local`, plików `backend/.env*`,
`dev-secrets/*` ani żadnych lokalnych konfiguracji. Nie kopiuj z VM żadnych
sekretów ani plików `.env*`. Instalator nie wymaga tokenów (repo jest publiczne),
nie dotyka aliasu `bra`, plików RC ani konfiguracji dostawców modeli.

## 3. Weryfikacja środowiska

Na Macu w katalogu workspace:

```bash
cd ~/projekty/braggly
pwd

python3 --version
gh auth status
tmux -V
codex --help       # albo: codex-ds --help (zależnie od wybranego agenta)

python3 scripts/braggly-dispatch.py doctor --executor bra --offline
python3 scripts/braggly-dispatch.py repos --executor bra
sh scripts/braggly-install-bra.sh --root "$PWD"
```

Oczekiwane:

- `doctor --executor bra --offline`: `ok: true` (executor/environment/
  instructions/repositories PASS); środowisko Darwin, host Maca, workspace
  `~/projekty/braggly` z configu.
- `braggly-install-bra.sh`: potwierdza obecność plików protokołu i wyzwalacza
  `scripts/braggly-bra-trigger.py`; nie zapisuje żadnych plików, nie zmienia
  aliasu `bra`, RC ani konfiguracji dostawców modeli.
- `repos --executor bra`: oba repozytoria z właściwym `origin`
  (`kielak1/braggly`, `kielak1/braggly-frontend`), bieżącymi gałęziami i SHA.

Pełny `doctor --executor bra` (bez `--offline`) sprawdzi dodatkowo `gh auth
status`. Nie wypisuj tokenów w raportach.

## 4. Zachowanie dotychczasowego aliasu i brak ingerencji w dostawców

- Nie uruchamiaj żadnej instalacji aliasu `bra`. Jeśli wcześniejsza wersja
  protokołu dodała do `~/.zshrc` blok markera
  `# >>> Braggly Codex alias bra (BRA-001) >>>`, usuń go ręcznie lub przywróć
  kopię zapasową `*.bak.*` — alias musi pozostać w postaci:

  ```bash
  alias bra='tmux new-session -A -s bra -c "$HOME/projekty/braggly"'
  ```

  Protokół nie zarządza już tym aliasem. `scripts/braggly-install-bra.sh`
  pełni wyłącznie funkcję weryfikatora (opcje `--root`, `--dry-run`) i nigdy
  nie modyfikuje plików RC.
- Nie modyfikuj konfiguracji dostawców modeli (`codex`, `codex-ds`, ich
  profili, kluczy API ani zmiennych dostawcy). Wybór agenta i modelu należy do
  użytkownika; protokół nie uruchamia `codex`/`codex-ds` i nie wywołuje
  wrappera `scripts/braggly-start.py` dla `bra` (wrapper obsługuje wyłącznie
  `brao`/OpenCode).

## 5. Weryfikacja wyzwalacza bez angażowania zadania

1. Sprawdź, że nie ma aktywnej dyspozycji dla `bra` (tylko odczyt):
   `python3 scripts/braggly-dispatch.py status --executor bra`.
2. W sesji `bra` uruchom `codex` albo `codex-ds` i wpisz `bra`. Przy braku
   aktywnej dyspozycji wyzwalacz kończy się kodem 1 i komunikatem
   `BRAGGLY BLOCKED: Brak aktywnej dyspozycji ...`; agent nie powinien wykonać
   żadnych zmian.
3. Gdy właściciel utworzy zatwierdzony Issue z `executor:bra`, wpisz `bra` w
   agencie. Wyzwalacz powinien wypisać JSON z `"matched": true`, `dispatch_id`,
   `claim_id` i `prompt`. Sprawdź, że w `status --issue N` pojawił się komentarz
   przejęcia (`claim_id`, host Maca), etykieta `status:in-progress`, a Issue
   pozostało otwarte.

Jeżeli wyzwalacz zgłosi błąd, agent zatrzymuje się przed wykonaniem zmian.
Issue pozostaje `in-progress` z claimem (jeśli został już przejęty); nie twórz
nowego `claim_id` ani nie obchodź konfliktu — zgłoś blokadę właścicielowi.
Ponowne wpisanie `bra` na tym samym hoście wznowi ten sam claim.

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
- Nie commituj plików sekretów ani lokalnej konfiguracji DEV
  (`frontend/next.config.mjs`, `frontend/.env.local`).
- Nie wykonuj `git push`, `git rebase`, `git reset --hard`, `git clean`,
  `git stash` ani `git checkout` na inne gałęzie. Nie twórz PR ani nowych gałęzi.
- Issue zamyka wyłącznie właściciel po akceptacji.
- Testy protokołu wykonuj offline (`python3 -m unittest discover -s tests -v`);
  nie twórz testowych Issue na zdalnym repo bez zgody właściciela.
