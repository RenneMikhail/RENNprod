"""Writes the knowledge base as Markdown for people and for other projects: python3 -m knowledge.export <folder>

montage.md holds only what editing and post production need, base.md holds every role and kind of shoot."""
import pathlib, sys
from . import load, names

MONTAGE_ROLES = ('editor', 'post_producer', 'sound_post', 'colorist', 'composer', 'designer', 'cg', 'vfx_supervisor', 'director', 'script_supervisor', 'camera', 'dop', 'screenwriter', 'publisher')
MONTAGE_STAGES = ('handover', 'edit', 'approve', 'deliver', 'review')
LEVELS = {'official': '', 'expert': '', 'weak': 'слабый источник: '}


def note(item, sources):
    """Where a fact comes from, in brackets."""
    basis = item['basis']
    if basis == 'inference':return ' (вывод автора базы)'
    s = sources[basis]
    who = s.get('who', '').split(',')[0] or s['title']
    if s.get('kind') == 'book':who += f", {s['title']}"
    return f" ({LEVELS[s['level']]}{who}{', стр. ' + str(item['page']) if item.get('page') else ''})"


def block(title, items, sources):
    return [f'**{title}**', '', *(f"- {x['text']}{note(x, sources)}" for x in items), ''] if items else []


def role_lines(role, sources):
    r = load(f'roles/{role}')
    said = [{**e, 'text': f"{e['who']}, {e['known']}: {e['text']}"} for e in r['experts']]
    asks = [f"- {q['text']}" for q in r['questions']]
    return [f"## {r['name']}", '', r['does'], '', *block('Правила из книг', r.get('rules', []), sources), *block('Где ошибаются', r['mistakes'], sources),
            *block('Что говорят опытные люди', said, sources), *(['**О чём спросить**', '', *asks, ''] if asks else [])]


def format_lines(name, sources, stages=None):
    f, out = load(f'formats/{name}'), []
    for s in f['stages']:
        if stages and s['id'] not in stages:continue
        lines = [f"- Решает {load('roles/' + d['who'])['name'].lower()}: {d['what']}" for d in s['decisions']]
        lines += [f"- Ошибка: {m['text']}{note(m, sources)}" for m in s['mistakes']]
        if lines:out += [f"**{s['name']}**", '', *lines, '']
    if not stages:out = [f['summary'], '', *out]
    return [f"## {f['name']}", '', *out, *block('Что ещё важно', f['nuances'], sources)]


def document(title, intro, roles, formats, stages=None):
    sources = {s['id']: s for s in load('sources')['sources']}
    out = [f'# {title}', '', intro, '', '# Роли', '']
    for r in roles:out += role_lines(r, sources)
    out += ['# Виды съёмок', '']
    for f in formats:out += format_lines(f, sources, stages)
    out += ['# Источники', '', *(f"- {s.get('who') or s['title']}{': ' + s['title'] if s.get('who') else ''}{' ' + s['url'] if s['url'] else ''}" for s in sources.values())]
    return '\n'.join(out).rstrip() + '\n'


def write(folder):
    folder = pathlib.Path(folder);folder.mkdir(parents=True, exist_ok=True)
    how = 'Всё пересказано своими словами, страница указана по файлу PDF. Пометка «слабый источник» значит: подсказка, а не правило.'
    files = {'montage.md': document('Знания для монтажа', f'Монтаж, звук, цвет, музыка, титры и то, что на съёмке решает судьбу монтажа. {how}', MONTAGE_ROLES, names('formats'), MONTAGE_STAGES),
             'base.md': document('База знаний RENNprod', f'Все роли и виды съёмок. {how}', names('roles'), names('formats'))}
    for name, text in files.items():(folder / name).write_text(text, encoding='utf-8')
    return sorted(files)


if __name__ == '__main__':
    if len(sys.argv) != 2:sys.exit('Нужна папка: python3 -m knowledge.export <folder>')
    print(', '.join(write(sys.argv[1])))
