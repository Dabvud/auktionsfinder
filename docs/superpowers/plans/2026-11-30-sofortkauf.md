# Sofortkauf für gespeicherte Suchen – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> Ausführung hier: Codex setzt Tasks um (Sandbox, ohne Commit), Claude prüft, testet, committet.

**Goal:** Gespeicherte Suchen können „auch Sofortkauf“ markieren; der Suchlauf holt dafür Festpreis-Angebote in `daten/sofortkauf.json`, die App zeigt sie im Reiter „Sofortkauf“.

**Architecture:** Neuer Abfragepfad im `EbayClient` (Festpreis, neueste zuerst, höchstens 5 Seiten), neue Planfunktion für markierte Suchen, Suchlauf schreibt nach den Auktionen eine bei jedem Lauf ersetzte Liste. App lädt die Liste als dritte Ansicht und zeigt beim Speichern den Umfang.

**Tech Stack:** Python 3.12 (stdlib, pytest), Vanilla-JS-Module (node:test), statische GitHub-Pages-Seite.

**Spec:** `docs/superpowers/specs/2026-11-30-sofortkauf-design.md`

## Global Constraints

- Keine neuen Abhängigkeiten.
- Sofortkauf-Abfragen: Filter `buyingOptions:{FIXED_PRICE},deliveryCountry:DE`, `sort=newlyListed`, höchstens 5 Seiten à 200 je Abfrage, kein Preisband-Aufteilen.
- Angebote mit `AUCTION` in `buyingOptions` werden aus Sofortkauf ausgelassen.
- Sofortkauf läuft nach allen Auktionsabfragen und zählt gegen `MAX_ABFRAGEN` (1500).
- Häkchen nur, wenn die Suche Spieler, Verein, Gruppe oder Liga eingrenzt.
- `daten/sofortkauf.json` hat dasselbe Format wie `laufend.json` (`{"auktionen": [...]}`, `schreibe_auktionen`) und wird je erfolgreichem Lauf komplett ersetzt; `zuerst_gesehen` bleibt für bekannte `item_id` erhalten.
- Texte in der App auf Deutsch mit Umlauten.

## Review Focus

1. Festpreis-Angebote ohne `itemEndDate` (`ende: null`): App darf weder „Invalid Date“ zeigen noch abstürzen; Sortierung „Endet bald“ wirkt in der Sofortkauf-Ansicht wie „Neueste zuerst“. → Task 4, manueller Browsertest.
2. Abfragegrenze mitten in den Sofortkauf-Abfragen erreicht: bisher Gefundenes wird geschrieben, Warnung im Status. → Task 3 Test.
3. Alte `suchen.json`-Einträge ohne Feld `sofortkauf` und gespeicherte Suchen ohne Eingrenzung: keine Sofortkauf-Abfragen. → Task 2 Test.
4. App-Zählung (Spieler, Abfragen) stimmt mit dem Python-Plan überein (gleiche Nachnamen-Gruppen). → Task 2 + Task 4 Tests mit denselben Fixture-Spielern.
5. Keine markierte Suche mehr vorhanden: `sofortkauf.json` wird zur leeren Liste. → Task 3 Test.

---

### Task 1: Festpreis-Abfrage im EbayClient

**Files:**
- Modify: `finder/ebay.py` (`_seite`, neue Methode)
- Test: `tests/test_ebay.py`

**Interfaces:**
- Produces: `EbayClient.suche_sofortkauf(q: str, aspekt: bool, max_seiten: int = 5) -> list[dict]` – Item-Summaries ohne Auktionen, nach `itemId` entdoppelt. Bei `total > max_seiten*200` hängt sie an `self.warnungen` an: `f"Sofortkauf „{q}“: nur die neuesten {max_seiten*200} von {total}"`.
- `_seite` bekommt Parameter `optionen: str = "AUCTION"` und setzt `buyingOptions:{<optionen>}`; bestehendes Verhalten unverändert.

- [ ] **Step 1: Tests schreiben** (mit `fake_http`, Antworten per `seite(...)`-Helfer):
  - `test_sofortkauf_filter_und_sortierung`: jede Suchanfrage hat `FIXED_PRICE` im Filter, kein `AUCTION`, kein `price:[`, `sort == ["newlyListed"]`.
  - `test_sofortkauf_hoechstens_fuenf_seiten`: `total=5000` → genau 5 Suchaufrufe (Offsets 0,200,…,800), Warnung `"Sofortkauf „(reus)“: nur die neuesten 1000 von 5000"`.
  - `test_sofortkauf_ohne_auktionen`: Item mit `buyingOptions: ["AUCTION","FIXED_PRICE"]` fehlt im Ergebnis, Item mit `["FIXED_PRICE"]` ist drin.
  - `test_sofortkauf_wenige_treffer`: `total=150` → 1 Suchaufruf, keine Warnung.
- [ ] **Step 2:** `python -m pytest -p no:cacheprovider tests/test_ebay.py -q` → neue Tests FAIL.
- [ ] **Step 3:** `suche_sofortkauf` implementieren (Seiten bis `min(total, max_seiten*200)`).
- [ ] **Step 4:** gleicher Befehl → alle PASS.
- [ ] **Step 5:** Commit `Sofortkauf: Festpreis-Abfrage im eBay-Client`.

### Task 2: Plan für Sofortkauf-Suchen (Python + JS-Zählung)

**Files:**
- Modify: `finder/suchplan.py`, `web/filter.js`
- Test: `tests/test_suchplan.py`, `web/filter.test.mjs`

**Interfaces:**
- Produces (Python): `plane_sofortkauf(suchen: dict, index: SpielerIndex) -> list[Suche]` – für jede Suche mit `sofortkauf: true` und mindestens einem von `spieler`/`verein`/`gruppe`/`liga` im Filter: ODER-Gruppen der Nachnamen aller passenden Spieler (`_passt`), `typ="alle"`, je `aspekt` True und False, entdoppelt in Reihenfolge.
- Die Nachnamen-Ermittlung aus `plane_suchen` wird als `_nachnamen(index, filterwerte) -> list[str]` herausgezogen und von beiden genutzt (Verhalten von `plane_suchen` unverändert).
- Produces (JS): `export function sofortkaufUmfang(filter, spielerListe) -> { spieler: number, abfragen: number }` in `web/filter.js`. `filter` im App-Format (`spieler`, `verein`, `gruppe`, `liga`). `spieler` = Zahl passender Spieler, `abfragen` = ODER-Gruppen × 2 × 5. Gleiche Regeln wie Python: Nachname = letztes Wort von `vereinheitliche(name)`, nur Länge ≤ 90, sortiert, entdoppelt, Gruppen höchstens 100 Zeichen im Format `(a, b)`. Ohne Eingrenzung → `{ spieler: 0, abfragen: 0 }`.

- [ ] **Step 1: Tests schreiben**
  - Python `test_sofortkauf_nur_markierte`: Suche ohne `sofortkauf` → `[]`; `sofortkauf: true` ohne Eingrenzung → `[]`.
  - Python `test_sofortkauf_verein`: `gespeichert(verein="bvb")` + `sofortkauf: True` mit `spieler_daten` → `{(q, aspekt)} == {("(haaland, reus)", True), ("(haaland, reus)", False)}`, alle `typ == "alle"`.
  - Python `test_sofortkauf_liga`: `liga="PL"` → nur `(haaland)`.
  - Python `test_sofortkauf_entdoppelt`: zwei markierte Suchen mit gleichem Verein → 2 Einträge.
  - JS `sofortkaufUmfang zählt Spieler und Abfragen`: `{verein:'bvb'}` mit den Testspielern aus `filter.test.mjs` → `{ spieler: 1, abfragen: 10 }`; `{}` → `{ spieler: 0, abfragen: 0 }`; 30 Spieler mit Nachnamen `nachname00`…`nachname29` und Gruppe `x` → `abfragen` = Gruppenzahl aus Python-`oder_gruppen` für dieselben Namen × 10 (Wert im Test fest eintragen, vorher mit Python ausrechnen).
- [ ] **Step 2:** `python -m pytest -p no:cacheprovider tests/test_suchplan.py -q` und `node --test web/` → neue Tests FAIL.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Beide Befehle → alle PASS.
- [ ] **Step 5:** Commit `Sofortkauf: Plan und Umfangszählung`.

### Task 3: Suchlauf schreibt sofortkauf.json

**Files:**
- Modify: `finder/suchlauf.py`, `tests/conftest.py` (`FakeEbayClient.suche_sofortkauf`)
- Test: `tests/test_suchlauf.py`

**Interfaces:**
- Consumes: `plane_sofortkauf` (Task 2), `client.suche_sofortkauf(q, aspekt)` (Task 1).
- Produces: `daten/sofortkauf.json`; Status zusätzlich `sofortkauf_gefunden: int` (eindeutige `item_id`) und `sofortkauf_abfragen: int` (Anzahl Abfragen dieses Teils, aus Differenz von `client.abfragen`).

Ablauf nach der Auktionsschleife, vor dem Schreiben: Grenze vor jeder Sofortkauf-Abfrage prüfen (gleiche Warnung wie bei Auktionen); Treffer mit `erkenne(title, "alle", …)` und derselben Behalte-Regel wie Auktionen per `zu_auktion` umwandeln; nach `item_id` entdoppeln (Zuordnungen vereinigen wie `archiv._vereinige` oder einfach erster Treffer + vereinigte Listen); `zuerst_gesehen` aus alter `sofortkauf.json` übernehmen; nach `zuerst_gesehen` absteigend sortiert mit `schreibe_auktionen` schreiben. Bei Fehler bleibt alles unverändert (wie heute).

- [ ] **Step 1: Tests schreiben**
  - `FakeEbayClient` bekommt `sofortkauf_antwort` (Standard `[]`) und `suche_sofortkauf(q, aspekt)`, zählt `abfragen` hoch und protokolliert in `sofortkauf_aufrufe`.
  - `test_sofortkauf_wird_geschrieben`: `suchen.json` mit `{"id":"bvb","name":"BVB","filter":{"typ":"alle","verein":"bvb"},"sofortkauf":true}`, Fake liefert ein Reus-Item → `sofortkauf.json` enthält es mit `spieler == ["marco-reus"]`; Status `sofortkauf_gefunden == 1`, `sofortkauf_abfragen == 2`.
  - `test_sofortkauf_behaelt_zuerst_gesehen`: alte Datei mit dem Item und `zuerst_gesehen="2026-11-01T00:00:00Z"` → bleibt so, `zuletzt_gesehen == jetzt`.
  - `test_sofortkauf_ohne_markierte_suche_leer`: alte Datei mit einem Item, keine markierte Suche → `{"auktionen": []}`.
  - `test_sofortkauf_grenze`: `MAX_ABFRAGEN` per monkeypatch auf Auktionsabfragen + 1 → genau 1 Sofortkauf-Aufruf, Warnung enthalten, Datei mit dem bisher Gefundenen geschrieben, `ok == True`.
  - Bestehenden `set(status)`-Assert um die zwei neuen Felder erweitern.
- [ ] **Step 2:** `python -m pytest -p no:cacheprovider tests/test_suchlauf.py -q` → FAIL.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** `python -m pytest -p no:cacheprovider -q` (alle) → PASS.
- [ ] **Step 5:** Commit `Sofortkauf: Suchlauf schreibt sofortkauf.json`.

### Task 4: App – Reiter, Speichern mit Häkchen, Umfang

**Files:**
- Modify: `web/index.html`, `web/app.js`, `web/app.css` (nur falls nötig)

**Interfaces:**
- Consumes: `sofortkaufUmfang` (Task 2), `daten/sofortkauf.json` (Task 3), `suchen.json`-Feld `sofortkauf`.

- [ ] **Step 1: HTML**
  - Reiter: zwischen „Laufend“ und „Archiv“ Knopf `#reiter-sofortkauf` „Sofortkauf“.
  - Im `#speichern-form` unter der Zeile: `<label class="schalter"><input id="speichern-sofortkauf" type="checkbox"> auch Sofortkauf</label>` und `<p id="speichern-umfang" class="hinweis" aria-live="polite"></p>`.
- [ ] **Step 2: app.js**
  - `ladeAlles` lädt `daten/sofortkauf.json` → `zustand.sofortkauf`.
  - `reiter('sofortkauf')`: `aria-pressed` für drei Knöpfe; `#f-zeit-label` und das Label von `#f-gebote` ausgeblendet.
  - `zeichne`: Quelle `zustand.sofortkauf`, Filter mit `ende_in_h: null, gebote: null` und `sortierung: 'neu'` wenn `'ende'` gewählt; Treffertext „1 Angebot“/„N Angebote“; Leertext „Noch keine Sofortkauf-Angebote. Eine Suche mit „auch Sofortkauf“ speichern; nach dem nächsten Suchlauf erscheinen sie hier.“
  - `karte`: ohne `a.ende` keine Uhr und keine Ende-Zeile; in der Sofortkauf-Ansicht statt Geboten „Sofortkauf“ im Zusatz.
  - Speichern-Form beim Öffnen und bei Filteränderung: Häkchen `disabled`, wenn weder Spieler, Verein, Gruppe noch Liga gesetzt (dann Hinweis „Für Sofortkauf erst Spieler, Verein, Gruppe oder Liga wählen.“), sonst Text `umfasst ${spieler} Spieler · bis zu ${abfragen} eBay-Abfragen pro Lauf (Grenze 1500)`.
  - `speichereSuche` speichert `sofortkauf: true` nur wenn angehakt; Chip zeigt bei `suche.sofortkauf` ein `<small>` „+ Sofortkauf“.
  - `zeigeStatus`: bei `status.sofortkauf_gefunden` Zusatz `, ${n} Sofortkauf`.
- [ ] **Step 3:** `node --test web/` → PASS (keine Regression).
- [ ] **Step 4: Browsertest (Claude):** lokal `python -m http.server` im Ordner mit `web/` + Testdaten-`daten/` inkl. Item ohne `ende`; prüfen: Reiter, Karte ohne „Invalid Date“, Häkchen-Sperre, Umfangstext, Chip-Marke.
- [ ] **Step 5:** Commit `Sofortkauf: Reiter und Speichern mit Umfang`.
