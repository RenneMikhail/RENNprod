"""The look of the bot: what is sent to Telegram, with an invented Telegram."""
import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import bot, brand, core


class BrandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.sent = [];self.username = 'TestRennprodbot';self.old = []
        for p in (patch.object(core, 'DB', Path(self.tmp.name) / 'core.sqlite'), patch.object(bot, 'call', self.call), patch.dict(brand._icons, clear=True)):p.start();self.addCleanup(p.stop)
        core.init()

    def call(self, method, payload=None, kind=''):
        self.sent.append((method, payload))
        return {'getMe': {'id': 1, 'username': self.username}, 'getUserProfilePhotos': {'photos': self.old},
                'getForumTopicIconStickers': [{'emoji': '🎬', 'custom_emoji_id': '11'}, {'emoji': '📝', 'custom_emoji_id': '22'}]}.get(method, True)

    def methods(self):return [m for m, _ in self.sent]

    def test_another_bot_is_left_alone(self):
        self.username = 'RENNPROD_bot'
        with self.assertRaises(SystemExit):brand.dress('TestRennprodbot', Path(self.tmp.name))
        self.assertEqual(self.methods(), ['getMe'])

    def test_photo_and_texts(self):
        brand.dress('@testrennprodbot', Path(self.tmp.name))
        body = dict(self.sent)['setMyProfilePhoto']
        self.assertIn(b'"animation": "attach://avatar"', body);self.assertIn((brand.FILES / 'avatar.mp4').read_bytes(), body)
        self.assertLessEqual(len(brand.SHORT), 120);self.assertLessEqual(len(brand.ABOUT), 512);self.assertLessEqual(len(brand.LOOK), 1024)

    def test_still_photo_when_the_film_is_refused(self):
        def call(method, payload=None, kind=''):
            answer = self.call(method, payload, kind)
            if method == 'setMyProfilePhoto' and b'"animated"' in payload:e = RuntimeError();e.code = 400;raise e
            return answer
        with patch.object(bot, 'call', call):brand.dress('TestRennprodbot', Path(self.tmp.name))
        self.assertIn((brand.FILES / 'avatar.jpg').read_bytes(), self.sent[-4][1]);self.assertEqual(self.methods()[-1], 'setMyCommands')

    def test_greeting_comes_once(self):
        hello = {'chat': {'id': 5, 'type': 'private'}, 'text': '/start'}
        brand.greet(hello);brand.greet(hello);self.assertEqual(self.methods(), ['sendAnimation'])
        brand.greet({**hello, 'text': 'привет'});brand.greet({**hello, 'text': '/look'});self.assertEqual(self.methods(), ['sendAnimation', 'sendMediaGroup', 'sendMessage']);self.assertIn(b'filename="RENN-Prod.tgios-theme"', self.sent[1][1]);self.assertLess(len(brand.LOOK), 4096)

    def test_lost_picture_does_not_stop_the_bot(self):
        with patch.object(bot, 'call', side_effect=RuntimeError):brand.greet({'chat': {'id': 5}, 'text': '/start'})
        brand.greet({'chat': {'id': 5}, 'text': '/start'});self.assertEqual(self.methods(), ['sendAnimation'])

    def test_buttons_take_the_colour_only_after_a_yes(self):
        import chats, home
        with core.connect() as c:MENU = home.menu(c, 5)
        card = {'chat_id': 5, 'reply_markup': {'inline_keyboard': [[{'text': 'Да'}, {'text': 'Нет'}]]}};menu = {'chat_id': 5, 'reply_markup': MENU}
        tap = lambda data, chat=5:{'from': {'id': 5}, 'data': data, 'message': {'chat': {'id': chat}}}
        self.assertEqual(brand.paint(card), card)
        with core.connect() as c:chats.schema(c);self.assertIn('недоступна', brand.press(c, tap('lk:on', -7)));brand.press(c, tap('lk:on'))
        self.assertEqual([b.get('style') for b in brand.paint(card)['reply_markup']['inline_keyboard'][0]], ['primary', None])
        self.assertEqual({b.get('style') for row in brand.paint(menu)['reply_markup']['keyboard'] for b in row}, {'primary'});self.assertNotIn('style', str(MENU))
        self.assertEqual(brand.paint({**card, 'chat_id': 6}), {**card, 'chat_id': 6});self.assertEqual(brand.paint(b'bytes'), b'bytes')
        with core.connect() as c:brand.press(c, tap('lk:off'))
        self.assertEqual(brand.paint(card), card)

    def test_topics(self):
        self.assertEqual(brand.topic_look('form')['icon_custom_emoji_id'], '22');self.assertEqual(brand.topic_look('shoot'), {'icon_color': brand.AMBER, 'icon_custom_emoji_id': '11'})


if __name__ == '__main__':unittest.main()
