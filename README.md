<p align="center">
  <img src="docs/bilder/banner.svg" alt="Ping-Overlay: Zeigt auf einen Blick, ob gerade das Netz hängt" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-11-0078D4" alt="Windows 11">
  <img src="https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white" alt="Python 3.14">
  <img src="https://img.shields.io/badge/Zusatzpakete-keine-2EA66A" alt="Keine Zusatzpakete">
  <img src="https://img.shields.io/badge/Adminrechte-nicht_nötig-2EA66A" alt="Keine Adminrechte nötig">
  <img src="https://img.shields.io/badge/Vibe_Coded-mit_Claude_Code-D97757" alt="Vibe Coded mit Claude Code">
</p>

<p align="center">
  <a href="#wozu-das-ganze">Zweck</a> ·
  <a href="#zwei-anzeigen">Anzeigen</a> ·
  <a href="#die-farben">Farben</a> ·
  <a href="#loslegen">Loslegen</a> ·
  <a href="#bedienung">Bedienung</a> ·
  <a href="#technik">Technik</a> ·
  <a href="#vibe-coding">Vibe Coding</a> ·
  <a href="#grenzen">Grenzen</a>
</p>

---

## Wozu das Ganze?

Im Zug lädt eine Seite nicht. Liegt es an der Seite, am Programm oder steckt der Zug gerade im Funkloch?

Ping-Overlay beantwortet das, ohne dass du etwas öffnen musst. Es misst im Hintergrund jede Sekunde die Antwortzeit ins Internet und zeigt sie **über deinen Fenstern** an: als kleine Anzeige mit Zahl und Verlauf oder als schmalen Farbstreifen am Bildschirmrand.

<table>
  <tr>
    <td width="50%"><img src="docs/bilder/szene-gut.png" alt="Desktop mit grünem Streifen am rechten Rand und Overlay mit 66 ms"></td>
    <td width="50%"><img src="docs/bilder/szene-funkloch.png" alt="Desktop mit rotem Streifen am rechten Rand und Overlay mit der Meldung keine Antwort"></td>
  </tr>
  <tr>
    <td align="center"><b>Alles gut:</b> Streifen und Overlay sind grün</td>
    <td align="center"><b>Funkloch:</b> beides wird rot, der Streifen pulsiert</td>
  </tr>
</table>

<p align="center"><sub>Echte Aufnahmen des Programms mit Beispielwerten vor einer gezeichneten Kulisse.</sub></p>

## Zwei Anzeigen

Beide lassen sich einzeln oder zusammen verwenden.

### Das Overlay

Zeigt den mittleren Ping, die letzten 30 Messungen als Balken und den Paketverlust. Ein roter Balken in voller Höhe ist ein verlorener Ping.

<table>
  <tr>
    <td><img src="docs/bilder/zustand-gut.png" alt="Overlay grün, 66 ms, 0 % Verlust"></td>
    <td><img src="docs/bilder/zustand-mittel.png" alt="Overlay gelb, 285 ms"></td>
  </tr>
  <tr>
    <td><img src="docs/bilder/zustand-langsam.png" alt="Overlay orange, 580 ms, 10 % Verlust"></td>
    <td><img src="docs/bilder/zustand-funkloch.png" alt="Overlay rot, keine Antwort, 20 % Verlust"></td>
  </tr>
</table>

- Frei verschiebbar und am Rand stufenlos von 60 bis 400 % ziehbar
- Deckkraft einstellbar, auf Wunsch durchklickbar

### Der Streifen

Wer keine Zahl braucht, nimmt nur die Farbe. Der Streifen ist anfangs 6 Pixel breit, liegt am Bildschirmrand und lässt jeden Klick an das Programm darunter durch.

<p align="center"><img src="docs/bilder/streifen.svg" alt="Animation: Der Streifen wechselt weich von Grün über Gelb und Orange zu Rot und pulsiert im Funkloch" width="90%"></p>

- Rechter, linker oder oberer Rand
- 3, 6, 10 oder 16 Pixel breit, 20 bis 100 % Deckkraft
- Pulsierendes Rot heißt Funkloch, ruhiges Rot heißt sehr langsam oder viel Verlust

## Die Farben

Die Farben gehen stufenlos ineinander über, es gibt keine harten Grenzen. Die Skala ist auf unterwegs ausgelegt: 130 ms sind dort normal und deshalb noch grün.

<p align="center"><img src="docs/bilder/farbskala.svg" alt="Farbskala: grün bis 150 ms, gelb um 280, orange um 500, rot ab 800 ms" width="90%"></p>

**Die Skala lernt mit.** Auf einer sehr guten Leitung wären 120 ms schon ein deutlicher Einbruch, unterwegs sind sie normal. Deshalb lernt das Programm aus den letzten 5 Minuten, was gerade üblich ist, und verschiebt alle Farbgrenzen im selben Verhältnis:

| Situation | Grün bis | Gelb um | Orange um | Rot ab |
|---|---|---|---|---|
| Unterwegs, um 130 ms | 150 ms | 280 ms | 500 ms | 800 ms |
| Gutes Netz, um 60 ms | 99 ms | 185 ms | 330 ms | 528 ms |
| Sehr gutes Netz, um 20 ms | 60 ms | 112 ms | 200 ms | 320 ms |

Die Werte sind Beispiele. Maßstab ist der Ping, unter dem vier von fünf Messungen liegen; Grün reicht bis zum 1,5-Fachen davon, mindestens bis 60 und höchstens bis 150 ms. In der ersten Minute gilt die Skala aus dem Bild. In den Einstellungen lässt sie sich auch fest einstellen.

**Ruhig statt nervös.** Mobiles Netz schwankt von Sekunde zu Sekunde. Zahl und Farbe folgen deshalb dem Median der letzten 15 Sekunden, einzelne Ausreißer ändern nichts. Ein Funkloch wird davon getrennt erkannt und ist nach etwa 5 Sekunden sichtbar. Der Zeitraum ist von 5 bis 60 Sekunden einstellbar.

## Loslegen

**Voraussetzung:** Windows 11 und Python mit tkinter (getestet mit 3.14). Weitere Pakete sind nicht nötig.

```powershell
git clone https://github.com/apulanto-ai/ping-overlay.git
```

Danach im Ordner `Ping Overlay.pyw` doppelklicken. Neben der Uhr erscheint ein farbiger Punkt, eventuell unter `^`.

> [!TIP]
> Zieh den Punkt aus dem `^`-Bereich heraus. Wenn nur der Streifen sichtbar ist, kommst du über ihn ins Menü.

## Bedienung

<table>
  <tr>
    <td width="45%"><img src="docs/bilder/menue.png" alt="Menü mit aktuellem Ping, Auswahl Fenster, Streifen oder Beides, Anzeige ausblenden, Einstellungen und Beenden"></td>
    <td valign="top">
      <b>Verschieben:</b> in der Mitte anfassen und ziehen<br><br>
      <b>Größe ändern:</b> am Rand oder an einer Ecke ziehen<br><br>
      <b>Menü öffnen:</b> Rechtsklick auf das Overlay oder Klick auf den Punkt neben der Uhr<br><br>
      <b>Anzeige wählen:</b> direkt im Menü. „Fenster“ ist das Overlay mit der Zahl
    </td>
  </tr>
</table>

Alles Weitere steht unter **Einstellungen …** und wirkt sofort:

<p align="center"><img src="docs/bilder/einstellungen.png" alt="Einstellungsfenster mit den Bereichen Anzeige, Messung, Fenster, Streifen und Programm" width="90%"></p>

| Bereich | Was du dort einstellst |
|---|---|
| **Anzeige** | Was zu sehen ist, wie ruhig es wirkt, ob sich die Farbgrenzen anpassen |
| **Messung** | Ziel (Cloudflare, Google oder eine eigene Adresse) und Abstand der Pings |
| **Fenster** | Größe, Deckkraft, Klicks durchlassen, Platz zurücksetzen |
| **Streifen** | Rand, Breite, Deckkraft |
| **Programm** | Mit Windows starten (anfangs aus; wird der Ordner verschoben, danach neu einschalten) |

Ein zweiter Doppelklick auf die Datei blendet eine ausgeblendete Anzeige wieder ein. Einstellungen und ein Fehlerprotokoll liegen in `%APPDATA%\PingOverlay\`.

## Technik

```mermaid
flowchart LR
    A["Pinger-Thread<br>1 Ping pro Sekunde"] -->|Queue| B["Verlauf<br>Median, Verlust, Funkloch"]
    B --> C["Overlay<br>Zahl und Balken"]
    B --> D["Streifen<br>nur Farbe"]
    B --> E["Tray-Symbol<br>eigener Thread"]
```

| Datei | Inhalt |
|---|---|
| `Ping Overlay.pyw` | Starter ohne Konsolenfenster |
| `ping_core.py` | Ping, Statistik, Farbskala, Einstellungen; ohne Oberfläche |
| `ping_overlay.py` | Overlay, Streifen, Tray-Symbol |
| `ping_menu.py` | Menü und Einstellungsfenster, selbst gezeichnet |
| `test_*.py` | 48 automatische Tests: `python -m unittest` |

- **Nur Standardbibliothek:** tkinter für die Fenster, `ctypes` für die Windows-Funktionen.
- **Kein `ping.exe`:** Gemessen wird direkt über die Windows-Funktion `IcmpSendEcho`, ohne Adminrechte.
- **Sparsam:** Das Overlay brauchte im Test unter 1 % CPU und rund 34 MB RAM. Der Datenverbrauch liegt geschätzt bei 0,5 bis 1 MB pro Stunde.
- **Stört nicht:** Die Fenster stehen nicht in der Taskleiste, und Klicks auf das Overlay nehmen deinem Programm den Tastaturfokus nicht weg.

## Vibe Coding

Dieses Projekt ist im Gespräch entstanden. **apulanto** hatte die Idee, traf die Entscheidungen und gab Rückmeldung aus der Benutzung. **Claude** (über Claude Code) schrieb den Code, die Tests und diese Seite.

Fast jede Version war die Antwort auf eine Rückmeldung:

| Version | Anlass | Ergebnis |
|---|---|---|
| 1.0 | Der Ping soll überall in Windows sichtbar sein | Overlay mit Zahl, Verlauf und Verlust |
| 1.0.1 | Die Größe soll einstellbar sein | Größenstufen im Menü |
| 1.0.2 | Lieber stufenlos am Rand ziehen | Ziehen an allen Rändern und Ecken |
| 1.0.3 | Beim Neustart war das Fenster unsichtbar | Fehler bei 100 % Deckkraft behoben |
| 1.0.4 | Ein ganz anderer Modus, nur mit Ampelfarben | Streifen am Bildschirmrand |
| 1.0.5 | Insgesamt zu unruhig | Median und fließende Farben |
| 1.0.6 | 130 ms sollen noch grün sein | Farbskala verschoben |
| 1.0.7 | Bei sehr guten Werten sollen sich die Grenzen anpassen | Farbskala lernt, was gerade normal ist |
| 1.0.8 | Das Menü soll professioneller und verständlicher werden | Kurzes Menü und eigenes Einstellungsfenster |

**Was dabei half**

- **Erst fragen, dann bauen:** Vor größeren Schritten klärte eine kurze Fragerunde Lage, Breite, Farben und Verhalten.
- **Messen statt raten:** Für die ruhigere Anzeige wurde eine Minute echter Pings aufgezeichnet. Der Ping sprang ständig zwischen etwa 50 und 135 ms und damit über die damalige Grenze zwischen Grün und Gelb. Daraus entstanden der Median und die fließenden Farben.
- **Am laufenden Programm prüfen:** Neben den automatischen Tests gab es echte Mausklicks, Screenshots und Farbmessungen am Bildschirm. So fiel auch der Fehler aus 1.0.3 auf.

> [!NOTE]
> Der Code stammt von einer KI und ist bisher nur auf einem Windows-11-Laptop getestet. Nutzung auf eigene Verantwortung.

## Grenzen

- Über exklusivem Vollbild (manche Spiele), UAC-Abfragen und dem Sperrbildschirm ist nichts zu sehen.
- Der Streifen erscheint nur auf dem Hauptbildschirm.
- Manche WLANs blockieren Pings. Dann steht dort „keine Antwort“, obwohl Webseiten laden.
- Bei aktivem VPN mit vollem Tunnel enthält der Wert den Umweg über den VPN-Server.
- Bleibt das Netz länger schlechter, aber unter 150 ms, gilt das der dynamischen Farbskala nach ein bis zwei Minuten als normal.
- Gemessen wird nur über IPv4.

## Lizenz

[MIT](LICENSE): Du darfst den Code frei nutzen, ändern und weitergeben, solange der Lizenztext dabei bleibt.
