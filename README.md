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

Du sitzt im Zug, und die Seite lädt. Und lädt. Liegt es an der Seite, am Programm oder steckt der Zug mal wieder im Funkloch? Du lädst neu, wartest, lädst noch einmal neu, und drei Kilometer später kommt plötzlich alles auf einmal.

Oder du bist im Hotel und hast wieder das Zimmer in der letzten WLAN-Ecke erwischt. Der Laptop behauptet, er sei verbunden. In der Videokonferenz stehen trotzdem alle still, und du fragst dich, ob sie dich noch hören oder ob du seit zwei Minuten mit dir selbst redest. Im Café, auf dem Campingplatz und am Handy-Hotspot geht es genauso weiter.

Am meisten nervt dabei das Raten. Warten oder neu laden? Die große Mail jetzt noch schnell abschicken oder lieber nach dem Tunnel?

**Ping-Overlay nimmt dir das Raten ab.** Es misst im Hintergrund jede Sekunde die Antwortzeit ins Internet und zeigt sie über deinen Fenstern an: als kleine Anzeige mit Zahl und Verlauf oder als schmalen Farbstreifen am Bildschirmrand. Grün heißt, das Netz ist da. Rot heißt, du kannst in Ruhe aus dem Fenster schauen.

<table>
  <tr>
    <td width="50%"><img src="docs/bilder/szene-gut.png" alt="Desktop mit grünem Rahmen links, oben und rechts und Overlay mit 66 ms"></td>
    <td width="50%"><img src="docs/bilder/szene-funkloch.png" alt="Desktop mit rotem Rahmen links, oben und rechts und Overlay mit der Meldung keine Antwort"></td>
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

Du kannst es frei verschieben, am Rand größer oder kleiner ziehen und auf Wunsch Klicks durchlassen.

### Der Streifen

Wer keine Zahl braucht, nimmt nur die Farbe. Der Streifen liegt rechts, links oder oben am Bildschirmrand oder als Rahmen links, oben und rechts zugleich. Er ist 1 bis 16 Pixel breit und lässt jeden Klick an das Programm darunter durch.

<p align="center"><img src="docs/bilder/streifen.svg" alt="Animation: Der Streifen als Rahmen wechselt weich von Grün über Gelb und Orange zu Rot und pulsiert im Funkloch" width="90%"></p>

Pulsierendes Rot heißt Funkloch, ruhiges Rot heißt sehr langsam oder viel Verlust.

## Die Farben

Die Farben gehen stufenlos ineinander über. Die Skala ist auf unterwegs ausgelegt: 130 ms sind dort normal und deshalb noch grün.

<p align="center"><img src="docs/bilder/farbskala.svg" alt="Farbskala: grün bis 150 ms, gelb um 280, orange um 500, rot ab 800 ms" width="90%"></p>

**Die Skala lernt mit.** Zu Hause wären 120 ms ein deutlicher Einbruch, unterwegs sind sie normal. Deshalb lernt das Programm aus den letzten 5 Minuten, was gerade üblich ist, und verschiebt alle Farbgrenzen im selben Verhältnis. Bei üblichen 20 ms endet Grün schon bei 60 ms, bei üblichen 130 ms erst bei 150 ms. Wer das nicht möchte, stellt die Skala fest ein.

**Ruhig statt nervös.** Mobiles Netz schwankt von Sekunde zu Sekunde. Zahl und Farbe zeigen deshalb den mittleren Wert der letzten 15 Sekunden (einstellbar von 5 bis 60). Ein Funkloch wird getrennt erkannt und ist nach etwa 5 Sekunden sichtbar.

## Tempo und Webseiten

Ein guter Ping heißt noch nicht, dass auch Daten fließen. Im Zug antwortet das Netz oft flott und lädt trotzdem kaum etwas. Darum gibt es zwei Zusatzprüfungen:

**Speedtest (ab Werk aus).** Lädt und sendet regelmäßig ein kleines Stück Daten und zeigt das Tempo in einer zusätzlichen Zeile. Die Farbe richtet sich dann nach dem Schlechtesten aus Ping, Download und Upload: Grün ab 5 Mbit/s beim Laden und ab 2,5 Mbit/s beim Senden. Erst zwei langsame Messungen in Folge färben um, ein einzelner Ausreißer nicht.

<table>
  <tr>
    <td><img src="docs/bilder/zustand-tempo-gut.png" alt="Overlay grün, 64 ms, darunter Download mindestens 24 Mbit/s und Upload 5,4 Mbit/s"></td>
    <td><img src="docs/bilder/zustand-tempo-langsam.png" alt="Overlay gelb bei gutem Ping, weil der Download nur 1,2 und der Upload 0,4 Mbit/s schafft"></td>
  </tr>
</table>

Jede Messung lädt höchstens 1 MB und sendet höchstens 0,5 MB, beides nach spätestens 2 Sekunden beendet. Bei einer Messung pro Minute sind das bis zu 90 MB pro Stunde, deshalb lässt sich der Abstand auf 3 oder 10 Minuten verlängern. Wer gerade selbst viel lädt oder im Funkloch steckt, bekommt keinen Speedtest dazwischen. Schnelle Leitungen erkennt der kleine Test nicht mehr genau, dort steht dann zum Beispiel „≥ 24 Mbit/s“.

**Webseiten-Test (ab Werk an).** Fragt alle 30 Sekunden mit wenigen Bytes, ob Webseiten laden. Antwortet stattdessen eine Anmeldeseite, wie im Zug- oder Hotel-WLAN vor dem Einloggen, steht „WLAN-Login“ in der Anzeige. Kommt zweimal nichts zurück, steht dort „Web gestört“.

Beide Prüfungen fragen bei Cloudflare an (`speed.cloudflare.com`, `cp.cloudflare.com`), wie der Ping an 1.1.1.1.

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

<p align="center"><img src="docs/bilder/einstellungen.png" alt="Einstellungsfenster, Bereich Streifen: Rand mit Links, Oben, Rechts oder Rahmen, Breite von 1 bis 16 Pixel, Deckkraft" width="90%"></p>

| Bereich | Was du dort einstellst |
|---|---|
| **Anzeige** | Was zu sehen ist, wie ruhig es wirkt, ob sich die Farbgrenzen anpassen |
| **Messung** | Ziel (Cloudflare, Google oder eine eigene Adresse) und Abstand der Pings |
| **Fenster** | Größe, Deckkraft, Klicks durchlassen, Platz zurücksetzen |
| **Streifen** | Rand oder Rahmen, Breite (1 bis 16 Pixel), Deckkraft |
| **Tempo** | Speedtest an oder aus und wie oft, letzte Messung, Webseiten-Test |
| **Programm** | Mit Windows starten (anfangs aus; wird der Ordner verschoben, danach neu einschalten) |

Ein zweiter Doppelklick auf die Datei blendet eine ausgeblendete Anzeige wieder ein. Einstellungen und ein Fehlerprotokoll liegen in `%APPDATA%\PingOverlay\`.

## Technik

```mermaid
flowchart LR
    A["Pinger-Thread<br>1 Ping pro Sekunde"] -->|Queue| B["Verlauf<br>Median, Verlust, Funkloch"]
    B --> C["Overlay<br>Zahl und Balken"]
    B --> D["Streifen<br>nur Farbe"]
    B --> E["Tray-Symbol<br>eigener Thread"]
    F["Tempo-Thread<br>Speedtest, Webseiten-Test"] -->|Queue| B
```

| Datei | Inhalt |
|---|---|
| `Ping Overlay.pyw` | Starter ohne Konsolenfenster |
| `ping_core.py` | Ping, Speedtest, Statistik, Farbskala, Einstellungen; ohne Oberfläche |
| `ping_overlay.py` | Overlay, Streifen, Tray-Symbol |
| `ping_menu.py` | Menü und Einstellungsfenster, selbst gezeichnet |
| `test_*.py` | 75 automatische Tests: `python -m unittest` |

- **Schlank:** nur die Python-Standardbibliothek. Gemessen wird direkt über die Windows-Funktion `IcmpSendEcho`, ohne `ping.exe` und ohne Adminrechte. Beim Upload zählt nur, was die Gegenseite per TCP bestätigt hat; was noch in einem Puffer steckt, täuscht kein Tempo vor.
- **Sparsam:** Das Programm braucht rund 1 bis 2 % eines Prozessorkerns und rund 45 MB RAM. Ping und Webseiten-Test verbrauchen zusammen unter 1 MB Daten pro Stunde, der Speedtest je nach Abstand bis zu 90 MB.
- **Stört nicht:** Overlay und Streifen stehen nicht in der Taskleiste, und Klicks auf das Overlay nehmen deinem Programm den Tastaturfokus nicht weg.

## Vibe Coding

Dieses Projekt ist im Gespräch entstanden. **apulanto** hatte die Idee, traf die Entscheidungen und gab Rückmeldung aus der Benutzung. **Claude** (über Claude Code) schrieb den Code, die Tests und diese Seite. Fast jede Version war die Antwort auf eine Rückmeldung:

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
| 1.0.9 | Der Streifen soll wie ein umgedrehtes U um den Bildschirm laufen, gern noch schmaler | Rahmen links, oben und rechts, Breite ab 1 Pixel |
| 1.1.0 | Nicht nur nach dem Ping richten, sondern auch nach einem kleinen Speedtest | Speedtest im Hintergrund und Webseiten-Test |

Am meisten half das Messen: Für die ruhigere Anzeige wurde eine Minute echter Pings aufgezeichnet. Der Wert sprang ständig zwischen etwa 50 und 135 ms und damit über die damalige Grenze zwischen Grün und Gelb. Daraus entstanden der mittlere Wert und die fließenden Farben.

> [!NOTE]
> Der Code stammt von einer KI und ist bisher nur auf einem Windows-11-Laptop getestet. Nutzung auf eigene Verantwortung.

## Grenzen

- Über exklusivem Vollbild (manche Spiele), UAC-Abfragen und dem Sperrbildschirm ist nichts zu sehen. Der Streifen erscheint nur auf dem Hauptbildschirm.
- Manche WLANs blockieren Pings, gern auch die im Hotel. Dann steht dort „keine Antwort“, obwohl Webseiten laden.
- Bei aktivem VPN mit vollem Tunnel enthält der Wert den Umweg über den VPN-Server.
- Bleibt das Netz länger schlechter, aber unter 150 ms, gilt das der mitlernenden Farbskala nach ein bis zwei Minuten als normal.
- Gemessen wird nur über IPv4.
- Der Speedtest ist bewusst klein. Er sagt verlässlich, ob es für normales Arbeiten reicht, aber nicht, wie schnell eine schnelle Leitung wirklich ist.

## Lizenz

[MIT](LICENSE): Du darfst den Code frei nutzen, ändern und weitergeben, solange der Lizenztext dabei bleibt.
