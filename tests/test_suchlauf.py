from datetime import datetime, timezone
import json
import sys

import pytest

from finder.ebay import EbayFehler
import finder.suchlauf as suchlauf_modul
from finder.suchlauf import suchlauf


def test_lauf_schreibt_laufend_und_status(daten_ordner, fake_client, fixture_json, json_lesen, jetzt):
    treffer = fixture_json("ebay_seite1.json")["itemSummaries"] + fixture_json("ebay_seite2.json")["itemSummaries"]
    client = fake_client(lambda q, aspekt: treffer)
    client.warnungen = ["Preisband abgeschnitten"]
    status = suchlauf(daten_ordner, client, jetzt)
    auktionen = json_lesen(daten_ordner / "laufend.json")["auktionen"]
    assert len(auktionen) == 3
    assert {a["item_id"]: a["spieler"] for a in auktionen} == {
        "v1|100000000001|0": ["marco-reus"],
        "v1|100000000002|0": ["erling-haaland"], "v1|100000000003|0": [],
    }
    assert all(a["status"] == "laufend" for a in auktionen)
    zeilen = [json.dumps(a, ensure_ascii=False, separators=(",", ":")) for a in auktionen]
    assert (daten_ordner / "laufend.json").read_bytes() == (
        '{"auktionen": [\n' + ",\n".join(zeilen) + "\n]}\n"
    ).encode("utf-8")
    assert status["start"] == jetzt
    assert status["ok"] == True
    assert status["fehler"] == None
    assert status["gefunden"] == 3
    assert status["neu"] == 3
    assert status["beendet"] == 0
    assert status["abfragen"] == 10
    assert status["warnungen"] == ["Preisband abgeschnitten"]
    assert json_lesen(daten_ordner / "status.json") == status
    assert set(status) == {"start", "ende", "ok", "fehler", "gefunden", "neu", "beendet", "abfragen", "warnungen",
                           "sofortkauf_gefunden", "sofortkauf_abfragen"}
    assert status["ende"].endswith("Z") == True
    assert datetime.fromisoformat(status["ende"].replace("Z", "+00:00")).tzinfo == timezone.utc
    assert len(client.aufrufe) == 10


def test_lauf_archiviert_beendete(daten_ordner, fake_client, auktion_fabrik, json_schreiben, json_lesen, jetzt):
    alt = auktion_fabrik(ende="2026-10-31T23:00:00Z", preis_cent=2350)
    json_schreiben(daten_ordner / "laufend.json", {"auktionen": [alt]})
    status = suchlauf(daten_ordner, fake_client(), jetzt)
    assert json_lesen(daten_ordner / "laufend.json") == {"auktionen": []}
    assert json_lesen(daten_ordner / "archiv/2026-10-31.json") == {
        "auktionen": [{**alt, "status": "beendet", "endpreis_cent": 2350}],
    }
    assert json_lesen(daten_ordner / "archiv/index.json") == {"tage": ["2026-10-31"]}
    assert status["beendet"] == 1
    assert status["neu"] == 0
    assert status["ok"] == True


def test_fehler_laesst_daten_unveraendert(
    daten_ordner, fake_client, fixture_json, auktion_fabrik, json_schreiben, json_lesen, jetzt, monkeypatch,
):
    alt = auktion_fabrik(ende="2026-10-31T23:00:00Z")
    json_schreiben(daten_ordner / "laufend.json", {"auktionen": [alt]})
    json_schreiben(daten_ordner / "archiv/2026-09-30.json", {"auktionen": [
        auktion_fabrik("v1|100000000099|0", status="beendet", ende="2026-09-30T23:00:00Z", endpreis_cent=1250),
    ]})
    json_schreiben(daten_ordner / "archiv/index.json", {"tage": ["2026-09-30"]})
    vorher = {pfad.relative_to(daten_ordner): pfad.read_bytes() for pfad in daten_ordner.rglob("*.json")}

    def erstelle_client(*args, **kwargs):
        client = fake_client()

        def antwort(q, aspekt):
            if client.abfragen == 2:
                raise EbayFehler("HTTP 500 auf Seite 3")
            return fixture_json("ebay_seite1.json")["itemSummaries"]

        client.antwort = antwort
        return client

    status = suchlauf(daten_ordner, erstelle_client(), jetzt)
    assert status["ok"] == False
    assert "HTTP 500 auf Seite 3" in status["fehler"]
    assert status["abfragen"] == 2
    assert json_lesen(daten_ordner / "status.json") == status
    assert {p.relative_to(daten_ordner): p.read_bytes() for p in daten_ordner.rglob("*.json")
            if p.name != "status.json"} == vorher
    monkeypatch.setenv("EBAY_CLIENT_ID", "test-id")
    monkeypatch.setenv("EBAY_CLIENT_SECRET", "test-secret")
    monkeypatch.setattr(suchlauf_modul, "EbayClient", erstelle_client)
    monkeypatch.setattr(sys, "argv", ["finder.suchlauf", "--daten", str(daten_ordner)])
    assert suchlauf_modul.main() == 1
    status = json_lesen(daten_ordner / "status.json")
    assert status["ok"] == False
    assert "HTTP 500 auf Seite 3" in status["fehler"]
    assert {p.relative_to(daten_ordner): p.read_bytes() for p in daten_ordner.rglob("*.json")
            if p.name != "status.json"} == vorher


@pytest.mark.parametrize("fehlend", ["EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET"])
def test_fehlende_secrets(daten_ordner, json_lesen, monkeypatch, fehlend):
    monkeypatch.setenv("EBAY_CLIENT_ID", "test-id")
    monkeypatch.setenv("EBAY_CLIENT_SECRET", "test-secret")
    monkeypatch.delenv(fehlend)
    monkeypatch.setattr(sys, "argv", ["finder.suchlauf", "--daten", str(daten_ordner)])
    assert suchlauf_modul.main() == 1
    status = json_lesen(daten_ordner / "status.json")
    assert status["ok"] == False
    assert status["fehler"] == "eBay-Schlüssel fehlt"


@pytest.mark.parametrize(("aspekt", "anzahl"), [(False, 0), (True, 1)])
def test_b_ohne_bezug_verworfen(daten_ordner, fake_client, fixture_json, json_lesen, jetzt, aspekt, anzahl):
    item = fixture_json("ebay_seite1.json")["itemSummaries"][0]
    item["title"] = "Topps Basketball Unbekannt Auto"
    client = fake_client(lambda q, a: [item] if a == aspekt else [])
    status = suchlauf(daten_ordner, client, jetzt)
    auktionen = json_lesen(daten_ordner / "laufend.json")["auktionen"]
    assert len(auktionen) == anzahl
    assert status["neu"] == anzahl
    assert [a["item_id"] for a in auktionen] == (["v1|100000000001|0"] if aspekt else [])


def test_b_mit_spieler_behalten(daten_ordner, fake_client, fixture_json, json_lesen, jetzt):
    item = fixture_json("ebay_seite1.json")["itemSummaries"][0]
    client = fake_client(lambda q, aspekt: [] if aspekt else [item])
    status = suchlauf(daten_ordner, client, jetzt)
    auktionen = json_lesen(daten_ordner / "laufend.json")["auktionen"]
    assert len(auktionen) == 1
    assert auktionen[0]["spieler"] == ["marco-reus"]
    assert auktionen[0]["item_id"] == "v1|100000000001|0"
    assert status["neu"] == 1


def test_main_kuerzt_zeitstempel(daten_ordner, fake_client, fixture_json, json_lesen, monkeypatch):
    class FesteZeit(datetime):
        @classmethod
        def now(cls, tz):
            return cls(2026, 11, 6, 9, 16, 1, 987654, tzinfo=tz)

    monkeypatch.setattr(suchlauf_modul, "datetime", FesteZeit)
    monkeypatch.setenv("EBAY_CLIENT_ID", "test-id")
    monkeypatch.setenv("EBAY_CLIENT_SECRET", "test-secret")
    monkeypatch.setattr(sys, "argv", ["finder.suchlauf", "--daten", str(daten_ordner)])
    item = fixture_json("ebay_echt_beispiel.json")["itemSummaries"][1]
    monkeypatch.setattr(suchlauf_modul, "EbayClient", lambda *args: fake_client(lambda q, aspekt: [item]))
    assert suchlauf_modul.main() == 0
    auktion = json_lesen(daten_ordner / "laufend.json")["auktionen"][0]
    assert auktion["zuerst_gesehen"] == auktion["zuletzt_gesehen"] == "2026-11-06T09:16:01Z"
    assert auktion["ende"] == item["itemEndDate"]


@pytest.mark.parametrize(("titel", "erwartete_vereine"), [
    ("BVB Unbekannt Auto", ["bvb"]), ("UEFA Champions League Unbekannt Auto", []),
])
def test_b_mit_fussball_oder_verein_behalten(
    daten_ordner, fake_client, fixture_json, json_lesen, jetzt, titel, erwartete_vereine,
):
    item = fixture_json("ebay_seite1.json")["itemSummaries"][0]
    item["title"] = titel
    status = suchlauf(daten_ordner, fake_client(lambda q, aspekt: [] if aspekt else [item]), jetzt)
    auktionen = json_lesen(daten_ordner / "laufend.json")["auktionen"]
    assert len(auktionen) == 1
    assert auktionen[0]["spieler"] == []
    assert auktionen[0]["vereine"] == erwartete_vereine
    assert status["neu"] == 1


def test_favoriten_werden_angelegt_und_gesucht(daten_ordner, fake_client, json_schreiben, json_lesen, jetzt):
    json_schreiben(daten_ordner / "favoriten.json", {"namen": ["Víctor Ibarbo", "Marco Reus"]})
    client = fake_client()
    status = suchlauf(daten_ordner, client, jetzt)
    assert status["ok"] == True
    spieler = {s["id"]: s for s in json_lesen(daten_ordner / "spieler.json")["spieler"]}
    assert spieler["victor-ibarbo"]["gruppen"] == ["favorit"]
    assert "favorit" in spieler["marco-reus"]["gruppen"]
    assert {(q, aspekt) for q, aspekt in client.aufrufe if q == "(ibarbo, reus)"} == {
        ("(ibarbo, reus)", True), ("(ibarbo, reus)", False)}


def test_ohne_favoriten_bleibt_spieler_json_unberuehrt(daten_ordner, fake_client, jetzt):
    vorher = (daten_ordner / "spieler.json").read_bytes()
    suchlauf(daten_ordner, fake_client(), jetzt)
    assert (daten_ordner / "spieler.json").read_bytes() == vorher


def test_abfragegrenze_stoppt_sauber(daten_ordner, fake_client, fixture_json, json_lesen, jetzt, monkeypatch):
    monkeypatch.setattr(suchlauf_modul, "MAX_ABFRAGEN", 3)
    treffer = fixture_json("ebay_seite1.json")["itemSummaries"]
    client = fake_client(lambda q, aspekt: treffer)
    status = suchlauf(daten_ordner, client, jetzt)
    assert len(client.aufrufe) == 3
    assert status["ok"] == True
    assert any("Abfragegrenze" in w for w in status["warnungen"])
    assert json_lesen(daten_ordner / "laufend.json")["auktionen"] != []


@pytest.fixture
def sofortkauf_suche(daten_ordner, json_schreiben):
    json_schreiben(daten_ordner / "suchen.json", {"suchen": [{
        "id": "bvb", "name": "BVB", "filter": {"typ": "alle", "verein": "bvb"}, "sofortkauf": True,
    }]})


@pytest.fixture
def sofortkauf_item(fixture_json):
    item = fixture_json("ebay_seite1.json")["itemSummaries"][0]
    for feld in ("itemEndDate", "currentBidPrice", "bidCount"):
        item.pop(feld, None)
    item.update(title="Topps Marco Reus", buyingOptions=["FIXED_PRICE"],
                price={"value": "15.00", "currency": "EUR"})
    return item


def test_sofortkauf_wird_geschrieben(
    daten_ordner, fake_client, sofortkauf_suche, sofortkauf_item, json_lesen, jetzt,
):
    client = fake_client(sofortkauf_antwort=lambda q, aspekt: [sofortkauf_item])
    status = suchlauf(daten_ordner, client, jetzt)
    angebote = json_lesen(daten_ordner / "sofortkauf.json")["auktionen"]
    assert status["ok"] == True
    assert len(angebote) == 1
    assert angebote[0]["item_id"] == sofortkauf_item["itemId"]
    assert angebote[0]["spieler"] == ["marco-reus"]
    assert angebote[0]["ende"] is None
    assert angebote[0]["preis_cent"] == 1500
    assert angebote[0]["zuerst_gesehen"] == angebote[0]["zuletzt_gesehen"] == jetzt
    assert client.sofortkauf_aufrufe == [("(haaland, reus)", True), ("(haaland, reus)", False)]
    assert status["sofortkauf_gefunden"] == 1
    assert status["sofortkauf_abfragen"] == 2
    assert status["abfragen"] == len(client.aufrufe) + 2
    assert status["gefunden"] == 0
    assert json_lesen(daten_ordner / "laufend.json") == {"auktionen": []}


def test_sofortkauf_behaelt_zuerst_gesehen(
    daten_ordner, fake_client, sofortkauf_suche, sofortkauf_item, auktion_fabrik,
    json_schreiben, json_lesen, jetzt,
):
    alt = auktion_fabrik(zuerst_gesehen="2026-11-01T00:00:00Z", zuletzt_gesehen="2026-11-02T00:00:00Z")
    verschwunden = auktion_fabrik("verschwunden", zuerst_gesehen="2026-10-01T00:00:00Z")
    json_schreiben(daten_ordner / "sofortkauf.json", {"auktionen": [alt, verschwunden]})
    neu = {**sofortkauf_item, "itemId": "neu"}
    client = fake_client(sofortkauf_antwort=lambda q, aspekt: [sofortkauf_item, neu])
    status = suchlauf(daten_ordner, client, jetzt)
    angebote = json_lesen(daten_ordner / "sofortkauf.json")["auktionen"]
    assert status["ok"] == True
    assert [a["item_id"] for a in angebote] == ["neu", alt["item_id"]]
    assert angebote[1]["zuerst_gesehen"] == alt["zuerst_gesehen"]
    assert angebote[1]["zuletzt_gesehen"] == jetzt
    assert angebote[1]["preis_cent"] == 1500
    assert status["sofortkauf_gefunden"] == 2


def test_sofortkauf_ohne_markierte_suche_leer(
    daten_ordner, fake_client, auktion_fabrik, json_schreiben, json_lesen, jetzt,
):
    json_schreiben(daten_ordner / "sofortkauf.json", {"auktionen": [auktion_fabrik()]})
    client = fake_client()
    status = suchlauf(daten_ordner, client, jetzt)
    assert status["ok"] == True
    assert json_lesen(daten_ordner / "sofortkauf.json") == {"auktionen": []}
    assert client.sofortkauf_aufrufe == []
    assert status["sofortkauf_gefunden"] == status["sofortkauf_abfragen"] == 0


def test_sofortkauf_grenze(
    daten_ordner, fake_client, sofortkauf_suche, sofortkauf_item, json_lesen, jetzt, monkeypatch,
):
    auktionsabfragen = len(suchlauf_modul.plane_suchen(
        json_lesen(daten_ordner / "kartentypen.json"), json_lesen(daten_ordner / "suchen.json"),
        suchlauf_modul.baue_index(json_lesen(daten_ordner / "spieler.json")),
        json_lesen(daten_ordner / "vereine.json")))
    monkeypatch.setattr(suchlauf_modul, "MAX_ABFRAGEN", auktionsabfragen + 1)
    client = fake_client(sofortkauf_antwort=lambda q, aspekt: [sofortkauf_item])
    status = suchlauf(daten_ordner, client, jetzt)
    assert status["ok"] == True
    assert len(client.aufrufe) == auktionsabfragen
    assert client.sofortkauf_aufrufe == [("(haaland, reus)", True)]
    assert status["sofortkauf_abfragen"] == 1
    assert status["sofortkauf_gefunden"] == 1
    assert status["abfragen"] == auktionsabfragen + 1
    assert status["warnungen"] == [
        f"Abfragegrenze {auktionsabfragen + 1} erreicht, restliche Suchen im nächsten Lauf"]
    assert [a["item_id"] for a in json_lesen(daten_ordner / "sofortkauf.json")["auktionen"]] == [
        sofortkauf_item["itemId"]]


def test_sofortkauf_fehler_laesst_daten_unveraendert(
    daten_ordner, fake_client, sofortkauf_suche, sofortkauf_item, auktion_fabrik,
    json_schreiben, json_lesen, jetzt,
):
    json_schreiben(daten_ordner / "laufend.json", {"auktionen": [auktion_fabrik(ende="2026-10-31T23:00:00Z")]})
    json_schreiben(daten_ordner / "sofortkauf.json", {"auktionen": [auktion_fabrik()]})
    json_schreiben(daten_ordner / "favoriten.json", {"namen": ["Víctor Ibarbo"]})
    vorher = {p.relative_to(daten_ordner): p.read_bytes() for p in daten_ordner.rglob("*.json")}

    def antwort(q, aspekt):
        if not aspekt:
            raise EbayFehler("Sofortkauf fehlgeschlagen")
        return [sofortkauf_item]

    client = fake_client(sofortkauf_antwort=antwort)
    status = suchlauf(daten_ordner, client, jetzt)
    assert status["ok"] == False
    assert status["fehler"] == "Sofortkauf fehlgeschlagen"
    assert status["sofortkauf_abfragen"] == 2
    assert json_lesen(daten_ordner / "status.json") == status
    assert {p.relative_to(daten_ordner): p.read_bytes() for p in daten_ordner.rglob("*.json")
            if p.name != "status.json"} == vorher


@pytest.mark.parametrize(("aspekt", "titel", "anzahl"), [
    (False, "Topps Basketball Unbekannt", 0),
    (True, "Topps Basketball Unbekannt", 1),
    (False, "Topps Marco Reus", 1),
    (False, "BVB Unbekannt", 1),
    (False, "UEFA Champions League Unbekannt", 1),
])
def test_sofortkauf_behalte_regel(
    daten_ordner, fake_client, sofortkauf_suche, sofortkauf_item, json_lesen, jetzt, aspekt, titel, anzahl,
):
    item = {**sofortkauf_item, "title": titel}
    client = fake_client(sofortkauf_antwort=lambda q, a: [item] if a == aspekt else [])
    status = suchlauf(daten_ordner, client, jetzt)
    assert status["ok"] == True
    assert len(json_lesen(daten_ordner / "sofortkauf.json")["auktionen"]) == anzahl
    assert status["sofortkauf_gefunden"] == anzahl


def test_sofortkauf_vereinigt_zuordnungen(
    daten_ordner, fake_client, sofortkauf_suche, sofortkauf_item, json_lesen, jetzt,
):
    def antwort(q, aspekt):
        assert len(client.aufrufe) == 12
        return [{**sofortkauf_item, "title": "Marco Reus Auto" if aspekt else "Erling Haaland Relic"}]

    client = fake_client(sofortkauf_antwort=antwort)
    status = suchlauf(daten_ordner, client, jetzt)
    angebote = json_lesen(daten_ordner / "sofortkauf.json")["auktionen"]
    assert status["ok"] == True
    assert len(angebote) == 1
    assert angebote[0]["spieler"] == ["erling-haaland", "marco-reus"]
    assert angebote[0]["vereine"] == ["bvb", "manchester-city"]
    assert angebote[0]["typen"] == ["auto", "relic"]
