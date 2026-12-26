"""Settings: the process environment first, then the private env file (RENN_PROD_ENV_FILE or the repository .env)."""
import os
import core


def get(name, default=''):
    value = os.environ.get(name, '').strip()
    if value:return value
    explicit = os.environ.get('RENN_PROD_ENV_FILE')
    path = core.Path(explicit).expanduser() if explicit else core.ROOT.parent.parent / '.env'
    try:
        for line in path.read_text().splitlines():
            if line.startswith(name + '='):
                return line.split('=', 1)[1].strip().strip('"').strip("'") or default
    except OSError:pass
    return default
