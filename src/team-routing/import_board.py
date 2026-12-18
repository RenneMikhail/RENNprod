"""Import the pre-production board into a project, pictures included.

  python3 import_board.py --order ORDER_ID --board ../../../preprod/index.html --owner USERNAME

Reads the board's seed JSON (or a plain .json file), copies the pictures from the img/ folder next to it
into the server's media folder and imports films, shoots, speakers, locations and maps. Safe to repeat."""
import argparse, json, re, sys
from pathlib import Path
import core, auth, shoots

def read_board(path):
    raw = Path(path).read_text()
    if path.endswith('.json'):return json.loads(raw)
    m = re.search(r'<script[^>]*id="seed"[^>]*>(.*?)</script>', raw, re.S)
    if not m:raise SystemExit('В файле нет блока seed')
    return json.loads(m.group(1))

def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument('--order', required=True);a.add_argument('--board', required=True);a.add_argument('--owner', required=True, help='логин владельца или менеджера проекта')
    a.add_argument('--images', help='папка с картинками (по умолчанию img/ рядом с доской)')
    args = a.parse_args(argv)
    core.init();auth.init()
    with auth.connect() as db:
        row = db.execute('SELECT * FROM account WHERE username=? AND active=1', (args.owner.casefold(),)).fetchone()
    if not row:raise SystemExit('Аккаунт не найден')
    images = Path(args.images) if args.images else Path(args.board).parent / 'img'
    copied = shoots.copy_media(images) if images.is_dir() else 0
    with core.connect() as c:
        result = shoots.import_board(c, auth.user(row), args.order, read_board(args.board))
    print(json.dumps(dict(result, images=copied), ensure_ascii=False))

if __name__ == '__main__':sys.exit(main())
