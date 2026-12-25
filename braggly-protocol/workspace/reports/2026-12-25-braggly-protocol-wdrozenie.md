# Braggly — wdrożenie protokołu komunikacyjnego BRA-001

**Data:** 2026-12-25  \
**Wykonawca wdrożenia:** OpenCode (`brao`, VM `lima-lai-agent`)  \
**Centrum dyspozycji i raportów:** GitHub Issues `kielak1/braggly`  \
**Status:** wdrożone i zweryfikowane dla `brao` (VM); opublikowane w `kielak1/braggly` na gałęzi `testy` w katalogu `braggly-protocol/` (commity `3930ee5`, `549186d` i commit raportowy na końcu gałęzi); przygotowane do instalacji z GitHuba na Macu dla `bra` (Codex / codex-ds). **Korekta mechanizmu uruchamiania Codexa z 2026-12-25:** alias `bra` pozostaje aliasem użytkownika (tylko tmux w `~/projekty/braggly`), agent jest uruchamiany ręcznie (`codex`/`codex-ds`), a dyspozycję pobiera wyzwalacz `bra` w agencie — szczegóły w [`2026-12-25-braggly-codex-trigger-fix.md`](2026-12-25-braggly-codex-trigger-fix.md).  
**Publikacja:** [`braggly-protocol/` na gałęzi `testy`](https://github.com/kielak1/braggly/tree/testy/braggly-protocol)  \
**Commit dystrybucji:** `3930ee5c89c93563fcacaaddf6af0c1da83f5eec` (poprawka instalatora: `549186d3699dae439c37769922980229eceb05db`)  \
**Raport w repo:** [`braggly-protocol/workspace/reports/2026-12-25-braggly-protocol-wdrozenie.md`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/reports/2026-12-25-braggly-protocol-wdrozenie.md)

## 1. Opis wdrożonego protokołu

Protokół BRA-001 zastępuje wcześniejszy mechanizm LAI/Harcownik/Bankman jako
centrum dyspozycji i raportów, wykorzystując GitHub Issues w `kielak1/braggly`.

- **Dyspozycja** to Issue z jednym blokiem JSON ```` ```braggly-dispatch ````
  (schemat `braggly-dispatch-v1`): `dispatch_id`, `executor`, `owner_approved`,
  `repos`, `scope`, `acceptance`, `permissions`, opcjonalnie `base_branch`.
- **Wykonawca** jest wskazany jednoznacznie: etykieta `executor:bra`
  (Codex / Mac Studio) albo `executor:brao` (OpenCode / VM) oraz pole
  `executor` w JSON muszą być zgodne. Issue dla jednego wykonawcy może mieć
  najwyżej jedną aktywną dyspozycję.
- **Maszyna stanów** opiera się na dokładnie jednej etykiecie statusu:
  `status:approved` → `status:in-progress` → `status:review` albo
  `status:blocked`. Właściciel zatwierdza (`owner_approved: true`,
  `status:approved`), odbiera raport i zamyka Issue. Wykonawca nigdy nie zamyka
  Issue i nie zmienia treści Issue ani etykiety wykonawcy.
- **Pobieranie po starcie aliasu:** alias `brao`/`bra` otwiera lub wznawia sesję
  tmux i uruchamia `scripts/braggly-start.py` (preflight → `pull` → start
  agenta z promptem handoffu albo bez zadania, gdy brak dyspozycji). Błąd lub
  konflikt zatrzymuje start bez przekazania zakresu modelowi.
- **Claim i konflikt:** deterministyczny `claim_id` z hosta, komentarz z ukrytym
  markerem (digest dyspozycji, SHA obu repo, host), lokalny `flock`, weryfikacja
  odczytem po zapisie, wykrywanie równoległych claimów i zmiany treści Issue po
  przejęciu. Brak transakcyjnego CAS w GitHub Issues API jest jawnie
  udokumentowany jako ograniczenie gwarancji.
- **Trigger promptu `brao`:** pasywny plugin OpenCode
  `.opencode/plugins/braggly-dispatch/index.ts` reaguje wyłącznie na prompt
  równy dokładnie `brao` i wywołuje `scripts/braggly-brao-trigger.py`
  (ponowny `pull`/wznowienie claimu).
- **Raport:** `report` publikuje komentarz z markerem w Issue, zapisuje kopię
  atomowo w `reports/YYYY-MM-DD-<dispatch_id>-issue-<N>.md`, zmienia etykietę na
  `status:review`/`status:blocked`, jest idempotentny i nigdy nie zamyka Issue.
  Raport zawiera SHA i zmiany obu repozytoriów od przejęcia, wyniki testów,
  weryfikację DEV i uwagi; nie ujawnia zawartości plików sekretów (tylko nazwy).
- **DEV:** każdy wykonawca samodzielnie aktualizuje i weryfikuje wyłącznie własne
  środowisko (`brao`: `braggly-lai-*`, porty 4001/8092; `bra`: `bragglydev` /
  `bragglybackenddev`). Wynik weryfikacji DEV jest obowiązkowy w raporcie (albo
  jawnie `NOT APPLICABLE` z powodem).
- **Synchronizacja:** po akceptacji i zamknięciu Issue przez właściciela oraz
  ogłoszeniu zakończenia synchronizacji dozwolone jest wyłącznie bezpieczne
  `git fetch` + `git merge --ff-only` na czystym drzewie (poza chronionymi
  plikami DEV), bez nowych gałęzi, `reset --hard`, `stash`, `clean`, `rebase`,
  `push` i PR.
- **Dystrybucja z GitHuba:** kompletna implementacja (instrukcje, skrypty,
  konfiguracja, dokumentacja, testy, szablony Issue i ten raport) jest
  wersjonowana w `kielak1/braggly` na istniejącej gałęzi `testy` w katalogu
  `braggly-protocol/`. Instalator/aktualizator `braggly-protocol/install.py`
  pobiera snapshot z GitHuba dla rozwiązanego commita, instaluje wyłącznie pliki
  protokołu, tworzy kopie zapasowe zmienianych plików i zapisuje metadane w
  `.braggly/protocol-version.json`. Nie dotyka kodu aplikacji ani plików
  sekretów/DEV. Szczegóły i uzasadnienie wyboru gałęzi:
  `docs/INSTALL-FROM-GITHUB.md`.
- **Bezpieczeństwo:** nie modyfikowano `local-ai-platform`, kodu funkcjonalnego
  aplikacji, PROD, usług Codexa ani plików chronionych DEV
  (`frontend/next.config.mjs`, `frontend/.env.local`, plików `.env*`,
  `dev-secrets/*`).

Dokumentacja:

- `docs/BRA-001-protocol.md` — kontrakt, maszyna stanów, CLI, claim, raport,
  ograniczenia CAS i bezpieczeństwa.
- `docs/issue-template.md` — szablon Issue i checklista właściciela.
- `docs/operations.md` — codzienna obsługa obu wykonawców, komendy, DEV,
  rozwiązywanie sytuacji, synchronizacja.
- `docs/mac-codex-install.md` — instalacja i weryfikacja `bra` na Macu.
- `docs/INSTALL-FROM-GITHUB.md` — instalacja i aktualizacja protokołu z GitHuba
  na obu maszynach, bezpieczeństwo i wybór gałęzi `testy`.
- `AGENTS.opencode.md` — stałe instrukcje dla OpenCode (`brao`).
- `AGENTS.md` — stałe instrukcje dla Codexa (`bra`).

## 2. Wykaz utworzonych i zmienionych plików

### Workspace Braggly (`/home/tadek.guest/projekty-opencode/braggly`)

| Plik | Przeznaczenie |
|---|---|
| `AGENTS.opencode.md` | instrukcje OpenCode (`brao`), protokół BRA-001, granice, DEV |
| `AGENTS.md` | instrukcje Codex (`bra`), protokół BRA-001, granice, DEV |
| `config/braggly-protocol.json` | konfiguracja executorów, statusów, repozytoriów i DEV |
| `scripts/braggly-dispatch.py` | CLI protokołu (status/list/validate/find-active/claim/handoff/pull/report/repos/doctor/setup-labels) |
| `scripts/braggly-start.py` | wrapper startowy wyłącznie `brao`/OpenCode: preflight → pull → uruchomienie OpenCode (nie uruchamia Codexa) |
| `scripts/braggly-bra-trigger.py` | wyzwalacz promptu `bra` w działającym agencie (Codex/codex-ds): pull → handoff JSON |
| `scripts/braggly-brao-trigger.py` | trigger promptu `brao` dla pluginu OpenCode |
| `scripts/braggly-install-brao-alias.sh` | instalator aliasu `brao` (bash/zsh, backup, idempotencja) |
| `scripts/braggly-install-bra.sh` | weryfikator integracji `bra` (nie modyfikuje aliasu/RC/konfiguracji dostawców) |
| `scripts/braggly-protocol-install.py` | instalator/aktualizator protokołu z GitHuba (instalowany też jako `braggly-protocol/install.py`) |
| `.opencode/plugins/braggly-dispatch/index.ts` | pasywny plugin promptu OpenCode |
| `.opencode/opencode.jsonc` | rejestracja lokalnego pluginu ścieżką absolutną (generowany lokalnie przez instalator) |
| `tests/test_braggly_protocol.py` | 57 testów jednostkowych offline (fake GitHub API, tymczasowe repo Git i RC, wyzwalacze `bra`/`brao`, instalator protokołu) |
| `docs/BRA-001-protocol.md` | dokumentacja protokołu |
| `docs/issue-template.md` | szablon Issue dyspozycji |
| `docs/operations.md` | runbook codziennej obsługi |
| `docs/mac-codex-install.md` | instrukcja instalacji `bra` na Macu |
| `docs/INSTALL-FROM-GITHUB.md` | instalacja/aktualizacja z GitHuba, wybór gałęzi `testy`, weryfikacja |
| `reports/2026-12-25-braggly-protocol-wdrozenie.md` | ten raport |
| `reports/2026-12-25-braggly-codex-trigger-fix.md` | raport korekty mechanizmu uruchamiania Codexa (`bra`) |

Pliki wcześniejsze (`reports/2026-12-25-braggly-repository-state.md`,
`reports/2026-12-24-*`, `scripts/run-with-env.py`, skrypty startowe DEV)
zachowano bez zmian. Katalogi `config/`, `docs/`, `tests/`, `.braggly/`
utworzono w ramach wdrożenia.

### Środowisko lokalne VM

| Element | Zmiana |
|---|---|
| `~/.bashrc` | dodano blok markera `Braggly OpenCode alias brao (BRA-001)`; kopia zapasowa `~/.bashrc.bak.20261225185458` |
| `~/.zshrc` | dodano blok markera `Braggly OpenCode alias brao (BRA-001)`; kopia zapasowa `~/.zshrc.bak.20261225185458` |

### GitHub `kielak1/braggly`

- Utworzono etykiety protokołu: `executor:bra`, `executor:brao`,
  `status:approved`, `status:in-progress`, `status:review`, `status:blocked`
  (drugie uruchomienie `setup-labels`: wszystkie `unchanged`).
- Opublikowano kompletną dystrybucję protokołu na istniejącej gałęzi `testy`
  (fast-forward z `90bfb55`, bez force, bez nowej gałęzi i PR):
  - `3930ee5c89c93563fcacaaddf6af0c1da83f5eec` — dodanie
    `braggly-protocol/` (`README.md`, `install.py`, `workspace/`) oraz
    `.github/ISSUE_TEMPLATE/braggly-dispatch-bra.md` i
    `braggly-dispatch-brao.md` (20 plików),
  - `549186d3699dae439c37769922980229eceb05db` — poprawka odczytu odpowiedzi
    GitHub Git Trees API (`tree` zamiast `entries`) w `install.py` i test
    regresyjny w `workspace/tests/test_braggly_protocol.py`,
  - kolejny commit na końcu gałęzi `testy` aktualizuje raport i dokumentację
    instalacji (bez zmian kodu protokołu).
- Nie utworzono żadnego Issue ani PR. Nie zmieniano istniejących Issues
  (wcześniej brak Issues w repo). `prod`, `main` i `dev` pozostały nietknięte
  (`592a8e5`, `1c0acac`, `8b5182d`). Brak nowych deploymentów Railway
  (liczba wpisów w Deployments API nadal 30; 0 dla nowych commitów) i brak
  uruchomień GitHub Actions (`total_count = 0`).

### Repozytoria aplikacyjne

- `backend/` (repo `kielak1/braggly`) — lokalna gałąź `lai/development` wskazuje
  teraz na commit raportowy (poprzednio `592a8e5…` = `origin/prod`); nowe
  commity (`3930ee5`, `549186d` i commit raportowy) dotyczą wyłącznie
  `braggly-protocol/` i `.github/ISSUE_TEMPLATE/`, nie zmieniają żadnego pliku
  kodu aplikacji. Push wykonano wyłącznie na istniejącą gałąź `testy`
  (`HEAD:refs/heads/testy`); nie pushowano na `lai/development`, `prod`,
  `main` ani `dev`.
- `frontend/` — bez zmian (`lai/development`, `0dce4fa2e879…`); zachowane
  lokalne ` M next.config.mjs` i `?? .env.local`.
- Brak zmian w PROD, brak PR, brak nowych gałęzi, brak commitów z sekretami
  lub plikami DEV.

## 3. Wyniki weryfikacji

| Test / sprawdzenie | Wynik | Szczegóły |
|---|---|---|
| `python3 -m py_compile scripts/braggly-protocol-install.py scripts/braggly-dispatch.py scripts/braggly-brao-trigger.py scripts/braggly-start.py tests/test_braggly_protocol.py` | PASS | brak błędów składni |
| `python3 -m unittest discover -s tests` | PASS | **54 testy, 0 błędów**; testy offline: walidacja kontraktu i etykiet, claim/resume/konflikt, zmiana digestu, handoff, raporty `reported`/`blocked`, idempotencja i odzyskanie po błędzie POST/etykiety, brak zamykania Issue, `setup_labels` (tworzenie/aktualizacja/422 race), `find-active`, walidacja hosta, snapshot repo, `doctor`, `braggly-start.py` (idle/dispatch/blocked), trigger `brao`, instalatory `brao`/`bra`, instalator/aktualizator protokołu (CREATE/UPDATE/UNCHANGED, `--dry-run`, kopie zapasowe, ochrona plików DEV i `.env`, odrzucanie niedozwolonych ścieżek i brakujących plików, parser Git Trees API po kluczu `tree` i pobieranie po `commit_sha`) |
| Instalator protokołu na tymczasowym workspace (`--source-dir backend`, `--dry-run` i instalacja) | PASS | utworzono 18 plików; `AGENTS.md`, skrypty, plugin, docs i raport zainstalowane; pliki chronione `frontend/next.config.mjs`, `frontend/.env.local`, `backend/.env`, `dev-secrets/*` nienaruszone; `scripts/braggly-protocol-install.py` i `.opencode/opencode.jsonc` wygenerowane lokalnie |
| Instalacja z GitHuba na tymczasowym workspace (`curl raw .../<SHA>/braggly-protocol/install.py \| python3 - --root ... --ref testy`) | PASS | użyto pełnego SHA `549186d…`; utworzono 18 plików; `.braggly/protocol-version.json`: `source = github:kielak1/braggly@testy`, `source_ref = testy`, `commit_sha = 549186d3699dae439c37769922980229eceb05db`; pliki chronione `frontend/next.config.mjs`, `frontend/.env.local`, `backend/.env`, `dev-secrets/x` nienaruszone; `.opencode/opencode.jsonc` wygenerowany lokalnie; drugie uruchomienie lokalnego instalatora: `bez_zmian=18` (idempotentne) |
| `sh -n scripts/braggly-install-brao-alias.sh scripts/braggly-install-bra.sh` | PASS | brak błędów składni |
| Weryfikacja pushu: `git ls-remote`, GitHub API, Deployments API, Actions API | PASS | `refs/heads/testy = 549186d…` po drugim pushu; `prod=592a8e5`, `main=1c0acac`, `dev=8b5182d` bez zmian; deploymenty: nadal 30, 0 dla `3930ee5` i `549186d`; Actions runs: 0; brak status/check-runs; plik `raw .../<SHA>/braggly-protocol/install.py` zgodny z workspace (SHA-256 `6ea1106e…`) |
| `python3 scripts/braggly-dispatch.py doctor --executor brao --offline` | PASS | `ok: true`; executor/environment/instructions/repositories |
| `python3 scripts/braggly-dispatch.py doctor --executor brao` | PASS | dodatkowo `github_auth: ok` |
| `python3 scripts/braggly-dispatch.py setup-labels` (1. i 2. raz) | PASS | pierwsze: 6 × `created`; drugie: 6 × `unchanged`; `gh label list` potwierdza etykiety |
| `python3 scripts/braggly-dispatch.py find-active --executor brao` | PASS | poprawne `Brak aktywnej dyspozycji`, exit 1 (brak Issues) |
| `python3 scripts/braggly-start.py --executor brao --dry-run` | PASS | `mode: idle`, preflight OK, planowane polecenie `opencode --standalone`; brak wywołania modelu |
| Ładowanie pluginu OpenCode (`plugin list` z logowaniem debug) | PASS | log `loading plugin` dla `.opencode/plugins/braggly-dispatch`; brak błędu; brak promptu/modelu; `No plugins found` to normalne zachowanie `plugin list` |
| Instalator `brao`: `--dry-run`, instalacja na testowym RC, idempotencja, backup, ochrona cudzych wpisów, niekompletny marker, zachowanie wewnątrz/zewnątrz tmux | PASS | sprawdzone w testach jednostkowych i na żywo na `~/.bashrc`/`~/.zshrc` |
| `bash -n ~/.bashrc` + `bash -ic 'type brao'` | PASS | funkcja `brao` zdefiniowana; blok w `~/.bashrc` i `~/.zshrc` |
| Instalator `bra`: `--dry-run`, test `--allow-non-mac` na tymczasowym RC, blokada zapisu na Linux bez flagi, walidacja sesji | PASS (tylko testy) | właściwa instalacja na Macu: **NOT RUN** |
| Testy DEV (bez zmian w PROD): HTTP `https://braggly-lai.kielak.com/` = 200; `https://bragglybackend-lai.kielak.com/` = 403 (oczekiwane bez auth); `braggly-lai-frontend.service` i `braggly-lai-backend.service` = active | PASS | brak restartów w ramach wdrożenia (nie zmieniano kodu aplikacji) |
| End-to-end z prawdziwą dyspozycją (utworzenie Issue, auto-pull z aliasu, raport) | NOT RUN | brak Issues w repo; wymaga utworzenia zatwierdzonego Issue przez właściciela; nie tworzono testowego Issue na zdalnym repo |
| Instalacja i weryfikacja `bra` na Macu, DEV Codexa, składnia `codex` | NOT RUN | brak dostępu z VM do Maca; procedura w `docs/mac-codex-install.md` |

## 4. Instrukcja codziennej obsługi

### Właściciel

1. Utwórz Issue z `docs/issue-template.md` w `kielak1/braggly`.
2. Ustaw dokładnie jedną etykietę `executor:brao` (VM) albo `executor:bra`
   (Mac) oraz dokładnie jedną `status:approved`. Upewnij się, że dla danego
   wykonawcy nie ma innej aktywnej dyspozycji.
3. Uruchom alias właściwego wykonawcy (`brao` w VM, `bra` na Macu). Alias
   wykona preflight, przejmie dyspozycję i uruchomi agenta z promptem.
4. Odbierz raport: Issue dostaje `status:review` (lub `status:blocked`),
   komentarz z markerem i kopia w `reports/`. Zweryfikuj wyniki i DEV.
5. Po akceptacji zamknij Issue. Zamknięcie Issue jest wyłącznie decyzją
   właściciela.
6. Synchronizacja kodu po akceptacji odbywa się według decyzji właściciela;
   wykonawca może po ogłoszeniu zakończenia synchronizacji wykonać wyłącznie
   `git fetch` + `git merge --ff-only` na czystym drzewie.

### `brao` — OpenCode w VM

```bash
brao
```

- Poza tmux: tworzy/dołącza sesję tmux `brao` i uruchamia wrapper startowy.
- Wewnątrz tmux: przełącza do sesji `brao`; gdy jej nie ma, tworzy ją
  odłączoną i przełącza.
- W sesji: preflight → `pull` → `opencode --standalone --prompt <handoff>`
  albo `opencode --standalone` bez zadania.
- W OpenCode wpisanie dokładnie `brao` ponownie pobiera/wznawia aktywną
  dyspozycję przez plugin promptu.
- Błąd/konflikt: `BRAGGLY BLOCKED: ...`, brak przekazania zakresu modelowi,
  otwarta powłoka w sesji (napraw przyczynę i uruchom ponownie).
- Bieżąca sesja tmux `brao` (utworzona przed instalacją aliasu) nie wykonuje
  jeszcze auto-pull; po zakończeniu bieżącej pracy zamknij ją świadomie i
  uruchom `brao` ponownie.

Przykładowy raport:

```bash
python3 scripts/braggly-dispatch.py report \
  --issue 123 --state reported --executor brao \
  --claim-id BRAO-CLAIM-... \
  --results "pytest -q: 42 passed; npm run lint: OK; npm run build: OK" \
  --dev-check "frontend HTTP 200; backend HTTP 403 (bez auth); usługi active; logi bez błędów krytycznych" \
  --commit-backend <SHA> --commit-frontend <SHA>
```

Blokada:

```bash
python3 scripts/braggly-dispatch.py report \
  --issue 123 --state blocked --executor brao \
  --claim-id BRAO-CLAIM-... \
  --note "Powód blokady i wymagana decyzja właściciela."
```

### `bra` — Codex / codex-ds na Macu

Po instalacji protokołu z GitHuba na Macu (sekcja 1 `docs/mac-codex-install.md`
i `docs/INSTALL-FROM-GITHUB.md`):

1. Wpisz `bra` — istniejący alias
   `alias bra='tmux new-session -A -s bra -c "$HOME/projekty/braggly"'`
   pozostaje niezmieniony i otwiera wyłącznie sesję tmux w `~/projekty/braggly`.
2. W sesji uruchom samodzielnie `codex` albo `codex-ds` (wybór dostawcy modelu
   należy do użytkownika; protokół nie zmienia konfiguracji dostawców).
3. W agencie wpisz dokładnie `bra`. Zgodnie z `AGENTS.md` agent uruchomi
   `python3 scripts/braggly-bra-trigger.py --root "$PWD" --message bra`,
   pobierze/przejmie dyspozycję i wykona handoff; błąd → `BRAGGLY BLOCKED`,
   brak zmian. Raporty: CLI z `--executor bra`; DEV Codexa aktualizowany
   wyłącznie lokalną procedurą na Macu.

## 5. Blokady i ryzyka pozostałe po wdrożeniu

1. **Brak dostępu z VM do Maca** — nie można było zainstalować protokołu z
   GitHuba na Macu ani zweryfikować DEV Codexa. Protokół nie instaluje już
   aliasu `bra` i nie modyfikuje powłoki: istniejący alias
   `alias bra='tmux new-session -A -s bra -c "$HOME/projekty/braggly"'`
   pozostaje bez zmian, użytkownik uruchamia `codex` albo `codex-ds` ręcznie i
   wpisuje `bra` w agencie. Wymagane działanie właściciela na Macu według
   `docs/mac-codex-install.md` i `docs/INSTALL-FROM-GITHUB.md`. Instalator nie
   wymaga kopiowania plików z VM ani sekretów i nie nadpisuje plików DEV.
2. **Nieznana gałąź robocza Codexa** — config ma `branch: null` dla `bra`;
   rzeczywista gałąź lokalna na Macu musi zostać potwierdzona w handoffie/
   raporcie. Workspace Codexa jest ustawiony w config jako `~/projekty/braggly`.
   Jeśli właściciel chce sztywnej walidacji gałęzi, może ustawić `branch` w
   configu po potwierdzeniu nazwy.
3. **Rzeczywisty test wyzwalacza `bra` w agencie Codex/codex-ds i DEV Codexa**
   — brak dostępu z VM do Maca oraz brak modelu w testach offline; wyzwalacz
   `scripts/braggly-bra-trigger.py` jest przetestowany jednostkowo. Na Macu
   sprawdź, że agent stosuje `AGENTS.md` i wywołuje wyzwalacz po wpisaniu `bra`
   (bez narzucania dostawcy modelu).
4. **Brak rzeczywistego testu end-to-end** — nie utworzono testowego Issue na
   zdalnym repo (wymaga decyzji właściciela). Po utworzeniu pierwszego
   zatwierdzonego Issue warto sprawdzić pełny cykl pull → praca → raport →
   zamknięcie.
5. **GitHub Issues API nie zapewnia transakcyjnego CAS** — protokół używa
   lokalnego `flock`, deterministycznego `claim_id`, markerów i weryfikacji po
   zapisie; wykryty konflikt zatrzymuje pracę i wymaga decyzji właściciela
   (nie wolno obchodzić konfliktu ani zmieniać `claim_id`). Ograniczenie jest
   udokumentowane w `docs/BRA-001-protocol.md`.
6. **Istniejąca sesja tmux `brao`** — nie została zatrzymana; nowe
   auto-pull zacznie działać po świadomym zamknięciu i ponownym uruchomieniu
   aliasu.
7. **Uwaga bezpieczeństwa (poza zakresem zmian)** — w publicznych repo
   aplikacyjnych znajdują się wrażliwe wartości w śledzonych plikach env
   (`frontend/.env.development`, `backend/.env*`). Nie modyfikowano ich w tym
   wdrożeniu; nie kopiowano ich wartości do Issue, raportów, promptów, logów
   ani commitów. Właściciel powinien rozważyć odrębną dyspozycję rotacji/
   oczyszczenia tych plików.

## 6. Szybka diagnoza

```bash
cd /home/tadek.guest/projekty-opencode/braggly
python3 scripts/braggly-dispatch.py doctor --executor brao
python3 scripts/braggly-dispatch.py repos --executor brao
python3 scripts/braggly-dispatch.py status --executor brao
python3 -m unittest discover -s tests -v
```

## 7. Publikacja w GitHub i linki

- Repozytorium: [`kielak1/braggly`](https://github.com/kielak1/braggly)
- Gałąź: [`testy`](https://github.com/kielak1/braggly/tree/testy)
- Katalog dystrybucji:
  [`braggly-protocol/`](https://github.com/kielak1/braggly/tree/testy/braggly-protocol)
- Instalator:
  [`braggly-protocol/install.py`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/install.py)
- README dystrybucji:
  [`braggly-protocol/README.md`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/README.md)
- Workspace protokołu:
  [`braggly-protocol/workspace/`](https://github.com/kielak1/braggly/tree/testy/braggly-protocol/workspace)
- Instrukcje:
  [`AGENTS.md`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/AGENTS.md),
  [`AGENTS.opencode.md`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/AGENTS.opencode.md)
- Konfiguracja:
  [`config/braggly-protocol.json`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/config/braggly-protocol.json)
- Skrypty:
  [`scripts/` w repo](https://github.com/kielak1/braggly/tree/testy/braggly-protocol/workspace/scripts)
- Dokumentacja:
  [`docs/` w repo](https://github.com/kielak1/braggly/tree/testy/braggly-protocol/workspace/docs),
  w tym
  [`INSTALL-FROM-GITHUB.md`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/docs/INSTALL-FROM-GITHUB.md)
  i [`BRA-001-protocol.md`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/docs/BRA-001-protocol.md)
- Testy:
  [`tests/test_braggly_protocol.py`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/tests/test_braggly_protocol.py)
- Plugin OpenCode:
  [`.opencode/plugins/braggly-dispatch/index.ts`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/.opencode/plugins/braggly-dispatch/index.ts)
- Raport wdrożeniowy w repo:
  [`reports/2026-12-25-braggly-protocol-wdrozenie.md`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/reports/2026-12-25-braggly-protocol-wdrozenie.md)
- Szablony Issue:
  [`.github/ISSUE_TEMPLATE/`](https://github.com/kielak1/braggly/tree/testy/.github/ISSUE_TEMPLATE)
  ([`bra`](https://github.com/kielak1/braggly/blob/testy/.github/ISSUE_TEMPLATE/braggly-dispatch-bra.md),
  [`brao`](https://github.com/kielak1/braggly/blob/testy/.github/ISSUE_TEMPLATE/braggly-dispatch-brao.md))
- Commity publikacji:
  - [`3930ee5c89c93563fcacaaddf6af0c1da83f5eec`](https://github.com/kielak1/braggly/commit/3930ee5c89c93563fcacaaddf6af0c1da83f5eec)
    — dystrybucja protokołu (20 plików),
  - [`549186d3699dae439c37769922980229eceb05db`](https://github.com/kielak1/braggly/commit/549186d3699dae439c37769922980229eceb05db)
    — poprawka parsera Git Trees API w instalatorze + test regresyjny.
  - Commit raportowy (aktualizacja tego raportu i `docs/INSTALL-FROM-GITHUB.md`)
    znajduje się na końcu gałęzi `testy`; jego SHA podaje końcowe podsumowanie
    wdrożenia.
- Szybka instalacja z GitHuba na obu maszynach (pełny opis:
  [`docs/INSTALL-FROM-GITHUB.md`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/docs/INSTALL-FROM-GITHUB.md)):

```bash
# Mac (bra): ~/projekty/braggly; VM (brao): ~/projekty-opencode/braggly
ROOT="${BRAGGLY_ROOT:-$HOME/projekty/braggly}"
curl -fsSL https://raw.githubusercontent.com/kielak1/braggly/testy/braggly-protocol/install.py \
  | python3 - --root "$ROOT" --ref testy
```

**Aktualizacja 2026-12-25:** korekta mechanizmu uruchamiania Codexa jest opisana
w [`2026-12-25-braggly-codex-trigger-fix.md`](2026-12-25-braggly-codex-trigger-fix.md);
alias `bra` pozostaje aliasem użytkownika, a wyzwalacz `bra` działa w
uruchomionym agencie `codex`/`codex-ds`.

> `raw.githubusercontent.com/.../testy/...` jest buforowany przez CDN GitHuba
> (`max-age=300`, do 5 min) — bezpośrednio po pushu URL gałęzi może chwilowo
> zwracać poprzednią wersję. Dla instalacji powtarzalnej użyj URL-i `--ref` z
> pełnym SHA commita (`549186d3699dae439c37769922980229eceb05db` lub nowszego
> z gałęzi `testy`). Szczegóły w `docs/INSTALL-FROM-GITHUB.md`.
