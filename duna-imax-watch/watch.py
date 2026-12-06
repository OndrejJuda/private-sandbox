"""Hlídá, jestli Cinema City Flora vypsala Dunu: část třetí v IMAXu na 2. a 3.1.2027.

Běží v GitHub Actions, spouští ho cron-job.org každou hodinu přes workflow_dispatch.
Když najde promítání, pošle zprávu Telegram botem a workflow sám vypne.

Konfigurace z env (TELEGRAM_TOKEN, TELEGRAM_CHAT_ID), lokálně případně z ~/.config/duna-imax-watch.json.

    python watch.py            # kontrola
    python watch.py --chat-id  # vypíše chat_id z poslední zprávy, kterou jsi botovi napsal
    python watch.py --test     # zkušební zpráva
    python watch.py --check 2026-12-23   # ověření detekce na jiném dni, nic neposílá
"""
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

CINEMA_ID = "1052"  # Flora
FILM_ID = "8105s2r"  # Duna: část třetí
DATES = ["2027-01-02", "2027-01-03"]
LAST_DAY = dt.date(2027, 1, 3)
API = "https://www.cinemacity.cz/cz/data-api-service/v1/quickbook/10101/film-events/in-cinema/{cinema}/at-date/{date}?attr=&lang=cs_CZ"
PAGE = "https://www.cinemacity.cz/cinemas/flora/1052#/buy-tickets-by-cinema?in-cinema=1052&at={date}&view-mode=list"
LOCAL_CONFIG = Path.home() / ".config" / "duna-imax-watch.json"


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


def imax_times(date: str) -> list[str]:
    events = get_json(API.format(cinema=CINEMA_ID, date=date))["body"]["events"]
    return sorted(
        e["eventDateTime"][11:16]
        for e in events
        if e["filmId"] == FILM_ID
        and (e.get("auditoriumTinyName") == "IMAX" or "70-mm" in e.get("attributeIds", []))
    )


DATES_API = "https://www.cinemacity.cz/cz/data-api-service/v1/quickbook/10101/dates/in-cinema/{cinema}/until/2027-12-31?attr=&lang=cs_CZ"


def fmt(date: str) -> str:
    return f"{int(date[8:])}.{int(date[5:7])}."


def is_imax(e: dict) -> bool:
    return e.get("auditoriumTinyName") == "IMAX" or "70-mm" in e.get("attributeIds", [])


def daily_report() -> str:
    """Poslední den, kdy kino Dunu hraje, a do kdy má vypsaný souvislý program."""
    dates = get_json(DATES_API.format(cinema=CINEMA_ID))["body"]["dates"]
    # souvislý program = do první mezery delší než týden (dál jsou jen jednotlivé akce)
    program_end = dates[0] if dates else None
    for prev, cur in zip(dates, dates[1:]):
        if (dt.date.fromisoformat(cur) - dt.date.fromisoformat(prev)).days > 7:
            break
        program_end = cur
    lines = ["Duna teď v programu není vůbec."]
    for date in reversed(dates):
        events = [e for e in get_json(API.format(cinema=CINEMA_ID, date=date))["body"]["events"] if e["filmId"] == FILM_ID]
        if events:
            imax = sorted(e["eventDateTime"][11:16] for e in events if is_imax(e))
            other = sorted(e["eventDateTime"][11:16] for e in events if not is_imax(e))
            lines = [f"Poslední den s Dunou: {fmt(date)}", f"IMAX: {', '.join(imax) or 'nic'}"]
            if other:
                lines.append(f"2D: {', '.join(other)}")
            break
    if program_end:
        lines.append(f"Program kina vypsaný do {fmt(program_end)}")
    return "☀️ Duna hlídač – ranní stav\n" + "\n".join(lines)


def is_report_time() -> bool:
    if os.environ.get("REPORT") == "true":  # ruční spuštění se zaškrtnutým reportem
        return True
    from zoneinfo import ZoneInfo
    now = dt.datetime.now(ZoneInfo("Europe/Prague"))
    return now.hour == 6 and now.minute < 15  # cron-job.org každých 15 min → jen první běh po 6:00


def tg(method: str, **params) -> dict:
    data = urllib.parse.urlencode(params).encode() if params else None
    res = get_json(f"https://api.telegram.org/bot{config('TELEGRAM_TOKEN')}/{method}", data)
    if not res.get("ok"):
        raise RuntimeError(res)
    return res["result"]


def send_telegram(text: str) -> None:
    tg("sendMessage", chat_id=config("TELEGRAM_CHAT_ID"), text=text)


def disable_workflow() -> None:
    """V GitHub Actions vypne tenhle workflow, další dispatch z cron-job.org už nic nespustí."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        subprocess.run(["gh", "workflow", "disable", "duna-imax-watch.yml"], check=False)


def main() -> None:
    if "--chat-id" in sys.argv:
        chats = [u["message"]["chat"] for u in tg("getUpdates") if "message" in u]
        print(chats[-1]["id"] if chats else "Bot nemá žádnou zprávu. Napiš mu /start a spusť znovu.")
        return
    if "--test" in sys.argv:
        send_telegram("Test: Duna IMAX hlídač běží. Takhle přijde upozornění.\n" + PAGE.format(date=DATES[0]))
        print("Zpráva odeslána.")
        return
    if "--report" in sys.argv:  # jen vypíše, nic neposílá
        print(daily_report())
        return
    if "--check" in sys.argv:
        date = sys.argv[sys.argv.index("--check") + 1]
        print(date, imax_times(date))
        return

    if dt.date.today() > LAST_DAY:
        print("Po termínu, vypínám workflow.")
        disable_workflow()
        return

    if is_report_time():
        send_telegram(daily_report())

    found, errors = {}, 0
    for date in DATES:
        try:
            times = imax_times(date)
        except Exception as ex:  # síť, blokace, změna API…
            print(f"{date}: chyba {ex!r}")
            errors += 1
            continue
        if times:
            found[date] = times
    if errors == len(DATES):
        sys.exit("API kina nedostupné.")  # failnutý běh → GitHub pošle email
    if not found:
        print("IMAX na 2.–3.1. zatím není.")
        return

    summary = "; ".join(f"{int(d[8:])}.{int(d[5:7])}.: {', '.join(t)}" for d, t in found.items())
    links = "\n".join(PAGE.format(date=d) for d in found)
    print(f"NALEZENO – {summary}")
    send_telegram(f"🎬 Duna v IMAXu je v prodeji – Flora\n{summary}\n\n{links}")  # výjimka → failnutý běh, další hodinu znovu
    disable_workflow()


if __name__ == "__main__":
    main()
