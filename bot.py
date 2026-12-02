"""Telegram long-polling bot. Start with BOT_TOKEN set in the environment."""
import json
import logging
import os
import re
import time
from urllib import request, error

from dice import DiceError, advantage, format_result, roll

LOG = logging.getLogger("roll20dice")
HELP = (
    "🎲 Roll20Dice — кубики для настольных RPG\n\n"
    "Напиши 2д20, 5d4, d100 или 2d8+1d4+5.\n"
    "В группе используй /r 2d20 или кнопки /dice.\n"
    "• /adv 3 — преимущество +3\n"
    "• /dis -1 — помеха -1\n"
    "• 4d6kh3 — три лучших из четырёх\n"
    "• /stats — шесть характеристик\n"
    "• d% — процентный кубик\n"
    "Числа в круглых скобках отброшены.\n"
    "До 100 кубиков в одной формуле."
)
COMMANDS = [
    ("start", "Начать игру"), ("dice", "Выбрать кубики"),
    ("roll", "Бросить кубики: /roll 2d20"), ("r", "Быстрый бросок"),
    ("adv", "Бросок с преимуществом"), ("dis", "Бросок с помехой"),
    ("stats", "Шесть характеристик"), ("help", "Справка"),
]
BUTTONS = [
    ["d4", "d6", "d8", "d10"],
    ["d12", "d20", "d100", "d2"],
    ["2d20", "2d6", "5d4"],
    ["2d20kh1", "2d20kl1", "4d6kh3"],
]
LABELS = {"2d20kh1": "Преимущество", "2d20kl1": "Помеха"}
KEYBOARD = {"inline_keyboard": [
    [{"text": LABELS.get(v, v), "callback_data": "roll:" + v} for v in row]
    for row in BUTTONS
]}


class TelegramError(Exception):
    def __init__(self, code: int, retry_after: int = 0):
        self.code, self.retry_after = code, retry_after
        super().__init__(f"Telegram API error {code}")


class Telegram:
    def __init__(self, token: str):
        self.base = "https://api.telegram.org/bot" + token + "/"

    def call(self, method: str, **params):
        req = request.Request(
            self.base + method,
            data=json.dumps(params).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=45) as response:
                data = json.load(response)
        except error.HTTPError as exc:
            try:
                data = json.load(exc)
                retry = int(data.get("parameters", {}).get("retry_after", 0))
            except (ValueError, OSError):
                retry = 0
            raise TelegramError(exc.code, retry) from None
        except (OSError, ValueError):
            raise TelegramError(0) from None
        if not data.get("ok"):
            raise TelegramError(data.get("error_code", 0))
        return data["result"]

    def send(self, message: dict, text: str, keyboard=None):
        params = {"chat_id": message["chat"]["id"], "text": text}
        if message.get("message_thread_id") is not None:
            params["message_thread_id"] = message["message_thread_id"]
        if keyboard:
            params["reply_markup"] = keyboard
        self.call("sendMessage", **params)


def name(user: dict) -> str:
    return str(user.get("first_name") or "Игрок").replace("\n", " ")[:64]


def reply_roll(expression: str, user: dict) -> str:
    try:
        return f"{name(user)} бросает:\n" + format_result(roll(expression))
    except DiceError as exc:
        return f"⚠️ {exc}"


def stats(user: dict) -> str:
    lines = [f"🎲 Характеристики: {name(user)}"]
    values = []
    for i in range(1, 7):
        result = roll("4d6kh3")
        values.append(result.total)
        lines.append(f"{i}. {result.details[0]}")
    lines.append("✨ Значения: " + ", ".join(map(str, values)))
    return "\n".join(lines)


def handle(api: Telegram, update: dict, username: str):
    callback = update.get("callback_query")
    if callback:
        try:
            api.call("answerCallbackQuery", callback_query_id=callback["id"])
        except TelegramError:
            pass
        message = callback.get("message")
        data = callback.get("data", "")
        if message and data.startswith("roll:") and data[5:] in {v for row in BUTTONS for v in row}:
            api.send(message, reply_roll(data[5:], callback.get("from", {})))
        return

    message = update.get("message")
    if not message or not isinstance(message.get("text"), str):
        return
    text = message["text"].strip()
    if not text:
        return
    user = message.get("from", {})
    if user.get("is_bot"):
        return
    if text.startswith("/"):
        parts = text.split(maxsplit=1)
        command, _, target = parts[0][1:].partition("@")
        if target and target.lower() != username.lower():
            return
        command = command.lower()
        arg = parts[1] if len(parts) > 1 else ""
        if command in ("start", "help", "dice"):
            api.send(message, HELP if command != "dice" else "🎲 Выбери кубик:", KEYBOARD)
        elif command in ("roll", "r"):
            api.send(message, reply_roll(arg, user))
        elif command in ("adv", "dis"):
            try:
                expr = advantage(arg, "kh" if command == "adv" else "kl")
                api.send(message, reply_roll(expr, user))
            except DiceError as exc:
                api.send(message, f"⚠️ {exc}")
        elif command == "stats":
            api.send(message, stats(user))
        return

    # Ignore ordinary group conversation. Accept formulas with or without a command.
    if re.fullmatch(r"[0-9dDдД%khKHlL+\-−\s]+", text) and re.search(r"[dDдД]", text):
        api.send(message, reply_roll(text, user))
    elif message["chat"]["type"] == "private":
        api.send(message, "Напиши формулу, например 2д20 или /dice.")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        raise SystemExit("Установи BOT_TOKEN в переменной окружения.")
    api = Telegram(token)
    try:
        me = api.call("getMe")
        username = me["username"]
        api.call("deleteWebhook", drop_pending_updates=False)
        api.call("setMyCommands", commands=[{"command": c, "description": d} for c, d in COMMANDS])
    except TelegramError as exc:
        raise SystemExit(f"Не удалось подключиться: код {exc.code}. Проверь токен и интернет.") from None
    LOG.info("Bot @%s started", username)
    offset = 0
    delay = 1
    while True:
        try:
            updates = api.call("getUpdates", offset=offset, timeout=30, allowed_updates=["message", "callback_query"])
            delay = 1
            for update in updates:
                try:
                    handle(api, update, username)
                except TelegramError as exc:
                    LOG.warning("Update delivery failed: code %s", exc.code)
                    if exc.retry_after:
                        time.sleep(exc.retry_after)
                except Exception as exc:
                    LOG.error("Update processing failed: %s", type(exc).__name__)
                finally:
                    offset = max(offset, update["update_id"] + 1)
        except TelegramError as exc:
            if exc.code in (401, 409):
                raise SystemExit(f"Остановка: код {exc.code}. Проверь токен и другой экземпляр бота.") from None
            LOG.warning("Polling interrupted: code %s", exc.code)
            time.sleep(max(delay, exc.retry_after))
            delay = min(delay * 2, 60)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        LOG.info("Bot stopped")
