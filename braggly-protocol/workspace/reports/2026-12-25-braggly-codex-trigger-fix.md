# Braggly — korekta mechanizmu uruchamiania Codexa (BRA-001)

**Data:** 2026-12-25  \
**Wykonawca:** OpenCode (`brao`, VM `lima-lai-agent`)  \
**Gałąź publikacji:** `testy` (`kielak1/braggly`, katalog `braggly-protocol/`)  \
**Status:** zaimplementowane, przetestowane offline i przygotowane do publikacji.

## 1. Problem i wymaganie

Poprzednia wersja protokołu zakładała, że alias `bra` na Macu jest instalowany
przez `scripts/braggly-install-bra.sh` i uruchamia wrapper
`scripts/braggly-start.py --executor bra`, który sam wywoływał
`codex --cd <workspace> <prompt>`. Było to niezgodne z rzeczywistym sposobem
pracy właściciela:

1. istniejący alias `alias bra='tmux new-session -A -s bra -c "$HOME/projekty/braggly"'`
   ma pozostać niezmieniony i służyć wyłącznie do wejścia do sesji tmux;
2. użytkownik samodzielnie uruchamia `codex` albo `codex-ds` (wybór dostawcy
   modelu należy do użytkownika);
3. w uruchomionym agencie wpisuje dokładnie `bra`, co ma pobrać i wykonać
   dyspozycję z GitHub Issues.

Protokół musi działać niezależnie od wybranego dostawcy modelu, nie może
zastępować aliasu powłoki, narzucać sposobu uruchamiania Codexa ani modyfikować
konfiguracji dostawców modeli. Rzeczywisty workspace Codexa na Macu to
`~/projekty/braggly`.

## 2. Wprowadzone zmiany

- **Nowy wyzwalacz `scripts/braggly-bra-trigger.py`** — odpowiednik
  `braggly-brao-trigger.py` dla wykonawcy `bra`:
  - reaguje wyłącznie na dokładny prompt `bra`;
  - wywołuje `pull(executor="bra")` (aktywna dyspozycja → claim/wznowienie
    deterministycznego claimu → zweryfikowany handoff);
  - waliduje spójność handoffu (`executor=bra`, `state=in-progress`,
    `dispatch_id`, `claim_id`, host, niepusty `prompt`);
  - zwraca JSON z `matched`, `executor`, `dispatch_id`, `claim_id`, `issue`,
    `issue_url`, `resumed`, `prompt`;
  - przy braku aktywnej dyspozycji/konflikcie/błędzie kończy się kodem
    niezerowym i komunikatem `BRAGGLY BLOCKED: ...` (fail closed).
- **`AGENTS.md`** — opisany rzeczywisty przepływ: niezmieniony alias `bra`
  (tylko tmux w `~/projekty/braggly`), ręczny wybór `codex`/`codex-ds` oraz
  wyzwalacz `bra`: agent ma uruchomić
  `python3 scripts/braggly-bra-trigger.py --root "$PWD" --message bra`
  i wykonać wyłącznie handoff; przy błędzie zatrzymać się. Zakazano modyfikacji
  aliasu, RC, sesji tmux i konfiguracji dostawców modeli.
- **`scripts/braggly-start.py`** — wrapper obsługuje wyłącznie `brao`
  (OpenCode) i nie buduje już polecenia `codex --cd ...`. Dla `--executor bra`
  zwraca komunikat z instrukcją użycia wyzwalacza (bez uruchamiania agenta,
  bez `pull`). Usunięto zależność `BRAGGLY_CODEX_BIN`.
- **`scripts/braggly-install-bra.sh`** — zamieniony w weryfikator integracji
  `bra`: sprawdza obecność plików protokołu i wyzwalacza, nigdy nie zapisuje
  plików, nie modyfikuje aliasu `bra`, plików RC, tmux ani konfiguracji
  `codex`/`codex-ds`. Nie wymaga macOS i nie zastępuje aliasu.
- **`scripts/braggly-dispatch.py`** — handoff `bra` informuje o wyzwalaczu w
  działającym agencie i niezależności od dostawcy modelu; walidacja instrukcji
  wymaga wyzwalacza, ścieżki `~/projekty/braggly`, aliasu użytkownika i wzmianki
  `codex-ds`; walidacja configu sprawdza opcjonalne pole `workspace`; `doctor`
  pokazuje skonfigurowany workspace; dla `brao` wymagane są nadal
  `braggly-start.py` i `braggly-brao-trigger.py`.
- **`config/braggly-protocol.json`** — dodano `workspace`:
  `~/projekty/braggly` dla `bra` oraz `~/projekty-opencode/braggly` dla `brao`.
- **`scripts/braggly-protocol-install.py`** — dodano wyzwalacz
  `scripts/braggly-bra-trigger.py` do wymaganych plików; domyślny workspace
  zależy od platformy: macOS `~/projekty/braggly`, Linux
  `~/projekty-opencode/braggly`.
- **Dokumentacja** — zaktualizowano `docs/BRA-001-protocol.md`,
  `docs/operations.md`, `docs/mac-codex-install.md`,
  `docs/INSTALL-FROM-GITHUB.md`, `docs/issue-template.md`,
  `README.md` dystrybucji oraz powiązane opisy w raporcie wdrożeniowym.
- **Testy** — dodano testy wyzwalacza `bra`, braku uruchamiania Codexa przez
  wrapper, niezmieniania aliasu/RC przez weryfikator `bra`, wymagań walidacji
  instrukcji i configu, ścieżek domyślnych instalatora; testy `brao` pozostały
  i przechodzą.

## 3. Zgodność z OpenCode (`brao`)

Sprawdzono, że analogiczne założenia nie naruszają dotychczasowego sposobu
pracy z OpenCode:

- alias `brao` i `scripts/braggly-install-brao-alias.sh` pozostały bez zmian:
  otwierają sesję tmux i uruchamiają wrapper `scripts/braggly-start.py
  --executor brao --hold-on-error`, który wykonuje preflight → `pull` →
  `opencode --standalone --prompt <handoff>` (lub bez promptu przy braku
  dyspozycji);
- pasywny plugin OpenCode `.opencode/plugins/braggly-dispatch/index.ts` i
  `scripts/braggly-brao-trigger.py` pozostały bez zmian; wpisanie dokładnie
  `brao` w OpenCode (w tym przy ręcznie uruchomionym `opencode` w workspace)
  nadal pobiera/wznawia dyspozycję;
- zmiany w `braggly-start.py` ograniczają się do rozdzielenia `bra` (który nie
  jest już uruchamiany przez wrapper) i nie zmieniają zachowania `brao`;
  odpowiednie testy wrappera i triggera `brao` przechodzą;
- nie modyfikowano konfiguracji dostawców modeli ani plików DEV/PROD.

## 4. Weryfikacja

| Sprawdzenie | Wynik | Szczegóły |
|---|---|---|
| `python3 -m unittest discover -s tests` | PASS | **57 testów, 0 błędów** (offline: fake GitHub API, tymczasowe repo Git/RC; testy wyzwalacza `bra`, braku uruchamiania Codexa przez wrapper, wyzwalacza `brao`, obu instalatorów, walidacji instrukcji/configu i instalatora protokołu) |
| `python3 -m py_compile scripts/braggly-dispatch.py scripts/braggly-start.py scripts/braggly-bra-trigger.py scripts/braggly-brao-trigger.py scripts/braggly-protocol-install.py tests/test_braggly_protocol.py` | PASS | brak błędów składni |
| `sh -n scripts/braggly-install-bra.sh scripts/braggly-install-brao-alias.sh` | PASS | brak błędów składni |
| `scripts/braggly-install-bra.sh` na tymczasowym `HOME` z aliasem `bra` | PASS | alias i pliki RC bajtowo bez zmian, brak backupów, brak zapisów; skrypt nie zawiera bloku instalacji aliasu |
| `scripts/braggly-start.py --executor bra --dry-run` | PASS | `mode: manual`, exit 1, komunikat o użyciu `scripts/braggly-bra-trigger.py`; brak `command`, brak `preflight`/`pull`, brak wywołania Codexa |
| `scripts/braggly-start.py --executor brao --dry-run` | PASS | `mode: idle`, preflight OK, planowane polecenie `opencode --standalone` (zachowanie OpenCode bez zmian) |
| `scripts/braggly-bra-trigger.py --root . --message "inny prompt"` | PASS | `{"matched": false}` bez kontaktu z GitHubem |
| `scripts/braggly-install-brao-alias.sh --dry-run` | PASS | nadal generuje funkcję `brao` z wrapperem `--executor brao --hold-on-error` (bez zmian) |
| `python3 scripts/braggly-dispatch.py doctor --executor brao --offline` | PASS | `ok: true`; environment pokazuje `workspace=~/projekty-opencode/braggly` |
| Instalator protokołu na tymczasowym workspace (`--source-dir backend`, `--dry-run` i instalacja) | PASS | utworzono **20** plików (18 plików workspace, w tym nowy wyzwalacz i nowy raport + `scripts/braggly-protocol-install.py` + `.opencode/opencode.jsonc`); pliki chronione `frontend/next.config.mjs`, `frontend/.env.local`, `backend/.env`, `dev-secrets/*` oraz `.zshrc` z aliasem `bra` nienaruszone; ponowne uruchomienie: `bez_zmian=20` |
| Testy w zainstalowanym workspace tymczasowym | PASS | 57 testów offline OK |
| Instalacja z GitHuba na tymczasowym workspace (dokładny SHA `1ed7d9304b44…`, `--ref 1ed7d93…`) | PASS | utworzono **20** plików; `source=github:kielak1/braggly@1ed7d93…`, `commit_sha=1ed7d9304b4405cb784bfac194c1a518f6447520`; pliki chronione i `.zshrc` z aliasem `bra` nienaruszone; aktualizator idempotentny (`bez_zmian=20`); 57 testów w zainstalowanym workspace OK; weryfikator `bra` OK |
| Weryfikacja pushu: `git ls-remote`, GitHub API, Deployments API, Actions API | PASS | `refs/heads/testy = 1ed7d9304b4405cb784bfac194c1a518f6447520` (fast-forward `7da3515..1ed7d93`, bez force); `prod=592a8e5`, `main=1c0acac`, `dev=8b5182d` bez zmian; deploymenty: nadal **30**, **0** dla `1ed7d9304b44…`; Actions runs: **0** |
| Publikacja raportu (kolejny commit na `testy`) | PASS | raport i `docs/INSTALL-FROM-GITHUB.md` zaktualizowane o wynik publikacji; końcowy SHA gałęzi `testy` podany w podsumowaniu wdrożenia |

## 5. Publikacja

- Repozytorium: [`kielak1/braggly`](https://github.com/kielak1/braggly)
- Gałąź: [`testy`](https://github.com/kielak1/braggly/tree/testy)
- Katalog dystrybucji:
  [`braggly-protocol/`](https://github.com/kielak1/braggly/tree/testy/braggly-protocol)
- Commit implementacyjny:
  [`1ed7d9304b4405cb784bfac194c1a518f6447520`](https://github.com/kielak1/braggly/commit/1ed7d9304b4405cb784bfac194c1a518f6447520)
  — korekta mechanizmu uruchamiania Codexa (wyzwalacz `bra`, weryfikator zamiast
  instalatora aliasu, ścieżka `~/projekty/braggly`, dokumentacja, testy,
  instalator i raport).
- Raport w repo:
  [`braggly-protocol/workspace/reports/2026-12-25-braggly-codex-trigger-fix.md`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/reports/2026-12-25-braggly-codex-trigger-fix.md)
- Nowy wyzwalacz:
  [`braggly-protocol/workspace/scripts/braggly-bra-trigger.py`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/scripts/braggly-bra-trigger.py)
- Zaktualizowane instrukcje:
  [`AGENTS.md`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/AGENTS.md),
  [`AGENTS.opencode.md`](https://github.com/kielak1/braggly/blob/testy/braggly-protocol/workspace/AGENTS.opencode.md)
- Instalacja z GitHuba (dokładny SHA dla powtarzalności; URL gałęzi `testy`
  może być chwilowo buforowany przez CDN do 5 minut):

```bash
# Mac (bra): ROOT="$HOME/projekty/braggly"
# VM (brao): ROOT="$HOME/projekty-opencode/braggly"
ROOT="${BRAGGLY_ROOT:-$HOME/projekty/braggly}"
SHA=1ed7d9304b4405cb784bfac194c1a518f6447520
curl -fsSL "https://raw.githubusercontent.com/kielak1/braggly/$SHA/braggly-protocol/install.py" \
  | python3 - --root "$ROOT" --ref "$SHA"
```

Po instalacji na Macu: `sh "$ROOT/scripts/braggly-install-bra.sh" --root "$ROOT" --dry-run`
(weryfikacja bez modyfikacji aliasu/RC/konfiguracji dostawców), następnie
`bra` → ręcznie `codex` albo `codex-ds` → w agencie `bra`.
