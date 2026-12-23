# Startet das Ping-Overlay ohne schwarzes Konsolenfenster (Doppelklick genügt).
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ping_overlay

sys.exit(ping_overlay.main())
