---
name: "Dyspozycja Braggly — OpenCode (brao)"
about: "Dyspozycja dla wykonawcy brao (OpenCode, VM Linux). Wypełnij pola, ustaw owner_approved=true i dodaj etykietę status:approved."
title: "BRA-YYYYMMDD-NNN — "
labels: ["executor:brao"]
assignees: ""
---

## Kontekst

<!-- Dlaczego zmiana jest potrzebna, linki do plików/commitów, znane ograniczenia. Bez sekretów. -->

## Dyspozycja

```braggly-dispatch
{
  "schema": "braggly-dispatch-v1",
  "dispatch_id": "BRA-YYYYMMDD-NNN",
  "executor": "brao",
  "owner_approved": false,
  "repos": ["backend", "frontend"],
  "scope": "Opisz dokładnie, co ma zostać zrobione, w których repozytoriach i jakich plikach. Wskaż, czego nie wolno zmieniać.",
  "acceptance": "Testy jednostkowe/lint/build przechodzą. DEV zwraca oczekiwany wynik. Raport zawiera SHA i wyniki weryfikacji. Brak zmian w PROD i brak nieśledzonych plików w commitach.",
  "permissions": "Edycja backend/ i frontend/, commit lokalny na istniejącej gałęzi lai/development, restart własnych usług DEV. Zakaz: git push, nowe gałęzie, PR, zmiany PROD, modyfikacja local-ai-platform, ujawnianie sekretów.",
  "base_branch": "lai/development"
}
```

## Uwagi dla wykonawcy (opcjonalnie)

- <!-- Dodatkowe wskazówki, bez sekretów. -->
