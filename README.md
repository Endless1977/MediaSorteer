# MediaSorteer

**Dubbele media vinden · Beste kwaliteit bewaren · Netjes indelen**

MediaSorteer scant je schijven op **muziek, video's en foto's**. Het vindt dubbele en kapotte bestanden en bewaart steeds de versie met de beste kwaliteit. Daarnaast herkent het muziek en vult het de tags en albumhoezen aan. Alles wordt slim opnieuw ingedeeld in overzichtelijke mappen. Je kunt er ook je oude CD's mee digitaliseren en muziek naar een SD-kaart zetten voor je mp3-speler of auto.

Het is een Windows-programma (Python + Qt) en werkt ook op Linux en macOS.

![Hoofdscherm](screenshots/02-geluid-dubbelen.png)

---

## Wat kan het?

| | |
|---|---|
| **Dubbele bestanden** | Vindt identieke bestanden (zelfde inhoud) én bijna-identieke: dezelfde foto in een andere resolutie of gedraaid, hetzelfde nummer als FLAC en als MP3, dezelfde video in 1080p en 480p. |
| **Beste kwaliteit** | Per groep krijgt de beste versie een ★: lossless boven hoge bitrate, megapixels × formaat, resolutie × codec (AV1/HEVC > H.264). Kopieën als "(1)", "- Kopie" of iets in Downloads verliezen bij gelijke kwaliteit. |
| **Kapotte bestanden** | Herkent onleesbare en afgebroken bestanden. Met *grondige controle* wordt elk bestand één keer volledig afgespeeld. Een gezonde kopie wint altijd. |
| **Slim indelen** | Wat bij elkaar staat blijft bij elkaar (`Vakantie Ameland 2023/DCIM/100CANON` wordt `Albums/Vakantie Ameland 2023`). De rest gaat op opnamedatum. Series en films worden herkend. |
| **Muziekherkenning** | Herkent nummers aan het geluid zelf (AcoustID + MusicBrainz) en stelt titel, artiest, album, tracknummer en jaar voor. |
| **Tags bewerken** | Pas tags en albumhoes van één of meer nummers aan, direct in het bestand. |
| **Albums compleet?** | Laat per album zien welke nummers ontbreken (met titels) en welke kapot zijn. |
| **CD digitaliseren** | Herkent een CD via disc-ID of barcode, ript naar FLAC/MP3 met tags en hoes, en kan alleen de nummers rippen die je nog mist. |
| **Naar SD-kaart** | Stel een selectie samen als project, zie meteen of het past, en schrijf de kaart opnieuw vol. Daarna wordt elk bestand gecontroleerd. |
| **Spellen en programma's** | Mappen van spellen en programma's worden automatisch overgeslagen. |
| **Veilig** | Altijd eerst een voorbeeld, standaard naar de Prullenbak, en alles terug te draaien. |

---

## Schermen

### Dubbele foto's en video's
De beste versie is groen gemarkeerd; de rest staat rood klaar om op te ruimen. Rechts zie je een voorbeeld en de details.

![Dubbele foto's](screenshots/03-foto-dubbelen.png)

### Albums: ontbrekend en kapot
Per album: wat er is, wat er mist en wat kapot is. Met **Tracklijsten ophalen** krijgen ontbrekende nummers hun echte titel.

![Albums](screenshots/04-albums-ontbrekend-kapot.png)

### Nummers herkennen en tags bewerken
Herkende tags verschijnen in blauw. Je kunt ze controleren en opslaan, of zelf aanpassen in het paneel **Tags bewerken**.

![Tags bewerken](screenshots/05-herkennen-en-tags.png)

![Herkenning opslaan](screenshots/06-herkenning-opslaan.png)

### Opruimen en indelen
Kies wat er met dubbele bestanden gebeurt, waar alles naartoe gaat en wat er met tags en hoezen gebeurt. **Voorbeeld maken** laat precies zien wat er gaat gebeuren, voordat er iets verandert.

![Opruimen en indelen](screenshots/07-opruimen-en-indelen.png)

### Naar SD-kaart
Vink artiesten, albums of losse nummers aan. Je ziet direct hoeveel ruimte het inneemt. Geen kaart in de lezer? Dan wordt de keuze bewaard als project voor later.

![SD-kaart](screenshots/08-naar-sd-kaart.png)

### CD digitaliseren
![CD digitaliseren](screenshots/09-cd-digitaliseren.png)

---

## Installeren (Windows)

1. Installeer **Python 3.10 of nieuwer** via [python.org](https://www.python.org/downloads/). Vink *Add Python to PATH* aan.
2. Installeer **ffmpeg**. Dat is nodig voor video-analyse, de kapot-controle, CD rippen en MP3-conversie:
   ```
   winget install Gyan.FFmpeg
   ```
3. Download deze repo (groene knop **Code → Download ZIP**) en pak hem uit.
4. Dubbelklik **`start.bat`**. Die installeert de benodigde Python-pakketten en start het programma.

Handmatig kan ook:
```
pip install -r requirements.txt
python mediasorteer.py
```

**Optioneel:**
- Voor muziekherkenning: een gratis **AcoustID-sleutel**, aan te vragen via [acoustid.org/new-application](https://acoustid.org/new-application). Plak hem in *Instellingen → AcoustID-sleutel*. Het programma `fpcalc` (Chromaprint) wordt de eerste keer automatisch gedownload.
- Het wapen (`wapen.png` / `wapen.ico`) staat in de kop, als venstericoon en in het venster *Over*. Vervang het bestand door een eigen afbeelding als je dat wilt.

---

## Gebruik in het kort

1. **Locaties aanvinken**: je gebruikersmap staat standaard aan. Voeg schijven of mappen toe met **Map toevoegen**.
2. **Scannen**: de analyses worden onthouden, dus een volgende scan gaat veel sneller.
3. **Bekijken**: per tab (Geluid, Video, Afbeeldingen) zie je de groepen dubbelen. Een vinkje betekent verwijderen. Rechtsklik → *Bewaar alléén deze versie* om zelf te kiezen. Er blijft altijd minstens één exemplaar bewaard.
4. **Opruimen en indelen…**: maak eerst een voorbeeld en klik dan op **Uitvoeren**.
5. **Spijt?** **Laatste opruiming ongedaan maken** zet verplaatste bestanden, tags en hoezen terug. Wat naar de Prullenbak ging, zet je zelf terug via de Prullenbak.

### Mapindeling na het opruimen

```
Muziek/
  Artiest/Album (Jaar)/01 - Titel.flac + folder.jpg
Video/
  Series/Naam/Seizoen 01/…
  Films/Titel (Jaar)/…
  Collecties/<mapnaam>/…
  Eigen video's/2023/2023-07/…
Foto's/
  Albums/Vakantie Ameland 2023/…
  Op datum/2022/2022-08/…
```

De datum van een foto komt, in deze volgorde, uit:
1. EXIF
2. de bestandsnaam (`IMG_20230715`, `WhatsApp Image 2023-07-15`)
3. de mapnaam (`2022/08`, `Mei 2014`)
4. en anders de bestandsdatum

### Muziektags
- MP3-tags worden opgeslagen als **ID3v2.3 + ID3v1**, zodat Windows Verkenner, autoradio's en oude mp3-spelers ze goed lezen.
- Nep-tags zoals "Unknown Artist" of "Track 01" gelden als leeg en worden vervangen.
- Albumhoezen worden ín het bestand gezet én als `folder.jpg` in de albummap.

### SD-kaart
- Alleen de muziekmap op de kaart (standaard `Muziek`) wordt gewist en opnieuw geschreven. Foto's en andere bestanden blijven staan.
- FLAC kan automatisch worden omgezet naar MP3 320 of 192 kbps, voor spelers die geen FLAC kunnen afspelen.
- Na het schrijven wordt elk bestand teruggelezen en vergeleken met een controlelijst (SHA-1) die op de kaart staat. **Kaart controleren** kan dat later opnieuw doen, bijvoorbeeld na het opnieuw insteken van de kaart. Zo vind je ook slijtende of namaak-kaarten.

### CD's
- **CD lezen en herkennen** berekent het MusicBrainz *disc-ID* van de CD en haalt album, titels en hoes op.
- Met de **barcode** (EAN/UPC) kies je de juiste persing.
- Nummers die al gezond in je bibliotheek staan worden niet aangevinkt. Zo rip je alleen wat ontbreekt of kapot is.
- Al geripte bestanden uit een ander programma (`Track01.wav`…) kunnen ook getagd en geconverteerd worden.

---

## Bestanden

| Bestand | Inhoud |
|---|---|
| `mediasorteer.py` | Hoofdprogramma: scannen, groeperen, opruimplan, vensters |
| `ms_ui.py` | Interface: iconen, stijl, zijbalk, achtergrond |
| `ms_muziek.py` | Herkenning (AcoustID/MusicBrainz), tags, albumhoezen, kapot-controle |
| `ms_cd.py` | Audio-CD lezen (Windows), disc-ID, rippen |
| `ms_sd.py` | SD-kaart: projecten, ruimte, schrijven, integriteitscontrole |
| `start.bat` | Installeert pakketten en start het programma |
| `wapen.png`, `wapen.ico` | Wapen van ENDLESS (logo en venstericoon) |

Instellingen, de analyse-cache, SD-projecten en logboeken (voor *ongedaan maken*) staan in `%USERPROFILE%\.mediasorteer`.

## Gebruikte diensten en software
- [AcoustID](https://acoustid.org) en [Chromaprint](https://acoustid.org/chromaprint): muziekherkenning aan de hand van het geluid
- [MusicBrainz](https://musicbrainz.org): gegevens van albums en nummers
- [Cover Art Archive](https://coverartarchive.org): albumhoezen
- [FFmpeg](https://ffmpeg.org), [PySide6 (Qt)](https://doc.qt.io/qtforpython/), [Pillow](https://python-pillow.org), [Mutagen](https://mutagen.readthedocs.io), [Send2Trash](https://github.com/arsenetar/send2trash)

---

<p align="center"><img src="wapen.png" height="110" alt="ENDLESS"><br>Gemaakt door <b>Joris Zuijdervliet (ENDLESS)</b></p>
