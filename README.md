# Ping-Overlay

Kleines Windows-Overlay, das in jedem Programm den aktuellen Ping in ms zeigt. Gedacht für unterwegs mit schlechtem Netz.

## Start
Doppelklick auf `Ping Overlay.pyw`. Nötig ist nur Python 3.14 mit tkinter, keine weiteren Pakete, keine Adminrechte.

## Anzeige
- **Zahl und Punkt:** mittlerer Ping (Median) der letzten 15 Sekunden. Der Zeitraum ist im Menü unter **Beruhigung** einstellbar (5, 15, 30, 60 s).
- **Farbe:** stufenlos von Grün (bis 150 ms) über Gelb (um 280) und Orange (um 500) bis Rot (ab 800).
- **Balken:** jeder einzelne der letzten 30 Pings, neuester rechts. Ein roter Balken in voller Höhe ist ein verlorener Ping.
- **„keine Antwort“:** zwei Pings in Folge verloren, erkannt nach etwa 5 s. **„kein Netz“:** Windows hat keine Verbindung.

## Streifen
Im Menü unter **Anzeige** wählbar: Overlay, Streifen oder beides. Der Streifen liegt am Rand des Hauptbildschirms (bis zur Taskleiste) und zeigt die Ampelfarbe.
- Er hat dieselbe beruhigte, weich überblendete Farbe wie der Punkt im Overlay.
- Langsam pulsierendes Rot heißt: keine Antwort oder kein Netz. Ruhiges Rot heißt: sehr langsam oder viel Verlust.
- Er ist immer durchklickbar. Rand, Breite und Deckkraft stellst du im Menü unter **Streifen** ein, das Menü öffnet das Tray-Symbol.

## Bedienung
- Mit der linken Maustaste verschieben, Rechtsklick öffnet das Menü.
- Das Tray-Symbol (farbiger Punkt neben der Uhr, eventuell unter `^`) öffnet dasselbe Menü.
- **Größe:** stufenlos am Rand oder an einer Ecke ziehen (60 bis 400 %, das Seitenverhältnis bleibt). Feste Stufen gibt es im Menü.
- **Overlay durchklickbar** und **Anzeige ausblenden** schaltest du über das Tray-Symbol zurück. Ein zweiter Doppelklick auf die Datei blendet das Overlay ebenfalls wieder ein.
- **Mit Windows starten** ist anfangs aus. Wird der Ordner verschoben, danach einmal neu anhaken.

## Gut zu wissen
- Bei aktivem VPN mit vollem Tunnel enthält der Wert den Umweg über den VPN-Server.
- Manche WLANs blockieren Pings. Dann steht dort „keine Antwort“, obwohl Webseiten laden.
- Über exklusivem Vollbild (manche Spiele), UAC-Abfragen und dem Sperrbildschirm ist das Overlay nicht sichtbar.
- Datenverbrauch: grob 0,5 bis 1 MB pro Stunde bei einem Ping pro Sekunde.
- Einstellungen und Fehlerprotokoll liegen in `%APPDATA%\PingOverlay\`.
