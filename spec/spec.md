Projektując `speckit.refine` w wersji `v0.2.0`, warto potraktować to rozszerzenie jak **mini-silnik orkiestracji z twardymi bramkami kontrolnymi**, a nie jak jeden rozrośnięty prompt. Im więcej logiki (parsowanie flag, walidacja checkboxów, kontrola brudu w gicie) przeniesiesz do małych, deterministycznych skryptów i osobnych plików ról, tym stabilniej system zachowa się zarówno na dużych modelach chmurowych, jak i na słabszych modelach lokalnych.

Poniżej kompletny projekt architektury w kolejności od fundamentów (struktura i determinizm) po szczegóły wykonania (role, kontrakty i maszyna stanów).

---

## 1. Architektura rozszerzenia i podział na pliki

**Tak — role subagentów zdecydowanie warto rozpisać w osobnych plikach.** Daje to trzy konkretne korzyści inżynierskie:

* **Higiena kontekstu:** W wariancie `quick` agent ładuje wyłącznie krótką rolę recenzenta zbiorczego, nie zaśmiecając okna kontekstowego instrukcjami 3 wyspecjalizowanych recenzentów z `careful`.
* **Izolacja perspektywy (brak „efektu potwierdzenia”):** Subagent dostaje własny, czysty plik roli bez historii rozumowania autora planu.
* **Zgodność z filozofią SpecKit:** Zespół może lokalnie nadpisać pojedynczą rolę (np. dodać w `reviewer-architect.md` reguły bezpieczeństwa typowe dla fintechu) bez forkowania całego rozszerzenia.

Rekomendowana struktura rozszerzenia:

```text
extensions/refine/
├── extension.yml                     # Manifest rozszerzenia, komendy i deklaracja hooków
├── commands/                         # Cienkie punkty wejścia (tylko wybór profilu + delegacja)
│   ├── speckit.refine.md             # Alias na standard
│   ├── speckit.refine.quick.md
│   ├── speckit.refine.standard.md
│   └── speckit.refine.careful.md
├── core/
│   ├── engine.md                     # Wspólna maszyna stanów, zasady SSOT, Scope Check, eskalacja
│   └── review-contract.md            # Wspólny format wyjściowy dla wszystkich recenzentów
├── roles/                            # Osobne pliki ról subagentów
│   ├── reviewer-unified.md           # Dla quick i standard (kod + testy + SSOT w jednym przebiegu)
│   ├── reviewer-architect.md         # Dla careful: architektura, regresje, kompatybilność
│   ├── reviewer-qa.md                # Dla careful: edge case'y, pokrycie i realność testów
│   └── reviewer-ssot.md              # Dla careful: zgodność spec.md/plan.md/tasks.md i user docs
├── templates/
│   ├── refine-plan.md                # Szablon artefaktu roboczego z checkboxami
│   └── refine.yml.example            # Przykładowa konfiguracja domyślna
└── scripts/                          # Deterministyczne skrypty pomocnicze (Python 3.11+)
    ├── resolve_config.py             # Kaskada YAML + walidacja i parsowanie flag z $ARGUMENTS
    ├── workspace.py                  # Tworzenie/status artefaktu planu, walidacja checkboxów
    └── guardrails.py                 # Kontrola git diff (Plan-Artifact-Only) i detekcja "patch notes"

```

---

## 2. Deterministyczne skrypty vs. LLM — podział odpowiedzialności

**Tak — w tym rozszerzeniu dodanie 3 małych skryptów w Pythonie 3.11+ (który i tak jest wymagany przez `specify-cli`) ma ogromny zwrot z inwestycji.** Modele językowe są świetne w diagnozie kodu i redagowaniu dokumentacji, ale zawodne w łączeniu 4 warstw YAML z flagami CLI, liczeniu nieodhaczonych checkboxów i pilnowaniu własnych zakazów zapisu.

| Obszar | Kto odpowiada | Co dokładnie robi |
| --- | --- | --- |
| **Konfiguracja i walidacja flag** | Skrypt `resolve_config.py` | Wczytuje kaskadę: profil → `~/.specify/refine.yml` → `.specify/refine.yml` → `$ARGUMENTS`. Wykrywa konflikty (np. `no-reviews` + `plan-review-only`), zwraca czysty JSON z efektywną konfiguracją oraz czytelny komunikat błędu przy niepoprawnych flagach. |
| **Zarządzanie artefaktem planu** | Skrypt `workspace.py` | Tworzy katalog `.specify/refines/<slug>/`, generuje `plan.md` z szablonu, inkrementuje liczniki iteracji w frontmatterze i działa jako **twarda bramka przed Review Implementacji** — zwraca błąd, jeśli w `plan.md` zostały nieodhaczone `[ ]` bez jawnego statusu `SKIPPED (powód)`. |
| **Bramki bezpieczeństwa (Guardrails)** | Skrypt `guardrails.py` | 1) Po fazie planowania sprawdza `git status --porcelain` i weryfikuje, że **żaden plik spoza `.specify/refines/<slug>/` nie został zmodyfikowany**.<br>

<br>2) Po implementacji skanuje `git diff` plików `spec.md`/`plan.md` pod kątem zakazanych fraz typu `Changelog`, `Patch notes`, `Change history`, `Update 2026-`. |
| **Diagnoza, plan, kod, testy, review** | LLM + subagenci | Cała praca poznawcza: zrozumienie kodu, wykrycie ryzyka architektonicznego, napisanie kodu/testów i ocena merytoryczna. |

*(Warto w `core/engine.md` zapisać miękki fallback: jeśli środowisko agenta blokuje uruchamianie Pythona, agent wykonuje te sprawdzenia ręcznie — ale ścieżką domyślną są skrypty.)*

---

## 3. Artefakt planu z checkboxami i trzy tryby dostępu

Trzymanie planu w pliku rozwiązuje największy problem wieloetapowych poprawek: **utratę szczegółów przy przechodzeniu między iteracjami review a wdrażaniem**.

### Lokalizacja i higiena gita (ważne dla SSOT)

Plik roboczy trafia do `.specify/refines/<YYYYMMDD>-<slug>/`:

* `plan.md` — żywy plan z frontmatterem stanu i checkboxami,
* `reviews/plan-iter-<N>.md` oraz `reviews/impl-iter-<N>.md` — zapisy raportów subagentów (zapobiegają puchnięciu kontekstu głównego agenta i pozwalają wykrywać powtarzające się uwagi).

**Kluczowa zasada SSOT:** Katalog `.specify/refines/` powinien być traktowany jako **artefakt tymczasowy (dodany do `.gitignore`)** albo automatycznie usuwany/archiwizowany po zakończeniu zadania (`artifacts_retention: keep | cleanup`, domyślnie `keep` w ignorowanym katalogu). Gdyby pliki `refine/plan.md` lądowały w repozytorium na stałe, same stałyby się „historią patchy” równoległą do `spec.md`.

### Trzy precyzyjne tryby dostępu (rozwiązanie problemu `Read & Write` z tabeli)

Zamiast binarnego podziału `Read-Only` / `Read & Write`, wprowadzamy trzy poziomy uprawnień w cyklu życia zadania:

1. **`Read-Only`** — Scope Check, Diagnosis/Research, wszystkie przebiegi Review, Podsumowania. Zero zapisu czegokolwiek.
2. **`Plan-Artifact-Only`** — tworzenie i poprawianie planu (w tym pętla poprawek po Review Planu). Dozwolony zapis **wyłącznie** w `.specify/refines/<slug>/`. Złamanie tego zakazu wychwytuje natychmiast `guardrails.py`.
3. **`Read & Write`** — Implementacja i Poprawianie Implementacji. Edycja kodu, testów, artefaktów SpecKit i dokumentacji użytkownika ściśle według zatwierdzonych checkboxów.

### Szablon `.specify/refines/<slug>/plan.md`

Każdy krok w sekcjach 3–6 ma unikalny identyfikator (`CODE-1`, `TEST-1`, `SPEC-1`, `DOC-1`), dzięki czemu zarówno wykonawca, jak i recenzent implementacji odwołują się do konkretnych punktów bez domysłów:

```markdown
---
slug: login-empty-password-button
feature_dir: specs/004-auth-flow
profile: standard
status: drafting          # drafting | plan_review | awaiting_approval | implementing | impl_review | completed | escalated
plan_review_iter: 0
impl_review_iter: 0
approved_by: null         # user | auto-approve
---

## 1. Scope Check
- **Decision:** IN_SCOPE
- **Rationale:** Zmiana dotyczy wyłącznie walidacji kontrolki formularza; nie modyfikuje kontraktów API ani modelu danych.

## 2. Diagnosis, Context and Research
- **Root cause:** ...
- **Patterns & conventions in repo:** ...

## 3. Code Modification Plan
- [ ] **[CODE-1]** `src/components/LoginForm.tsx` — zablokuj przycisk submit przy pustym haśle i wywołaj istniejący helper `validateCredentials`.

## 4. Test Modification Plan
- [ ] **[TEST-1]** `tests/LoginForm.test.tsx` — zaktualizuj istniejący test stanu początkowego przycisku.
- [ ] **[TEST-2]** `tests/LoginForm.test.tsx` — dodaj przypadek testowy dla pustego hasła i białych znaków.
- [ ] **[TEST-3]** Uruchom `pytest` / `npm test` i zapisz wynik w sekcji weryfikacji.

## 5. SpecKit Documentation Update Plan (SSOT)
- [ ] **[SPEC-1]** `specs/004-auth-flow/spec.md` (sekcja *Login Validation*) — doprecyzuj w czasie teraźniejszym wymaganie aktywności przycisku submit.
- [ ] **[SPEC-2]** `specs/004-auth-flow/tasks.md` — dopisz i oznacz jako ukończone zadanie korekcyjne w sekcji *Refinements*.

## 6. User Documentation Update Plan
- [ ] **[DOC-1]** `docs/auth.md` — brak wymaganych zmian (lub konkretna sekcja do aktualizacji).

## Execution Log (uzupełniane w fazie implementacji)
- **Tests run:** (komenda + realny wynik pass/fail)
- **Deviations from plan:** (puste lub jawne uzasadnienie każdego odstępstwa)

```

---

## 4. Profile, konfiguracja YAML i parametry (w tym `auto-approve`)

### Matryca 3 profili

| Ustawienie | `quick` | `standard` *(domyślny)* | `careful` |
| --- | --- | --- | --- |
| **Głębokość sekcji 2 (Research)** | Minimalna (tylko wskazane pliki) | Standardowa (lokalne wzorce w repo) | Pogłębiona (zależności, ryzyka regresji, wzorce architektoniczne) |
| **Review Planu** | **Wyłączone** (`max_plan_review: 0`) | 1 subagent (`reviewer-unified`) | 3 subagentów (`architect`, `qa`, `ssot`) |
| **Review Implementacji** | 1 zbiorczy subagent (`reviewer-unified`) | 1 subagent (`reviewer-unified`, osobna instancja) | 3 subagentów (`architect`, `qa`, `ssot`) |
| **Domyślne limity iteracji** | plan: `0`, impl: `1` | plan: `2`, impl: `2` | plan: `4`, impl: `4` |
| **Domyślny `auto_approve**` | `false` | `false` | `false` |

### Plik konfiguracji `.specify/refine.yml` (oraz globalny `~/.specify/refine.yml`)

Kaskada ładowania (późniejszy poziom nadpisuje wcześniejszy):
`wbudowane wartości profilu` → `~/.specify/refine.yml` → `.specify/refine.yml` → `flagi w $ARGUMENTS`.

```yaml
defaults:
  profile: standard
  only_plan: false
  auto_approve: false
  reviews: both                   # both | none | plan-only | implementation-only
  max_review: 2                   # ogólny limit dla obu faz review
  max_plan_review: null           # jeśli liczba >= 0, nadpisuje max_review
  max_implementation_review: null # jeśli liczba >= 0, nadpisuje max_review
  subagents: serial               # serial | parallel (domyślnie serial dla bezpieczeństwa lokalnych modeli)
  artifacts_retention: keep       # keep (w .gitignore) | cleanup

profiles:
  quick:
    reviews: implementation-only
    max_plan_review: 0
    max_implementation_review: 1
  standard:
    reviews: both
    max_plan_review: 2
    max_implementation_review: 2
  careful:
    reviews: both
    max_plan_review: 4
    max_implementation_review: 4

```

### Mapowanie parametrów z `$ARGUMENTS` i reguły bezpieczeństwa

| Parametr | Efekt | Reguła konfliktów / bezpieczeństwa |
| --- | --- | --- |
| `only-plan` | Zatrzymuje proces po zatwierdzeniu/podsumowaniu planu. | Pomija `implementation-review-only` i `max-implementation-review` z krótkim ostrzeżeniem. |
| `no-reviews` | Ustawia `reviews: none` (oba limity = `0`). | Błąd walidacji przy jednoczesnym podaniu `plan-review-only` lub `implementation-review-only`. |
| `plan-review-only` | Ustawia `reviews: plan-only`. | Wyklucza się z `no-reviews` i `implementation-review-only`. |
| `implementation-review-only` | Ustawia `reviews: implementation-only`. | Wyklucza się z `no-reviews` i `plan-review-only`. |
| `max-review: X` | Ustawia oba limity iteracji na `X` (`X >= 0`). | Nadpisywane przez bardziej szczegółowe flagi poniżej. |
| `max-plan-review: X` | Ustawia limit iteracji Review Planu na `X`. | Nadpisuje `max-review` dla fazy planu (`0` wyłącza). |
| `max-implementation-review: X` | Ustawia limit iteracji Review Implementacji na `X`. | Nadpisuje `max-review` dla fazy implementacji (`0` wyłącza). |
| `subagents-parallel` / `subagents-serial` | Wybiera tryb uruchamiania wielu subagentów (w `careful`). | Błąd walidacji przy podaniu obu naraz. W `quick`/`standard` (1 subagent) flaga jest bezpiecznie ignorowana. |
| `auto-approve` | Pomija zatrzymanie na bramce decyzyjnej przed implementacją. | **Twarda blokada bezpieczeństwa:** działa **wyłącznie**, gdy `Scope Check == IN_SCOPE` oraz (jeśli włączono Review Planu) werdykt to `APPROVED`. Przy eskalacji, stagnacji lub `OUT_OF_SCOPE` proces **zawsze** zatrzymuje się i oddaje kontrolę użytkownikowi lub nadrzędnemu agentowi. |

---

## 5. Role subagentów i ustandaryzowany kontrakt Review

### Co sprawdza każdy recenzent (różnica między Review Planu a Review Implementacji)

| Plik roli | W fazie **Review Planu** (`plan.md`) | W fazie **Review Implementacji** (`git diff` + log testów + docs) |
| --- | --- | --- |
| **`reviewer-unified.md`** *(quick / standard)* | Kompletność 6 sekcji, brak luki w Scope Check, konkretność ścieżek i zadań, spójność aktualizacji SSOT. | Zgodność `git diff` z każdym `[x]` w planie, brak zmian spoza zakresu, realne przejście testów, brak „patch notes” w `spec.md`, aktualność user docs. |
| **`reviewer-architect.md`** *(careful)* | Czy zmiana na pewno nie łamie kompatybilności wstecznej, kontraktów i granic modułów z `constitution.md`/`plan.md`; czy rozwiązanie jest idiomatyczne dla wzorców w repo i optymalne bez over-engineeringu. | Jakość kodu w `git diff`, bezpieczeństwo, obsługa błędów, brak niepożądanych skutków ubocznych i regresji w powiązanych modułach, brak nieplanowanego refaktoringu. |
| **`reviewer-qa.md`** *(careful)* | Edge case'y, stany brzegowe, ścieżki błędów, czy plan testów realnie odtwarza zgłaszany problem i weryfikuje naprawę. | Czy testy zostały **faktycznie uruchomione** (dowód z outputu, nie deklaracja), czy nowe testy nie są tautologiami i czy pokrywają wszystkie zidentyfikowane edge case'y. |
| **`reviewer-ssot.md`** *(careful)* | Czy każda zmiana zachowania ma odpowiadający wpis `[SPEC-*]` i `[DOC-*]`, czy opisy są w czasie teraźniejszym. | Porównanie `git diff` kodu z `git diff` dokumentacji: zero dryfu między kodem a `spec.md`/`plan.md`/`tasks.md`, zero sekcji typu changelog/patch notes, zsynchronizowany `README`/docs użytkownika. |

### Kontrakt wyjściowy subagenta (`core/review-contract.md`)

Każdy recenzent (niezależnie od profilu) musi zwrócić wynik w sztywnym formacie, co eliminuje „gadulstwo” i pozwala maszynie stanów jednoznacznie podjąć decyzję:

```markdown
VERDICT: APPROVED | CHANGES_REQUESTED | ESCALATE_TO_FULL_SDD
ROLE: reviewer-architect
ITERATION: 1

## Findings
- [BLOCKER] [ID: ARCH-01] `src/auth/token.ts` — proponowana zmiana zmienia domyślny czas wygasania tokenu, co łamie kompatybilność wsteczną konfiguracji.
  - Expected fix: Zachowaj dotychczasową wartość domyślną i obsłuż przypadek brzegowy wyłącznie przy jawnym `ttl: null`.
- [WARN] [ID: ARCH-02] Można uprościć warunek w linii 42 (nie blokuje wdrożenia).

```

* **`BLOCKER`** — jedyna kategoria uruchamiająca kolejną iterację poprawek.
* **`WARN`** — trafia do podsumowania dla użytkownika, ale **nie blokuje** przejścia dalej (zapobiega marnowaniu iteracji na kosmetykę).
* **`ESCALATE_TO_FULL_SDD`** — hamulec awaryjny: jeśli dopiero podczas głębszego review okaże się, że naprawa wymaga zmiany modelu danych lub kluczowej logiki, proces natychmiast stopuje i odsyła do pełnego cyklu SpecKit.

---

## 6. Maszyna stanów, pętla poprawek i protokół eskalacji

Pełny przepływ wykonania w `core/engine.md` wygląda następująco:

1. **Pre-Execution & Config Resolve (`Read-Only`)**
* Wywołanie `resolve_config.py` → wypisanie jednej linijki aktywnej konfiguracji (np. `Active: profile=careful | reviews=both (plan:4, impl:4) | subagents=serial | auto_approve=false`).
* Sprawdzenie i wykonanie pre-hooków `hooks.before_refine_plan` (poprawiając przy okazji z `v0.1` przykład konwersji kropek na myślniki: `speckit.git.commit` → `/speckit-git-commit` oraz referencję do nieistniejącej sekcji `Goal`).




2. **Discovery, Diagnosis & Scope Check (`Read-Only`)**
* Wykrycie struktury repozytorium i aktywnej funkcji (`.specify/feature.json`).
* Wczytanie `spec.md`, `plan.md`, `tasks.md`, `constitution.md` oraz odpowiednich plików kodu/testów/docs.
* **Bramka Scope Check:** jeśli zmiana przekracza zakres drobnej poprawki → natychmiastowy `STOP` z rekomendacją `/speckit-specify` lub `/speckit-clarify` → `/speckit-plan` → `/speckit-tasks` → `/speckit-implement`.




3. **Drafting Plan (`Plan-Artifact-Only`)**
* Wywołanie `workspace.py init` → zapis 6-sekcyjnego planu z checkboxami w `.specify/refines/<slug>/plan.md`.
* Wywołanie `guardrails.py check-plan-only` (potwierdzenie, że kod i `spec.md` są nietknięte).


4. **Pętla Review Planu (`Read-Only` ↔ `Plan-Artifact-Only`)** *(pomijana, jeśli `max_plan_review == 0` lub `implementation-review-only` / `no-reviews`)*
* Uruchomienie subagenta/subagentów (równolegle lub sekwencyjnie wg `subagents`) z wejściem: `plan.md` + ścieżki artefaktów źródłowych.
* Zapis raportów do `reviews/plan-iter-<N>.md`.
* **Decyzja pętli:**
* `ESCALATE_TO_FULL_SDD` → natychmiastowy stop i eskalacja.
* `0 BLOCKER` → wyjście z pętli (`status: awaiting_approval`).
* `>= 1 BLOCKER` → sprawdzenie warunków stopu (limit iteracji LUB stagnacja — opis niżej). Jeśli można kontynuować: główny agent poprawia wyłącznie `.specify/refines/<slug>/plan.md`, inkrementuje iterację i wraca do Review Planu.




5. **Bramka Decyzyjna (`Read-Only`)**
* Wypisanie zwięzłego podsumowania planu, ścieżki do `plan.md`, ewentualnych uwag `[WARN]` oraz liczby wykonanych iteracji review.
* Sprawdzenie post-hooków `hooks.after_refine_plan`.
* Jeśli `only-plan == true` → koniec procesu.
* Jeśli `auto-approve == true` i plan przeszedł czysto → automatyczne przejście do Kroku 6 z wpisem `approved_by: auto-approve`.
* W przeciwnym razie → **STOP i oczekiwanie na akceptację lub korekty użytkownika**.


6. **Implementacja (`Read & Write`)**
* Sprawdzenie pre-hooków `hooks.before_refine_implement`.
* Jeden agent wykonuje zatwierdzone checkboxy w ścisłej kolejności 4 faz, odhaczając `[x]` w `.specify/refines/<slug>/plan.md` na bieżąco po każdej zmianie:
1. **Kod** (`[CODE-*]`),
2. **Testy i ich faktyczne uruchomienie** (`[TEST-*]`) z wpisaniem realnego wyniku do `Execution Log`,
3. **Dokumentacja SpecKit SSOT** (`[SPEC-*]`, czas teraźniejszy, zero changelogów),
4. **Dokumentacja użytkownika** (`[DOC-*]`).


* **Bramka deterministyczna przed Review:** `workspace.py verify-checked` (czy wszystkie `[ ]` są odhaczone) + `guardrails.py check-ssot` (czy nie wkradły się „patch notes”).


7. **Pętla Review Implementacji (`Read-Only` ↔ `Read & Write`)** *(pomijana, jeśli `max_implementation_review == 0` lub `plan-review-only` / `no-reviews`)*
* Uruchomienie subagenta/subagentów na danych źródłowych: `plan.md` + `git diff` + surowy output testów + zaktualizowane pliki `spec.md`/`plan.md`/`tasks.md`.
* Jeśli wykryto `BLOCKER`y (np. nieprzechodzący test, niezsynchronizowany wpis w `spec.md`, brak obsługi edge case'u): wykonawca naprawia kod/testy/docs, **ponownie uruchamia testy**, aktualizuje `Execution Log` i wraca do Review Implementacji (do limitu `max_implementation_review`).


8. **Podsumowanie całości i zamknięcie (`Read-Only`)**
* Raport końcowy: lista zmienionych plików (kod, testy, SpecKit SSOT, user docs), wynik uruchomionych testów, zestawienie uwag `[WARN]` (jeśli wystąpiły) oraz wynik hooków `hooks.after_refine_implement`.
* Opcjonalne sprzątnięcie katalogu roboczego według `artifacts_retention`.



### Reguły wyjścia z pętli i protokół eskalacji (ochrona przed kręceniem się w kółko)

W obu pętlach (planu i implementacji) proces przerywa pętlę i eskaluje do użytkownika lub nadrzędnego agenta, gdy zajdzie **którykolwiek** z 3 warunków:

1. **Osiągnięcie twardego limitu:** `iteracja >= max_plan_review` (lub `max_implementation_review`) i nadal istnieje co najmniej jeden `BLOCKER`.
2. **Wykrycie stagnacji / oscylacji:** ten sam problem (to samo ID lub ta sama przyczyna w tym samym pliku) pojawia się jako `BLOCKER` w **dwóch kolejnych iteracjach**, albo łączna liczba `BLOCKER`ów wzrosła po próbie poprawki. Zatrzymanie przy stagnacji oszczędza tokeny i czas — jeśli model dwa razy nie potrafił naprawić tej samej uwagi, trzecia i czwarta próba bez interwencji człowieka rzadko pomagają.
3. **Przekroczenie zakresu:** którykolwiek recenzent zwróci `ESCALATE_TO_FULL_SDD`.

Format komunikatu eskalacji jest jednolity dla człowieka i dla nadrzędnego agenta (łatwy do sparsowania):

* `ESCALATION_REASON`: `MAX_ITERATIONS | STAGNATION | SCOPE_EXCEEDED`
* `STAGE`: `PLAN_REVIEW | IMPLEMENTATION_REVIEW`
* `ARTIFACT`: `.specify/refines/<slug>/plan.md`
* `UNRESOLVED_BLOCKERS`: lista z ID i konkretnym opisem + co było już próbowane
* `NEXT_ACTIONS`: `[1] Wprowadź wskazówkę i wznów`, `[2] Zaakceptuj mimo uwag`, `[3] Wycofaj zmiany i przerwij`, `[4] Przejdź na pełny cykl SDD`.

---

## 7. Rekomendowana kolejność wdrażania `v0.2.0`

Żeby nie utknąć w pisaniu wszystkiego naraz, najlepiej zbudować `v0.2.0` w czterech małych, testowalnych krokach:

1. **Warstwa deterministyczna (`scripts/` + `templates/`):** Najpierw napisz i przetestuj jednostkowo `resolve_config.py`, `workspace.py`, `guardrails.py` oraz szablon `templates/refine-plan.md` i `.specify/refine.yml`.
2. **Kontrakt i role (`core/review-contract.md` + `roles/*.md`):** Dopiero mając stabilny szablon planu, napisz 4 pliki ról recenzentów, odwołując się wprost do identyfikatorów `[CODE-*]`, `[TEST-*]`, `[SPEC-*]`, `[DOC-*]`.
3. **Silnik (`core/engine.md`):** Złóż całą maszynę stanów z pętlami, obsługą 4 osobnych hooków (`before/after_refine_plan` oraz `before/after_refine_implement`) i naprawą drobnych błędów z `v0.1`.
4. **Punkty wejścia (`commands/*.md`):** Na samym końcu dopisz lekkie wrappery dla `quick`, `standard` i `careful` oraz przetestuj je na 3 realnych scenariuszach (1 literówka/styl w `quick`, 1 realny bug w `standard`, 1 celowo zepsuty/zbyt szeroki temat w `careful`, żeby sprawdzić `ESCALATE_TO_FULL_SDD` i `auto-approve`).



Rozpoczynamy od **Etapu 1: warstwy deterministycznej i szablonów**. Wszystkie poniższe pliki są napisane w języku angielskim, korzystają wyłącznie z **biblioteki standardowej Pythona 3.11+** (zero zewnętrznych zależności typu `PyYAML`, dzięki czemu skrypty zadziałają w każdym środowisku bez dodatkowej instalacji) i zapewniają twarde bramki kontrolne dla silnika rozszerzenia.

---

### 1. Szablon konfiguracji (`templates/refine.yml.example`)

Plik wzorcowy kopiowany do `.specify/refine.yml` (ustawienia projektu) lub `~/.specify/refine.yml` (ustawienia globalne użytkownika, np. wymuszenie `subagents: serial` dla lokalnego modelu).

```yaml
# SpecKit Refine Extension Configuration
# Precedence (lowest to highest):
#   1. Built-in profile defaults
#   2. User global config (~/.specify/refine.yml)
#   3. Project config (.specify/refine.yml)
#   4. Inline flags passed in $ARGUMENTS

defaults:
  profile: standard               # quick | standard | careful
  only_plan: false                # true = stop after plan approval/summary
  auto_approve: false             # true = skip human approval gate if IN_SCOPE and plan APPROVED
  reviews: both                   # both | none | plan-only | implementation-only
  max_review: 2                   # fallback max iterations for both review stages
  max_plan_review: null           # integer >= 0 overrides max_review for plan review
  max_implementation_review: null # integer >= 0 overrides max_review for implementation review
  subagents: serial               # serial | parallel (serial is safer for local LLMs)
  artifacts_retention: keep       # keep (ignored in git) | cleanup (delete workspace on finish)

profiles:
  quick:
    reviews: implementation-only
    max_plan_review: 0
    max_implementation_review: 1

  standard:
    reviews: both
    max_plan_review: 2
    max_implementation_review: 2

  careful:
    reviews: both
    max_plan_review: 4
    max_implementation_review: 4

```

---

### 2. Szablon artefaktu roboczego planu (`templates/refine-plan.md`)

Każdy krok w sekcjach 3–6 posiada unikalny identyfikator (`[CODE-1]`, `[TEST-1]`, `[SPEC-1]`, `[DOC-1]`) oraz checkbox `[ ]`, który agent odhacza na bieżąco w fazie implementacji.

```markdown
---
slug: "{{SLUG}}"
created_at: "{{CREATED_AT}}"
feature_dir: "{{FEATURE_DIR}}"
profile: "{{PROFILE}}"
status: drafting
plan_review_iter: 0
impl_review_iter: 0
approved_by: null
---

# Refinement Plan: {{SLUG}}

## 1. Scope Check

- **Decision:** `IN_SCOPE`
- **Target Feature:** `{{FEATURE_DIR}}`
- **Rationale:** <!-- Explain why this change is a leaf-level post-implementation refinement and does not alter core modules, domain logic, backward compatibility, or data contracts. -->

## 2. Diagnosis, Context and Research

- **Root Cause:** <!-- Exact cause of the issue or discrepancy. -->
- **Affected Touch-Points:** <!-- Exact files, components, functions, and documentation sections. -->
- **Repository Patterns & Conventions:** <!-- Local patterns, helpers, styling rules, and test conventions observed in the codebase. -->

## 3. Code Modification Plan

- [ ] **[CODE-1]** `path/to/file` — <!-- Exact structural and behavioral change. -->

## 4. Test Modification Plan

- [ ] **[TEST-1]** `path/to/test_file` — <!-- Update existing test or add new test case covering the refinement and edge cases. -->
- [ ] **[TEST-2]** Run test suite (`<exact test command>`) and record raw verification output in the Execution Log.

## 5. SpecKit Documentation Update Plan (SSOT)

- [ ] **[SPEC-1]** `{{FEATURE_DIR}}/spec.md` (`<Section Name>`) — <!-- Present-tense update describing intended behavior as if present from the start. No changelog/patch notes. -->
- [ ] **[SPEC-2]** `{{FEATURE_DIR}}/plan.md` (`<Section Name>`) — <!-- Present-tense update if component details changed, or mark SKIPPED if unaffected. -->
- [ ] **[SPEC-3]** `{{FEATURE_DIR}}/tasks.md` (`<Section Name>`) — <!-- Add and check off refinement task entry in present tense. -->

## 6. User Documentation Update Plan

- [ ] **[DOC-1]** `README.md` / `docs/...` — <!-- Update user-facing documentation, or mark `- [-] **[DOC-1]** SKIPPED: <reason>` if no user-facing docs are affected. -->

## Execution Log

- **Tests Run:** _Pending_
- **Deviations from Plan:** _None_
- **Review & Escalation Notes:** _None_

```

---

### 3. Skrypt konfiguracji i parser flag (`scripts/resolve_config.py`)

Łączy wszystkie 4 warstwy ustawień, wykrywa sprzeczne flagi przed startem pracy agenta i oddziela parametry sterujące od właściwego opisu zadania użytkownika (`task_description`).

```python
#!/usr/bin/env python3
"""Deterministic configuration and CLI argument resolver for speckit.refine."""

from __future__ import annotations

import argparse
import copy
import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any

BUILTIN_PROFILES: dict[str, dict[str, Any]] = {
    "quick": {
        "reviews": "implementation-only",
        "max_plan_review": 0,
        "max_implementation_review": 1,
    },
    "standard": {
        "reviews": "both",
        "max_plan_review": 2,
        "max_implementation_review": 2,
    },
    "careful": {
        "reviews": "both",
        "max_plan_review": 4,
        "max_implementation_review": 4,
    },
}

BUILTIN_DEFAULTS: dict[str, Any] = {
    "profile": "standard",
    "only_plan": False,
    "auto_approve": False,
    "reviews": "both",
    "max_review": 2,
    "max_plan_review": None,
    "max_implementation_review": None,
    "subagents": "serial",
    "artifacts_retention": "keep",
}

VALID_PROFILES = {"quick", "standard", "careful"}
VALID_REVIEWS = {"both", "none", "plan-only", "implementation-only"}
VALID_SUBAGENTS = {"serial", "parallel"}
VALID_RETENTION = {"keep", "cleanup"}


def _parse_scalar(raw: str) -> Any:
    val = raw.strip()
    if not val or val.lower() in {"null", "~", "none"}:
        return None
    if val.lower() == "true":
        return True
    if val.lower() == "false":
        return False
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    if re.fullmatch(r"-?\d+", val):
        return int(val)
    return val


def load_simple_yaml(path: Path) -> dict[str, Any]:
    """Minimal indentation-based YAML parser (stdlib-only) for refine.yml."""
    if not path.exists():
        return {}

    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]

    for line_no, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        # Strip inline comments outside quotes
        cleaned = re.sub(r'\s+#(?=(?:[^"]*"[^"]*")*[^"]*$).*$', "", raw_line).rstrip()
        if not cleaned.strip():
            continue

        indent = len(cleaned) - len(cleaned.lstrip(" "))
        content = cleaned.strip()

        if ":" not in content:
            raise ValueError(f"Invalid YAML syntax in {path}:{line_no}: {raw_line}")

        key, _, rest = content.partition(":")
        key = key.strip()
        rest = rest.strip()

        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()

        current = stack[-1][1]
        if rest == "":
            child: dict[str, Any] = {}
            current[key] = child
            stack.append((indent, child))
        else:
            current[key] = _parse_scalar(rest)

    return root


def _normalize_flag_token(token: str) -> str:
    return token.lstrip("-").lower()


def parse_arguments(raw_args: str) -> tuple[dict[str, Any], str]:
    """Extract known refine flags from $ARGUMENTS and return (overrides, remaining_task_text)."""
    if not raw_args.strip():
        return {}, ""

    try:
        tokens = shlex.split(raw_args)
    except ValueError:
        tokens = raw_args.split()

    overrides: dict[str, Any] = {}
    remaining: list[str] = []
    seen_review_modes: set[str] = set()
    seen_subagent_modes: set[str] = set()

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        norm = _normalize_flag_token(tok)

        # Profile shortcuts
        if norm in VALID_PROFILES:
            overrides["profile"] = norm
            i += 1
            continue
        if norm.startswith("profile:") or norm.startswith("profile="):
            val = re.split(r"[:=]", norm, maxsplit=1)[1]
            if not val and i + 1 < len(tokens):
                i += 1
                val = tokens[i].lower()
            if val not in VALID_PROFILES:
                raise ValueError(f"Unknown profile '{val}'. Expected one of: {sorted(VALID_PROFILES)}")
            overrides["profile"] = val
            i += 1
            continue

        # Boolean flags
        if norm in {"only-plan", "only_plan"}:
            overrides["only_plan"] = True
            i += 1
            continue
        if norm in {"auto-approve", "auto_approve"}:
            overrides["auto_approve"] = True
            i += 1
            continue

        # Review mode flags (mutually exclusive)
        if norm in {"no-reviews", "no_reviews"}:
            seen_review_modes.add("none")
            overrides["reviews"] = "none"
            i += 1
            continue
        if norm in {"plan-review-only", "plan_review_only"}:
            seen_review_modes.add("plan-only")
            overrides["reviews"] = "plan-only"
            i += 1
            continue
        if norm in {"implementation-review-only", "implementation_review_only", "impl-review-only"}:
            seen_review_modes.add("implementation-only")
            overrides["reviews"] = "implementation-only"
            i += 1
            continue

        # Subagent execution mode flags (mutually exclusive, includes typo tolerance for pararel)
        if norm in {"subagents-parallel", "subagents-pararel", "subagents_parallel", "parallel"}:
            seen_subagent_modes.add("parallel")
            overrides["subagents"] = "parallel"
            i += 1
            continue
        if norm in {"subagents-serial", "subagents_serial", "serial"}:
            seen_subagent_modes.add("serial")
            overrides["subagents"] = "serial"
            i += 1
            continue
        if norm.startswith("subagents:") or norm.startswith("subagents="):
            val = re.split(r"[:=]", norm, maxsplit=1)[1]
            if not val and i + 1 < len(tokens):
                i += 1
                val = tokens[i].lower()
            if val == "pararel":
                val = "parallel"
            if val not in VALID_SUBAGENTS:
                raise ValueError(f"Invalid subagents mode '{val}'. Expected serial or parallel.")
            seen_subagent_modes.add(val)
            overrides["subagents"] = val
            i += 1
            continue

        # Artifact retention
        if norm in {"artifacts-keep", "artifacts-cleanup"}:
            overrides["artifacts_retention"] = norm.split("-", 1)[1]
            i += 1
            continue

        # Numeric iteration limits: max-review, max-plan-review, max-implementation-review
        m = re.match(
            r"^(max-review|max-plan-review|max-implementation-review|max-impl-review)(?:[:=](.*))?$",
            norm,
        )
        if m:
            raw_key, inline_val = m.group(1), m.group(2)
            key_map = {
                "max-review": "max_review",
                "max-plan-review": "max_plan_review",
                "max-implementation-review": "max_implementation_review",
                "max-impl-review": "max_implementation_review",
            }
            target_key = key_map[raw_key]
            val_str = inline_val if inline_val not in (None, "") else None
            if val_str is None:
                if i + 1 >= len(tokens):
                    raise ValueError(f"Flag '{tok}' requires a non-negative integer value.")
                i += 1
                val_str = tokens[i]
            if not re.fullmatch(r"\d+", val_str):
                raise ValueError(f"Flag '{tok}' expects a non-negative integer, got '{val_str}'.")
            overrides[target_key] = int(val_str)
            i += 1
            continue

        remaining.append(tok)
        i += 1

    if len(seen_review_modes) > 1:
        raise ValueError(
            f"Conflicting review flags specified: {sorted(seen_review_modes)}. Choose only one."
        )
    if len(seen_subagent_modes) > 1:
        raise ValueError(
            "Conflicting subagent execution flags: cannot specify both serial and parallel."
        )

    return overrides, " ".join(remaining).strip()


def _apply_layer(state: dict[str, Any], layer: dict[str, Any], active_profile: str) -> None:
    defaults = layer.get("defaults", {})
    if isinstance(defaults, dict):
        for k, v in defaults.items():
            if k in state and v is not None:
                state[k] = v

    profiles = layer.get("profiles", {})
    if isinstance(profiles, dict) and isinstance(profiles.get(active_profile), dict):
        for k, v in profiles[active_profile].items():
            if k in state and v is not None:
                state[k] = v


def resolve(
    default_profile: str,
    user_config_path: Path,
    project_config_path: Path,
    raw_args: str,
) -> dict[str, Any]:
    warnings: list[str] = []
    overrides, task_description = parse_arguments(raw_args)

    user_cfg = load_simple_yaml(user_config_path)
    project_cfg = load_simple_yaml(project_config_path)

    # Determine active profile first so profile-specific blocks apply cleanly
    active_profile = default_profile
    for cfg in (user_cfg, project_cfg):
        prof = cfg.get("defaults", {}).get("profile") if isinstance(cfg.get("defaults"), dict) else None
        if prof:
            active_profile = str(prof)
    if "profile" in overrides:
        active_profile = overrides["profile"]

    if active_profile not in VALID_PROFILES:
        raise ValueError(f"Invalid profile '{active_profile}'. Expected one of: {sorted(VALID_PROFILES)}")

    state = copy.deepcopy(BUILTIN_DEFAULTS)
    state["profile"] = active_profile
    _apply_layer(state, {"profiles": BUILTIN_PROFILES}, active_profile)
    _apply_layer(state, user_cfg, active_profile)
    _apply_layer(state, project_cfg, active_profile)

    # Apply explicit CLI overrides
    explicit_plan_max = "max_plan_review" in overrides
    explicit_impl_max = "max_implementation_review" in overrides
    for k, v in overrides.items():
        state[k] = v

    # If max_review was overridden via CLI without specific overrides, propagate it
    if "max_review" in overrides:
        if not explicit_plan_max:
            state["max_plan_review"] = overrides["max_review"]
        if not explicit_impl_max:
            state["max_implementation_review"] = overrides["max_review"]

    # Validate enums from YAML layers
    if state["reviews"] not in VALID_REVIEWS:
        raise ValueError(f"Invalid reviews mode '{state['reviews']}'.")
    if state["subagents"] not in VALID_SUBAGENTS:
        raise ValueError(f"Invalid subagents mode '{state['subagents']}'.")
    if state["artifacts_retention"] not in VALID_RETENTION:
        raise ValueError(f"Invalid artifacts_retention '{state['artifacts_retention']}'.")

    # Compute effective iteration limits
    base_max = int(state["max_review"])
    eff_plan = int(state["max_plan_review"]) if state["max_plan_review"] is not None else base_max
    eff_impl = (
        int(state["max_implementation_review"])
        if state["max_implementation_review"] is not None
        else base_max
    )

    reviews_mode = state["reviews"]
    if reviews_mode == "none":
        eff_plan = 0
        eff_impl = 0
    elif reviews_mode == "plan-only":
        eff_impl = 0
    elif reviews_mode == "implementation-only":
        eff_plan = 0

    if state["only_plan"] and eff_impl > 0:
        warnings.append(
            "only-plan is enabled: implementation and implementation-review stages will be skipped."
        )
        eff_impl = 0

    state["effective_max_plan_review"] = eff_plan
    state["effective_max_implementation_review"] = eff_impl

    summary_line = (
        f"Active: profile={state['profile']} | "
        f"reviews={reviews_mode} (plan:{eff_plan}, impl:{eff_impl}) | "
        f"subagents={state['subagents']} | "
        f"only_plan={str(state['only_plan']).lower()} | "
        f"auto_approve={str(state['auto_approve']).lower()}"
    )

    return {
        "ok": True,
        "config": state,
        "task_description": task_description,
        "warnings": warnings,
        "summary_line": summary_line,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Resolve speckit.refine configuration.")
    parser.add_argument("--default-profile", default="standard")
    parser.add_argument("--user-config", default=str(Path.home() / ".specify" / "refine.yml"))
    parser.add_argument("--project-config", default=".specify/refine.yml")
    parser.add_argument("--args", default="")
    args = parser.parse_args()

    try:
        result = resolve(
            default_profile=args.default_profile,
            user_config_path=Path(args.user_config),
            project_config_path=Path(args.project_config),
            raw_args=args.args,
        )
        print(json.dumps(result, indent=2))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())

```

---

### 4. Zarządzanie artefaktem planu i walidacja checkboxów (`scripts/workspace.py`)

Obsługuje tworzenie katalogu `.specify/refines/<YYYYMMDD>-<slug>/`, zapis bazowego stanu repozytorium (żeby nie mylić wcześniejszych niezcommitowanych plików z naruszeniem trybu `Plan-Artifact-Only`), aktualizację frontmattera, weryfikację odhaczenia wszystkich `[ ]` oraz wykrywanie stagnacji między iteracjami review.

```python
#!/usr/bin/env python3
"""Workspace and plan-artifact lifecycle manager for speckit.refine."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return cleaned[:48] or "refinement"


def _file_fingerprint(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def capture_git_baseline(repo_root: Path) -> dict[str, Any]:
    """Capture current git dirty files and their hashes before planning starts."""
    proc = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return {"git_available": False, "files": {}}

    files: dict[str, str | None] = {}
    for line in proc.stdout.splitlines():
        if len(line) < 4:
            continue
        rel_path = line[3:].strip().strip('"')
        if " -> " in rel_path:
            rel_path = rel_path.split(" -> ", 1)[1]
        files[rel_path] = _file_fingerprint(repo_root / rel_path)

    return {"git_available": True, "files": files}


def ensure_gitignored(repo_root: Path) -> None:
    """Ensure .specify/refines/ is gitignored so temporary plans never pollute SSOT."""
    check = subprocess.run(
        ["git", "check-ignore", "-q", ".specify/refines"],
        cwd=repo_root,
        capture_output=True,
        check=False,
    )
    if check.returncode == 0:
        return

    specify_dir = repo_root / ".specify"
    if specify_dir.is_dir():
        gitignore = specify_dir / ".gitignore"
        entry = "refines/\n"
    else:
        gitignore = repo_root / ".gitignore"
        entry = ".specify/refines/\n"

    existing = gitignore.read_text(encoding="utf-8") if gitignore.exists() else ""
    if entry.strip() not in existing.splitlines():
        prefix = "" if (not existing or existing.endswith("\n")) else "\n"
        gitignore.write_text(existing + prefix + entry, encoding="utf-8")


def cmd_init(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    template_path = Path(args.template).resolve()
    date_prefix = datetime.now(timezone.utc).strftime("%Y%m%d")
    clean_slug = slugify(args.slug)
    workspace_dir = repo_root / ".specify" / "refines" / f"{date_prefix}-{clean_slug}"
    reviews_dir = workspace_dir / "reviews"
    reviews_dir.mkdir(parents=True, exist_ok=True)

    ensure_gitignored(repo_root)

    baseline = capture_git_baseline(repo_root)
    (workspace_dir / "baseline.json").write_text(json.dumps(baseline, indent=2), encoding="utf-8")

    template_text = template_path.read_text(encoding="utf-8")
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rendered = (
        template_text.replace("{{SLUG}}", clean_slug)
        .replace("{{CREATED_AT}}", created_at)
        .replace("{{FEATURE_DIR}}", args.feature_dir)
        .replace("{{PROFILE}}", args.profile)
    )

    plan_path = workspace_dir / "plan.md"
    plan_path.write_text(rendered, encoding="utf-8")

    print(
        json.dumps(
            {
                "ok": True,
                "workspace_dir": str(workspace_dir.relative_to(repo_root)),
                "plan_path": str(plan_path.relative_to(repo_root)),
                "reviews_dir": str(reviews_dir.relative_to(repo_root)),
            },
            indent=2,
        )
    )
    return 0


def cmd_set_status(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan)
    text = plan_path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, flags=re.DOTALL)
    if not m:
        print(json.dumps({"ok": False, "error": "Missing YAML frontmatter in plan.md"}))
        return 1

    fm_lines = m.group(1).splitlines()
    body = m.group(2)
    updated_lines: list[str] = []

    for line in fm_lines:
        if args.status and line.startswith("status:"):
            updated_lines.append(f"status: {args.status}")
        elif args.approved_by and line.startswith("approved_by:"):
            updated_lines.append(f"approved_by: {args.approved_by}")
        elif args.bump_plan_iter and line.startswith("plan_review_iter:"):
            cur = int(line.split(":", 1)[1].strip())
            updated_lines.append(f"plan_review_iter: {cur + 1}")
        elif args.bump_impl_iter and line.startswith("impl_review_iter:"):
            cur = int(line.split(":", 1)[1].strip())
            updated_lines.append(f"impl_review_iter: {cur + 1}")
        else:
            updated_lines.append(line)

    plan_path.write_text("---\n" + "\n".join(updated_lines) + "\n---\n" + body, encoding="utf-8")
    print(json.dumps({"ok": True, "plan_path": str(plan_path)}))
    return 0


def cmd_verify_checked(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan)
    lines = plan_path.read_text(encoding="utf-8").splitlines()

    unchecked: list[dict[str, Any]] = []
    checked_count = 0
    skipped_count = 0

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if re.match(r"^-\s*\[\s\]\s+", stripped):
            unchecked.append({"line": idx, "item": stripped})
        elif re.match(r"^-\s*\[[xX]\]\s+", stripped):
            checked_count += 1
        elif re.match(r"^-\s*\[-\]\s+", stripped):
            if "SKIPPED:" not in stripped:
                unchecked.append(
                    {"line": idx, "item": stripped, "reason": "Skipped item must include 'SKIPPED: <reason>'"}
                )
            else:
                skipped_count += 1

    ok = len(unchecked) == 0
    print(
        json.dumps(
            {
                "ok": ok,
                "checked": checked_count,
                "skipped": skipped_count,
                "unchecked_count": len(unchecked),
                "unchecked": unchecked,
            },
            indent=2,
        )
    )
    return 0 if ok else 1


def _extract_blockers(review_files: list[Path]) -> list[str]:
    blockers: list[str] = []
    for rf in review_files:
        if not rf.exists():
            continue
        for line in rf.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s.startswith("- [BLOCKER]"):
                # Normalize description to detect repeated issues even if IDs shift
                normalized = re.sub(r"\[ID:\s*[^\]]+\]\s*", "", s)
                blockers.append(normalized.lower())
    return sorted(set(blockers))


def cmd_check_stagnation(args: argparse.Namespace) -> int:
    reviews_dir = Path(args.reviews_dir)
    cur = args.current_iter
    if cur < 2:
        print(json.dumps({"stagnated": False, "reason": "Fewer than 2 iterations completed."}))
        return 0

    prev_files = sorted(reviews_dir.glob(f"{args.stage}-iter-{cur - 1}*.md"))
    curr_files = sorted(reviews_dir.glob(f"{args.stage}-iter-{cur}*.md"))

    prev_blockers = _extract_blockers(prev_files)
    curr_blockers = _extract_blockers(curr_files)

    repeated = sorted(set(prev_blockers).intersection(curr_blockers))
    if repeated:
        print(
            json.dumps(
                {
                    "stagnated": True,
                    "reason": "Identical BLOCKER(s) persisted across two consecutive review iterations.",
                    "repeated_blockers": repeated,
                },
                indent=2,
            )
        )
        return 0

    if len(curr_blockers) > len(prev_blockers) and len(prev_blockers) > 0:
        print(
            json.dumps(
                {
                    "stagnated": True,
                    "reason": f"BLOCKER count increased from {len(prev_blockers)} to {len(curr_blockers)}.",
                    "repeated_blockers": [],
                },
                indent=2,
            )
        )
        return 0

    print(json.dumps({"stagnated": False, "reason": "Progress detected."}))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Workspace manager for speckit.refine.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init")
    p_init.add_argument("--repo-root", default=".")
    p_init.add_argument("--template", required=True)
    p_init.add_argument("--slug", required=True)
    p_init.add_argument("--feature-dir", required=True)
    p_init.add_argument("--profile", default="standard")
    p_init.set_defaults(func=cmd_init)

    p_status = sub.add_parser("set-status")
    p_status.add_argument("--plan", required=True)
    p_status.add_argument("--status")
    p_status.add_argument("--approved-by")
    p_status.add_argument("--bump-plan-iter", action="store_true")
    p_status.add_argument("--bump-impl-iter", action="store_true")
    p_status.set_defaults(func=cmd_set_status)

    p_verify = sub.add_parser("verify-checked")
    p_verify.add_argument("--plan", required=True)
    p_verify.set_defaults(func=cmd_verify_checked)

    p_stag = sub.add_parser("check-stagnation")
    p_stag.add_argument("--reviews-dir", required=True)
    p_stag.add_argument("--stage", choices=["plan", "impl"], required=True)
    p_stag.add_argument("--current-iter", type=int, required=True)
    p_stag.set_defaults(func=cmd_check_stagnation)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

```

---

### 5. Bramki bezpieczeństwa architektonicznego i SSOT (`scripts/guardrails.py`)

Dwie twarde kontrole uruchamiane automatycznie:

1. `check-plan-only` — weryfikuje na podstawie `baseline.json`, że w fazie planowania i review planu żaden plik spoza `.specify/refines/` (i `.specify/.gitignore`) nie został zmieniony.
2. `check-ssot` — skanuje `spec.md`, `plan.md` i `tasks.md` w katalogu funkcji pod kątem sekcji typu *Change History*, *Changelog* czy *Patch Notes*, chroniąc zasadę Single Source of Truth.

```python
#!/usr/bin/env python3
"""Deterministic guardrails for Plan-Artifact-Only isolation and SSOT hygiene."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

FORBIDDEN_SSOT_PATTERNS = [
    re.compile(r"^#{1,6}\s+(change\s+history|changelog|patch\s+notes|revision\s+history|release\s+notes)\b", re.I),
    re.compile(r"^#{1,6}\s+update\s+\d{4}-\d{2}-\d{2}\b", re.I),
    re.compile(r"^\*\*patch\s+note\*\*:", re.I),
]


def _sha256(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def cmd_check_plan_only(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    workspace_dir = Path(args.workspace).resolve()
    baseline_path = workspace_dir / "baseline.json"

    if not baseline_path.exists():
        print(json.dumps({"ok": False, "error": f"Missing baseline file: {baseline_path}"}))
        return 1

    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    if not baseline.get("git_available"):
        print(json.dumps({"ok": True, "warning": "Git unavailable; skipped working-tree diff check."}))
        return 0

    proc = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    baseline_files: dict[str, str | None] = baseline.get("files", {})
    allowed_prefixes = (".specify/refines/", ".specify/.gitignore", ".gitignore")

    violations: list[dict[str, str]] = []
    for line in proc.stdout.splitlines():
        if len(line) < 4:
            continue
        rel_path = line[3:].strip().strip('"')
        if " -> " in rel_path:
            rel_path = rel_path.split(" -> ", 1)[1]

        if rel_path.startswith(allowed_prefixes):
            continue

        current_hash = _sha256(repo_root / rel_path)
        if rel_path not in baseline_files:
            violations.append({"file": rel_path, "reason": "Modified or created during planning phase"})
        elif baseline_files[rel_path] != current_hash:
            violations.append({"file": rel_path, "reason": "Pre-existing dirty file was further modified during planning"})

    ok = len(violations) == 0
    print(json.dumps({"ok": ok, "violations": violations}, indent=2))
    return 0 if ok else 1


def cmd_check_ssot(args: argparse.Namespace) -> int:
    feature_dir = Path(args.feature_dir)
    target_files = [feature_dir / "spec.md", feature_dir / "plan.md", feature_dir / "tasks.md"]

    violations: list[dict[str, Any]] = []
    for tf in target_files:
        if not tf.exists():
            continue
        for idx, line in enumerate(tf.read_text(encoding="utf-8").splitlines(), start=1):
            stripped = line.strip()
            for pat in FORBIDDEN_SSOT_PATTERNS:
                if pat.search(stripped):
                    violations.append(
                        {
                            "file": str(tf),
                            "line": idx,
                            "content": stripped,
                            "reason": "Forbidden changelog/patch-note section in SSOT artifact.",
                        }
                    )

    ok = len(violations) == 0
    print(json.dumps({"ok": ok, "violations": violations}, indent=2))
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Guardrail checks for speckit.refine.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_plan = sub.add_parser("check-plan-only")
    p_plan.add_argument("--repo-root", default=".")
    p_plan.add_argument("--workspace", required=True)
    p_plan.set_defaults(func=cmd_check_plan_only)

    p_ssot = sub.add_parser("check-ssot")
    p_ssot.add_argument("--feature-dir", required=True)
    p_ssot.set_defaults(func=cmd_check_ssot)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

```

---

### Co dalej (Etap 2)?

Mając gotowy fundament deterministyczny, w kolejnym kroku przygotuję komplet plików sterujących agentami (również w języku angielskim):

1. **`core/review-contract.md`** — sztywny format odpowiedzi subagentów (`VERDICT`, `BLOCKER`, `WARN`, `ESCALATE_TO_FULL_SDD`).
2. **4 pliki ról w `roles/**` (`reviewer-unified.md`, `reviewer-architect.md`, `reviewer-qa.md`, `reviewer-ssot.md`) z osobnymi checklistami dla *Review Planu* i *Review Implementacji*.
3. **`core/engine.md` oraz `extension.yml**` — pełna maszyna stanów z obsługą hooków (`before/after_refine_plan`, `before/after_refine_implement`), trybów `serial`/`parallel`, `auto-approve` i eskalacji.
4. **`commands/*.md`** — cienkie punkty wejścia dla `quick`, `standard` (`speckit.refine`) i `careful`.




Przechodzimy do **Etapu 3: testów automatycznych warstwy deterministycznej oraz pełnej dokumentacji rozszerzenia**.

---

### 1. Zestaw testów automatycznych (`tests/test_refine_scripts.py`)

Testy uruchamiane przez wbudowany moduł `unittest` (zero zewnętrznych zależności). Weryfikują realne wywołania CLI wszystkich trzech skryptów, w tym izolację na tymczasowym repozytorium Git.

```python
#!/usr/bin/env python3
"""End-to-end unit tests for speckit.refine deterministic scripts (stdlib only)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EXT_ROOT = Path(__file__).resolve().parent.parent
RESOLVE_SCRIPT = EXT_ROOT / "scripts" / "resolve_config.py"
WORKSPACE_SCRIPT = EXT_ROOT / "scripts" / "workspace.py"
GUARDRAILS_SCRIPT = EXT_ROOT / "scripts" / "guardrails.py"
PLAN_TEMPLATE = EXT_ROOT / "templates" / "refine-plan.md"


def run_script(script: Path, *args: str, cwd: Path | None = None) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, str(script), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(
            f"Script {script.name} did not emit valid JSON.\n"
            f"returncode={proc.returncode}\nstdout={proc.stdout}\nstderr={proc.stderr}"
        ) from exc
    return proc.returncode, payload


class TestResolveConfig(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.user_cfg = self.root / "user-refine.yml"
        self.project_cfg = self.root / "project-refine.yml"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_builtin_profiles(self) -> None:
        cases = {
            "quick": ("implementation-only", 0, 1),
            "standard": ("both", 2, 2),
            "careful": ("both", 4, 4),
        }
        for profile, (exp_rev, exp_plan, exp_impl) in cases.items():
            with self.subTest(profile=profile):
                code, out = run_script(
                    RESOLVE_SCRIPT,
                    "--default-profile",
                    profile,
                    "--user-config",
                    str(self.user_cfg),
                    "--project-config",
                    str(self.project_cfg),
                    "--args=Fix empty state message",
                )
                self.assertEqual(code, 0)
                self.assertTrue(out["ok"])
                cfg = out["config"]
                self.assertEqual(cfg["profile"], profile)
                self.assertEqual(cfg["reviews"], exp_rev)
                self.assertEqual(cfg["effective_max_plan_review"], exp_plan)
                self.assertEqual(cfg["effective_max_implementation_review"], exp_impl)
                self.assertEqual(out["task_description"], "Fix empty state message")

    def test_four_layer_precedence(self) -> None:
        self.user_cfg.write_text(
            "defaults:\n"
            "  subagents: parallel\n"
            "  max_plan_review: 3\n"
            "  artifacts_retention: cleanup\n",
            encoding="utf-8",
        )
        self.project_cfg.write_text(
            "defaults:\n"
            "  max_plan_review: 1\n"
            "  auto_approve: true\n",
            encoding="utf-8",
        )

        code, out = run_script(
            RESOLVE_SCRIPT,
            "--default-profile",
            "standard",
            "--user-config",
            str(self.user_cfg),
            "--project-config",
            str(self.project_cfg),
            "--args=--subagents-serial --max-plan-review=5 Trim trailing spaces in email field",
        )
        self.assertEqual(code, 0)
        cfg = out["config"]
        # User config won over built-in for artifacts_retention
        self.assertEqual(cfg["artifacts_retention"], "cleanup")
        # Project config won over built-in for auto_approve
        self.assertTrue(cfg["auto_approve"])
        # CLI flag won over user config (parallel -> serial) and project config (1 -> 5)
        self.assertEqual(cfg["subagents"], "serial")
        self.assertEqual(cfg["effective_max_plan_review"], 5)
        self.assertEqual(out["task_description"], "Trim trailing spaces in email field")

    def test_typo_tolerance_and_max_review_propagation(self) -> None:
        code, out = run_script(
            RESOLVE_SCRIPT,
            "--default-profile",
            "standard",
            "--user-config",
            str(self.user_cfg),
            "--project-config",
            str(self.project_cfg),
            "--args=--subagents-pararel --max-review 3 --max-plan-review:1 Align icon padding",
        )
        self.assertEqual(code, 0)
        cfg = out["config"]
        self.assertEqual(cfg["subagents"], "parallel")
        self.assertEqual(cfg["effective_max_plan_review"], 1)
        self.assertEqual(cfg["effective_max_implementation_review"], 3)
        self.assertEqual(out["task_description"], "Align icon padding")

    def test_only_plan_disables_impl_review_with_warning(self) -> None:
        code, out = run_script(
            RESOLVE_SCRIPT,
            "--default-profile",
            "standard",
            "--user-config",
            str(self.user_cfg),
            "--project-config",
            str(self.project_cfg),
            "--args=--only-plan Update tooltip wording",
        )
        self.assertEqual(code, 0)
        self.assertEqual(out["config"]["only_plan"], True)
        self.assertEqual(out["config"]["effective_max_implementation_review"], 0)
        self.assertTrue(any("only-plan" in w for w in out["warnings"]))

    def test_conflicting_flags_fail_fast(self) -> None:
        bad_invocations = [
            "--no-reviews --plan-review-only Fix copy",
            "--subagents-serial --subagents-parallel Fix copy",
            "--profile:unknown Fix copy",
            "--max-review -1 Fix copy",
        ]
        for raw_args in bad_invocations:
            with self.subTest(raw_args=raw_args):
                code, out = run_script(
                    RESOLVE_SCRIPT,
                    "--default-profile",
                    "standard",
                    "--user-config",
                    str(self.user_cfg),
                    "--project-config",
                    str(self.project_cfg),
                    f"--args={raw_args}",
                )
                self.assertEqual(code, 2)
                self.assertFalse(out["ok"])
                self.assertIn("error", out)


class TestWorkspaceAndGuardrails(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self._git("init")
        self._git("config", "user.email", "test@example.com")
        self._git("config", "user.name", "Test User")

        # Seed minimal SpecKit project layout
        (self.repo / "src").mkdir()
        (self.repo / "src" / "app.py").write_text("print('hello')\n", encoding="utf-8")
        (self.repo / "src" / "dirty.py").write_text("x = 1\n", encoding="utf-8")

        self.feature_dir = self.repo / "specs" / "001-login"
        self.feature_dir.mkdir(parents=True)
        (self.feature_dir / "spec.md").write_text(
            "# Login Specification\n\nThe form trims leading and trailing spaces.\n",
            encoding="utf-8",
        )
        (self.feature_dir / "plan.md").write_text("# Plan\n\nUses standard validator.\n", encoding="utf-8")
        (self.feature_dir / "tasks.md").write_text("# Tasks\n\n- [x] Implement login form\n", encoding="utf-8")

        self._git("add", ".")
        self._git("commit", "-m", "initial commit")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True)

    def test_workspace_init_and_status_lifecycle(self) -> None:
        code, init_out = run_script(
            WORKSPACE_SCRIPT,
            "init",
            "--repo-root",
            str(self.repo),
            "--template",
            str(PLAN_TEMPLATE),
            "--slug",
            "Trim Email Input!",
            "--feature-dir",
            "specs/001-login",
            "--profile",
            "careful",
        )
        self.assertEqual(code, 0)
        self.assertTrue(init_out["ok"])

        plan_path = self.repo / init_out["plan_path"]
        self.assertTrue(plan_path.exists())
        self.assertTrue((self.repo / init_out["workspace_dir"] / "baseline.json").exists())
        self.assertIn("profile: \"careful\"", plan_path.read_text(encoding="utf-8"))

        code, status_out = run_script(
            WORKSPACE_SCRIPT,
            "set-status",
            "--plan",
            str(plan_path),
            "--status",
            "approved",
            "--approved-by",
            "user",
            "--bump-plan-iter",
        )
        self.assertEqual(code, 0)
        self.assertTrue(status_out["ok"])
        updated = plan_path.read_text(encoding="utf-8")
        self.assertIn("status: approved", updated)
        self.assertIn("approved_by: user", updated)
        self.assertIn("plan_review_iter: 1", updated)

    def test_verify_checked_validation(self) -> None:
        plan_path = self.repo / "plan.md"
        plan_path.write_text(
            "- [x] **[CODE-1]** Done\n"
            "- [ ] **[TEST-1]** Missing test\n"
            "- [-] **[DOC-1]** Missing skip reason\n",
            encoding="utf-8",
        )
        code, out = run_script(WORKSPACE_SCRIPT, "verify-checked", "--plan", str(plan_path))
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertEqual(out["unchecked_count"], 2)

        plan_path.write_text(
            "- [x] **[CODE-1]** Done\n"
            "- [X] **[TEST-1]** Executed\n"
            "- [-] **[DOC-1]** SKIPPED: Internal validation only\n",
            encoding="utf-8",
        )
        code, out = run_script(WORKSPACE_SCRIPT, "verify-checked", "--plan", str(plan_path))
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])
        self.assertEqual(out["checked"], 2)
        self.assertEqual(out["skipped"], 1)

    def test_stagnation_detection(self) -> None:
        reviews = self.repo / "reviews"
        reviews.mkdir()
        (reviews / "plan-iter-1-unified.md").write_text(
            "VERDICT: CHANGES_REQUESTED\n"
            "### Blockers\n"
            "- [BLOCKER] [ID: missing-test] `plan.md` — Specify exact test command.\n",
            encoding="utf-8",
        )
        # Same blocker with a different ID must trigger stagnation
        (reviews / "plan-iter-2-unified.md").write_text(
            "VERDICT: CHANGES_REQUESTED\n"
            "### Blockers\n"
            "- [BLOCKER] [ID: test-cmd-2] `plan.md` — Specify exact test command.\n",
            encoding="utf-8",
        )
        code, out = run_script(
            WORKSPACE_SCRIPT,
            "check-stagnation",
            "--reviews-dir",
            str(reviews),
            "--stage",
            "plan",
            "--current-iter",
            "2",
        )
        self.assertEqual(code, 0)
        self.assertTrue(out["stagnated"])

        # Replacing with a completely different single blocker should report progress
        (reviews / "plan-iter-2-unified.md").write_text(
            "VERDICT: CHANGES_REQUESTED\n"
            "### Blockers\n"
            "- [BLOCKER] [ID: ssot-tense] `spec.md` — Use present tense.\n",
            encoding="utf-8",
        )
        code, out = run_script(
            WORKSPACE_SCRIPT,
            "check-stagnation",
            "--reviews-dir",
            str(reviews),
            "--stage",
            "plan",
            "--current-iter",
            "2",
        )
        self.assertEqual(code, 0)
        self.assertFalse(out["stagnated"])

    def test_plan_only_guardrail_respects_preexisting_dirty_files(self) -> None:
        # Pre-existing dirty file before workspace init
        (self.repo / "src" / "dirty.py").write_text("x = 2\n", encoding="utf-8")

        _, init_out = run_script(
            WORKSPACE_SCRIPT,
            "init",
            "--repo-root",
            str(self.repo),
            "--template",
            str(PLAN_TEMPLATE),
            "--slug",
            "guardrail-test",
            "--feature-dir",
            "specs/001-login",
        )
        workspace_dir = self.repo / init_out["workspace_dir"]

        # Editing only plan.md must pass even with pre-existing dirty.py
        plan_path = self.repo / init_out["plan_path"]
        plan_path.write_text(plan_path.read_text(encoding="utf-8") + "\n<!-- draft -->\n", encoding="utf-8")
        code, out = run_script(
            GUARDRAILS_SCRIPT,
            "check-plan-only",
            "--repo-root",
            str(self.repo),
            "--workspace",
            str(workspace_dir),
        )
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])

        # Touching a tracked file during planning must fail
        (self.repo / "src" / "app.py").write_text("print('changed early')\n", encoding="utf-8")
        code, out = run_script(
            GUARDRAILS_SCRIPT,
            "check-plan-only",
            "--repo-root",
            str(self.repo),
            "--workspace",
            str(workspace_dir),
        )
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertEqual(out["violations"][0]["file"], "src/app.py")

        # Reverting app.py but mutating pre-existing dirty.py further must also fail
        self._git("checkout", "--", "src/app.py")
        (self.repo / "src" / "dirty.py").write_text("x = 3\n", encoding="utf-8")
        code, out = run_script(
            GUARDRAILS_SCRIPT,
            "check-plan-only",
            "--repo-root",
            str(self.repo),
            "--workspace",
            str(workspace_dir),
        )
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertEqual(out["violations"][0]["file"], "src/dirty.py")

    def test_ssot_guardrail(self) -> None:
        code, out = run_script(
            GUARDRAILS_SCRIPT,
            "check-ssot",
            "--feature-dir",
            str(self.feature_dir),
        )
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])

        with (self.feature_dir / "spec.md").open("a", encoding="utf-8") as fh:
            fh.write("\n## Patch Notes\n- Fixed whitespace issue.\n")

        code, out = run_script(
            GUARDRAILS_SCRIPT,
            "check-ssot",
            "--feature-dir",
            str(self.feature_dir),
        )
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertEqual(len(out["violations"]), 1)


if __name__ == "__main__":
    unittest.main()

```

---

### 2. Dokumentacja użytkownika (`README.md`)

```markdown
# SpecKit Refine

A disciplined post-implementation SpecKit extension for **leaf-level refinements** — small UI tweaks, validation fixes, copy adjustments, local edge cases, and minor UX polish — without the overhead of spinning up a full feature specification, while preserving **Single Source of Truth (SSOT)** discipline.

## When to Use `speckit.refine` vs Full SpecKit SDD

| Criterion | `speckit.refine` | Full SpecKit (`/speckit.specify` → `implement`) |
| --- | --- | --- |
| **Feature State** | Already implemented in the repository | Net-new feature or unimplemented capability |
| **Blast Radius** | Leaf-level (local component, validation, helper, copy, styling) | Core domain logic, public APIs, DB schemas, cross-module contracts |
| **Backward Compatibility** | Preserved | May evolve contracts or data models |
| **Artifacts** | Isolated temporary plan in `.specify/refines/` + present-tense updates to existing SSOT docs | New feature directory under `specs/` |

If a refinement request breaches leaf-level boundaries during discovery or review, the engine stops immediately and escalates to `/speckit.specify`.

---

## Requirements & Installation

- **SpecKit** `>= 0.1.0`
- **Python** `>= 3.11` (standard library only — zero external packages required)
- **Git** (optional, strongly recommended for deterministic `Plan-Artifact-Only` isolation checks)

### Installing the Extension

Place this extension directory in your SpecKit extensions path (or install via SpecKit CLI once published), then optionally copy the configuration template:

```bash
cp templates/refine.yml.example .specify/refine.yml

```

For user-wide defaults across all repositories (for example, forcing serial subagent execution when running local LLMs):

```bash
mkdir -p ~/.specify
cp templates/refine.yml.example ~/.specify/refine.yml

```

---

## Commands & Profiles

The extension exposes three command entry points sharing one orchestration engine (`core/engine.md`):

| Command | Default Profile | Reviewers | Plan Reviews | Impl Reviews | Best For |
| --- | --- | --- | --- | --- | --- |
| `/speckit.refine.quick` | `quick` | `unified` (1) | `0` | `1` | Copy tweaks, styling fixes, trivial edge cases |
| `/speckit.refine` | `standard` | `unified` (1) | `2` | `2` | Everyday post-implementation bugfixes & refinements |
| `/speckit.refine.careful` | `careful` | `architect`, `qa`, `ssot` (3) | `4` | `4` | Sensitive flows, complex validation, high-assurance polish |

---

## Configuration Hierarchy

Settings are resolved deterministically by `scripts/resolve_config.py` in ascending order of precedence (later layers override earlier ones):

1. **Built-in profile defaults** (`quick`, `standard`, `careful`)
2. **User global config** (`~/.specify/refine.yml`)
3. **Project config** (`.specify/refine.yml`)
4. **Inline flags in `$ARGUMENTS**`

### CLI Flags Reference

Flags can be placed anywhere in `$ARGUMENTS` (with or without leading `--`). All non-flag tokens are preserved as the refinement description.

| Flag | Effect |
| --- | --- |
| `quick` / `standard` / `careful` / `--profile:<name>` | Switch active profile |
| `--only-plan` | Stop after drafting, reviewing, and summarizing the plan (zero code edits) |
| `--auto-approve` | Skip manual plan approval gate when `IN_SCOPE` and plan review passes |
| `--no-reviews` | Disable both plan and implementation review loops |
| `--plan-review-only` | Run plan review loop; skip implementation review |
| `--implementation-review-only` | Skip plan review; run implementation review |
| `--max-review <N>` | Override max review iterations for both stages |
| `--max-plan-review <N>` | Override max iterations for plan review only |
| `--max-implementation-review <N>` | Override max iterations for implementation review only |
| `--subagents-serial` / `--subagents-parallel` | Control whether specialist reviewers run sequentially or concurrently |
| `--artifacts-keep` / `--artifacts-cleanup` | Keep (gitignored) or delete `.specify/refines/<date>-<slug>/` on completion |

> Conflicting flags (such as combining `--no-reviews` with `--plan-review-only`, or `--subagents-serial` with `--subagents-parallel`) fail immediately in State 0 before any workspace is created.

### Examples

```text
# Everyday refinement using standard profile
/speckit.refine Trim leading and trailing whitespace in the login email input

# Generate and review a plan only, without touching repository code
/speckit.refine --only-plan Align empty-state padding on the billing table

# Careful profile with parallel specialist reviewers on a fast cloud model
/speckit.refine.careful --subagents-parallel Fix race condition in search input debounce

# Fast autonomous polish with auto-approve
/speckit.refine.quick --auto-approve Change submit button label from "Send" to "Save"

# Local LLM setup: serial subagents and capped review budget
/speckit.refine.careful --subagents-serial --max-review 2 Validate ISO date format in filter bar

```

---

## Workflow State Machine

```text
[State 0] resolve_config.py (4-layer config + flag validation)
    │
[State 1] Read-Only Discovery & Scope Gate ──(OUT_OF_SCOPE)──► Escalate to /speckit.specify
    │ (IN_SCOPE)
[State 2] Hook: before_refine_plan + workspace.py init (git baseline + gitignore)
    │
[State 3] Draft Plan Artifact (.specify/refines/<date>-<slug>/plan.md)
    │     + guardrails.py check-plan-only
    ▼
[State 4] Plan Review Loop (unified OR architect/qa/ssot)
    │     ├── ESCALATE_TO_FULL_SDD ──► STOP & Escalate
    │     ├── Stagnation / Max Iter ──► Human Decision Gate
    │     └── APPROVED
    │     + Hook: after_refine_plan
    ▼
[State 5] Plan Gate
    │     ├── --only-plan ──► STOP (return plan path)
    │     ├── --auto-approve ──► Continue automatically
    │     └── Default ──► Wait for User Approval
    ▼
[State 6] Hook: before_refine_implement
    │     Execute [CODE-*], [TEST-*], [SPEC-*] (present tense), [DOC-*]
    │     + workspace.py verify-checked
    │     + guardrails.py check-ssot
    ▼
[State 7] Implementation Review Loop (inspects diff, Execution Log, SSOT)
    │     ├── ESCALATE_TO_FULL_SDD ──► STOP & Escalate
    │     ├── Stagnation / Max Iter ──► Human Decision Gate
    │     └── APPROVED
    ▼
[State 8] Finalize status, Hook: after_refine_implement, retention (keep | cleanup)

```

---

## Deterministic Guardrails

The orchestration engine enforces four script-backed invariants so LLM judgment is never the sole safety net:

1. **Pre-Flight Flag Validation (`scripts/resolve_config.py`):** Rejects conflicting flags and invalid numbers before execution starts.
2. **Plan-Artifact-Only Isolation (`scripts/guardrails.py check-plan-only`):** Snapshots pre-existing dirty files in `baseline.json` and verifies that no repository file outside `.specify/refines/` was created or modified prior to approval.
3. **Checklist Completion (`scripts/workspace.py verify-checked`):** Fails if any `[CODE-*]`, `[TEST-*]`, `[SPEC-*]`, or `[DOC-*]` item remains unchecked (`[ ]`) or skipped without an explicit `SKIPPED: <reason>`.
4. **SSOT Purity & Stagnation Detection (`scripts/guardrails.py check-ssot`, `scripts/workspace.py check-stagnation`):** Blocks changelog/patch-note sections in `spec.md`/`plan.md`/`tasks.md` and halts review loops when identical `[BLOCKER]` items persist across two consecutive iterations.

---

## Lifecycle Hooks

Projects can attach custom SpecKit hooks in `.specify/extensions.yml`:

* `before_refine_plan` — runs after Scope Gate passes, before plan drafting.
* `after_refine_plan` — runs after plan drafting/review completes, before the approval gate.
* `before_refine_implement` — runs right after approval, before code edits begin.
* `after_refine_implement` — runs after implementation, tests, SSOT checks, and review finish.

---

## Running Extension Tests

Verify all deterministic scripts from the extension root:

```bash
python3 -m unittest discover -s tests -v

```

```

---

### Kompletna struktura gotowego rozszerzenia

Cały pakiet z Etapów 1–3 tworzy spójne repozytorium:

```text
speckit-refine/
├── extension.yml
├── README.md
├── commands/
│   ├── speckit.refine.md
│   ├── speckit.refine.quick.md
│   └── speckit.refine.careful.md
├── core/
│   ├── engine.md
│   └── review-contract.md
├── roles/
│   ├── reviewer-unified.md
│   ├── reviewer-architect.md
│   ├── reviewer-qa.md
│   └── reviewer-ssot.md
├── scripts/
│   ├── resolve_config.py
│   ├── workspace.py
│   └── guardrails.py
├── templates/
│   ├── refine.yml.example
│   └── refine-plan.md
└── tests/
    └── test_refine_scripts.py

```

Po zapisaniu plików na dysku wystarczy uruchomić `python3 -m unittest discover -s tests -v` w katalogu głównym rozszerzenia, aby zweryfikować warstwę skryptów. Jeśli chcesz, mogę też przygotować paczkę `.zip` z całą tą strukturą do pobrania lub dostosować manifest pod konkretny format narzędzia AI (np. Claude Code / Cursor / Codex CLI).

