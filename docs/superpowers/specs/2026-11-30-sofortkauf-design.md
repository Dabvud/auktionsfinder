# Sofortkauf für gespeicherte Suchen – Kurzdesign

## Warum
Der Nutzer (App ist jetzt für ihn selbst) will neben Auktionen auch Sofortkauf-Angebote sehen –
aber nicht alles, sondern nur für Suchen, die er gezielt einstellt. Vor dem Speichern soll die App
sagen, wie viele Spieler die Suche umfasst, damit er den Umfang selbst abschätzen kann.

## Ziele
- Beim „Als Suche speichern“ ein Häkchen **„auch Sofortkauf“**.
- Darunter live: **„umfasst N Spieler · M Suchgruppen pro Lauf (je bis 5 eBay-Abfragen)“**.
- Suchlauf holt Sofortkauf nur für so markierte Suchen und schreibt eine eigene Liste
  `daten/sofortkauf.json`, die jeden Lauf **ersetzt** wird (Momentaufnahme: was gerade zu haben ist).
- App: Umschalter oben **Auktionen | Sofortkauf**. Im Sofortkauf-Modus entfallen „Endet in“,
  „Gebote“ und Archiv; Sortierung „neu“ (Standard) oder „Preis aufsteigend“.

## Nicht-Ziele
Archiv für Sofortkauf, Benachrichtigungen, Bearbeiten gespeicherter Suchen (löschen + neu anlegen
reicht), Sofortkauf ohne gespeicherte Suche.

## Ansätze
- **A (gewählt):** eigene Sofortkauf-Liste, je Lauf ersetzt, Umschalter in der App.
- B: Sofortkauf in `laufend.json` mischen – verworfen, Angebote ohne Ende verschwänden nie und
  stören „Endet in“-Filter und Archiv.
- Live-Suche aus dem Browser – unmöglich, eBay-Secret wäre öffentlich.

## Umsetzung (Festlegungen von Claude, korrigierbar)
- `suchen.json`-Eintrag bekommt `"sofortkauf": true`.
- Häkchen nur aktiv, wenn die Suche Spieler, Verein, Gruppe oder Liga eingrenzt
  (sonst wären es alle Spieler).
- Abfragen: ODER-Gruppen der Nachnamen aller passenden Spieler (wie heute bei Typ „alle“),
  je mit und ohne Fußball-Aspekt, Filter `buyingOptions:{FIXED_PRICE}`.
  Angebote, die zugleich Auktion sind, werden ausgelassen (stehen schon bei den Auktionen).
- Je Abfrage höchstens 5 Seiten (1000 Angebote), sortiert nach „neu eingestellt“; wird
  abgeschnitten, Warnung im Status („nur die neuesten 1000 von N“). Kein Preisband-Aufteilen.
- Sofortkauf-Abfragen laufen **nach** den Auktionen und zählen gegen dieselbe Grenze
  (1500 je Lauf); bei Erreichen Warnung, bisher Gefundenes wird trotzdem geschrieben.
- Format der Angebote wie Auktionen (`zu_auktion`), `zuerst_gesehen` wird aus der vorigen
  Liste übernommen, damit „neu“ und „Nur neue seit letztem Besuch“ funktionieren.
- Status bekommt `sofortkauf_abfragen` und `sofortkauf_gefunden`.

## Offen für den Bau
Gestaltung von Umschalter und Hinweiszeile im bestehenden Stil der App.
