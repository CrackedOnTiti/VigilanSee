"""Put ml/ on sys.path (the modules import each other by bare name, like the ml/ scripts)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
