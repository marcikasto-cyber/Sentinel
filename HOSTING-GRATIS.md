# Sentinel gratis in de cloud (GitHub Actions)

Met deze handleiding draait Sentinel **zonder laptop en zonder localhost**.
GitHub Actions start elke 15 minuten een gratis scan in de cloud.
Het beveiligde dashboard staat op GitHub Pages. Kosten: € 0.

Je hebt nodig: een gratis GitHub-account en de zip `sentinel-cloud.zip`.

## Snelste weg vanaf je iPhone (5 stappen)

1. **Account en repo:** maak op https://github.com een gratis account en daarna een repo `sentinel` (Public).
2. **Zip uploaden:** tik in de lege repo op **Add file > Upload files** en kies `sentinel-cloud.zip`. Tik op **Commit changes**.
3. **Bestand toevoegen:** tik op **Add file > Create new file**, typ als naam `.github/workflows/sentinel.yml` en plak de inhoud van `.github/workflows/sentinel.yml` uit de zip (of de tekst uit de chat). Tik op **Commit changes**.
4. **Wachtwoord instellen:** ga naar **Settings > Secrets and variables > Actions > New repository secret**. Naam: `SENTINEL_PASSWORD`. Waarde: je eigen wachtwoord (minimaal 6 tekens). Tik op **Add secret**.
5. **Starten:** ga naar **Settings > Pages**, kies bij **Source** de optie **GitHub Actions**. Ga dan naar **Actions**, kies **Sentinel** en tik op **Run workflow > Run workflow**.

Wacht ongeveer 2 minuten. Je site staat op `https://<jouw-gebruikersnaam>.github.io/sentinel/`. De eerste run pakt zelf de zip uit en zet alle bestanden klaar.

## Wat je krijgt

- Een automatische scan elke 15 minuten (ook 's nachts en in het weekend).
- Een dashboard op een vaste link: `https://<jouw-gebruikersnaam>.github.io/<repo-naam>/`
- Login met gebruikersnaam en wachtwoord. De dashboardpagina is versleuteld; zonder het juiste wachtwoord is er niets leesbaars te zien.
- Signalen worden bijgehouden als paper-trades (geen broker-koppeling).
- Optioneel: Telegram-meldingen bij een nieuw signaal.

## Stap 1: account en repo

1. Ga naar https://github.com en maak een gratis account aan (of log in).
2. Klik rechtsboven op **+** > **New repository**.
3. Naam: bijvoorbeeld `sentinel`. Kies **Public**. Laat "Add a README" en ".gitignore" uit.
4. Klik **Create repository**.

## Stap 2: bestanden uploaden

1. Pak `sentinel-cloud.zip` uit op je computer.
2. Open in de lege repo de link **uploading an existing file**.
3. Sleep de **inhoud** van de uitgepakte map in het venster: de mappen `.github`, `trading_agent`, `tools` en de bestanden `HOSTING-GRATIS.md`, `README.md`, `.gitignore`.
4. Wacht tot alle bestanden klaar zijn en klik onderaan op **Commit changes**.

Let op: de map `.github` moet mee. Zie je hem niet in je verkenner? Zet dan in Windows Verkenner "Verborgen items" aan (Beeld > Verborgen items). Lukt uploaden niet? Maak de map dan met de hand aan via **Add file > Create new file**: typ als naam `.github/workflows/sentinel.yml` en plak de inhoud van dat bestand uit de zip.

Controleer daarna: het bestand `.github/workflows/sentinel.yml` moet in de repo staan. Dat is het "cron-schema".

Met de zip in de repo (in plaats van uitgepakt) kun je ook de korte iPhone-route hierboven gebruiken: de eerste run pakt de zip zelf uit.

## Stap 3: wachtwoord instellen (verplicht)

1. Ga in de repo naar **Settings > Secrets and variables > Actions**.
2. Klik **New repository secret**.
3. Naam: `SENTINEL_PASSWORD`. Waarde: kies een eigen wachtwoord (minimaal 6 tekens). Klik **Add secret**.
4. Optioneel: nog een secret `SENTINEL_USERNAME`. Zonder deze secret is de gebruikersnaam `markas82`.

Optioneel voor Telegram-meldingen: secrets `TELEGRAM_BOT_TOKEN` en `TELEGRAM_CHAT_ID` (maak een bot via @BotFather in Telegram).

## Stap 4: GitHub Pages aanzetten

1. Ga naar **Settings > Pages**.
2. Kies bij **Build and deployment > Source** de optie **GitHub Actions**.

## Stap 5: eerste scan starten

1. Ga naar het tabblad **Actions**.
2. Kies links **Sentinel** en klik rechts **Run workflow** > **Run workflow**.
3. Wacht ongeveer 2 minuten. Je ziet een groene vink bij de run als alles klaar is.
4. Open de site: `https://<jouw-gebruikersnaam>.github.io/<repo-naam>/`
5. Log in met je gebruikersnaam (`markas82` of je eigen secret) en je wachtwoord.

Vanaf nu start GitHub de scan automatisch elke 15 minuten.

## Wachtwoord wijzigen

Pas de secret `SENTINEL_PASSWORD` aan (Settings > Secrets and variables > Actions) en start daarna handmatig een run (Actions > Sentinel > Run workflow). Het oude wachtwoord werkt daarna niet meer.

## Goed om te weten

- **Gratis:** GitHub Actions is gratis voor publieke repo's. Soms start een geplande run een paar minuten later; dat is normaal.
- **Pauze na 60 dagen:** GitHub stopt geplande runs als een repo 60 dagen helemaal niet verandert. Sentinel bewaart elke scan zijn stand in de repo, dus dat gebeurt normaal niet. Gebeurt het toch: ga naar Actions en klik **Enable workflow**.
- **Geen dubbele signalen:** de stand (open paper-trades en resultaten) staat in `out/state.json` in de repo.
- **Resultaten bekijken:** in de repo onder `out/state.json` (papieren signalen en resultaten). De leesbare pagina staat alleen beveiligd op de site.
- **Geen financieel advies:** signalen zijn papieren signalen, bedoeld om te leren en te volgen.
