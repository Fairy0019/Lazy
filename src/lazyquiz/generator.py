"""Deterministic offline question generator (pilot: 高等数学).

Every template computes its own answer from the randomly chosen parameters;
no language model is involved, so generated questions always have a verifiable
answer.  Generated questions use the ordinary objective ``single`` schema and
can be practiced with the existing study window (auto-grading, history and
wrong-answer book all work unchanged).
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass

from .schema import Bank, Option, Question

TOPICS: tuple[tuple[str, str], ...] = (
    ("limits", "极限"),
    ("derivative", "导数与微分"),
    ("integral", "定积分"),
)
TOPIC_LABELS = dict(TOPICS)

# A template builder returns (stem, correct_value, distractor_values, analysis).
_GeneratedRaw = tuple[str, int, list[int], str]


def _signed_tail(coeff: int, kind: str) -> str:
    if coeff == 0:
        return ""
    sign = "+" if coeff > 0 else "-"
    mag = abs(coeff)
    if kind == "x2":
        body = "x²" if mag == 1 else f"{mag}x²"
    elif kind == "x":
        body = "x" if mag == 1 else f"{mag}x"
    else:
        body = str(mag)
    return f" {sign} {body}"


def _poly2(lead: int, x_coeff: int, constant: int) -> str:
    if lead == 0:
        raise ValueError("leading coefficient must be non-zero")
    if lead == 1:
        head = "x²"
    elif lead == -1:
        head = "-x²"
    else:
        head = f"{lead}x²"
    return head + _signed_tail(x_coeff, "x") + _signed_tail(constant, "const")


def _poly3(lead: int, x2: int, x: int, constant: int) -> str:
    if lead == 0:
        raise ValueError("leading coefficient must be non-zero")
    if lead == 1:
        head = "x³"
    elif lead == -1:
        head = "-x³"
    else:
        head = f"{lead}x³"
    return (
        head
        + _signed_tail(x2, "x2")
        + _signed_tail(x, "x")
        + _signed_tail(constant, "const")
    )


def _x_minus(value: int) -> str:
    if value == 0:
        return "x"
    if value > 0:
        return f"x - {value}"
    return f"x + {-value}"


def _build_choices(
    correct: int, extras: list[int], rng: random.Random
) -> tuple[list[dict[str, str]], list[str]]:
    correct_text = str(correct)
    values = [correct_text]
    for item in extras:
        text = str(item)
        if text not in values:
            values.append(text)
        if len(values) == 4:
            break
    delta = 1
    while len(values) < 4:
        for candidate in (correct + delta, correct - delta):
            text = str(candidate)
            if text not in values:
                values.append(text)
            if len(values) == 4:
                break
        delta += 1
    rng.shuffle(values)
    keys = ["A", "B", "C", "D"]
    options = [{"key": keys[i], "text": text} for i, text in enumerate(values)]
    answer = [keys[values.index(correct_text)]]
    return options, answer


# ---------------------------------------------------------------------------
# 高等数学 templates
# ---------------------------------------------------------------------------


def _limit_factor(rng: random.Random) -> _GeneratedRaw:
    choices = [-4, -3, -2, -1, 1, 2, 3, 4]
    a = rng.choice(choices)
    b = rng.choice([value for value in [-4, -3, -2, -1, 0, 1, 2, 3, 4] if value != a])
    numerator = _poly2(1, -(a + b), a * b)
    denominator = _x_minus(a)
    stem = f"求极限：lim(x→{a}) ({numerator}) / ({denominator})"
    correct = a - b
    extras = [a + b, b - a, -a - b, a * b, 0]
    analysis = (
        f"分子可因式分解为 ({_x_minus(a)})({_x_minus(b)})，"
        f"约去公共因式 ({_x_minus(a)}) 后，"
        f"原式 = lim(x→{a}) ({_x_minus(b)}) = {correct}。"
    )
    return stem, correct, extras, analysis


def _limit_infinity(rng: random.Random) -> _GeneratedRaw:
    k = rng.choice([-4, -3, -2, -1, 1, 2, 3, 4])
    d = rng.choice([1, 2, 3])
    lead_num = k * d
    b = rng.randint(-5, 5)
    c = rng.randint(-5, 5)
    e = rng.randint(-5, 5)
    f = rng.randint(-5, 5)
    if e == lead_num:
        e += 1
    if f == c:
        f -= 1
    numerator = _poly2(lead_num, b, c)
    denominator = _poly2(d, e, f)
    stem = f"求极限：lim(x→∞) ({numerator}) / ({denominator})"
    correct = k
    extras = [d, lead_num, -k, k + 1, 0, 1]
    analysis = (
        "分子、分母同除以 x²，只保留最高次项："
        f"极限 = {lead_num}/{d} = {correct}。"
    )
    return stem, correct, extras, analysis


def _derivative_polynomial(
    rng: random.Random, *, tangent_slope: bool = False
) -> _GeneratedRaw:
    a = rng.randint(1, 4)
    b = rng.randint(-4, 4)
    c = rng.randint(-5, 5)
    d = rng.randint(-5, 5)
    x0 = rng.randint(-3, 3)
    polynomial = _poly3(a, b, c, d)
    correct = 3 * a * x0 * x0 + 2 * b * x0 + c
    if tangent_slope:
        stem = f"曲线 y = {polynomial} 在 x = {x0} 处的切线斜率是多少？"
    else:
        stem = f"已知函数 f(x) = {polynomial}，求 f'({x0}) 的值。"
    extras = [
        3 * a * x0 * x0 + b * x0 + c,
        a * x0 * x0 + b * x0 + c,
        correct + x0,
        -correct,
        correct + 1,
    ]
    derivative = _poly2(3 * a, 2 * b, c)
    if tangent_slope:
        analysis = (
            f"切线斜率 k = f'({x0})。求导得 f'(x) = {derivative}，"
            f"代入 x = {x0} 得 f'({x0}) = {correct}。"
        )
    else:
        analysis = (
            f"求导得 f'(x) = {derivative}，"
            f"代入 x = {x0} 计算得 f'({x0}) = {correct}。"
        )
    return stem, correct, extras, analysis


def _definite_integral(rng: random.Random) -> _GeneratedRaw:
    upper = rng.choice([2, 3, 4, 5])
    a = 3 * rng.randint(1, 3)
    b = 2 * rng.randint(-2, 2)
    c = rng.randint(-4, 4)
    polynomial = _poly2(a, b, c)
    stem = f"计算定积分：∫₀^{upper} ({polynomial}) dx"
    correct = (a * upper**3) // 3 + (b * upper**2) // 2 + c * upper
    lead_integral = a // 3
    lead_text = "x³" if lead_integral == 1 else f"{lead_integral}x³"
    antiderivative = lead_text + _signed_tail(b // 2, "x2") + _signed_tail(c, "x")
    extras = [
        a * upper * upper + b * upper + c,
        correct + upper,
        correct - upper,
        -correct,
        correct + 1,
    ]
    analysis = (
        f"原函数 F(x) = {antiderivative}，"
        f"由牛顿-莱布尼茨公式，F({upper}) - F(0) = {correct}。"
    )
    return stem, correct, extras, analysis


@dataclass(frozen=True)
class GeneratorTemplate:
    id: str
    topic: str
    title: str
    description: str
    builder: Callable[[random.Random], _GeneratedRaw]


TEMPLATES: tuple[GeneratorTemplate, ...] = (
    GeneratorTemplate(
        "limit_factor",
        "limits",
        "有理式 0/0 型极限",
        "通过因式分解约去公因式求极限",
        _limit_factor,
    ),
    GeneratorTemplate(
        "limit_infinity",
        "limits",
        "x→∞ 有理式极限",
        "比较最高次项系数求无穷远极限",
        _limit_infinity,
    ),
    GeneratorTemplate(
        "derivative_polynomial",
        "derivative",
        "多项式在一点的导数",
        "用幂函数求导公式计算 f'(x₀)",
        _derivative_polynomial,
    ),
    GeneratorTemplate(
        "tangent_slope",
        "derivative",
        "曲线切线的斜率",
        "曲线 y=f(x) 在 x=x₀ 处的导数即切线斜率",
        lambda rng: _derivative_polynomial(rng, tangent_slope=True),
    ),
    GeneratorTemplate(
        "definite_integral",
        "integral",
        "多项式定积分",
        "用牛顿-莱布尼茨公式计算定积分",
        _definite_integral,
    ),
)


def template_catalog() -> list[dict[str, str]]:
    """Return human-readable metadata for the UI."""

    return [
        {
            "id": template.id,
            "topic": template.topic,
            "topic_label": TOPIC_LABELS[template.topic],
            "title": template.title,
            "description": template.description,
        }
        for template in TEMPLATES
    ]


def topic_for_label(label: str) -> str | None:
    """Resolve a localized/Chinese topic label to its key, or None for all."""

    text = str(label or "").strip()
    if not text:
        return None
    for key, topic_label in TOPICS:
        if text in (key, topic_label):
            return key
    return None


def generate_questions(
    count: int = 5,
    *,
    topic: str | None = None,
    seed: int | None = None,
) -> list[dict]:
    """Generate ``count`` practice-ready single-choice questions.

    Parameters
    ----------
    topic:
        Topic key (``limits`` / ``derivative`` / ``integral``), Chinese label,
        or ``None`` for all topics.
    seed:
        Optional seed for reproducible generation (used by tests).
    """

    wanted = int(count)
    if not 1 <= wanted <= 50:
        raise ValueError("count must be between 1 and 50")
    topic_key: str | None
    if topic is None or str(topic).strip() in ("", "all", "全部"):
        topic_key = None
    else:
        topic_key = topic_for_label(str(topic))
        if topic_key is None:
            raise ValueError(f"unknown generator topic: {topic!r}")

    pool = [template for template in TEMPLATES if topic_key is None or template.topic == topic_key]
    if not pool:
        raise ValueError(f"no templates for topic: {topic!r}")
    rng = random.Random(seed) if seed is not None else random.Random()
    questions: list[dict] = []
    used_stems: set[str] = set()
    order: list[GeneratorTemplate] = []
    while len(questions) < wanted:
        if not order:
            order = list(pool)
            rng.shuffle(order)
        template = order.pop()
        stem, correct, extras, analysis = template.builder(rng)
        if stem in used_stems:
            for _attempt in range(20):
                stem, correct, extras, analysis = template.builder(rng)
                if stem not in used_stems:
                    break
            else:
                stem = f"{stem}（{len(questions) + 1}）"
        used_stems.add(stem)
        options, answer = _build_choices(correct, extras, rng)
        topic_label = TOPIC_LABELS[template.topic]
        questions.append(
            {
                "no": len(questions) + 1,
                "type": "single",
                "stem": stem,
                "options": options,
                "answer": answer,
                "analysis": analysis,
                "chapter": f"高数 · {topic_label}",
                "material": "",
                "bank_name": f"高数出题 · {topic_label}",
            }
        )
    return questions


def questions_to_bank_dict(
    questions: list[dict], name: str = "高数出题练习"
) -> dict:
    """Convert generated question dicts into a schema-valid bank dictionary."""

    converted: list[Question] = []
    for index, item in enumerate(questions, start=1):
        converted.append(
            Question(
                no=int(item.get("no") or index),
                type="single",
                stem=str(item.get("stem") or ""),
                options=[
                    Option(str(option.get("key") or ""), str(option.get("text") or ""))
                    for option in item.get("options") or []
                ],
                answer=[str(key) for key in item.get("answer") or []],
                analysis=str(item.get("analysis") or ""),
                chapter=str(item.get("chapter") or ""),
            )
        )
    bank_name = str(name or "").strip() or "高数出题练习"
    return Bank(name=bank_name, questions=converted).to_dict()


__all__ = [
    "TEMPLATES",
    "TOPICS",
    "TOPIC_LABELS",
    "GeneratorTemplate",
    "generate_questions",
    "questions_to_bank_dict",
    "template_catalog",
    "topic_for_label",
]
