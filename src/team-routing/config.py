"""Settings: the process environment first, then the private env file (RENN_PROD_ENV_FILE or the repository .env)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def get(name, default=''):
    value = os.environ.get(name, '').strip()
    if value:return value
    explicit = os.environ.get('RENN_PROD_ENV_FILE')
    path = Path(explicit).expanduser() if explicit else ROOT.parent.parent / '.env'
    try:
        for line in path.read_text().splitlines():
            if line.startswith(name + '='):
                return line.split('=', 1)[1].strip().strip('"').strip("'") or default
    except OSError:pass
    return default


def data_dir():
    """One company is one folder. Read from the env file too, so a start without exported variables opens the same database."""
    return Path(get('RENN_DATA_DIR') or ROOT / 'data').expanduser()
