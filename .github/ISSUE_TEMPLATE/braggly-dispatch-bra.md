---
name: "Dyspozycja Braggly — Codex (bra)"
about: "Dyspozycja dla wykonawcy bra (Codex, Mac Studio). Wypełnij pola, ustaw owner_approved=true i dodaj etykietę status:approved."
title: "BRA-YYYYMMDD-NNN — "
labels: ["executor:bra"]
assignees: ""
---

## Kontekst

<!-- Dlaczego zmiana jest potrzebna, linki do plików/commitów, znane ograniczenia. Bez sekretów. -->

## Dyspozycja

```braggly-dispatch
{
  "schema": "braggly-dispatch-v1",
  "dispatch_id": "BRA-YYYYMMDD-NNN",
  "executor": "bra",
  "owner_approved": false,
  "repos": ["backend", "frontend"],
  "scope": "Opisz dokładnie, co ma zostać zrobione, w których repozytoriach i plikach. Wskaż, czego nie wolno zmieniać.",
  "acceptance": "Testy jednostkowe/lint/build przechodzą. DEV zwraca oczekiwany wynik. Raport zawiera SHA i wyniki weryfikacji. Brak zmian w PROD i brak plików sekretów w commitach.",
  "permissions": "Edycja wskazanych plików, commit lokalny na prod (backend) lub main (frontend), aktualizacja własnego DEV. Zakaz: git push, nowe gałęzie, PR, zmiany PROD, modyfikacja local-ai-platform, zmiana aliasu bra/plików RC/konfiguracji dostawców modeli, ujawnianie sekretów."
}
```

## Uwagi dla wykonawcy (opcjonalnie)

- <!-- Dodatkowe wskazówki, bez sekretów. -->
