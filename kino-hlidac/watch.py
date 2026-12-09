"""Kino hlídač — Cinema City Flora, zprávy na Telegram.

Hlídá:
- Dunu: část třetí v IMAXu na 2. a 3.1.2027 (do 3.1.2027),
- Spider-Man: Beyond the Spider-Verse — zařazení do katalogu Cinema City, vypsání na Floře, IMAX na Floře.
U IMAXu hlásí vypsání i s časem začátku prodeje a pak zvlášť start prodeje.
Každé ráno v 6:00 pošle stav.

Běží v GitHub Actions, spouští ho cron-job.org každých 15 minut přes workflow_dispatch.
Co už oznámil, si pamatuje v state.json (workflow ho commitne, když se změní), takže každá zpráva přijde jednou.

Konfigurace z env (TELEGRAM_TOKEN, TELEGRAM_CHAT_ID), lokálně případně z ~/.config/kino-hlidac.json.

    python watch.py            # kontrola (posílá zprávy, zapisuje state.json)
    python watch.py --report   # vypíše ranní stav, nic neposílá ani nezapisuje
    python watch.py --dry      # projde kontrolu, vypíše co by poslal, nic neposílá ani nezapisuje
    python watch.py --test     # zkušební zpráva
"""
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

CINEMA_ID = "1052"  # Flora
BASE = "https://www.cinemacity.cz/cz/data-api-service/v1/quickbook/10101"
EVENTS_API = BASE + "/film-events/in-cinema/{cinema}/at-date/{date}?attr=&lang=cs_CZ"
DATES_API = BASE + "/dates/in-cinema/{cinema}/until/{until}?attr=&lang=cs_CZ"
FILMS_API = BASE + "/films/until/{until}?attr=&lang={lang}"  # celostátní katalog
PAGE = "https://www.cinemacity.cz/cinemas/flora/1052#/buy-tickets-by-cinema?in-cinema=1052&at={date}&view-mode=list"

DUNA_ID = "8105s2r"
DUNA_DATES = ["2027-01-02", "2027-01-03"]
DUNA_LAST_DAY = dt.date(2027, 1, 3)

HERE = Path(__file__).parent
STATE = HERE / "state.json"
LOCAL_CONFIG = Path.home() / ".config" / "kino-hlidac.json"
REPORT_ONLY = "--report" in sys.argv
DRY = "--dry" in sys.argv or REPORT_ONLY


# ---------- infrastruktura ----------

def config(key: str) -> str:
    if os.environ.get(key):
        return os.environ[key]
    if LOCAL_CONFIG.exists():
        value = json.loads(LOCAL_CONFIG.read_text(encoding="utf-8")).get(key.lower())
        if value:
            return str(value)
    sys.exit(f"Chybí {key} (env nebo {LOCAL_CONFIG}).")


def get_json(url: str, data: bytes | None = None) -> dict:
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def send_telegram(text: str) -> None:
    if DRY:
        if not REPORT_ONLY:
            print(f"[dry] Telegram:\n{text}\n")
        return
    data = urllib.parse.urlencode({"chat_id": config("TELEGRAM_CHAT_ID"), "text": text}).encode()
    res = get_json(f"https://api.telegram.org/bot{config('TELEGRAM_TOKEN')}/sendMessage", data)
    if not res.get("ok"):
        raise RuntimeError(res)


def load_state() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}


def save_state(state: dict) -> None:
    if not DRY:
        STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def fmt(date: str) -> str:
    return f"{int(date[8:10])}.{int(date[5:7])}."


def until() -> str:
    return f"{dt.date.today().year + 1}-12-31"


def is_imax(e: dict) -> bool:
    attrs = e.get("attributeIds", [])
    return e.get("auditoriumTinyName") == "IMAX" or "70-mm" in attrs or "imax" in attrs


def flora_dates() -> list[str]:
    return get_json(DATES_API.format(cinema=CINEMA_ID, until=until()))["body"]["dates"]


def film_events(date: str, film_id: str) -> list[dict]:
    return [e for e in get_json(EVENTS_API.format(cinema=CINEMA_ID, date=date))["body"]["events"] if e["filmId"] == film_id]


def times(events: list[dict]) -> str:
    return ", ".join(sorted(e["eventDateTime"][11:16] for e in events))


# ---------- začátek prodeje ----------
# Představení bývá v programu dřív, než se otevře prodej (např. vypsané v pondělí, prodej ve středu v 17:00).
# Programové API to neukazuje (blockOnlineSales je false), prodejní API ano: TICKETING_NOT_STARTED + čas.

SALES_API = "https://tickets.cinemacity.cz/api/presentations/{id}?referralMiniSiteId=0"
WEEKDAYS = ["pondělí", "úterý", "středa", "čtvrtek", "pátek", "sobota", "neděle"]


def sales_start(event: dict) -> str | None:
    """'YYYY-MM-DD HH:MM', když prodej ještě nezačal; None, když se už prodává."""
    res = get_json(SALES_API.format(id=event["id"]))
    err = res.get("error") or {}
    if err.get("error") == "TICKETING_NOT_STARTED":
        return err.get("data") or "?"
    if err:
        print(f"Prodejní API: {err}")  # vyprodáno apod. — bereme jako 'prodej běží'
    return None


def fmt_start(start: str) -> str:
    try:
        d = dt.datetime.strptime(start, "%Y-%m-%d %H:%M")
    except ValueError:
        return start
    return f"{WEEKDAYS[d.weekday()]} {d.day}.{d.month}. v {d:%H:%M}"


def announce_imax(state: dict, key: str, title: str, by_day: dict[str, list[dict]]) -> str:
    """Zpráva při vypsání (s časem začátku prodeje) a při startu prodeje. Vrací stav pro ranní report."""
    if state.get(f"{key}_onsale"):
        return "v prodeji"
    first_day = next(iter(by_day))
    start = sales_start(by_day[first_day][0])
    lines = "\n".join(f"{fmt(d)}: {times(evs)}" for d, evs in list(by_day.items())[:7])
    link = PAGE.format(date=first_day)
    if not state.get(f"{key}_listed"):
        if start:
            send_telegram(f"{title}: vypsáno na Floře\n{lines}\n\n⏰ Prodej začne {fmt_start(start)}\n{link}")
        else:
            send_telegram(f"{title}: v prodeji – Flora\n{lines}\n\n{link}")
            state[f"{key}_onsale"] = True
        state[f"{key}_listed"] = True
    elif not start:
        send_telegram(f"🟢 {title}: prodej právě začal – Flora\n{lines}\n\n{link}")
        state[f"{key}_onsale"] = True
    return "v prodeji" if state.get(f"{key}_onsale") else f"vypsáno, prodej od {fmt_start(start)}"


# ---------- Spider-Verse ----------

def is_spiderverse(name_en: str, name_cs: str) -> bool:
    """Beyond the Spider-Verse. Ne Brand New Day ani reedice Into/Across the Spider-Verse."""
    en, cs = name_en.lower(), name_cs.lower()
    if "spider-verse" in en and "beyond" in en:
        return True
    return "spider" in cs and ("hranic" in cs or "beyond" in cs)  # pojistka, kdyby anglický název chyběl


def find_spiderverse() -> dict | None:
    en = {f["id"]: f["name"] for f in get_json(FILMS_API.format(until=until(), lang="en_GB"))["body"]["films"]}
    for f in get_json(FILMS_API.format(until=until(), lang="cs_CZ"))["body"]["films"]:
        if is_spiderverse(en.get(f["id"], ""), f["name"]):
            return f
    return None


def spiderverse_flora(film: dict) -> dict[str, list[dict]]:
    """Promítání na Floře po dnech, od týdne před premiérou."""
    release = dt.date.fromisoformat(film["releaseDate"][:10])
    start = max(dt.date.today(), release - dt.timedelta(days=7)).isoformat()
    out = {}
    for date in [d for d in flora_dates() if d >= start][:60]:
        events = film_events(date, film["id"])
        if events:
            out[date] = events
    return out


def check_spiderverse(state: dict) -> str:
    """Pošle zprávy o změnách a vrátí řádek do ranního stavu."""
    film = find_spiderverse()
    if not film:
        return "Spider-Verse: v katalogu zatím není"
    release = fmt(film["releaseDate"][:10])
    if state.get("spiderverse_catalog") != film["id"]:
        send_telegram(f"🕷️ Spider-Verse je v katalogu Cinema City\n{film['name']} – premiéra {release}\nPředprodej na Floře zatím ne, hlídám dál.\n{film['link']}")
        state["spiderverse_catalog"] = film["id"]
    by_day = spiderverse_flora(film)
    if not by_day:
        return f"Spider-Verse: v katalogu (premiéra {release}), na Floře zatím nic"
    imax = {d: [e for e in evs if is_imax(e)] for d, evs in by_day.items()}
    imax = {d: evs for d, evs in imax.items() if evs}
    if imax:
        status = announce_imax(state, "spiderverse_imax", "🕷️🎬 Spider-Verse v IMAXu", imax)
        state["spiderverse_flora"] = True
        return f"Spider-Verse IMAX: {status} ({len(imax)} dní, od {fmt(next(iter(imax)))})"
    if not state.get("spiderverse_flora"):
        lines = "\n".join(f"{fmt(d)}: {times(evs)}" for d, evs in list(by_day.items())[:5])
        send_telegram(f"🕷️ Spider-Verse je vypsaný na Floře, zatím bez IMAXu\n{lines}\nIMAX hlídám dál.\n\n{PAGE.format(date=next(iter(by_day)))}")
        state["spiderverse_flora"] = True
    return f"Spider-Verse: na Floře od {fmt(next(iter(by_day)))}, IMAX zatím ne"


# ---------- Duna ----------

def check_duna(state: dict) -> None:
    if dt.date.today() > DUNA_LAST_DAY or state.get("duna_imax_onsale"):
        return
    found = {}
    for date in DUNA_DATES:
        imax = [e for e in film_events(date, DUNA_ID) if is_imax(e)]
        if imax:
            found[date] = imax
    if not found:
        print("Duna: IMAX na 2.–3.1. zatím není.")
        return
    print("Duna 2.–3.1.:", announce_imax(state, "duna_imax", "🎬 Duna v IMAXu (2.–3.1.)", found))


def duna_report(dates: list[str]) -> list[str]:
    if dt.date.today() > DUNA_LAST_DAY:
        return []
    for date in reversed(dates):
        events = film_events(date, DUNA_ID)
        if events:
            imax = [e for e in events if is_imax(e)]
            other = [e for e in events if not is_imax(e)]
            lines = [f"Poslední den s Dunou: {fmt(date)}", f"IMAX: {times(imax) or 'nic'}"]
            if other:
                lines.append(f"2D: {times(other)}")
            return lines
    return ["Duna teď v programu není vůbec."]


# ---------- ranní stav ----------

def program_end(dates: list[str]) -> str | None:
    """Souvislý program = do první mezery delší než týden (dál jsou jen jednotlivé akce)."""
    end = dates[0] if dates else None
    for prev, cur in zip(dates, dates[1:]):
        if (dt.date.fromisoformat(cur) - dt.date.fromisoformat(prev)).days > 7:
            break
        end = cur
    return end


def daily_report(spider_line: str) -> str:
    dates = flora_dates()
    lines = duna_report(dates) + [spider_line]
    end = program_end(dates)
    if end:
        lines.append(f"Program Flory vypsaný do {fmt(end)}")
    return "☀️ Kino hlídač – ranní stav\n" + "\n".join(lines)


def is_report_time() -> bool:
    if os.environ.get("REPORT") == "true":  # ruční spuštění se zaškrtnutým reportem
        return True
    from zoneinfo import ZoneInfo
    now = dt.datetime.now(ZoneInfo("Europe/Prague"))
    return now.hour == 6 and now.minute < 15  # cron-job.org každých 15 min → jen první běh po 6:00


# ---------- main ----------

def main() -> None:
    if "--test" in sys.argv:
        send_telegram("Test: Kino hlídač běží. Takhle přijde upozornění.")
        print("Zpráva odeslána.")
        return

    state = load_state()
    errors = []
    spider_line = "Spider-Verse: kontrola selhala"
    try:
        spider_line = check_spiderverse(state)
        print(spider_line)
    except Exception as ex:  # síť, blokace, změna API…
        errors.append(f"Spider-Verse: {ex!r}")
    try:
        check_duna(state)
    except Exception as ex:
        errors.append(f"Duna: {ex!r}")
    save_state(state)  # i při chybě jinde, ať se odeslané zprávy neopakují

    if REPORT_ONLY:
        print(daily_report(spider_line))
    elif is_report_time():
        send_telegram(daily_report(spider_line))

    if errors:
        sys.exit("\n".join(errors))  # failnutý běh → GitHub pošle email


if __name__ == "__main__":
    main()
