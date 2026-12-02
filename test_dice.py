import unittest

from dice import DiceError, advantage, format_result, roll
from bot import handle


def fixed(*values):
    iterator = iter(values)
    return lambda sides: next(iterator) - 1


class DiceTests(unittest.TestCase):
    def test_cyrillic(self):
        self.assertEqual(roll("2д20", fixed(2, 20)).total, 22)

    def test_multiple(self):
        self.assertEqual(roll("5d4", fixed(1, 2, 3, 4, 4)).total, 14)

    def test_modifiers(self):
        self.assertEqual(roll("2d8 + d4 - 3", fixed(8, 2, 4)).total, 11)
        self.assertEqual(roll("d6-d4+2", fixed(3, 4)).total, 1)

    def test_keep(self):
        self.assertEqual(roll("4d6kh3", fixed(2, 4, 4, 6)).total, 14)
        result = roll("2d20kl1", fixed(20, 1))
        self.assertEqual(result.total, 1)
        self.assertIn("(20)", format_result(result))

    def test_percent_and_custom(self):
        self.assertEqual(roll("d%", fixed(100)).total, 100)
        self.assertEqual(roll("d7", fixed(7)).total, 7)

    def test_bounds(self):
        for sides in (2, 4, 6, 8, 10, 12, 20, 100, 1000000):
            result = roll(f"100d{sides}")
            self.assertTrue(100 <= result.total <= 100 * sides)

    def test_invalid(self):
        for expr in ("", "0d20", "d1", "101d6", "d1000001", "50d6+51d6",
                     "2d20kh3", "2d20kl0", "d6++3", "d6x2", "123", "d6+",
                     "d6;print(1)", "d6d4"):
            with self.subTest(expr=expr), self.assertRaises(DiceError):
                roll(expr)

    def test_advantage(self):
        self.assertEqual(advantage("3", "kh"), "2d20kh1+3")
        self.assertEqual(advantage("-2", "kl"), "2d20kl1-2")
        self.assertEqual(advantage("", "kh"), "2d20kh1")
        with self.assertRaises(DiceError):
            advantage("d6", "kh")


class FakeTelegram:
    def __init__(self):
        self.sent = []
        self.calls = []

    def send(self, message, text, keyboard=None):
        self.sent.append((text, keyboard))

    def call(self, method, **params):
        self.calls.append(method)


class BotTests(unittest.TestCase):
    def test_commands_and_plain_text(self):
        api = FakeTelegram()
        for text in ("/r@DiceBot 2д20", "5d4", "/adv -2", "/stats", "/dice"):
            handle(api, {"message": {"text": text, "chat": {"type": "group"},
                                    "from": {"first_name": "Игрок"}}}, "DiceBot")
        self.assertEqual(len(api.sent), 5)
        self.assertIn("Итого:", api.sent[0][0])
        self.assertIn("Значения:", api.sent[3][0])
        self.assertTrue(api.sent[4][1])

    def test_ignores_other_bot_and_chat(self):
        api = FakeTelegram()
        for text in ("/r@OtherBot d20", "Привет всем"):
            handle(api, {"message": {"text": text, "chat": {"type": "group"}}}, "DiceBot")
        self.assertEqual(api.sent, [])

    def test_callback(self):
        api = FakeTelegram()
        handle(api, {"callback_query": {"id": "1", "data": "roll:d20",
                                       "from": {"first_name": "Игрок"},
                                       "message": {"chat": {"id": 1}}}}, "DiceBot")
        self.assertEqual(api.calls, ["answerCallbackQuery"])
        self.assertIn("Итого:", api.sent[0][0])


if __name__ == "__main__":
    unittest.main()
