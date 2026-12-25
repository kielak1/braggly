# Braggly — szablon Issue dyspozycji (BRA-001)

Skopiuj ten szablon do nowego Issue w `kielak1/braggly` (alternatywnie użyj
szablonu GitHub UI `.github/ISSUE_TEMPLATE/braggly-dispatch-bra.md` albo
`braggly-dispatch-brao.md`). Właściciel wypełnia pola, zatwierdza dyspozycję
(`"owner_approved": true`), ustawia **dokładnie jedną** etykietę wykonawcy i
**dokładnie jedną** etykietę statusu.

## Tytuł

`BRA-YYYYMMDD-NNN — <krótki opis zadania>`

## Treść

```markdown
## Kontekst

<dlaczego zmiana jest potrzebna, linki do plików/commitów, znane ograniczenia>

## Dyspozycja

```braggly-dispatch
{
  "schema": "braggly-dispatch-v1",
  "dispatch_id": "BRA-20261225-001",
  "executor": "brao",
  "owner_approved": true,
  "repos": ["backend", "frontend"],
  "scope": "Opisz dokładnie, co ma zostać zrobione, w których repozytoriach i jakich plikach. Wskaż, czego nie wolno zmieniać.",
  "acceptance": "Testy jednostkowe/lint/build przechodzą. DEV zwraca oczekiwany wynik. Raport zawiera SHA i wyniki weryfikacji. Brak zmian w PROD i brak nieśledzonych plików w commitach.",
  "permissions": "Edycja backend/ i frontend/, commit lokalny na istniejącej gałęzi, restart własnych usług DEV. Zakaz: git push, nowe gałęzie, PR, zmiany PROD, modyfikacja local-ai-platform, ujawnianie sekretów.",
  "base_branch": "lai/development",
  "prod_approved": false
}
```

## Uwagi dla wykonawcy (opcjonalnie)

- <dodatkowe wskazówki, bez sekretów>
```

## Checklista właściciela przed zatwierdzeniem

- [ ] `dispatch_id` jest unikalny i zgodny z `BRA-...`.
- [ ] `executor` to `brao` (OpenCode, VM) albo `bra` (Codex, Mac).
- [ ] `owner_approved` ma wartość `true` (boolean).
- [ ] `repos` zawiera tylko `backend` i/lub `frontend`.
- [ ] `scope`, `acceptance`, `permissions` są niepuste i jednoznaczne.
- [ ] Dla `brao`: `base_branch` równa się `lai/development` (dla `bra` można
      pominąć lub wskazać istniejącą gałąź lokalną).
- [ ] Etykiety Issue: dokładnie jedna `executor:bra` albo `executor:brao`
      oraz dokładnie jedna `status:approved`.
- [ ] Dla danego wykonawcy nie ma innej aktywnej dyspozycji
      (`status:approved`/`status:in-progress`).
- [ ] Opcjonalne `prod_approved` jest booleanem i służy wyłącznie jako
      informacja; zmiana PROD wymaga osobnej zgody właściciela
      (`--owner-consent-prod`), a mechanizm synchronizacji nigdy nie wdraża.
- [ ] Przed zadaniem aplikacyjnym wykonawca uruchomi plan
      `scripts/braggly-sync.py` (backend `origin/prod`, frontend `origin/main`;
      protokół oddzielnie na `testy`) i nie obejdzie blokady (`kod 2`).

## Typowe warianty

- **Codex / codex-ds (Mac):** `"executor": "bra"`, etykiety `executor:bra` +
  `status:approved`, `base_branch` pominięte albo istniejąca gałąź lokalna.
  Uruchomienie: `bra` (istniejący alias otwiera sesję tmux w `~/projekty/braggly`),
  ręcznie uruchom `codex` albo `codex-ds`, w agencie wpisz dokładnie `bra`.
- **OpenCode (VM):** `"executor": "brao"`, etykiety `executor:brao` +
  `status:approved`, `base_branch: "lai/development"`. Uruchomienie: alias
  `brao` (auto-pull w wrapperze) albo ręcznie `opencode` + prompt `brao`.

## Po wykonaniu

1. Wykonawca publikuje raport przez CLI; Issue dostaje `status:review` albo
   `status:blocked` i pozostaje otwarte.
2. Właściciel weryfikuje raport, testy i DEV.
3. Właściciel akceptuje i zamyka Issue. Zamknięcie Issue jest wyłączną decyzją
   właściciela; wykonawca nigdy nie zamyka Issue.
4. Kolejny wykonawca samodzielnie uruchamia plan/apply `scripts/braggly-sync.py`
   (lokalnie; źródła backend `origin/prod`, frontend `origin/main`; protokół
   oddzielnie przez instalator z `testy`) i raportuje własne DEV URL/SHA.
   Synchronizacja kodu do innych środowisk oraz PROD odbywa się wyłącznie
   według decyzji i procedury właściciela po akceptacji (szczegóły w
   `docs/operations.md`).
