"""Run with PYTHONPATH=services/api; schema generation needs no service connections."""

import json
from pathlib import Path

from nova.main import app

target = Path(__file__).with_name("openapi.json")
target.write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n")
