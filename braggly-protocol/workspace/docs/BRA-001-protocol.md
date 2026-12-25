# Braggly — protokół komunikacyjny BRA-001

**Status:** wdrożony w workspace Braggly (VM OpenCode)  
**Centrum dyspozycji i raportów:** GitHub Issues w repozytorium `kielak1/braggly`  
**Wykonawcy:** `bra` (Codex na Mac Studio) oraz `brao` (OpenCode w VM `lai-agent`)

Ten dokument opisuje kontrakt, mechanikę i ograniczenia protokołu. Instrukcje
operacyjne (codzienna praca, instalacja, raportowanie) znajdują się w
[`operations.md`](operations.md), a szablon Issue w
[`issue-template.md`](issue-template.md). Zasady obowiązujące agentów są w
`AGENTS.md` (Codex) i `AGENTS.opencode.md` (OpenCode).

## 1. Cel i zasady naczelne

1. Właściciel zleca pracę, zatwierdza dyspozycję, odbiera wynik i zamyka Issue.
   ChatGPT może pomagać w opisaniu zakresu i przygotowaniu treści Issue.
2. Wykonawca realizuje wyłącznie zatwierdzoną dyspozycję ze wskazaniem swojego
   identyfikatora (`executor:bra` albo `executor:brao`) i raportuje wynik.
3. Wykonawca nigdy nie zamyka Issue, nie zmienia treści Issue, nie zmienia
   etykiety wykonawcy ani nie przypisuje Issue do siebie. Zmienia wyłącznie
   etykietę statusu przez CLI protokołu i dodaje własne komentarze raportu.
4. Środowiska DEV są niezależne: `brao` używa `braggly-lai-*`, a `bra`
   `bragglydev` / `bragglybackenddev`. Wykonawca aktualizuje i weryfikuje
   wyłącznie własne DEV.
5. Nie tworzymy nowych repozytoriów, gałęzi, PR, VM ani środowisk. Nie
   modyfikujemy `local-ai-platform`, centralnego mechanizmu LAI ani PROD.
   Zaakceptowane źródła kodu aplikacji to backend `origin/prod` i frontend
   `origin/main`; protokół jest wersjonowany i publikowany oddzielnie w
   `braggly-protocol/` na gałęzi `testy`. Mechanizm synchronizacji
   (`scripts/braggly-sync.py`) działa wyłącznie lokalnie (plan/apply), nie
   pushuje i nie wdraża; zmiana PROD wymaga osobnej zgody właściciela.
6. Wartości sekretów (`.env*`, `dev-secrets/*`, klucze API, tokeny, hasła) nigdy
   nie trafiają do Issue, raportów, commitów, logów, promptów ani odpowiedzi.

## 2. Wykonawcy, repozytoria i DEV

| Wykonawca | Aliases / wyzwalacz | Host / platforma | Agent | Workspace | Gałąź robocza | DEV |
|---|---|---|---|---|---|---|
| `bra` | alias `bra` (tylko tmux, zarządzany przez użytkownika) + prompt `bra` w agencie (`scripts/braggly-bra-trigger.py`) | Mac Studio (Darwin) | `codex` albo `codex-ds` (wybór użytkownika, niezależnie od dostawcy modelu) | `~/projekty/braggly` | istniejąca gałąź lokalna; `branch: null` w config (potwierdzana w handoffie) | `https://bragglydev.kielak.com`, `https://bragglybackenddev.kielak.com` |
| `brao` | alias `brao` (wrapper auto-pull) + prompt `brao` w OpenCode (plugin `braggly-dispatch`) | VM Lima `lai-agent` / `lima-lai-agent` (Linux) | OpenCode | `~/projekty-opencode/braggly` (VM: `/home/tadek.guest/projekty-opencode/braggly`) | `lai/development` | `https://braggly-lai.kielak.com` (port 4001), `https://bragglybackend-lai.kielak.com` (port 8092) |

Repozytoria aplikacyjne:

- backend — `kielak1/braggly` (katalog `backend/`)
- frontend — `kielak1/braggly-frontend` (katalog `frontend/`)

Workspace Braggly nie jest repozytorium Git; `backend/` i `frontend/` są osobnymi
repozytoriami. Konfiguracja protokołu: `config/braggly-protocol.json`.

W `frontend/` występują lokalne pliki DEV: modyfikacja `next.config.mjs`
(`allowedDevOrigins`) oraz nieśledzony `.env.local`; chroniony jest również
śledzony `src/styles/globals.css` (wcześniej przepisywany przez watcher CSS).
W katalogu workspace chroniony jest `dev-secrets/`, a w obu repozytoriach
istniejące stashe Git (`pre-prod-sync-backend`, `pre-prod-sync-frontend`).
Wszystkie te elementy są weryfikowane przed i po synchronizacji (bez
wypisywania zawartości sekretów). Nie wolno ich commitować, nadpisywać, usuwać
przez `git clean`, stashować ani resetować przez `git reset --hard`.

## 3. Kontrakt Issue (dyspozycja)

Issue dyspozycji zawiera **jeden** blok JSON w ogrodzeniu `braggly-dispatch`:

````markdown
```braggly-dispatch
{
  "schema": "braggly-dispatch-v1",
  "dispatch_id": "BRA-20261225-001",
  "executor": "brao",
  "owner_approved": true,
  "repos": ["backend", "frontend"],
  "scope": "Zwięzły opis zakresu prac...",
  "acceptance": "Kryteria odbioru...",
  "permissions": "Dozwolone operacje i granice...",
  "base_branch": "lai/development"
}
```
````

Wymagane pola (walidacja w `parse_dispatch_body`):

| Pole | Wymagania |
|---|---|
| `schema` | dokładnie `braggly-dispatch-v1` |
| `dispatch_id` | unikalny identyfikator `BRA-...` (litery, cyfry, `.`, `_`, `-`) |
| `executor` | `bra` albo `brao`; musi zgadzać się z etykietą `executor:*` |
| `owner_approved` | wyłącznie boolean `true` (zatwierdzenie właściciela) |
| `repos` | niepusta lista bez duplikatów, elementy `backend` i/lub `frontend` |
| `scope` | niepusty tekst zakresu |
| `acceptance` | niepusty tekst kryteriów odbioru |
| `permissions` | niepusty tekst dozwolonych operacji |
| `base_branch` | opcjonalnie poprawna nazwa gałęzi; dla `brao` musi równać się `lai/development`, dla `bra` może wskazać gałąź lub zostać pominięta |
| `prod_approved` | opcjonalnie boolean (osobna zgoda właściciela na PROD); samo `true` nie uruchamia zmian PROD i nie zastępuje `--owner-consent-prod` w mechanizmie synchronizacji |

Zasady walidacji:

- dokładnie jeden blok `braggly-dispatch` (więcej bloków = błąd),
- poprawny JSON, bez zduplikowanych kluczy, bez znaku NUL w polach tekstowych,
- dozwolone są dodatkowe pola JSON (są objęte digestem dyspozycji),
- Issue musi być otwarte i nie może być Pull Requestem.

Etykiety Issue:

- **dokładnie jedna** etykieta wykonawcy: `executor:bra` albo `executor:brao`;
- **dokładnie jedna** etykieta statusu: `status:approved`, `status:in-progress`,
  `status:review` albo `status:blocked`;
- etykiety spoza protokołu są zachowywane przy zmianach statusu.

## 4. Maszyna stanów

```
                 (właściciel zatwierdza)
   [nowe Issue] ───────────────────────► status:approved
                                               │
                            pull/claim (wykonawca)
                                               ▼
                                        status:in-progress
                                         │            │
                          report reported│            │report blocked
                                         ▼            ▼
                                  status:review   status:blocked
                                         │            │
                          akceptacja i zamknięcie     │
                          Issue przez właściciela     │
                                                      │
                 (właściciel może ręcznie przywrócić status:approved;
                  ten sam claim_id wznawia pracę)     ▼
```

- Aktywne dyspozycje: `status:approved` i `status:in-progress`.
- Stany końcowe protokołu: `status:review` i `status:blocked`; nie są automatycznie
  przejmowane ani raportowane ponownie w innym stanie.
- Zamknięcie Issue (`state=closed`) jest zawsze decyzją właściciela. Zamknięte
  Issue nie jest przejmowane, modyfikowane ani raportowane.
- Dla jednego wykonawcy może istnieć najwyżej jedna aktywna dyspozycja. Więcej
  niż jedna → `AmbiguousDispatchError` i zatrzymanie (właściciel musi pozostawić
  jedną aktywną).

## 5. CLI protokołu

Plik: `scripts/braggly-dispatch.py` (wywoływany z katalogu workspace lub przez
`--root`). Komendy:

| Komenda | Działanie |
|---|---|
| `doctor --executor brao [--offline]` | diagnostyka: wykonawca, platforma/host, instrukcje, repozytoria, opcjonalnie `gh auth status` |
| `list --executor brao` | otwarte Issue wykonawcy |
| `status --issue N` / `status --executor brao` | pełny stan Issue z claimem/raportem albo lista Issue |
| `validate --issue N [--json]` | walidacja kontraktu Issue i wypisanie stanu |
| `find-active --executor brao` | szuka jedynej aktywnej dyspozycji (bez claimu) |
| `pull --executor brao` | `find-active` + `claim` + `handoff` (używane przez alias/wyzwalacz) |
| `handoff --issue N --dispatch-id D --claim-id C --executor brao` | zweryfikowany zakres i JSON dla aktywnego claimu |
| `claim --issue N --executor brao` | przejęcie `approved → in-progress` lub wznowienie własnego claimu |
| `report --issue N --state reported\|blocked --claim-id C --executor brao ...` | publikacja raportu w Issue + kopia w `reports/` + zmiana statusu |
| `repos --executor brao` | gałęzie, SHA, upstream i zmiany obu repozytoriów |
| `setup-labels` | tworzy/aktualizuje sześć etykiet protokołu w `kielak1/braggly` |

Kody wyjścia CLI: `0` — sukces, `1` — błąd protokołu/walidacji, `2` — konflikt
wymagający decyzji właściciela.

### 5a. Mechanizm synchronizacji przed zadaniem aplikacyjnym

Plik: `scripts/braggly-sync.py` (konfiguracja w sekcji `sync` pliku
`config/braggly-protocol.json`, walidowanej także przez `load_config` CLI).
Mechanizm obsługuje obu wykonawców (`--executor bra` / `--executor brao`;
domyślnie wykrywa platformę/host z konfiguracji) i działa wyłącznie lokalnie.

| Komenda / opcja | Działanie |
|---|---|
| `python3 scripts/braggly-sync.py --executor brao` | plan odczytowy obu repozytoriów (domyślnie bez mutacji, `--repo all`) |
| `... --repo backend` / `--repo frontend` | plan lub apply wybranego repozytorium |
| `... --fetch` | opcjonalny odczytowy `git fetch --no-tags origin <gałąź źródłowa>` przed planem |
| `... --apply` | wykonuje lokalny plan tylko gdy nie jest zablokowany (fast-forward albo merge zachowujący commity protokołu); bez push/deploy |
| `... --mode prod [--owner-consent-prod BRA-...]` | plan dla PROD; bez osobnej zgody blokada `PROD_CONSENT_REQUIRED`; `--apply` zawsze blokowany `PROD_APPLY_FORBIDDEN` |
| `... --dispatch-prod-approved` | tylko informacja, że dyspozycja ma `prod_approved=true` (nie zastępuje zgody na PROD) |
| `... --check-dev` | opcjonalny odczytowy health-check własnych adresów DEV (frontend 200, backend 403) |

Źródła i rozdzielenie protokołu:

- backend: źródło `origin/prod`; frontend: źródło `origin/main`
  (`sync.accepted_sources`);
- protokół (`braggly-protocol/` + towarzyszące `.github/ISSUE_TEMPLATE/`) jest
  klasyfikowany osobno na podstawie plików commitów; lokalne commity wyłącznie
  protokołu są zachowywane, a źródło modyfikujące ścieżki protokołu blokuje
  synchronizację (`source_mixes_protocol`);
- aktualizacja protokołu odbywa się wyłącznie przez
  `scripts/braggly-protocol-install.py` z gałęzi `testy`; wynik planu podaje
  `protocol.update_available` i podpowiedź instalatora, ale synchronizacja
  aplikacji nigdy nie podmienia plików protokołu.

Blokady bez utraty danych (kod wyjścia `2`, brak mutacji):

- rozbieżne historie bez wspólnego przodka (`no_merge_base`);
- lokalne commity poza ścieżkami protokołu (`unknown_local_commits`) oraz
  commity mieszające protokół i kod (`mixed_local_commit`);
- nieznane lokalne zmiany śledzone lub pliki nieśledzone
  (`unknown_local_changes`, `unknown_local_files`), zmiany staged
  (`staged_changes`), modyfikacje plików sekretów (`secret_local_changes`);
- zmiany źródła w chronionych ścieżkach (`protected_source_change`: m.in.
  `frontend/next.config.mjs`, `frontend/src/styles/globals.css`,
  `frontend/.env.local`) lub w plikach sekretów (`source_changes_secrets`);
- konflikty scalenia wykrywane bez mutacji drzewa roboczego
  (`git merge-tree --write-tree`; `merge_conflict`);
- operacja Git w toku, zła gałąź lokalna, brak lub niezgodność `origin`,
  brak ref źródłowej, zmiana plików chronionych, `dev-secrets/` lub stashy
  przed/po operacji.

Dozwolone lokalne zmiany w plikach chronionych (`next.config.mjs`,
`src/styles/globals.css`, `.env.local`) oraz nieśledzone pliki sekretów są
zachowywane i weryfikowane hashem przed/po; stash lista jest porównywana
(`stash list --format=%H`). Mechanizm nie używa `reset --hard`, `stash`,
`clean`, `rebase`, `checkout` na inną gałąź ani `push`.

Raportowanie i niezależność wykonawców:

- wynik JSON zawiera `dev.frontend_url`, `dev.backend_url`,
  `dev.isolated_per_executor=true`, `dev.reported` (lokalna gałąź, lokalny SHA,
  ref i SHA źródła dla każdego repozytorium), a opcjonalnie `dev.health`;
  pomocnicza funkcja `report_summary(result)` buduje zwięzłe podsumowanie
  URL/SHA do umieszczenia w raporcie Issue;
- każdy wykonawca uruchamia plan/apply samodzielnie na swoim hoście i raportuje
  wyłącznie własne DEV; DEV `bra` (`bragglydev`/`bragglybackenddev`) i DEV
  `brao` (`braggly-lai`/`bragglybackend-lai`) są rozdzielone w konfiguracji;
- PROD jest tylko planowany i wymaga osobnej zgody właściciela; mechanizm nie
  wykonuje wdrożeń Railway/Vercel ani zmian gałęzi `prod`/`main`.

## 6. Pobieranie dyspozycji: OpenCode (`brao`) i Codex (`bra`)

### OpenCode (`brao`, VM) — bez zmian

Alias `brao` jest instalowany przez `scripts/braggly-install-brao-alias.sh`
(blok markera w `~/.bashrc` i `~/.zshrc`). Funkcja powłoki:

1. jeśli jesteśmy w tmux i sesja `brao` istnieje — przełącza do niej;
2. jeśli jesteśmy w tmux i sesji nie ma — tworzy sesję odłączoną (`-d`) i
   przełącza;
3. poza tmux — tworzy/dołącza sesję `tmux new-session -A -s brao`.

W sesji tmux uruchamiany jest wrapper:

```
OPENCODE_CONFIG=~/.config/lai-native-dev/opencode.json \
OPENCODE_DISABLE_AUTOUPDATE=true SHELL=/bin/bash \
python3 scripts/braggly-start.py --executor brao --hold-on-error
```

Wrapper `scripts/braggly-start.py` obsługuje wyłącznie `brao`:

1. wykonuje preflight (platforma/host, instrukcje, repozytoria i gałąź);
2. wywołuje `pull`: znajduje aktywną dyspozycję, przejmuje ją lub wznawia
   deterministyczny claim i weryfikuje handoff;
3. przy aktywnej dyspozycji uruchamia
   `opencode --standalone --prompt <prompt z handoffem>`;
4. przy braku aktywnej dyspozycji uruchamia `opencode --standalone` bez zadania;
5. przy błędzie protokołu/konflikcie **nie przekazuje zakresu modelowi**,
   wypisuje `BRAGGLY BLOCKED: ...` i przy `--hold-on-error` pozostawia otwartą
   powłokę w sesji tmux.

Dodatkowo pasywny plugin OpenCode
`.opencode/plugins/braggly-dispatch/index.ts` (rejestrowany w
`.opencode/opencode.jsonc` ścieżką absolutną) nasłuchuje promptu. Wpisanie w
OpenCode **dokładnie** `brao` (także przy ręcznie uruchomionym `opencode` w
workspace) uruchamia `scripts/braggly-brao-trigger.py`, który pobiera/wznawia
aktywną dyspozycję i podmienia prompt na handoff. Plugin nie wykonuje żadnych
operacji sieciowych przy starcie TUI i nie reaguje na dłuższe teksty ani
prompty z załącznikami. Zmiany mechanizmu `bra` nie naruszają żadnej z tych
ścieżek OpenCode.

### Codex (`bra`, Mac Studio) — alias użytkownika + wyzwalacz w agencie

Protokół **nie instaluje, nie zastępuje i nie modyfikuje** aliasu `bra` ani
plików RC. Na Macu użytkownik ma istniejący alias:

```bash
alias bra='tmux new-session -A -s bra -c "$HOME/projekty/braggly"'
```

Przepływ pracy:

1. Użytkownik wpisuje `bra` w powłoce — alias otwiera/wznawia wyłącznie sesję
   tmux `bra` w workspace `~/projekty/braggly`.
2. Użytkownik samodzielnie uruchamia w sesji `codex` albo `codex-ds` (wybór
   dostawcy modelu należy do użytkownika). Protokół nie narzuca binarki, nie
   uruchamia agenta i nie modyfikuje konfiguracji dostawców modeli.
3. W uruchomionym agencie użytkownik wpisuje jako całą wiadomość dokładnie
   `bra`. Zgodnie z `AGENTS.md` agent uruchamia:

   ```bash
   python3 scripts/braggly-bra-trigger.py --root "$PWD" --message bra
   ```

Wyzwalacz `scripts/braggly-bra-trigger.py` (analogiczny do
`braggly-brao-trigger.py`, ale dla `executor=bra`):

1. reaguje wyłącznie na dokładny prompt `bra` (inne wiadomości zwracają
   `{"matched": false}`);
2. wywołuje `pull` dla `executor=bra` — znajduje aktywną dyspozycję, przejmuje
   ją lub wznawia deterministyczny claim hosta i weryfikuje handoff;
3. sprawdza spójność handoffu (`executor`, `state=in-progress`, `dispatch_id`,
   `claim_id`, `host`, niepusty `prompt`);
4. wypisuje JSON z `matched`, `executor`, `dispatch_id`, `claim_id`, `issue`,
   `issue_url`, `resumed` i `prompt` (pełny handoff z zakresem, kryteriami,
   uprawnieniami, repo_state i DEV);
5. przy braku aktywnej dyspozycji, konflikcie lub błędzie walidacji kończy się
   kodem niezerowym i komunikatem `BRAGGLY BLOCKED: ...` — agent zatrzymuje się
   bez wykonywania zmian i bez przekazywania niezweryfikowanego zakresu.

`scripts/braggly-install-bra.sh` jest wyłącznie weryfikatorem plików protokołu
i wyzwalacza (`--root`, opcjonalnie `--dry-run`); nigdy nie zapisuje plików RC,
nie tworzy funkcji `bra`, nie zmienia tmux ani konfiguracji dostawców modeli.
Wrapper `scripts/braggly-start.py` nie obsługuje uruchamiania Codexa (dla
`--executor bra` zwraca komunikat z instrukcją użycia wyzwalacza). Szerszy opis
pracy i weryfikacji na Macu: [`mac-codex-install.md`](mac-codex-install.md).

Uwaga: VM nie ma dostępu do Maca ani zainstalowanego `codex`/`codex-ds`;
instalacja i test wyzwalacza `bra` na Macu są oznaczone jako `NOT RUN` w
raportach wdrożenia.

## 7. Claim, handoff i wykrywanie konfliktów

- `claim_id` jest deterministyczny:
  `{EXECUTOR}-CLAIM-{sha256(dispatch_id + NUL + executor + NUL + host)[:24]}`.
  `session_id`/`session_key` może opcjonalnie zastąpić host (świadome
  rozdzielenie sesji).
- Przejęcie zapisuje komentarz z widoczną treścią oraz ukrytym markerem HTML
  `<!-- braggly-claim ... -->` zawierającym `dispatch_id`, `executor`, `issue`,
  `host`, `claim_id`, `dispatch_digest` (SHA-256 kanonicznego JSON) oraz
  początkowe `backend_head` i `frontend_head`.
- Ponowne uruchomienie na tym samym hoście z tym samym `claim_id` wznawia
  własny claim (brak duplikatu komentarza, także po częściowej awarii zapisu).
- Inny host lub inny `claim_id` przy `in-progress` → `ConflictError`; protokół
  nie nadpisuje cudzego claimu ani etykiet.
- Zmiana treści dyspozycji po przejęciu (inny digest niż w markerze) →
  `ConflictError` w `handoff`/`report`; wymagana decyzja właściciela.
- Wykrycie więcej niż jednego markera claimu z różnymi `claim_id` → konflikt.
- `handoff` wymaga zgodności `executor`, `dispatch_id`, `claim_id`, hosta,
  statusu `in-progress` i digestu; zwraca m.in. `scope`, `acceptance`,
  `permissions`, `dev`, `repos`, `base_branch`, `repo_state` oraz gotowy
  `prompt`.
- Raport może złożyć wyłącznie właściciel aktywnego claimu z tym samym hostem.

## 8. Raportowanie

Raport `reported` wymaga `--results` i `--dev-check`; raport `blocked` wymaga
`--note`. Treść można podać inline albo z plików (`--results-file`,
`--dev-check-file`, `--note-file`), co ułatwia wieloliniowy raport i unikanie
problemów z cytowaniem w powłoce. Pliki pomocnicze nie powinny znajdować się w
śledzonych repozytoriach i nie mogą zawierać sekretów.

Raport:

1. waliduje claim, host, digest i status (`in-progress` albo idempotentne
   ponowienie w stanie końcowym);
2. waliduje opcjonalne `--commit-backend SHA` / `--commit-frontend SHA`
   (pełne 40 znaków, istniejący commit będący przodkiem bieżącego `HEAD`);
3. buduje raport z metadanymi, zakresem, kryteriami odbioru, uprawnieniami,
   tabelą obu repozytoriów (gałąź, HEAD SHA, upstream, zmiany w drzewie, commit
   raportu), listą commitów i plików od przejęcia, wynikami testów, weryfikacją
   DEV i uwagami;
4. zapisuje lokalną kopię atomowo w
   `reports/YYYY-MM-DD-<dispatch_id>-issue-<N>.md` (istniejący plik dla tej
   pary `dispatch_id`/Issue jest aktualizowany);
5. publikuje komentarz w Issue z ukrytym markerem
   `<!-- braggly-report dispatch_id=... executor=... issue=... claim_id=...
   state=... dispatch_digest=... digest=... -->`;
6. zmienia etykietę statusu na `status:review` (raport) albo `status:blocked`
   (blokada) i weryfikuje odczytem;
7. **nie zamyka Issue**; `issue_closed` w wyniku zawsze pozostaje `false`.

Idempotencja: ponowne `report` z tym samym stanem i `claim_id` nie tworzy
drugiego komentarza — zwraca `reused: true` i odtwarza lokalny plik raportu.
Jeśli POST komentarza się udał, ale odpowiedź zaginęła, CLI szuka markera
raportu w komentarzach i kończy operację bez duplikatu. Zmiana stanu
(`reported` ↔ `blocked`) po stanie końcowym wymaga decyzji właściciela
(ponownego zatwierdzenia).

W raporcie nie ujawnia się zawartości plików sekretów — tabela repozytoriów
wymienia wyłącznie nazwy plików zmienionych/nieśledzonych.

## 9. Aktualizacja DEV i synchronizacja zaakceptowanego kodu

- Po zmianie kodu wykonawca samodzielnie aktualizuje wyłącznie własne DEV i
  weryfikuje efekt (health-check HTTP, testy/lint/build, logi bez sekretów).
  Wynik weryfikacji DEV jest obowiązkowy w raporcie; jeśli DEV nie dotyczy
  zmiany, należy wpisać jawnie `NOT APPLICABLE` z powodem.
- DEV `brao`: usługi systemd `braggly-lai-frontend.service` i
  `braggly-lai-backend.service`; skrypty startowe
  `scripts/start-frontend-dev.sh`, `scripts/start-backend-dev.sh`.
- DEV `bra`: lokalna procedura na Macu; nie modyfikować usług VM ani PROD.
- Raport nie jest odbiorem. Issue zamyka wyłącznie właściciel po akceptacji.
- Do zamknięcia Issue nie synchronizujemy kodu z innymi środowiskami.
- Przed zadaniem aplikacyjnym wykonawca uruchamia najpierw plan odczytowy
  `scripts/braggly-sync.py` (źródła: backend `origin/prod`, frontend
  `origin/main`), a lokalny `--apply` tylko jeśli plan nie jest zablokowany i
  dyspozycja na to pozwala. Alternatywne bezpieczne
  `git fetch` + `git merge --ff-only` jest dopuszczalne wyłącznie przy czystym
  drzewie poza chronionymi plikami DEV i gdy nie wymaga nowej gałęzi. W razie
  rozbieżności, nieznanego lokalnego kodu, brudnego drzewa lub konfliktu —
  stop i blokada; bez `reset --hard`, `stash`, `clean`, `rebase`, `checkout`
  na inną gałąź, `push` i bez PR.
- Każdy wykonawca synchronizuje samodzielnie własne kopie robocze i raportuje
  własne DEV (URL + SHA); zmiana PROD wymaga osobnej zgody właściciela i nigdy
  nie jest wykonywana automatycznie przez mechanizm synchronizacji.

## 10. Ograniczenia gwarancji i bezpieczeństwa

GitHub Issues API nie oferuje transakcyjnego CAS dla etykiet i komentarzy.
Protokół zapewnia:

- lokalną blokadę `flock` na Issue w `.braggly/locks/issue-N.lock`
  (serializacja sesji na tym samym hoście),
- deterministyczny `claim_id` i markery w komentarzach,
- digest treści dyspozycji i weryfikację odczytem po zapisie,
- wykrywanie równoległych claimów i zmian treści po przejęciu,
- etykietę wykonawcy i walidację platformy/hosta.

Nie da się całkowicie wyeliminować wyścigu sieciowego między hostami w
momencie zapisu komentarza i etykiety. Wykryte współbieżne markery zatrzymują
pracę i wymagają decyzji właściciela; nie wolno obchodzić konfliktu, usuwać
komentarzy ani zmieniać `claim_id`. Model zaufania zakłada, że Issue i etykiety
modyfikują wyłącznie właściciel i zaufani wykonawcy z uprawnieniami do repo.

Testy techniczne protokołu (jednostkowe) działają wyłącznie offline na
fałszywym API, tymczasowych repozytoriach Git i tymczasowych plikach RC; nie
zapisują do zdalnych Issues i nie wysyłają promptów do modeli. Test end-to-end z
prawdziwą dyspozycją wymaga Issue utworzonego i zatwierdzonego przez
właściciela.

## 11. Wersjonowanie i dystrybucja z GitHuba

Kompletna implementacja protokołu (instrukcje `AGENTS.md` i
`AGENTS.opencode.md`, skrypty CLI/start/synchronizacji/wyzwalaczy/aliasu
`brao`, konfiguracja, dokumentacja, testy, szablony Issue i raporty) jest
wersjonowana w publicznym
repozytorium `kielak1/braggly` na istniejącej gałęzi `testy`, w katalogu
`braggly-protocol/`. Wybór gałęzi i weryfikacja braku wdrożenia produkcyjnego
(w tym odrzucenie `dev` z powodu powiązania z Railway) są opisane w
[`INSTALL-FROM-GITHUB.md`](INSTALL-FROM-GITHUB.md). `prod` i `main` pozostają
nietknięte, a push jest fast-forward bez tworzenia nowej gałęzi/PR.

Instalacja i aktualizacja na obu maszynach odbywa się na podstawie zawartości
GitHuba przez `braggly-protocol/install.py` (po instalacji dostępny także jako
`scripts/braggly-protocol-install.py`). Domyślny workspace zależy od systemu:
macOS `~/projekty/braggly` (Codex / codex-ds), VM Linux
`~/projekty-opencode/braggly` (OpenCode):

```bash
# Mac (bra): ~/projekty/braggly
# VM (brao): ~/projekty-opencode/braggly
ROOT="${BRAGGLY_ROOT:-$HOME/projekty/braggly}"   # VM: ustaw odpowiednią ścieżkę
curl -fsSL https://raw.githubusercontent.com/kielak1/braggly/testy/braggly-protocol/install.py \
  | python3 - --root "$ROOT" --ref testy
# kolejna aktualizacja:
python3 "$ROOT/scripts/braggly-protocol-install.py" --root "$ROOT"
```

Instalator pobiera snapshot katalogu `braggly-protocol/workspace/` dla
rozwiązanego commita z GitHuba, waliduje listę dozwolonych ścieżek i wymagane
pliki, tworzy kopie zapasowe zmienianych plików w
`.braggly/backups/protocol-<timestamp>/`, zapisuje metadane wersji w
`.braggly/protocol-version.json` i generuje lokalny `.opencode/opencode.jsonc`
z absolutną ścieżką pluginu. Nie modyfikuje kodu aplikacji, repozytoriów
`backend/`/`frontend/`, plików `.env*`, `dev-secrets/*`, `frontend/next.config.mjs`,
aliasu `bra`, plików RC ani konfiguracji dostawców modeli. Szczegóły i
weryfikacja: [`INSTALL-FROM-GITHUB.md`](INSTALL-FROM-GITHUB.md).
