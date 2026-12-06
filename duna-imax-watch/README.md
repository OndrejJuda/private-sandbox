# duna-imax-watch

Součást repa `private-sandbox` — workflow `.github/workflows/duna-imax-watch.yml`.

Hlídá, jestli Cinema City Flora vypsala *Dunu: část třetí* v IMAXu na víkend 2.–3.1.2027. Když ano, pošle zprávu Telegram botem a workflow se sám vypne.

Program bere z JSON API, ze kterého čte i web kina (`data-api-service/v1/quickbook/10101/film-events/in-cinema/1052/at-date/YYYY-MM-DD`). IMAX promítání poznává podle `auditoriumTinyName == "IMAX"` (nebo atributu `70-mm`).

## Zprávy

- **Nález IMAXu** — časy a odkaz, pak se workflow vypne.
- **Ranní stav** — v běhu mezi 6:00–6:14 pražského času: poslední den, kdy kino Dunu hraje (IMAX a 2D časy), a do kdy má vypsaný program. Ručně: Run workflow se zaškrtnutým `report` (zároveň test, že zprávy chodí).

## Spouštění

Vestavěný `schedule` trigger GitHubu je nespolehlivý, proto workflow spouští cron-job.org každých 15 minut přes `workflow_dispatch`:

```
POST https://api.github.com/repos/OndrejJuda/private-sandbox/actions/workflows/duna-imax-watch.yml/dispatches
Authorization: Bearer <fine-grained PAT s Actions: write>
Accept: application/vnd.github+json
{"ref": "main"}
```

## Secrets

- `TELEGRAM_TOKEN` — token bota od @BotFather
- `TELEGRAM_CHAT_ID` — tvoje Telegram ID (napiš @userinfobot), případně `python watch.py --chat-id`

## Selhání

- API kina nedostupné nebo Telegram selže → běh failne, GitHub pošle email, za hodinu se zkusí znovu.
- Po 3.1.2027 se workflow vypne sám. Job v cron-job.org pak smaž ručně.

## Lokálně

```
python watch.py --check 2026-12-23   # ověří detekci, nic neposílá
python watch.py --test               # zkušební zpráva (token a chat_id z env nebo ~/.config/duna-imax-watch.json)
python watch.py --report             # vypíše ranní stav, nic neposílá
```

Jen standardní knihovna Pythonu 3.10+.
