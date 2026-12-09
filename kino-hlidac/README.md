# kino-hlidac

Hlídá program Cinema City Flora a posílá zprávy Telegram botem. Workflow `.github/workflows/duna-imax-watch.yml` (název souboru drží URL v cron-job.org).

## Co hlídá

- **Duna: část třetí v IMAXu na 2.–3.1.2027** — po 3.1.2027 se přestane kontrolovat.
- **Spider-Man: Beyond the Spider-Verse** — tři zprávy, každá jednou:
  1. film se objevil v celostátním katalogu Cinema City (premiéra, odkaz),
  2. Flora ho má vypsaný, ale bez IMAXu,
  3. IMAX na Floře (viz níž).

  Matchuje se na anglický název (`lang=en_GB`) obsahující „Beyond“ a „Spider-Verse“, takže nechytá Brand New Day ani reedice Into/Across the Spider-Verse.
- **Ranní stav** — v běhu mezi 6:00–6:14 pražského času: poslední den s Dunou, stav Spider-Verse, do kdy má Flora vypsaný program. Ručně: Run workflow se zaškrtnutým `report`.

U IMAXu (Duna i Spider-Verse) chodí dvě zprávy: **vypsáno** s časem začátku prodeje a pak **prodej právě začal**. Představení totiž bývá v programu dřív, než se otevře prodej (24.–30.12. vypsáno v pondělí, prodej od středy 9.12. 17:00). Programové API to neukazuje (`blockOnlineSales` je `false`), prodejní API ano: `https://tickets.cinemacity.cz/api/presentations/{id}` vrací chybu `TICKETING_NOT_STARTED` s časem v `data`.

Co už bylo oznámeno, je v `state.json`; workflow ho commitne, když se změní. Smazáním klíče se zpráva pošle znovu.

## API

Program bere z JSON API, ze kterého čte i web kina (`https://www.cinemacity.cz/cz/data-api-service/v1/quickbook/10101/…`):

- `films/until/{date}?lang=…` — celostátní katalog filmů včetně budoucích
- `dates/in-cinema/1052/until/{date}` — dny, na které má Flora program
- `film-events/in-cinema/1052/at-date/{date}` — promítání; IMAX poznává podle `auditoriumTinyName == "IMAX"` (nebo atributu `70-mm` / `imax`)

API neumí filtrovat podle filmu, proto se dny Flory procházejí až když je film v katalogu, a to od týdne před premiérou.

## Spouštění

Vestavěný `schedule` trigger GitHubu je nespolehlivý, proto workflow spouští cron-job.org každých 15 minut přes `workflow_dispatch`:

```
POST https://api.github.com/repos/OndrejJuda/private-sandbox/actions/workflows/duna-imax-watch.yml/dispatches
Authorization: Bearer <fine-grained PAT s Actions: write>
Accept: application/vnd.github+json
{"ref": "main"}
```

Token vyprší 06.03.2027.

## Secrets

- `TELEGRAM_TOKEN` — token bota od @BotFather
- `TELEGRAM_CHAT_ID` — tvoje Telegram ID (napiš @userinfobot)

## Selhání

API kina nebo Telegram selže → běh failne, GitHub pošle email, za 15 minut se zkusí znovu. Stav se commitne i při chybě, takže už odeslané zprávy se neopakují.

## Lokálně

```
python watch.py --report   # vypíše ranní stav, nic neposílá ani nezapisuje
python watch.py --dry      # projde kontrolu, vypíše co by poslal
python watch.py --test     # zkušební zpráva (token a chat_id z env nebo ~/.config/kino-hlidac.json)
```

Jen standardní knihovna Pythonu 3.10+.
