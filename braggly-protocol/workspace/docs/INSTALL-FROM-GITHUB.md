# Braggly — instalacja i aktualizacja protokołu BRA-001 z GitHuba

Protokół Braggly BRA-001 jest wersjonowany w publicznym repozytorium
[`kielak1/braggly`](https://github.com/kielak1/braggly) na istniejącej gałęzi
`lai-control`, w katalogu [`braggly-protocol/`](https://github.com/kielak1/braggly/tree/lai-control/braggly-protocol).
Zawiera on wszystkie pliki protokołu przeznaczone do workspace Braggly
(odpowiednik `braggly-protocol/workspace/`), instalator z GitHuba oraz szablony
Issue w `.github/ISSUE_TEMPLATE/`.

Zakres instalacji jest ograniczony do plików protokołu: instalator **nie
modyfikuje** kodu aplikacji, repozytoriów `backend/` i `frontend/`, plików
konfiguracji DEV (`frontend/next.config.mjs`), plików `.env*`, katalogu
`dev-secrets/`, aliasu powłoki `bra`, plików RC ani konfiguracji dostawców
modeli (`codex`/`codex-ds`). Zmieniane pliki są kopiowane do
`.braggly/backups/protocol-<timestamp>/`, a metadane wersji trafiają do
`.braggly/protocol-version.json`.

Domyślny workspace zależy od platformy:

- Mac Studio (`bra`, Codex / codex-ds): `~/projekty/braggly`,
- VM Linux (`brao`, OpenCode): `~/projekty-opencode/braggly`.

## 1. Instalacja / aktualizacja na obu maszynach

Wymagania: `python3` (biblioteka standardowa), dostęp do GitHuba (publiczne
repozytorium, bez tokenów), istniejący katalog workspace Braggly z katalogami
`backend/` i `frontend/`.

### OpenCode (`brao`, VM Linux)

```bash
ROOT="${BRAGGLY_ROOT:-$HOME/projekty-opencode/braggly}"
curl -fsSL https://raw.githubusercontent.com/kielak1/braggly/lai-control/braggly-protocol/install.py \
  | python3 - --root "$ROOT" --ref lai-control
```

Następnie (jeśli alias nie jest jeszcze zainstalowany lub ma być odświeżony):

```bash
sh "$ROOT/scripts/braggly-install-brao-alias.sh" --dry-run
sh "$ROOT/scripts/braggly-install-brao-alias.sh"
source ~/.bashrc   # lub ~/.zshrc; następnie sprawdź: type brao
```

### Codex / codex-ds (`bra`, Mac Studio)

```bash
ROOT="${BRAGGLY_ROOT:-$HOME/projekty/braggly}"
curl -fsSL https://raw.githubusercontent.com/kielak1/braggly/lai-control/braggly-protocol/install.py \
  | python3 - --root "$ROOT" --ref lai-control
```

Następnie (na macOS):

```bash
sh "$ROOT/scripts/braggly-install-bra.sh" --root "$ROOT" --dry-run
sh "$ROOT/scripts/braggly-install-bra.sh" --root "$ROOT"
```

> `scripts/braggly-install-bra.sh` jest wyłącznie weryfikatorem plików
> protokołu i wyzwalacza `scripts/braggly-bra-trigger.py`. **Nie instaluje ani
> nie modyfikuje aliasu `bra`, plików RC, tmux ani konfiguracji dostawców
> modeli.** Istniejący alias użytkownika
> `alias bra='tmux new-session -A -s bra -c "$HOME/projekty/braggly"'`
> pozostaje bez zmian. Przepływ pracy: `bra` → ręcznie `codex` albo `codex-ds`
> → w agencie wpisz `bra`. Szczegóły:
> [`mac-codex-install.md`](mac-codex-install.md).

## 2. Kolejne aktualizacje

Po pierwszej instalacji w workspace jest lokalny instalator
`scripts/braggly-protocol-install.py`. Aktualizacja pobiera najnowszy stan
katalogu `braggly-protocol/` z GitHuba (domyślnie gałąź `lai-control`) i podmienia
wyłącznie pliki zarządzane protokołem:

```bash
# Mac (bra): ROOT="$HOME/projekty/braggly"; VM (brao): ROOT="$HOME/projekty-opencode/braggly"
ROOT="${BRAGGLY_ROOT:-$HOME/projekty/braggly}"
python3 "$ROOT/scripts/braggly-protocol-install.py" --root "$ROOT" --dry-run
python3 "$ROOT/scripts/braggly-protocol-install.py" --root "$ROOT"
```

Zamiast lokalnego instalatora można zawsze użyć jednolinijkowca `curl ... | python3 -`
z sekcji 1 — jest to zarazem sposób pierwszej instalacji i aktualizacji.

Przydatne opcje:

| Opcja | Znaczenie |
|---|---|
| `--root DIR` | katalog workspace (domyślnie `$BRAGGLY_ROOT`, a bez niego na macOS `~/projekty/braggly`, na VM Linux `~/projekty-opencode/braggly`) |
| `--ref REF` | gałąź/tag/SHA protokołu (domyślnie `lai-control`; można wskazać pełny SHA commita dla powtarzalności) |
| `--dry-run` | pokaż plan CREATE/UPDATE/WOULD_* bez zapisu plików |
| `--source-dir DIR` | lokalny checkout repozytorium/katalog `braggly-protocol/` (testy/offline) |

Domyślnie instalator pobiera drzewo GitHuba dla podanego ref, ustala dokładny
`commit_sha`, a następnie pobiera pliki z `raw.githubusercontent.com` dla tego
właśnie commita (snapshot jest spójny w ramach jednego uruchomienia). SHA
źródła i hashe plików są zapisywane w `.braggly/protocol-version.json`.

> **Pamięć podręczna CDN:** `raw.githubusercontent.com/.../lai-control/...` jest
> buforowany przez CDN GitHuba (`Cache-Control: max-age=300`, do 5 minut).
> Bezpośrednio po pushu URL gałęzi może więc chwilowo zwracać poprzednią wersję
> pliku, mimo że commit na gałęzi jest już nowy. Sam instalator zawsze pobiera
> pliki po rozwiązanym `commit_sha` (URL z pełnym SHA), więc po uruchomieniu
> działa na spójnym snapshotcie. Dla powtarzalnej instalacji można od razu
> wskazać pełny SHA w URL i w `--ref`:
>
> ```bash
> SHA=<pełny-40-znakowy-SHA>
> curl -fsSL "https://raw.githubusercontent.com/kielak1/braggly/$SHA/braggly-protocol/install.py" \
>   | python3 - --root "$ROOT" --ref "$SHA"
> ```
>
> Gdy bootstrap z URL gałęzi zwróci błąd `GitHub nie zwrócił listy plików
> drzewa` (starsza wersja `install.py`), odczekaj do wygaśnięcia cache lub
> użyj URL z SHA.

## 3. Weryfikacja po instalacji / aktualizacji

```bash
cd "$ROOT"
python3 scripts/braggly-dispatch.py doctor --executor brao --offline   # VM
# python3 scripts/braggly-dispatch.py doctor --executor bra --offline  # Mac (~/projekty/braggly)
python3 scripts/braggly-sync.py --executor brao --repo all             # plan odczytowy
python3 -m unittest discover -s tests -v
python3 -c 'import json,pathlib; d=json.loads(pathlib.Path(".braggly/protocol-version.json").read_text()); print(d["source"], d["source_ref"], d["commit_sha"])'
```

Na Macu dodatkowo sprawdź integrację `bra` bez modyfikowania powłoki:
`sh scripts/braggly-install-bra.sh --root "$ROOT" --dry-run`.

Testy `unittest` są w pełni offline (fałszywe API GitHub, tymczasowe
repozytoria Git/RC); nie zapisują Issue i nie uruchamiają modeli. Sprawdzają
m.in. wyzwalacz `bra`, brak uruchamiania Codexa przez wrapper, brak modyfikacji
aliasu `bra`/RC przez weryfikator, instalator protokołu (w tym
`scripts/braggly-sync.py`) oraz mechanizm synchronizacji na izolowanych
tymczasowych repozytoriach (obu wykonawców, blokady konfliktów/nieznanego kodu,
ochronę plików DEV, sekretów i stashy, rozdzielenie protokołu i brak zgody na
PROD).

## 4. Bezpieczeństwo i granice

- Repozytorium `kielak1/braggly` jest publiczne; instalator nie wymaga ani nie
  przyjmuje tokenów/sekretów. Nie podawaj w komendach żadnych tokenów.
- Instalator akceptuje wyłącznie ścieżki z listy dozwolonych (instrukcje,
  `config/`, `scripts/`, `docs/`, `tests/`, `reports/`, `.opencode/plugins/`) i
  odrzuca m.in. `.env*`, `dev-secrets/`, `frontend/`, `backend/`.
- Instalator nigdy nie usuwa plików i nie zmienia:
  `frontend/next.config.mjs`, `frontend/.env.local`,
  `frontend/src/styles/globals.css`, `backend/.env*`, `dev-secrets/*`, stashy
  Git, aliasu `bra`, plików RC powłok, konfiguracji tmux, konfiguracji
  dostawców modeli (`codex`/`codex-ds`) ani konfiguracji usług.
- Mechanizm synchronizacji (`scripts/braggly-sync.py`) jest instalowany jako
  plik protokołu, ale nie jest automatycznie uruchamiany przez instalator.
  Pozwala wyłącznie na lokalny plan/apply (źródła: backend `origin/prod`,
  frontend `origin/main`), chroni pliki DEV/sekrety/stashe, blokuje konflikty i
  nieznany lokalny kod, nie pushuje i nie wdraża; PROD wymaga osobnej zgody
  właściciela (`--mode prod --owner-consent-prod BRA-...`, a `--apply` w PROD
  jest zabronione).
- `.opencode/opencode.jsonc` jest generowany lokalnie z absolutną ścieżką
  pluginu dla danego workspace (nie jest kopiowany z innej maszyny).
- Sposób uruchamiania agenta należy do użytkownika. Na Macu alias `bra` służy
  wyłącznie do wejścia do sesji tmux w `~/projekty/braggly`; użytkownik sam
  uruchamia `codex` albo `codex-ds` i wpisuje w agencie `bra`, co wywołuje
  `scripts/braggly-bra-trigger.py` zgodnie z `AGENTS.md`. Na VM OpenCode działa
  jak dotychczas: alias `brao` z wrapperem auto-pull oraz prompt `brao` przez
  plugin `braggly-dispatch`.
- Nie commituj do repozytorium protokołu żadnych plików sekretów ani wartości
  zmiennych środowiskowych. W Issue, raportach, logach i promptach podawaj
  wyłącznie nazwy plików i statusy.

## 5. Gałąź `lai-control` i brak wdrożenia produkcyjnego

Protokół jest publikowany na istniejącej gałęzi `lai-control` repozytorium
`kielak1/braggly`. Wybór i weryfikacja przed push:

- repozytorium nie ma workflow GitHub Actions (`.github/workflows` ani
  zarejestrowanych workflow) i nie ma skonfigurowanych webhooków w repozytorium,
  więc push nie uruchamia pipeline'u GitHub Actions;
- wdrożenia Railway `braggly-prod / production` są tworzone dla commitów z
  gałęzi `prod` (ostatni deployment `592a8e5…` = `origin/prod`); `prod` ani
  `main` nie są modyfikowane;
- **`dev` nie został wybrany:** w GitHub Deployments API istnieją rekordy
  deploymentu w środowiskach `braggly-prod / production` oraz `braggly-prod / dev`
  dla commita `8b5182d` (2026-07-05), który występuje wyłącznie na gałęzi
  `dev` (później oznaczone jako `inactive`). Oznacza to ryzyko powiązania
  pushy na `dev` z wdrożeniem produkcyjnym, dlatego `dev` jest pomijany;
- Dawna gałąź `testy` (obecnie `lai-control`) wskazywała wcześniej `90bfb55` (0 commitów przed `prod`, 7 za
  `prod`; ostatni commit z 2025-04-21), jest ancestorem `592a8e5`, więc push
  jest zwykłym fast-forwardem (bez force), bez nowej gałęzi i bez PR;
- nowy commit dotyczy wyłącznie katalogu `braggly-protocol/` oraz szablonów
  `.github/ISSUE_TEMPLATE/` — nie zmienia żadnego pliku w `backend/` (katalog
  aplikacji backend, w którym znajduje się `nixpacks.toml`), `frontend/` ani
  plików środowiskowych. Nie modyfikuje kodu aplikacji.
- Po push należy potwierdzić w GitHub Deployments API, że nie powstał żaden
  nowy deployment produkcyjny (`prod`/`production`), a następnie można wykonać
  instalację/aktualizację na obu maszynach zgodnie z sekcją 1.

### Wynik publikacji (2026-12-25)

- Historyczny push na ówczesną gałąź `testy` wykonany jako fast-forward:
  `90bfb55..3930ee5` (dystrybucja protokołu), następnie `3930ee5..549186d`
  (poprawka parsera odpowiedzi Git Trees API + test regresyjny). Nową gałąź,
  PR ani Issue nie utworzono.
- GitHub Deployments API: liczba deploymentów pozostała **30** (bez zmian),
  dla commitów `3930ee5` i `549186d` liczba deploymentów wynosi **0**;
  najnowszy wpis to nadal `592a8e5` (2026-12-23).
- GitHub Actions: `total_count = 0`; ówczesne statusy/check-runs dla `testy`: brak.
- Ówczesne zdalne gałęzie (stan historyczny przed porządkowaniem): `prod` = `592a8e5`, `main` = `1c0acac`,
  `dev` = `8b5182d`.
- Instalacja z GitHuba zweryfikowana na tymczasowym workspace: pobranie
  `install.py` po pełnym SHA `549186d...` + `--ref lai-control` utworzyło 18 plików
  protokołu, zapisało `.braggly/protocol-version.json` z
  `commit_sha = 549186d3699dae439c37769922980229eceb05db` i pozostawiło
  nienaruszone pliki chronione; drugie uruchomienie lokalnego instalatora
  było idempotentne (`bez_zmian=18`).
- **Korekta mechanizmu uruchamiania Codexa (2026-12-25):** commit
  `1ed7d9304b4405cb784bfac194c1a518f6447520` (fast-forward
  `7da3515..1ed7d93`, bez force) dodał wyzwalacz `bra` dla działającego agenta,
  zamienił `braggly-install-bra.sh` na weryfikator bez modyfikacji aliasu/RC,
  ustawił workspace Maca `~/projekty/braggly` i zachował OpenCode `brao` bez
  zmian. Weryfikacja: 57 testów offline PASS; instalacja z GitHuba po pełnym
  SHA utworzyła 20 plików, pliki chronione i `.zshrc` z aliasem `bra` pozostały
  nienaruszone, aktualizator idempotentny (`bez_zmian=20`); deploymenty nadal
  30 (0 dla nowego commita), Actions `total_count = 0`; `prod`, `main`, `dev`
  bez zmian. Pełny opis:
  [`../reports/2026-12-25-braggly-codex-trigger-fix.md`](../reports/2026-12-25-braggly-codex-trigger-fix.md).

## 6. Powiązane pliki w repozytorium

- [`braggly-protocol/install.py`](https://github.com/kielak1/braggly/blob/lai-control/braggly-protocol/install.py)
- [`braggly-protocol/README.md`](https://github.com/kielak1/braggly/blob/lai-control/braggly-protocol/README.md)
- [`braggly-protocol/workspace/AGENTS.md`](https://github.com/kielak1/braggly/blob/lai-control/braggly-protocol/workspace/AGENTS.md)
- [`braggly-protocol/workspace/AGENTS.opencode.md`](https://github.com/kielak1/braggly/blob/lai-control/braggly-protocol/workspace/AGENTS.opencode.md)
- [`braggly-protocol/workspace/docs/operations.md`](https://github.com/kielak1/braggly/blob/lai-control/braggly-protocol/workspace/docs/operations.md)
- [`braggly-protocol/workspace/reports/2026-12-25-braggly-protocol-wdrozenie.md`](https://github.com/kielak1/braggly/blob/lai-control/braggly-protocol/workspace/reports/2026-12-25-braggly-protocol-wdrozenie.md)
- [`braggly-protocol/workspace/reports/2026-12-25-braggly-codex-trigger-fix.md`](https://github.com/kielak1/braggly/blob/lai-control/braggly-protocol/workspace/reports/2026-12-25-braggly-codex-trigger-fix.md)
- [`braggly-protocol/workspace/scripts/braggly-bra-trigger.py`](https://github.com/kielak1/braggly/blob/lai-control/braggly-protocol/workspace/scripts/braggly-bra-trigger.py)
- [`.github/ISSUE_TEMPLATE/`](https://github.com/kielak1/braggly/tree/lai-control/.github/ISSUE_TEMPLATE)
