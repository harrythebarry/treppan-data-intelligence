"""Only import-time settings. Each test builds its own app; nothing here reaches a network or a real Brain."""

import os

os.environ.pop("BRAIN_SERVICE_TOKEN", None)
os.environ.pop("DEVBRAIN_KEY_DIR", None)
