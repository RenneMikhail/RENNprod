"""/flow: who sees the chain, who moves it, and that nothing moves without a «yes»."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import ai, chain, core, people, worker
from test_topics import TopicTests as Topics


class ChainTests(Topics):
    def setUp(self):
        super().setUp();self.press('ag:y:' + self.agreed()['id'], 2);self.say('Привет', user=70)
        with core.connect() as c:
            people.schema(c);chain.schema(c);people._set(c, 70, 'confirmed', ['director']);people._set(c, 2, 'confirmed', ['producer']);c.execute("INSERT INTO specialist(id,name,profile,verified,telegram_id,created_at) VALUES('s70','Р','{}',0,70,'2026')")
            c.execute("UPDATE calendar_event SET format='interview',day=?", (datetime.now(timezone.utc).astimezone(chain.ZoneInfo('Europe/Moscow')).date().isoformat(),))
        self.go();self.sent.clear();self.event = self.rows('SELECT id FROM calendar_event')[0]['id']

    def tap(self, data, ident):return self.update(callback_query={'id': 'q', 'from': {'id': ident}, 'data': data, 'message': {'message_id': 9, 'chat': {'id': ident, 'type': 'private'}}})['answer']
    def flow(self, ident=2):return self.private('/flow', self.topic('Подкаст', ident), ident)
    def happened(self, text, way, quote, ident=2):
        self.tap('fl:w:' + self.event, ident);self.assertIsNone(self.private(text, self.topic('Подкаст', ident), ident))
        with patch.object(ai, 'ask_json', return_value={'way': way, 'quote': quote}):self.assertTrue(worker.chain_next())
        worker.flush();return self.rows('SELECT * FROM shoot_turn ORDER BY id DESC')[0]
    def heard(self, ident):return [p for m, p in self.sent if m == 'sendMessage' and p['chat_id'] == ident]
    def stage(self):
        with core.connect() as c:return chain.stage(c, chain._chat(c, self.oid), c.execute('SELECT * FROM calendar_event').fetchone())
    def day(self, n):
        with core.connect() as c:c.execute('UPDATE calendar_event SET day=?', ((datetime.now(chain.ZoneInfo('Europe/Moscow')).date() + timedelta(days=n)).isoformat(),))

    def test_shows_the_stage_and_only_the_manager_gets_its_buttons(self):
        a, b = self.flow(), self.flow(70);self.assertIn('▶️ ЗАПИСЬ', a['text']);self.assertIn('Все на месте', a['text']);self.assertIn('fl:n:', str(a));self.assertNotIn('fl:n:', str(b));self.assertNotIn('fl:a:', str(b))
        self.assertTrue(all(len(k['callback_data'].encode()) <= 64 for row in a['reply_markup']['inline_keyboard'] for k in row))
        self.assertIn('топик проекта', self.private('/flow', self.topic('Анкета')))

    def test_stage_by_date(self):
        for n, want in ((9, 'prep'), (1, 'confirm'), (0, 'day'), (-3, 'handover')):self.day(n);self.assertEqual(self.stage(), want)

    def test_answer_and_next_stage(self):
        self.assertEqual(self.tap(f'fl:a:{self.event}:call:0', 70), 'Это отмечает менеджер проекта.')
        self.tap(f'fl:a:{self.event}:call:0', 2);self.assertIn('⚠️ Если: к мотору', self.flow()['text']);self.tap(f'fl:a:{self.event}:call:1', 2);self.assertIn('всё в порядке', self.flow()['text'])
        self.assertIn('Копии', self.tap(f'fl:n:{self.event}:day', 2));self.assertEqual(self.stage(), 'handover');self.assertIn('уже другой', self.tap(f'fl:n:{self.event}:day', 2));self.assertEqual(self.stage(), 'handover')

    def test_the_one_who_decides_says_yes(self):
        row = self.happened('Гость застрял, опаздывает на час', 'call.1', 'опаздывает на час');self.assertEqual((row['to_tg'], row['status']), (70, 'waiting'))
        card = self.heard(70)[-1];self.assertIn('Нужно ваше решение', card['text']);self.assertIn('fl:y:', str(card));self.assertIn('решает: режиссёр', self.heard(2)[-1]['text'])
        self.assertEqual(self.tap(f"fl:y:{row['id']}", 2), 'Решение уже принято.');self.assertEqual(self.tap(f"fl:y:{row['id']}", 70), 'Записал');self.assertEqual(self.tap(f"fl:r:{row['id']}", 70), 'Решение уже принято.')
        worker.flush();self.assertIn('✅ Решено', self.heard(2)[-1]['text']);self.assertEqual(self.stage(), 'day')

    def test_another_branch(self):
        self.day(1);self.tap(f'fl:a:{self.event}:people:1', 2)
        for answer, want in (('r', 'confirm'), ('y', 'prep')):
            row = self.happened('Главный герой заболел и не может', 'people.1', 'герой заболел', 70);self.assertEqual(row['to_tg'], 2);self.assertIn('вернётся на этап «Студия и схема»', self.heard(2)[-1]['text'])
            self.assertEqual(self.stage(), 'confirm');self.tap(f"fl:{answer}:{row['id']}", 2);self.assertEqual(self.stage(), want)
        self.assertEqual(self.rows('SELECT * FROM shoot_fact'), [])

    def test_nothing_fits(self):
        row = self.happened('Нас выгнала охрана', 'none', '', 70);self.assertEqual(row['status'], 'none');self.assertIn('выгнала охрана', self.heard(2)[-1]['text']);self.assertNotIn('fl:y', str(self.heard(2)[-1]));self.assertIn('передал', self.heard(70)[-1]['text'])

    def test_model_is_off_and_a_cancelled_shoot(self):
        self.tap('fl:w:' + self.event, 2);self.private('Камера упала', self.topic('Подкаст'))
        with patch.object(ai, 'ask_json', side_effect=ai.Unavailable),self.assertRaises(ai.Unavailable):worker.chain_next()
        self.assertEqual(self.rows('SELECT status FROM shoot_turn')[0]['status'], 'queued')
        with core.connect() as c:c.execute("UPDATE calendar_event SET status='cancelled'")
        self.assertFalse(worker.chain_next());self.assertEqual(self.rows('SELECT status FROM shoot_turn')[0]['status'], 'dropped');self.assertIn('не действует', self.tap('fl:w:' + self.event, 2))

    def test_stranger(self):self.assertIn('не действует', self.tap('fl:w:' + self.event, 4));self.assertIn('не действует', self.tap(f'fl:n:{self.event}:day', 4))


for name in [n for n in dir(Topics) if n.startswith('test_') and n not in vars(ChainTests)]:setattr(ChainTests, name, None)  # those run in test_topics
del Topics

class TransactionTests(unittest.TestCase):
    def test_making_the_tables_does_not_commit(self):
        import sqlite3, asks
        c = sqlite3.connect(':memory:', isolation_level=None);c.execute('CREATE TABLE t(x)');c.execute('BEGIN');c.execute('INSERT INTO t VALUES(1)')
        chain.schema(c);asks.schema(c);self.assertTrue(c.in_transaction);c.execute('ROLLBACK');self.assertEqual(c.execute('SELECT COUNT(*) FROM t').fetchone()[0], 0)


if __name__ == '__main__':unittest.main()
