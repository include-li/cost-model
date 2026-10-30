"""Authorized data-preparation reads, separate from prediction's read firewall."""
from pathlib import Path
from ..storage import digest as sha256

def allowed_path(value): return Path(value).expanduser().resolve()
