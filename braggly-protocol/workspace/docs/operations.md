# Braggly — obsługa codzienna protokołu BRA-001

Dokument dla właściciela i wykonawców (`bra` — Codex na Macu, `brao` — OpenCode
na VM). Szczegóły kontraktu: [`BRA-001-protocol.md`](BRA-001-protocol.md).
Instalacja/aktualizacja z GitHuba: [`INSTALL-FROM-GITHUB.md`](INSTALL-FROM-GITHUB.md).
Instalacja na Macu: [`mac-codex-install.md`](mac-codex-install.md).

## 1. Skrót dla właściciela

1. Utwórz Issue z [`issue-template.md`](issue-template.md) w `kielak1/braggly`.
2. Ustaw etykiety: dokładnie jedna `executor:bra` albo `executor:brao` oraz
   dokładnie jedna `status:approved`. Upewnij się, że dla tego wykonawcy nie ma
   innej aktywnej dyspozycji.
3. Uruchom alias właściwego wykonawcy (`brao` w VM albo `bra` na Macu). Alias
   wykona preflight, pobierze i przejmie dyspozycję, a następnie otworzy agenta z
   gotowym promptem.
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

- Uruchom alias `brao` (VM) albo `bra` (Mac). Przy braku aktywnej dyspozycji
  otworzy się zwykły agent bez zadania. Przy błędzie protokołu/konflikcie alias
  wypisze `BRAGGLY BLOCKED: ...` i nie przekaże zakresu modelowi.
- Realizuj wyłącznie zakres z handoffu/Issue. Nie modyfikuj Issue, nie zamykaj go,
  nie zmieniaj etykiety wykonawcy, nie pushuj, nie twórz gałęzi/PR.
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
Issue i raport wdrożeniowy) jest wersjonowany w `kielak1/braggly` na istniejącej
gałęzi `testy` w katalogu `braggly-protocol/`. Instalacja i aktualizacja na obu
maszynach odbywa się z zawartości GitHuba:

```bash
ROOT="${BRAGGLY_ROOT:-$HOME/projekty-opencode/braggly}"
curl -fsSL https://raw.githubusercontent.com/kielak1/braggly/testy/braggly-protocol/install.py \
  | python3 - --root "$ROOT" --ref testy

# kolejne aktualizacje (lokalny instalator pobrany przy pierwszej instalacji):
python3 "$ROOT/scripts/braggly-protocol-install.py" --root "$ROOT" --dry-run
python3 "$ROOT/scripts/braggly-protocol-install.py" --root "$ROOT"
```

Skrypt aktualizuje wyłącznie pliki protokołu, zapisuje kopie zmienianych plików
w `.braggly/backups/protocol-<timestamp>/`, metadane wersji (SHA commita źródła)
w `.braggly/protocol-version.json` i nie dotyka kodu aplikacji, plików `.env*`,
`frontend/next.config.mjs`, `dev-secrets/` ani plików RC. Szczegółowe opcje i
weryfikacja: [`INSTALL-FROM-GITHUB.md`](INSTALL-FROM-GITHUB.md). Gałąź `testy`
jest istniejącą gałęzią testową (fast-forward, bez force); `prod`, `main` i
`dev` pozostają nietknięte, a szczegóły wyboru i weryfikacji braku wdrożenia
produkcyjnego opisuje `INSTALL-FROM-GITHUB.md`.

## 3. Komendy diagnostyczne (tylko odczyt)

```bash
cd /home/tadek.guest/projekty-opencode/braggly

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
```

Dla Codexa na Macu analogicznie z `--executor bra`.

## 4. Uruchamianie aliasów

### `brao` — OpenCode w VM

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

Ważne: sesja tmux `brao` utworzona przed instalacją aliasu działa dalej ze
starym poleceniem i nie wykona automatycznego `pull`. Po zakończeniu bieżącej
pracy zamknij ją świadomie (nie zabijaj aktywnej sesji w trakcie pracy), aby
kolejne uruchomienie `brao` korzystało z wrappera startowego. Instalator nie
zatrzymuje istniejących sesji.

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

### `bra` — Codex na Mac Studio

Instalacja i test na Macu: [`mac-codex-install.md`](mac-codex-install.md).
Uruchomienie po instalacji: `bra` (sesja tmux `bra`).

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
`frontend/next.config.mjs` i `frontend/.env.local`.

## 7. Rozwiązywanie sytuacji

| Objaw | Znaczenie / działanie |
|---|---|
| `Brak aktywnej dyspozycji` w aliasie | alias otwiera zwykłego agenta bez zadania; poczekaj na Issue właściciela |
| `CONFLICT: ...` / kod 2 | konflikt claimu, statusu lub digestu; nie obchodź — zgłoś właścicielowi |
| `Issue ... jest zamknięte` | właściciel zamknął Issue; nie wznawiaj, nie modyfikuj |
| `AmbiguousDispatchError` | więcej niż jedna aktywna dyspozycja wykonawcy; właściciel zostawia jedną |
| `Treść dyspozycji ... zmieniła się po przejęciu` | właściciel zmienił Issue po claimie; stop i decyzja właściciela |
| `BRAGGLY BLOCKED` przy starcie | preflight/pull nie przeszedł; napraw środowisko/konflikt i uruchom alias ponownie |
| `opencode` nie widzi pluginu | sprawdź `.opencode/opencode.jsonc` (absolutna ścieżka) i `OPENCODE_CONFIG`; nie testuj promptem modelu bez dyspozycji |

## 8. Synchronizacja po akceptacji

1. Wykonawca publikuje raport; Issue pozostaje otwarte (`status:review`).
2. Właściciel weryfikuje i zamyka Issue po akceptacji.
3. Do zamknięcia Issue wykonawca nie synchronizuje kodu z innymi środowiskami.
4. Po akceptacji właściciel decyduje o przeniesieniu commitów (SHA z raportu) do
   właściwej gałęzi wydawniczej/środowiska według swojej procedury.
5. Po ogłoszeniu zakończenia synchronizacji wykonawca może zaktualizować lokalną
   gałąź wyłącznie przez `git fetch` + `git merge --ff-only`, na czystym drzewie
   (poza chronionymi plikami DEV) i bez tworzenia nowej gałęzi. Rozbieżność,
   brudne drzewo lub konflikt → stop i blokada; bez `reset --hard`/`stash`/`clean`.

## 9. Testy protokołu

```bash
cd /home/tadek.guest/projekty-opencode/braggly
python3 -m unittest discover -s tests -v
```

Testy są w pełni offline: fałszywe API GitHub, tymczasowe repozytoria Git,
tymczasowe pliki RC; nie zapisują zdalnych Issues i nie uruchamiają modeli.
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
