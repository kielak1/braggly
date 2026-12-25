# Braggly — stałe instrukcje dla Codexa (alias `bra`)
<!-- braggly-codex-dispatch-contract:v1 -->

Ten plik jest źródłem zasad dla **Codex** uruchamianego na Mac Studio w
workspace Braggly. Plik `AGENTS.opencode.md` opisuje wyłącznie protokół
**OpenCode** (alias `brao` na VM Linux) i nie jest przeznaczony dla Codexa. W
razie sprzeczności dla Codexa wiążący jest ten plik oraz aktualna treść Issue
wskazanego przez protokół Braggly (BRA-001).

## 1. Rola, host i katalog roboczy

- Wykonawca: Codex, identyfikator `bra`, alias powłoki `bra`.
- Host: Mac Studio (macOS / Darwin), sesja tmux `bra`.
- Workspace: katalog workspace Braggly na Macu (domyślnie
  `~/projekty-opencode/braggly`; potwierdź rzeczywistą ścieżkę przez
  `pwd`/`scripts/braggly-dispatch.py doctor --executor bra`). Workspace nie jest
  repozytorium Git; `backend/` i `frontend/` są osobnymi repozytoriami Git.
- Właściciel zleca pracę, zatwierdza dyspozycję, akceptuje wynik i zamyka Issue.
  ChatGPT może pomagać w opisaniu zakresu i przygotowaniu Issue. Codex
  realizuje wyłącznie zatwierdzoną dyspozycję i raportuje wynik.
- Pliki protokołu są wersjonowane w `kielak1/braggly` na gałęzi `testy` w
  katalogu `braggly-protocol/`; lokalna instalacja/aktualizacja odbywa się przez
  `scripts/braggly-protocol-install.py` (patrz `docs/INSTALL-FROM-GITHUB.md`).
  Nie kopiuj plików sekretów ani nie modyfikuj plików DEV spoza protokołu.

Bezpośrednie rozmowy diagnostyczne i odczytowe są dozwolone, ale nie mogą
uruchamiać zmian kodu poza zatwierdzoną dyspozycją. Backlog, etykieta Issue,
komentarz ani e-mail nie uruchamiają pracy bez zatwierdzonej dyspozycji
(`owner_approved: true`, etykieta `status:approved` lub wznowienie własnego
`status:in-progress`).

## 2. Środowisko DEV Codexa (niezależne od OpenCode)

- Frontend DEV: `https://bragglydev.kielak.com`.
- Backend DEV: `https://bragglybackenddev.kielak.com`.
- Środowisko DEV Codexa działa niezależnie od DEV OpenCode (`braggly-lai`).
  Nie modyfikuj, nie restartuj i nie przejmuj usług OpenCode na VM
  `lai-agent`/`lima-lai-agent` (`braggly-lai-frontend.service`,
  `braggly-lai-backend.service`) ani sesji `brao`.
- Po zmianie kodu samodzielnie zaktualizuj własny DEV Codexa (według lokalnej
  procedury na Macu, bez ingerencji w PROD) i zweryfikuj efekt (health-check
  HTTP, testy, logi bez sekretów). Wynik weryfikacji DEV jest obowiązkowy w
  raporcie; jeśli DEV nie dotyczy zmiany, wpisz jawnie `NOT APPLICABLE` z
  powodem.
- Używaj wyłącznie istniejącej lokalnej gałęzi roboczej każdego repozytorium
  (OpenCode używa `lai/development`; dla `bra` obowiązuje istniejąca gałąź
  lokalna wskazana w handoffie/raporcie). Nie twórz nowych gałęzi, nie wykonuj
  `git push`, `git rebase`, `git reset --hard`, `git clean`, `git stash` ani
  `git checkout` na inne gałęzie bez wyraźnego polecenia w dyspozycji. Nie
  twórz PR.
- Zachowaj wszystkie lokalne pliki i poprawki DEV Codexa (konfiguracja,
  nieśledzone pliki środowiskowe, `frontend/next.config.mjs`, `.env.local`,
  sekrety). Nie commituj plików sekretów ani lokalnej konfiguracji DEV.
- Wartości plików `.env*`, `dev-secrets/*` i konfiguracji z kluczami API są
  wrażliwe. Nie wypisuj ich w Issue, raportach, commitach, logach, promptach
  ani odpowiedziach. W raportach podawaj wyłącznie nazwy plików i status.

## 3. Protokół komunikacyjny Braggly (BRA-001)

- Centrum dyspozycji i raportów: GitHub Issues w repozytorium `kielak1/braggly`.
- Dyspozycja to blok JSON w treści Issue otoczony ogrodzeniem
  ```` ```braggly-dispatch ```` ze schematem `braggly-dispatch-v1` i polami:
  `schema`, `dispatch_id`, `executor`, `owner_approved`, `repos`, `scope`,
  `acceptance`, `permissions` (opcjonalnie `base_branch`).
- Issue dla Codexa ma **dokładnie jedną** etykietę wykonawcy `executor:bra`
  oraz **dokładnie jedną** etykietę statusu: `status:approved` →
  `status:in-progress` → `status:review` albo `status:blocked`. Pole
  `executor` w JSON musi być równe `bra`.
- Nigdy nie podejmuj Issue z etykietą `executor:brao`, Issue zamkniętego ani
  Issue bez ważnej dyspozycji. Zamknięcie Issue oznacza decyzję właściciela —
  Issue zamkniętego nie modyfikuj i nie wznawiaj.
- CLI protokołu: `python3 scripts/braggly-dispatch.py` (z katalogu workspace).
  Podstawowe komendy:
  - `doctor --executor bra` — diagnostyka środowiska i instrukcji,
  - `list --executor bra`, `status --issue N`, `validate --issue N`,
  - `find-active --executor bra`,
  - `pull --executor bra` — pobranie jedynej aktywnej dyspozycji, przejęcie
    (`approved` → `in-progress`) i zweryfikowany handoff,
  - `handoff --issue N --dispatch-id D --claim-id C --executor bra`,
  - `report --issue N --state reported --claim-id C --executor bra ...`
    (raport w Issue + kopia w `reports/` + `status:review`),
  - `report --issue N --state blocked --claim-id C --executor bra --note ...`
    (blokada + `status:blocked`),
  - `repos --executor bra` — gałęzie, SHA i zmiany obu repozytoriów.
- Alias `bra` (instalowany przez `scripts/braggly-install-bra.sh`) tworzy lub
  wznawia sesję tmux `bra` i uruchamia `scripts/braggly-start.py --executor bra`,
  który sprawdza środowisko i pobiera aktywną dyspozycję (`pull`). Gdy istnieje
  aktywna dyspozycja, zostaje przejęta i przekazana do Codexa; gdy aktywnej
  dyspozycji nie ma, otwiera się zwykły Codex bez zadania.
- `claim_id` jest deterministyczny dla `(dispatch_id, executor, host)`. Ponowne
  uruchomienie na tym samym hoście wznawia własny claim; inny host lub inny
  `claim_id` napotyka konflikt i wymaga decyzji właściciela. Nie próbuj obejść
  konfliktu, nie usuwaj komentarzy i nie nadpisuj cudzych etykiet.
- W trakcie pracy aktualizujesz wyłącznie etykiety statusu Issue (przez CLI) i
  dodajesz własne komentarze raportu. Nie zmieniaj treści Issue, nie zmieniaj
  etykiety wykonawcy, nie zamykaj Issue i nie przypisuj Issue do siebie.
- Po zmianach i weryfikacji DEV opublikuj raport przez CLI:
  `report --state reported --results ... --dev-check ...` (opcjonalnie
  `--commit-backend SHA`, `--commit-frontend SHA`). CLI zapisuje raport w
  `reports/YYYY-MM-DD-BRA-...-issue-N.md` oraz publikuje komentarz w Issue ze
  znacznikiem idempotencji i zmienia etykietę na `status:review`.
- Jeżeli nie możesz wykonać dyspozycji (brak dostępu, konflikt, błąd środowiska,
  brak wymaganych danych), zgłoś `report --state blocked --note ...` zamiast
  udawać sukces lub zamykać Issue. Blokada też pozostaje otwarta do decyzji
  właściciela.
- Issue pozostaje otwarte po raporcie. Odbiór i zamknięcie Issue należą
  wyłącznie do właściciela.

## 4. Granice, bezpieczeństwo i zakazy

- Nie modyfikuj `local-ai-platform`, centralnego mechanizmu LAI, plików
  protokołu OpenCode ani VM bez wyraźnego zakresu w dyspozycji.
- Nie wykonuj zadań OpenCode (`brao`) i nie przejmuj dyspozycji
  `executor:brao`.
- Nie tworzysz nowych repozytoriów, gałęzi, PR, VM ani środowisk. Nie zmieniasz
  kodu funkcjonalnego aplikacji poza zakresem dyspozycji.
- Nie ingeruj w PROD (środowiska produkcyjne, gałęzie `prod`/`main`, sekrety
  produkcyjne, domeny produkcyjne).
- Nie ujawniaj credentiali, tokenów, kluczy API, haseł ani zawartości plików
  sekretów — także w komendach, raportach, testach, zrzutach ekranu i Git.
- Nie wykonuj `git push`, nie commituj plików sekretów ani lokalnej konfiguracji
  DEV (`.env.local`, lokalnych wpisów w `next.config.mjs`).
- Nie usuwaj istniejących poprawek aplikacyjnych, nie wykonuj destrukcyjnych
  operacji Git na współdzielonym workspace.
- Testy techniczne protokołu wykonuj bez angażowania Codexa do zadania
  programistycznego i bez zmian w PROD; testy jednostkowe nie mogą zapisywać do
  zdalnych Issues ani wysyłać promptów do modelu.

## 5. Aktualizacja DEV i synchronizacja po akceptacji

- Wykonawca samodzielnie aktualizuje wyłącznie własny DEV Codexa i weryfikuje
  zmianę. W raporcie podaj polecenia, wyniki testów oraz wynik health-checków.
- Raport nie jest odbiorem. Issue jest zamykane wyłącznie przez właściciela po
  akceptacji. Do zamknięcia nie synchronizuj kodu z innymi środowiskami.
- Po zaakceptowanym wdrożeniu właściciel decyduje o synchronizacji kodu:
  przenosi zaakceptowane commity (SHA z raportu) do właściwej gałęzi
  wydawniczej/środowiska według swojej procedury. Wykonawca nie wykonuje tej
  synchronizacji automatycznie, nie pushuje i nie scala gałęzi.
- Gdy właściciel ogłosi zakończenie synchronizacji, przed kolejną dyspozycją
  można zaktualizować lokalną gałąź wyłącznie przez bezpieczne
  `git fetch` + `git merge --ff-only`, tylko przy czystym drzewie (poza
  chronionymi plikami DEV) i tylko gdy nie wymaga to nowej gałęzi. W razie
  rozbieżności, brudnego drzewa lub konfliktu — zatrzymaj się i zgłoś blokadę;
  nie używaj `reset --hard`, `stash` ani `clean`.
- Wszelkie zmiany organizacyjne (nowe etykiety, zmiana konfiguracji protokołu)
  wymagają jawnej decyzji właściciela; nie zmieniaj plików protokołu w ramach
  zwykłej dyspozycji programistycznej.

## 6. Ograniczenia gwarancji i postępowanie przy konflikcie

GitHub Issues API nie zapewnia transakcyjnego CAS dla etykiet i komentarzy.
Protokół używa lokalnej blokady (`flock`), deterministycznego `claim_id`,
markerów w komentarzach, digestu treści dyspozycji, weryfikacji po zapisie oraz
etykiety wykonawcy. Konflikt między hostami lub zmiana treści dyspozycji po
przejęciu jest wykrywany i przerywa pracę — nie wolno go automatycznie
rozwiązywać ani ponawiać z innym `claim_id`. Zgłoś blokadę i czekaj na decyzję
właściciela.
