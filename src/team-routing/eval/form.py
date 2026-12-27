"""How well the configured model reads a story for the questionnaire: python3 eval/form.py. Invented people only, no database."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import form

# story, professions that must be found, professions that must not be, one skill with its level, city
CASES = [
    ('Снимаю интервью и репортажи на Sony, сам монтирую в DaVinci. Живу в Твери.', 'camera editor', 'gaffer sound location', ('camera.1', 3), 'Твер'),
    ('Я гафер, семь лет ставлю свет на рекламе и в кино, есть своя команда осветителей.', 'gaffer', 'camera editor', None, ''),
    ('Пишу звук на площадке, петлички и пушка, живу в Казани. Монтажом не занимаюсь.', 'sound', 'editor location', None, 'Казан'),
    ('Делаю рилсы: снимаю на телефон и тут же собираю в кэпкате.', 'editor', 'gaffer', ('editor.2', 3), ''),
    ('Крашу видео в давинчи, учусь делать HDR.', 'colorist', 'camera gaffer', ('colorist.6', 1), ''),
    ('Работаю вторым ассистентом, хлопушка и карты, иногда помогаю с фокусом.', 'ac2', 'editor', None, ''),
    ('Продюсирую рекламные ролики, считаю сметы, собираю команду под проект. Барселона.', 'producer', 'camera', None, 'Барселон'),
    ('Стилист по костюму, подбираю одежду героям и слежу за ней на площадке.', 'stylist', 'camera editor', None, ''),
    ('Летаю на FPV-дроне, снимаю пролёты внутри помещений.', 'fpv', 'editor', None, ''),
    ('Монтирую подкасты и интервью с нескольких камер, делаю субтитры. На площадке не работаю.', 'editor', 'camera dit', ('editor.6', 3), ''),
    ('Раньше был администратором площадки, сейчас ищу локации и договариваюсь об аренде.', 'location', 'editor admin', None, ''),
    ('Пеку торты на заказ.', '', 'camera editor gaffer producer', None, ''),
]


def main():
    good = 0
    for story, want, never, skill, city in CASES:
        began = time.time();got, town = form.understand(story);form._merge({'grid': got}, form.read(story));wrong = []
        wrong += ['нет ' + r for r in want.split() if r not in got] + ['лишнее ' + r for r in never.split() if r in got]
        if skill and got.get(skill[0].split('.')[0], {}).get(skill[0]) != skill[1]:wrong.append(f'навык {skill[0]}')
        if city and not town.startswith(city):wrong.append(f'город «{town}»')
        good += not wrong;print('+' if not wrong else '-', f'{time.time() - began:.0f} с', story[:60], '|', got, town, '|', '; '.join(wrong), flush=True)
    print(f'{good} из {len(CASES)}')

if __name__ == '__main__':main()
