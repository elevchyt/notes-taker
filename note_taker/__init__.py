"""Note Taker - local-only AI meeting transcription & summarization.

Keep this module import-light: install.py imports the package (paths/config/
models/util) before the runtime dependencies in requirements.txt are present,
so nothing here may import numpy, soundcard, soxr, pystray, etc. at module load.
"""

__version__ = "0.1.0"
