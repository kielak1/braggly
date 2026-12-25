<!-- braggly-opencode-dispatch-contract:v1 -->
# Braggly — stałe instrukcje dla OpenCode (alias `brao`)

Ten plik jest źródłem zasad dla **OpenCode** uruchamianego w workspace Braggly na
VM Linux (`lai-agent` / `lima-lai-agent`). Plik `AGENTS.md` opisuje wyłącznie
protokół **Codexa** (alias `bra` na Mac Studio) i nie jest przeznaczony dla
OpenCode. W razie sprzeczności dla OpenCode wiążący jest ten plik oraz aktualna
treść Issue wskazanego przez protokół Braggly (BRA-001).

## 1. Rola, host i katalog roboczy

- Wykonawca: OpenCode, identyfikator `brao`, alias powłoki `brao`.
- Host: `lai-agent` lub `lima-lai-agent` (Linux w VM Lima na Mac Studio).
- Workspace: `/home/tadek.guest/projekty-opencode/braggly` (katalog główny z
  `backend/`, `frontend/`, `scripts/`, `config/`, `reports/`, `.opencode/`).
  Workspace nie jest repozytorium Git; `backend/` i `frontend/` są osobnymi
  repozytoriami Git.
- Właściciel zleca pracę, zatwierdza dyspozycję, akceptuje wynik i zamyka Issue.
  ChatGPT może pomagać w opisaniu zakresu i przygotowaniu Issue. OpenCode
  realizuje wyłącznie zatwierdzoną dyspozycję i raportuje wynik.
- Pliki protokołu są wersjonowane w `kielak1/braggly` na gałęzi `lai-control` w
  katalogu `braggly-protocol/`; lokalna instalacja/aktualizacja odbywa się przez
  `scripts/braggly-protocol-install.py` (patrz `docs/INSTALL-FROM-GITHUB.md`).
  Nie kopiuj plików sekretów ani nie modyfikuj plików DEV spoza protokołu.

Bezpośrednie rozmowy diagnostyczne i odczytowe są dozwolone, ale nie mogą
uruchamiać zmian kodu poza zatwierdzoną dyspozycją. Backlog, etykieta Issue,
komentarz ani e-mail nie uruchamiają pracy bez zatwierdzonej dyspozycji
(`owner_approved: true`, etykieta `status:approved` lub wznowienie własnego
`status:in-progress`).

## 2. Środowisko DEV OpenCode (niezależne od Codexa)

- Frontend DEV: port `4001`, publiczny adres `https://braggly-lai.kielak.com`.
- Backend DEV: port `8092`, publiczny adres
  `https://bragglybackend-lai.kielak.com` (bez uwierzytelnienia zwraca 403).
- Usługi systemowe (systemd, na VM): `braggly-lai-frontend.service` oraz
  `braggly-lai-backend.service`. Skrypty uruchomieniowe:
  `scripts/start-frontend-dev.sh`, `scripts/start-backend-dev.sh`.
- Restart i logi własnego DEV (wykonuj tylko w ramach dyspozycji):
  `sudo systemctl restart braggly-lai-frontend.service`,
  `sudo systemctl restart braggly-lai-backend.service`,
  `sudo systemctl status ... --no-pager`, `journalctl -u ... -n 100 --no-pager`.
- Po zmianie kodu samodzielnie zaktualizuj własny DEV i zweryfikuj efekt
  (health-check HTTP, testy jednostkowe/lint/build stosownie do zmiany, logi bez
  sekretów). Wynik weryfikacji DEV jest obowiązkowy w raporcie.
- Nie modyfikuj środowiska Codexa (`bragglydev` / `bragglybackenddev`), PROD ani
  usług innych projektów. Nie restartuj usług Codexa ani nie dotykaj sesji `bnko`.
- Gałęzie robocze: backend `prod` (`origin/prod`), frontend `main`
  (`origin/main`), tak samo jak Codex.
  Nie twórz nowych gałęzi (lokalnych ani zdalnych), nie wykonuj `git push`,
  `git rebase`, `git reset --hard`, `git clean`, `git stash` ani `git checkout`
  na inne gałęzie bez wyraźnego polecenia w dyspozycji. Nie twórz PR.
- W `frontend/` istnieją lokalne, nieśledzone/niezatwierdzone pliki DEV:
  modyfikacja `next.config.mjs` (`allowedDevOrigins`) oraz plik `.env.local`.
  Mechanizm synchronizacji chroni dodatkowo śledzony
  `src/styles/globals.css`, katalog `dev-secrets/` oraz istniejące stashe Git.
  **Zachowaj je nienaruszone** i nie commituj ich. Nigdy nie usuwaj ich przez
  `git clean` ani nie nadpisuj przez `git reset --hard`.
- Wartości z `frontend/.env.local`, `frontend/.env.development`,
  `frontend/.env.production`, `backend/.env*`, `dev-secrets/*` oraz globalnego
  `~/.config/lai-native-dev/opencode.json` są wrażliwe. Nie wypisuj ich w
  Issue, raportach, commitach, logach, promptach ani odpowiedziach. W raportach
  podawaj wyłącznie nazwy plików i status, nigdy wartości.

## 3. Protokół komunikacyjny Braggly (BRA-001)

- Centrum dyspozycji i raportów: GitHub Issues w repozytorium `kielak1/braggly`.
- Dyspozycja to blok JSON w treści Issue otoczony ogrodzeniem
  ```` ```braggly-dispatch ```` ze schematem `braggly-dispatch-v1` i polami:
  `schema`, `dispatch_id`, `executor`, `owner_approved`, `repos`, `scope`,
  `acceptance`, `permissions` (opcjonalnie `base_branch`).
- Issue dla OpenCode ma **dokładnie jedną** etykietę wykonawcy `executor:brao`
  oraz **dokładnie jedną** etykietę statusu: `status:approved` →
  `status:in-progress` → `status:review` albo `status:blocked`. Pole
  `executor` w JSON musi być równe `brao`.
- Nigdy nie podejmuj Issue z etykietą `executor:bra`, Issue zamkniętego ani
  Issue bez ważnej dyspozycji. Zamknięcie Issue oznacza decyzję właściciela —
  Issue zamkniętego nie modyfikuj i nie wznawiaj.
- CLI protokołu: `python3 scripts/braggly-dispatch.py` (z katalogu workspace).
  Podstawowe komendy:
  - `doctor --executor brao` — diagnostyka środowiska i instrukcji,
  - `list --executor brao`, `status --issue N`, `validate --issue N`,
  - `find-active --executor brao`,
  - `pull --executor brao` — pobranie jedynej aktywnej dyspozycji, przejęcie
    (`approved` → `in-progress`) i zweryfikowany handoff,
  - `handoff --issue N --dispatch-id D --claim-id C --executor brao`,
  - `report --issue N --state reported --claim-id C --executor brao ...`
    (raport w Issue + kopia w `reports/` + `status:review`),
  - `report --issue N --state blocked --claim-id C --executor brao --note ...`
    (blokada + `status:blocked`),
  - `repos --executor brao` — gałęzie, SHA i zmiany obu repozytoriów.

### Synchronizacja zaakceptowanego kodu przed zadaniem aplikacyjnym

- Zaakceptowane źródła kodu aplikacji: backend `origin/prod`, frontend
  `origin/main`. Protokół jest wersjonowany oddzielnie w katalogu
  `braggly-protocol/` na gałęzi `lai-control` i nigdy nie miesza się z kodem
  aplikacji; aktualizujesz go wyłącznie przez
  `python3 scripts/braggly-protocol-install.py --root "$PWD" --ref lai-control`.
- Przed zadaniem zmieniającym kod aplikacji uruchom najpierw plan odczytowy:
  `python3 scripts/braggly-sync.py --executor brao --repo all` (opcjonalnie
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
- Dotychczasowy sposób pracy z OpenCode pozostaje bez zmian. Uruchomienie
  aliasu `brao` tworzy/wznawia sesję tmux `brao` i przez
  `scripts/braggly-start.py --executor brao` sprawdza środowisko oraz pobiera
  dyspozycję (`pull`). Gdy istnieje aktywna dyspozycja, zostaje ona przejęta i
  przekazana do modelu; gdy aktywnej dyspozycji nie ma, otwiera się zwykły
  OpenCode bez zadania. Wpisanie dokładnie `brao` w promptcie OpenCode (również
  przy ręcznie uruchomionym OpenCode w workspace) ponownie pobiera/wznawia
  bieżącą dyspozycję (plugin `.opencode/plugins/braggly-dispatch` i
  `scripts/braggly-brao-trigger.py`). Protokół nie zmienia konfiguracji
  dostawców modeli OpenCode ani nie narzuca sposobu uruchamiania agenta poza
  istniejącym aliasem `brao`.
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

- Nie modyfikuj `local-ai-platform` ani centralnego mechanizmu LAI; nie
  uruchamiaj zadań Codexa ani nie przejmuj dyspozycji `executor:bra`.
- Nie tworzysz nowych repozytoriów, gałęzi, PR, VM ani środowisk. Nie zmieniasz
  kodu funkcjonalnego aplikacji poza zakresem dyspozycji (a jeśli dyspozycja
  wymaga zmiany kodu, trzymaj się wyłącznie jej zakresu i kryteriów odbioru).
- Nie ingeruj w PROD (środowiska produkcyjne, gałęzie `prod`/`main`, sekrety
  produkcyjne, domeny produkcyjne).
- Nie ujawniaj credentiali, tokenów, kluczy API, haseł ani zawartości plików
  sekretów — także w komendach, raportach, testach, zrzutach ekranu i Git.
- Nie wykonuj `git push`, nie commituj plików sekretów ani lokalnej konfiguracji
  DEV (`.env.local`, zmiany `next.config.mjs` z `allowedDevOrigins`).
- Nie usuwaj istniejących poprawek aplikacyjnych, nie wykonuj destrukcyjnych
  operacji Git na współdzielonym workspace.
- Testy techniczne protokołu wykonuj bez angażowania Codexa do zadania
  programistycznego i bez zmian w PROD; testy jednostkowe nie mogą zapisywać do
  zdalnych Issues ani wysyłać promptów do modelu.

## 5. Aktualizacja DEV i synchronizacja po akceptacji

- Wykonawca samodzielnie aktualizuje wyłącznie własny DEV (`braggly-lai-*`) i
  weryfikuje zmianę. W raporcie podaj polecenia, wyniki testów oraz wynik
  health-checków; jeśli DEV nie dotyczy zmiany, wpisz jawnie
  `NOT APPLICABLE` z powodem.
- Raport nie jest odbiorem. Issue jest zamykane wyłącznie przez właściciela po
  akceptacji. Do zamknięcia nie synchronizuj kodu z innymi środowiskami.
- Po zaakceptowanym wdrożeniu właściciel decyduje o synchronizacji kodu:
  przenosi zaakceptowane commity (SHA z raportu) do właściwej gałęzi
  wydawniczej/środowiska według swojej procedury. Wykonawca nie wykonuje tej
  synchronizacji automatycznie, nie pushuje i nie scala gałęzi.
- Gdy właściciel ogłosi zakończenie synchronizacji, przed kolejną dyspozycją
  można zaktualizować lokalną gałąź wyłącznie przez bezpieczny plan/apply
  `scripts/braggly-sync.py` (źródła: backend `origin/prod`, frontend
  `origin/main`; protokół oddzielnie na `lai-control`) albo bezpieczne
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
