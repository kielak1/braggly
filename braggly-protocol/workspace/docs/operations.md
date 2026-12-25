# Braggly — obsługa codzienna protokołu BRA-001

Dokument dla właściciela i wykonawców (`bra` — Codex / codex-ds na Macu,
`brao` — OpenCode na VM). Szczegóły kontraktu:
[`BRA-001-protocol.md`](BRA-001-protocol.md).
Instalacja/aktualizacja z GitHuba:
[`INSTALL-FROM-GITHUB.md`](INSTALL-FROM-GITHUB.md).
Instalacja na Macu: [`mac-codex-install.md`](mac-codex-install.md).

## 1. Skrót dla właściciela

1. Utwórz Issue z [`issue-template.md`](issue-template.md) w `kielak1/braggly`.
2. Ustaw etykiety: dokładnie jedna `executor:bra` albo `executor:brao` oraz
   dokładnie jedna `status:approved`. Upewnij się, że dla tego wykonawcy nie ma
   innej aktywnej dyspozycji.
3. Uruchom wykonawcę:
   - `bra` (Mac): wpisz `bra` w powłoce (istniejący alias otwiera sesję tmux w
     `~/projekty/braggly`), samodzielnie uruchom `codex` albo `codex-ds`, a w
     uruchomionym agencie wpisz `bra` jako całą wiadomość.
   - `brao` (VM): wpisz `brao` w powłoce (alias otwiera sesję z wrapperem
     auto-pull) albo uruchom `opencode` ręcznie i wpisz `brao` w promptcie.
   W obu przypadkach protokół pobiera i przejmuje dyspozycję i przekazuje
   handoff modelowi.
4. Poczekaj na raport wykonawcy (Issue → `status:review` albo `status:blocked`,
   komentarz z raportem, kopia w `reports/`).
5. Zweryfikuj wyniki i DEV. Jeśli akceptujesz — zamknij Issue. Zamknięcie Issue
   jest wyłącznie decyzją właściciela.
6. Po zamknięciu i ogłoszeniu zakończenia synchronizacji wykonawca może (jeśli
   istnieje taka potrzeba) wykonać bezpieczną aktualizację lokalnej gałęzi:
   `git fetch` + `git merge --ff-only` na czystym drzewie, bez nowych gałęzi i
   bez `reset --hard`/`stash`/`clean`.

Gdy Issue ma `status:blocked`, właściciel decyduje: poprawia warunki i ręcznie
przywraca `status:approved` (ten sam `claim_id` wznowi pracę), zamyka Issue albo
tworzy nową dyspozycję.

## 2. Skrót dla wykonawcy

- `bra` (Codex / codex-ds): alias `bra` tylko otwiera sesję tmux w workspace
  `~/projekty/braggly`; agenta uruchamia użytkownik. W agencie wpisz dokładnie
  `bra` — `AGENTS.md` nakazuje uruchomić `scripts/braggly-bra-trigger.py`, który
  pobiera/przejmuje dyspozycję i zwraca handoff. Brak aktywnej dyspozycji lub
  konflikt kończy się komunikatem `BRAGGLY BLOCKED` i zatrzymaniem pracy.
- `brao` (OpenCode): alias `brao` uruchamia sesję z wrapperem auto-pull; można
  też uruchomić `opencode` ręcznie i wpisać `brao` (trigger pluginu). Sposób
  pracy z OpenCode pozostaje bez zmian.
- Realizuj wyłącznie zakres z handoffu/Issue. Nie modyfikuj Issue, nie zamykaj go,
  nie zmieniaj etykiety wykonawcy, nie pushuj, nie twórz gałęzi/PR. Nie zmieniaj
  aliasu `bra`, plików RC ani konfiguracji dostawców modeli.
- Po zmianie kodu zaktualizuj i zweryfikuj własne DEV (albo wpisz jawnie
  `NOT APPLICABLE` z powodem).
- Opublikuj raport przez CLI (wzory poniżej). Wynik: Issue `status:review` lub
  `status:blocked`, komentarz z markerem i kopia w `reports/`.
- Jeżeli nie możesz wykonać zadania — zgłoś `blocked` zamiast udawać sukces.

W OpenCode wpisanie dokładnie `brao` w promptcie ponownie pobiera/wznawia
aktywną dyspozycję (plugin promptu). Nie jest to wymagane przy starcie aliasu,
który już wykonuje `pull`.

## 2a. Instalacja i aktualizacja protokołu z GitHuba

Protokół (instrukcje, skrypty, konfiguracja, dokumentacja, testy, szablony
Issue i raporty) jest wersjonowany w `kielak1/braggly` na istniejącej gałęzi
`lai-control` w katalogu `braggly-protocol/`. Instalacja i aktualizacja odbywa się z
zawartości GitHuba.

OpenCode (`brao`, VM Linux, workspace `~/projekty-opencode/braggly`):

```bash
ROOT="${BRAGGLY_ROOT:-$HOME/projekty-opencode/braggly}"
curl -fsSL https://raw.githubusercontent.com/kielak1/braggly/lai-control/braggly-protocol/install.py \
  | python3 - --root "$ROOT" --ref lai-control
```

Codex (`bra`, Mac Studio, workspace `~/projekty/braggly`):

```bash
ROOT="${BRAGGLY_ROOT:-$HOME/projekty/braggly}"
curl -fsSL https://raw.githubusercontent.com/kielak1/braggly/lai-control/braggly-protocol/install.py \
  | python3 - --root "$ROOT" --ref lai-control
```

Kolejne aktualizacje (lokalny instalator pobrany przy pierwszej instalacji):

```bash
python3 "$ROOT/scripts/braggly-protocol-install.py" --root "$ROOT" --dry-run
python3 "$ROOT/scripts/braggly-protocol-install.py" --root "$ROOT"
```

Skrypt aktualizuje wyłącznie pliki protokołu, zapisuje kopie zmienianych plików
w `.braggly/backups/protocol-<timestamp>/`, metadane wersji (SHA commita źródła)
w `.braggly/protocol-version.json` i nie dotyka kodu aplikacji, plików `.env*`,
`frontend/next.config.mjs`, `dev-secrets/`, aliasów powłoki, plików RC ani
konfiguracji dostawców modeli. Domyślny `--root` to na macOS
`~/projekty/braggly`, a na VM Linux `~/projekty-opencode/braggly`. Szczegółowe
opcje i weryfikacja: [`INSTALL-FROM-GITHUB.md`](INSTALL-FROM-GITHUB.md). Gałąź
`lai-control` jest gałęzią sterującą protokołu (fast-forward, bez force); `prod`,
`main` i `dev` pozostają nietknięte.

## 3. Komendy diagnostyczne (tylko odczyt)

```bash
cd /home/tadek.guest/projekty-opencode/braggly   # VM; na Macu: cd ~/projekty/braggly

# środowisko, instrukcje, repozytoria (bez sieci)
python3 scripts/braggly-dispatch.py doctor --executor brao --offline

# pełna diagnostyka (sprawdza gh auth; nie wypisuje tokenów)
python3 scripts/braggly-dispatch.py doctor --executor brao

# otwarte Issue wykonawcy / stan Issue / walidacja kontraktu
python3 scripts/braggly-dispatch.py list --executor brao
python3 scripts/braggly-dispatch.py status --issue N
python3 scripts/braggly-dispatch.py validate --issue N

# aktywna dyspozycja (bez claimu)
python3 scripts/braggly-dispatch.py find-active --executor brao

# gałęzie, SHA, upstream, zmiany obu repozytoriów
python3 scripts/braggly-dispatch.py repos --executor brao

# plan synchronizacji zaakceptowanego kodu (odczytowy, bez mutacji)
python3 scripts/braggly-sync.py --executor brao --repo all
python3 scripts/braggly-sync.py --executor brao --check-dev
```

Dla Codexa na Macu analogicznie z `--executor bra` (w katalogu
`~/projekty/braggly`).

## 4. Uruchamianie wykonawców

### `brao` — OpenCode w VM (bez zmian)

Po instalacji aliasu:

```bash
brao
```

- Poza tmux: tworzy/dołącza sesję `brao` i uruchamia wrapper.
- W tmux: przełącza do sesji `brao`; jeśli jej nie ma, tworzy ją odłączoną i
  przełącza.
- Wrapper: preflight → `pull` → `opencode --standalone --prompt <handoff>`
  (albo bez promptu, gdy brak aktywnej dyspozycji).
- Błąd/konflikt: komunikat `BRAGGLY BLOCKED`, brak promptu dla modelu, otwarta
  powłoka w sesji tmux (napraw przyczynę i uruchom alias ponownie).
- Alternatywnie: uruchomienie `opencode` ręcznie w workspace i wpisanie
  dokładnie `brao` w promptcie wywołuje pasywny plugin
  `.opencode/plugins/braggly-dispatch` → `scripts/braggly-brao-trigger.py`
  (pobranie/wznowienie dyspozycji). Ta ścieżka działa niezależnie od aliasu.

Ważne: sesja tmux `brao` utworzona przed instalacją aliasu działa dalej ze
starym poleceniem i nie wykona automatycznego `pull`. Po zakończeniu bieżącej
pracy zamknij ją świadomie (nie zabijaj aktywnej sesji w trakcie pracy), aby
kolejne uruchomienie `brao` korzystało z wrappera startowego. Instalator nie
zatrzymuje istniejących sesji. Zmiany w protokole dla `bra` nie zmieniają tego
mechanizmu ani konfiguracji dostawców modeli OpenCode.

Ponowna instalacja aliasu (idempotentna, z kopią zapasową RC):

```bash
sh scripts/braggly-install-brao-alias.sh --dry-run
sh scripts/braggly-install-brao-alias.sh
source ~/.bashrc   # lub ~/.zshrc
type brao
```

Instalator modyfikuje wyłącznie własny blok markera
`# >>> Braggly OpenCode alias brao (BRA-001) >>>` … `# <<< ... <<<` w istniejących
plikach RC; nie nadpisuje innych aliasów. Domyślnie aktualizuje istniejące
`~/.bashrc` i `~/.zshrc`.

### `bra` — Codex / codex-ds na Mac Studio

Instalacja i weryfikacja na Macu: [`mac-codex-install.md`](mac-codex-install.md).

1. W powłoce wpisz `bra`. Istniejący alias użytkownika
   `alias bra='tmux new-session -A -s bra -c "$HOME/projekty/braggly"'`
   pozostaje niezmieniony i otwiera/wznawia sesję tmux `bra` w
   `~/projekty/braggly`.
2. W sesji uruchom samodzielnie `codex` albo `codex-ds` (wybór dostawcy modelu
   należy do użytkownika; protokół nie narzuca binarki ani nie zmienia
   konfiguracji dostawców).
3. W uruchomionym agencie wpisz jako całą wiadomość `bra`. Agent stosuje
   `AGENTS.md` i uruchamia:

   ```bash
   python3 scripts/braggly-bra-trigger.py --root "$PWD" --message bra
   ```

   Wyzwalacz pobiera/przejmuje dyspozycję `executor:bra` i zwraca JSON z
   handoffem (`prompt`); agent wykonuje wyłącznie ten zakres i publikuje raport
   przez `scripts/braggly-dispatch.py report`.
4. Brak aktywnej dyspozycji, konflikt lub błąd walidacji → wyzwalacz kończy się
   niezerowym kodem i komunikatem `BRAGGLY BLOCKED`; agent zatrzymuje się bez
   wykonywania zmian.

`scripts/braggly-install-bra.sh` jest wyłącznie weryfikatorem plików protokołu
(`--root`, opcjonalnie `--dry-run`). Nie instaluje ani nie modyfikuje aliasu
`bra`, plików RC, tmux ani konfiguracji `codex`/`codex-ds`. Jeżeli wcześniejsza
wersja protokołu dodała blok markera `# >>> Braggly Codex alias bra (BRA-001) >>>`,
usuń go ręcznie, aby przywrócić alias użytkownika.

## 5. Raportowanie

Przykład raportu zakończonego (`reported`):

```bash
python3 scripts/braggly-dispatch.py report \
  --issue 123 \
  --state reported \
  --claim-id BRAO-CLAIM-0123456789abcdef01234567 \
  --executor brao \
  --results "pytest -q: 42 passed; npm run lint: OK; npm run build: OK" \
  --dev-check "Frontend https://braggly-lai.kielak.com/ HTTP 200; backend https://bragglybackend-lai.kielak.com/ HTTP 403 (oczekiwane bez auth); usługi aktywne; logi bez błędów krytycznych" \
  --commit-backend <40-znakowy-SHA> \
  --commit-frontend <40-znakowy-SHA>
```

Dla wieloliniowych treści użyj plików (poza śledzonymi repo, bez sekretów):

```bash
python3 scripts/braggly-dispatch.py report \
  --issue 123 --state reported \
  --claim-id BRAO-CLAIM-... --executor brao \
  --results-file /tmp/braggly-results.txt \
  --dev-check-file /tmp/braggly-dev.txt \
  --note-file /tmp/braggly-note.txt
```

Blokada:

```bash
python3 scripts/braggly-dispatch.py report \
  --issue 123 \
  --state blocked \
  --claim-id BRAO-CLAIM-... \
  --executor brao \
  --note "Brak dostępu do wymaganej usługi; potrzebna decyzja właściciela."
```

Wymagania:

- `reported`: niepuste `--results` i `--dev-check` (jeśli DEV nie dotyczy:
  `NOT APPLICABLE — <powód>`).
- `blocked`: niepuste `--note`.
- `--commit-backend`/`--commit-frontend` to pełne 40-znakowe SHA istniejące w
  historii bieżącego `HEAD` odpowiedniego repo; pomiń, jeśli brak nowego commitu.
- Nie podawaj wartości sekretów w `--results`, `--dev-check`, `--note` ani w
  plikach pomocniczych. W raporcie DEV podawaj adresy/statusy HTTP i nazwy
  plików, nigdy zawartość `.env*` ani klucze.

CLI zapisze lokalną kopię w `reports/YYYY-MM-DD-<dispatch_id>-issue-<N>.md`,
opublikuje komentarz w Issue i ustawi `status:review`/`status:blocked`. Issue
pozostanie otwarte. Ponowne wywołanie z tym samym stanem jest idempotentne.

## 6. DEV — aktualizacja i weryfikacja przez `brao`

Tylko w ramach dyspozycji i tylko własne usługi:

```bash
sudo systemctl restart braggly-lai-frontend.service
sudo systemctl restart braggly-lai-backend.service
sudo systemctl status braggly-lai-frontend.service braggly-lai-backend.service --no-pager
journalctl -u braggly-lai-frontend.service -n 100 --no-pager
journalctl -u braggly-lai-backend.service -n 100 --no-pager

curl -sS -o /dev/null -w '%{http_code}\n' https://braggly-lai.kielak.com/
curl -sS -o /dev/null -w '%{http_code}\n' https://bragglybackend-lai.kielak.com/
```

Oczekiwane: frontend HTTP 200; backend bez uwierzytelnienia HTTP 403 (to
normalne). Nie modyfikuj `bragglydev`/`bragglybackenddev`, PROD ani `local-ai-platform`.
Nie uruchamiaj `git clean`, `git reset --hard`, `git stash`, `git rebase`,
`git checkout` na inną gałąź, `git push`; nie twórz PR ani gałęzi. Chroń
`frontend/next.config.mjs`, `frontend/.env.local`, `frontend/src/styles/globals.css`,
`dev-secrets/` i istniejące stashe Git.

## 7. Rozwiązywanie sytuacji

| Objaw | Znaczenie / działanie |
|---|---|
| `Brak aktywnej dyspozycji` w aliasie `brao` | alias otwiera zwykłego agenta bez zadania; poczekaj na Issue właściciela |
| `BRAGGLY BLOCKED: Brak aktywnej dyspozycji` w wyzwalaczu `bra` | agent nie wykonuje zmian; poczekaj na Issue właściciela i wpisz `bra` ponownie |
| `CONFLICT: ...` / kod 2 | konflikt claimu, statusu lub digestu; nie obchodź — zgłoś właścicielowi |
| `Issue ... jest zamknięte` | właściciel zamknął Issue; nie wznawiaj, nie modyfikuj |
| `AmbiguousDispatchError` | więcej niż jedna aktywna dyspozycja wykonawcy; właściciel zostawia jedną |
| `Treść dyspozycji ... zmieniła się po przejęciu` | właściciel zmienił Issue po claimie; stop i decyzja właściciela |
| `BRAGGLY BLOCKED` przy starcie `brao` | preflight/pull nie przeszedł; napraw środowisko/konflikt i uruchom alias ponownie |
| `braggly-sync.py` kod `2` / `blocked: true` | plan zablokowany (konflikt, nieznany lokalny kod, sekret, plik chroniony, rozbieżna historia, PROD bez zgody); nie obchodź blokady, zgłoś właścicielowi |
| `PROD_CONSENT_REQUIRED` / `PROD_APPLY_FORBIDDEN` | brak osobnej zgody właściciela na PROD albo próba apply w trybie PROD; mechanizm nie zmienia PROD i nie wdraża |
| `protocol.update_available: true` | protokół na `lai-control` jest nowszy; zaktualizuj przez `scripts/braggly-protocol-install.py --ref lai-control` oddzielnie od synchronizacji aplikacji |
| `opencode` nie widzi pluginu | sprawdź `.opencode/opencode.jsonc` (absolutna ścieżka) i `OPENCODE_CONFIG`; nie testuj promptem modelu bez dyspozycji |
| Codex/codex-ds nie reaguje na `bra` | sprawdź, czy pracujesz w `~/projekty/braggly` z `AGENTS.md` i czy wpisano dokładnie `bra`; uruchom ręcznie `python3 scripts/braggly-bra-trigger.py --root "$PWD" --message bra` tylko do diagnostyki, bez omijania protokołu |

## 8. Synchronizacja zaakceptowanego kodu (mechanizm lokalny)

1. Wykonawca publikuje raport; Issue pozostaje otwarte (`status:review`).
2. Właściciel weryfikuje i zamyka Issue po akceptacji; do zamknięcia Issue nie
   synchronizujemy kodu z innymi środowiskami.
3. Po akceptacji właściciel decyduje o przeniesieniu commitów (SHA z raportu) do
   właściwej gałęzi wydawniczej/środowiska według swojej procedury.
4. Przed kolejnym zadaniem aplikacyjnym wykonawca samodzielnie uruchamia plan:
   `python3 scripts/braggly-sync.py --executor <bra|brao> --repo all`
   (opcjonalnie `--fetch` tylko za zgodą dyspozycji). Plan jest odczytowy i
   pokazuje źródła (`backend origin/prod`, `frontend origin/main`), SHA,
   klasyfikację commitów protokołu, stan plików chronionych/stashy, DEV URL/SHA
   oraz `protocol.update_available`. `--apply` wykonuje wyłącznie lokalną
   operację, tylko gdy plan nie jest zablokowany i dyspozycja na to pozwala.
5. Blokady (kod `2`) bez utraty danych: rozbieżne historie bez wspólnego
   przodka, lokalne commity poza ścieżkami protokołu, nieznane lokalne zmiany
   lub pliki nieśledzone, zmiany staged, modyfikacje sekretów, zmiany źródła w
   chronionych ścieżkach (`next.config.mjs`, `src/styles/globals.css`,
   `.env.local`) lub sekretach, konflikty scalenia, operacja Git w toku, zmiana
   `dev-secrets/`, plików chronionych lub stashy. Zablokowanego planu nie
   obchodź — zgłoś blokadę/wyjaśnij stan z właścicielem.
6. Protokół aktualizuj oddzielnie przez `scripts/braggly-protocol-install.py`
   (`--ref lai-control`); nigdy nie mieszaj commitów protokołu z kodem aplikacji.
7. PROD wymaga osobnej zgody właściciela: `--mode prod` bez
   `--owner-consent-prod BRA-...` → blokada `PROD_CONSENT_REQUIRED`; `--apply`
   w trybie PROD → `PROD_APPLY_FORBIDDEN`. Mechanizm nie pushuje i nie wdraża;
   zmiany PROD pozostają wyłącznie decyzją i procedurą właściciela.
8. Każdy wykonawca raportuje własne DEV (URL + SHA), np. przez wynik
   `dev.reported` i `report_summary(result)`; nie dotyka DEV ani repozytoriów
   drugiego wykonawcy. Bez `reset --hard`, `stash`, `clean`, `rebase`,
   `checkout` na inną gałąź, `push` i bez PR.

## 9. Testy protokołu

```bash
cd /home/tadek.guest/projekty-opencode/braggly   # VM; na Macu: cd ~/projekty/braggly
python3 -m unittest discover -s tests -v
```

Testy są w pełni offline: fałszywe API GitHub, tymczasowe repozytoria Git,
tymczasowe pliki RC; nie zapisują zdalnych Issues i nie uruchamiają modeli.
Testy synchronizacji (`SyncTests`) używają wyłącznie izolowanych tymczasowych
repozytoriów Git (bez rzeczywistych checkoutów `backend/`/`frontend/`) i
sprawdzają m.in. obu wykonawców, rozbieżne historie, zmiany lokalne, pliki
chronione, sekrety, stashe, konflikty, aktualizację protokołu i brak zgody na
PROD.
Test ładowania pluginu OpenCode (bez promptu i modelu):

```bash
env OPENCODE_CONFIG="$HOME/.config/lai-native-dev/opencode.json" \
  OPENCODE_DISABLE_AUTOUPDATE=true \
  opencode --standalone --print-logs --log-level debug plugin list
```

W logu powinno pojawić się `loading plugin` dla
`.opencode/plugins/braggly-dispatch`. `plugin list` może wypisać `No plugins
found` — dla lokalnego pluginu liczy się zdarzenie `loading plugin` bez błędu.
Nie uruchamiaj tego testu z prawdziwym promptem w aktywnej sesji bez dyspozycji.
