"""Dice expressions for tabletop RPGs. No eval or third-party dependencies."""
import re
from dataclasses import dataclass
from secrets import randbelow
from typing import Callable

MAX_DICE = 100
MAX_SIDES = 1_000_000
TOKEN = re.compile(r"([+-]?)(?:(\d{0,3})d(\d{1,7}|%)(?:(kh|kl)(\d{1,3}))?|(\d{1,7}))", re.ASCII)


class DiceError(ValueError):
    pass


@dataclass(frozen=True)
class Term:
    sign: int
    count: int = 0
    sides: int = 0
    keep: str = ""
    number: int = 0


@dataclass(frozen=True)
class Result:
    expression: str
    details: tuple[str, ...]
    total: int


def normalize(expression: str) -> str:
    if len(expression) > 200:
        raise DiceError("Формула слишком длинная (максимум 200 символов).")
    return re.sub(r"\s+", "", expression.lower().replace("д", "d").replace("−", "-"))


def parse(expression: str) -> tuple[str, list[Term]]:
    expr = normalize(expression)
    if not expr:
        raise DiceError("Укажи формулу: например, 2d20 или 5д4+3.")
    pos, count_all = 0, 0
    terms = []
    while pos < len(expr):
        m = TOKEN.match(expr, pos)
        if not m or (pos and not m[1]):
            raise DiceError("Не понимаю формулу. Примеры: 2d20, 5д4+3, 4d6kh3.")
        sign = -1 if m[1] == "-" else 1
        if m[6] is not None:
            terms.append(Term(sign, number=int(m[6])))
        else:
            count = int(m[2] or "1")
            sides = 100 if m[3] == "%" else int(m[3])
            keep = m[4] or ""
            number = int(m[5]) if keep else count
            if not 1 <= count <= MAX_DICE or not 2 <= sides <= MAX_SIDES:
                raise DiceError("Допустимо 1–100 кубиков, 2–1 000 000 граней.")
            if not 1 <= number <= count:
                raise DiceError("Нельзя оставить больше кубиков, чем бросаешь, или меньше одного.")
            count_all += count
            if count_all > MAX_DICE:
                raise DiceError("Максимум 100 кубиков на формулу.")
            terms.append(Term(sign, count, sides, keep, number))
        pos = m.end()
        if len(terms) > 30:
            raise DiceError("Максимум 30 слагаемых.")
    if not count_all:
        raise DiceError("В формуле должен быть хотя бы один кубик.")
    return expr, terms


def roll(expression: str, random_below: Callable[[int], int] = randbelow) -> Result:
    expr, terms = parse(expression)
    details = []
    total = 0
    for term in terms:
        prefix = "-" if term.sign < 0 else "+" if details else ""
        if not term.count:
            total += term.sign * term.number
            details.append(f"{prefix}{term.number}")
            continue
        values = [random_below(term.sides) + 1 for _ in range(term.count)]
        indices = list(range(term.count))
        if term.keep:
            indices.sort(key=lambda i: values[i], reverse=term.keep == "kh")
        kept = set(indices[:term.number])
        subtotal = sum(values[i] for i in kept)
        total += term.sign * subtotal
        display = ", ".join(str(v) if i in kept else f"({v})" for i, v in enumerate(values))
        label = f"{term.count}d{term.sides}"
        if term.keep:
            label += f"{term.keep}{term.number}"
        details.append(f"{prefix}{label}: [{display}] = {subtotal}")
    return Result(expr, tuple(details), total)


def format_result(result: Result) -> str:
    return "\n".join([
        f"🎲 {result.expression}",
        *result.details,
        f"✨ Итого: {result.total}",
    ])


def advantage(modifier: str, keep: str) -> str:
    mod = modifier.strip().replace("−", "-")
    if not mod:
        return f"2d20{keep}1"
    if not re.fullmatch(r"[+-]?[0-9]{1,7}", mod):
        raise DiceError("Укажи целый модификатор, например /adv 3 или /dis -2.")
    return f"2d20{keep}1{int(mod):+d}"
