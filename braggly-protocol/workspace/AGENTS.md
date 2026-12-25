# Braggly — stałe instrukcje dla Codexa (alias `bra`)
<!-- braggly-codex-dispatch-contract:v1 -->

Ten plik jest źródłem zasad dla **Codexa** uruchamianego na Mac Studio w
workspace Braggly. Plik `AGENTS.opencode.md` opisuje wyłącznie protokół
**OpenCode** (alias `brao` na VM Linux) i nie jest przeznaczony dla Codexa. W
razie sprzeczności dla Codexa wiążący jest ten plik oraz aktualna treść Issue
wskazanego przez protokół Braggly (BRA-001).

## 1. Rola, host i katalog roboczy

- Wykonawca: Codex, identyfikator `bra`, uruchamiany w sesji tmux `bra`.
- Host: Mac Studio (macOS / Darwin), sesja tmux `bra`.
- Workspace: `~/projekty/braggly` (katalog główny z `backend/`, `frontend/`,
  `scripts/`, `config/`, `reports/`). Workspace nie jest repozytorium Git;
  `backend/` i `frontend/` są osobnymi repozytoriami Git.
- **Alias powłoki `bra` należy do właściciela i pozostaje niezmieniony:**
  `alias bra='tmux new-session -A -s bra -c "$HOME/projekty/braggly"'`.
  Alias służy wyłącznie do wejścia lub wznowienia sesji tmux w workspace
  `~/projekty/braggly`. Nie zastępuj go, nie modyfikuj plików RC, nie twórz
  własnych funkcji `bra` ani nie zmieniaj konfiguracji tmux.
- **Sposób uruchamiania agenta wybiera użytkownik.** Po wejściu przez `bra`
  użytkownik samodzielnie uruchamia `codex` albo `codex-ds` (zależnie od
  wybranego dostawcy modelu). Nie narzucaj binarki, nie uruchamiaj agenta za
  użytkownika, nie modyfikuj konfiguracji dostawców modeli ani nie zakładaj
  konkretnego dostawcy/modelu. Protokół BRA-001 działa niezależnie od wyboru
  dostawcy.
- **Wyzwalacz dyspozycji:** w uruchomionym agencie użytkownik wpisuje jako
  całą wiadomość dokładnie `bra`. Wtedy uruchamiasz wyzwalacz
  `scripts/braggly-bra-trigger.py` (szczegóły w sekcji 3), który pobiera i
  przejmuje jedyną aktywną dyspozycję `executor:bra` z GitHub Issues i zwraca
  gotowy handoff do wykonania.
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
`status:in-progress`). Wyjątkiem jest samo pobranie i przejęcie zatwierdzonej
dyspozycji przez wyzwalacz `bra` opisany w sekcji 3.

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
  nieśledzone pliki środowiskowe, `frontend/next.config.mjs`,
  `frontend/.env.local`, `frontend/src/styles/globals.css`, katalog
  `dev-secrets/` oraz istniejące stashe Git, sekrety). Nie commituj plików
  sekretów ani lokalnej konfiguracji DEV.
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

### Synchronizacja zaakceptowanego kodu przed zadaniem aplikacyjnym

- Zaakceptowane źródła kodu aplikacji: backend `origin/prod`, frontend
  `origin/main`. Protokół jest wersjonowany oddzielnie w katalogu
  `braggly-protocol/` na gałęzi `testy` i nigdy nie miesza się z kodem
  aplikacji; aktualizujesz go wyłącznie przez
  `python3 scripts/braggly-protocol-install.py --root "$PWD" --ref testy`.
- Przed zadaniem zmieniającym kod aplikacji uruchom najpierw plan odczytowy:
  `python3 scripts/braggly-sync.py --executor bra --repo all` (opcjonalnie
  `--fetch` dla odczytowego pobrania ref źródłowej; tylko jeśli dyspozycja na
  to pozwala). Plan nie modyfikuje repozytoriów. `--apply` wykonuje wyłącznie
  lokalną synchronizację i tylko gdy plan nie jest zablokowany oraz dyspozycja
  na to pozwala.
- Mechanizm blokuje automatyczną synchronizację (kod wyjścia `2`) bez utraty
  danych m.in. przy: rozbieżnych historiach bez wspólnego przodka, lokalnych
  commitach poza ścieżkami protokołu, nieznanych lokalnych zmianach lub plikach
  nieśledzonych, zmianach staged, modyfikacji plików sekretów, próbie zmiany
  przez źródło chronionych ścieżek (`frontend/next.config.mjs`,
  `frontend/src/styles/globals.css`, `frontend/.env.local`), konfliktach
  scalenia oraz zmianie `dev-secrets/`, plików chronionych lub stashy.
  Zablokowanego planu nie obchodź: zgłoś blokadę lub czekaj na decyzję
  właściciela. Nie używaj `git reset --hard`, `git clean`, `git stash`,
  `git rebase`, `git checkout` na inną gałąź ani `git push`.
- Chronione lokalne pliki DEV, `dev-secrets/` i istniejące stashe Git muszą
  pozostać niezmienione (mechanizm weryfikuje to przed i po operacji, bez
  wypisywania zawartości sekretów). Protokół aktualizuj oddzielnie od
  synchronizacji aplikacji; wynik planu zawiera `protocol.update_available` i
  podpowiedź instalatora.
- Każdy wykonawca synchronizuje samodzielnie wyłącznie własne kopie robocze na
  swoim hoście i raportuje własne DEV (URL + SHA z sekcji `dev.reported`
  wyniku) oraz SHA lokalne i źródłowe. Nie dotykaj DEV ani repozytoriów
  drugiego wykonawcy.
- PROD wymaga osobnej zgody właściciela: `--mode prod` bez
  `--owner-consent-prod BRA-...` kończy się blokadą (`PROD_CONSENT_REQUIRED`),
  a `--apply` w trybie PROD jest zawsze zabronione (`PROD_APPLY_FORBIDDEN`).
  Samo `owner_approved: true` ani opcjonalne `prod_approved: true` w dyspozycji
  nie zastępuje tej zgody. Mechanizm nie pushuje i nie wykonuje wdrożeń
  Railway/Vercel ani zmian PROD.

### Wyzwalacz `bra` w działającym agencie (Codex / codex-ds)

Gdy wiadomość użytkownika to **dokładnie** `bra` (bez dodatkowego tekstu,
załączników, plików, skilli ani agentów):

1. Uruchom z katalogu workspace:
   ```bash
   python3 scripts/braggly-bra-trigger.py --root "$PWD" --message bra
   ```
2. Jeśli skrypt zakończy się kodem różnym od `0` lub wypisze
   `BRAGGLY BLOCKED: ...`: zatrzymaj się, przekaż użytkownikowi komunikat
   (np. brak aktywnej dyspozycji albo konflikt) i **nie wykonuj żadnych zmian**.
   Nie zgaduj dyspozycji, nie twórz nowych Issue, nie omijaj konfliktu.
3. Jeśli skrypt zwróci JSON z `"matched": true` i niepustym `"prompt"`:
   wykonaj wyłącznie dyspozycję z tego handoffu (pełna treść Issue,
   `dispatch_id`, `claim_id`, `scope`, `acceptance`, `permissions`,
   repozytoria i `repo_state`). Stosuj ten plik `AGENTS.md`; po zakończeniu
   pracy i weryfikacji opublikuj raport przez `scripts/braggly-dispatch.py report`
   z `--executor bra` i `--claim-id` z handoffu.
4. Nie uruchamiaj ponownie `codex`/`codex-ds`, nie zmieniaj dostawcy modelu,
   nie modyfikuj aliasu `bra` ani plików RC, nie wywołuj wrappera
   `scripts/braggly-start.py` (służy on wyłącznie do startu `brao`/OpenCode).

Dla każdej innej wiadomości (np. `bra dodatkowo`, `BRA`, zwykłe polecenie)
wyzwalacz nie jest uruchamiany; odpowiadaj normalnie jako Codex.

- `claim_id` jest deterministyczny dla `(dispatch_id, executor, host)`. Ponowne
  uruchomienie wyzwalacza na tym samym hoście wznawia własny claim; inny host
  lub inny `claim_id` napotyka konflikt i wymaga decyzji właściciela. Nie próbuj
  obejść konfliktu, nie usuwaj komentarzy i nie nadpisuj cudzych etykiet.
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
- Nie zastępuj ani nie modyfikuj aliasu powłoki `bra`, plików RC, sesji tmux
  ani konfiguracji dostawców modeli (`codex`, `codex-ds`, ich profili i kluczy).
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
  można zaktualizować lokalną gałąź wyłącznie przez bezpieczny plan/apply
  `scripts/braggly-sync.py` (źródła: backend `origin/prod`, frontend
  `origin/main`; protokół oddzielnie na `testy`) albo bezpieczne
  `git fetch` + `git merge --ff-only`, tylko przy czystym drzewie poza
  chronionymi plikami DEV i tylko gdy nie wymaga to nowej gałęzi. W razie
  rozbieżności, nieznanego lokalnego kodu, brudnego drzewa lub konfliktu —
  zatrzymaj się i zgłoś blokadę; nie używaj `reset --hard`, `stash` ani `clean`.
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

## Dostęp do usług zewnętrznych

Źródłem istniejących credentiali Railway, Vercel, Cloudflare i Backblaze B2 jest Mac Studio; sprawdź w pierwszej kolejności `~/.config/serwisy-zewnetrzne/` na tym hoście. Nie wypisuj ani nie publikuj wartości sekretów. OpenCode w VM korzysta z istniejącego autoryzowanego dostępu, a jeśli nie ma dostępu do hosta, zgłasza konkretną brakującą ścieżkę dostępu i przekazuje weryfikację Codexowi na Macu; nie utożsamiaj braku lokalnego tokena z brakiem credentiali. Nie generuj nowych kluczy ani nie kopiuj sekretów bez upoważnienia.
