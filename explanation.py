from dataclasses import dataclass


@dataclass
class ExplanationRow:
    code: str
    condition: str
    effect: str


@dataclass
class Diagnosis:
    direction: str
    direction_key: str
    confidence_label: str | None
    confidence_value: float | None
    confidence_text: str
    recommendation: str
    summary: str
    rows: list[ExplanationRow]
    insufficient: bool


def explain(matches, facts, scores, params, outcome) -> Diagnosis:
    rows = [_row_for_match(match, facts, outcome) for match in matches]
    rows.sort(key=lambda row: _rule_number(row.code))

    if outcome["conflict"]:
        rows.append(_conflict_row(matches, params))
    if not outcome["insufficient"]:
        rows.append(_recommendation_row(outcome, params))

    direction_key = outcome["direction_key"] or "net"
    if outcome["insufficient"]:
        direction = params.text_insufficient
        confidence_label = None
        confidence_value = None
        confidence_text = params.text_no_confidence
    else:
        direction = params.labels[direction_key]
        confidence_label = outcome["confidence_after"]
        confidence_value = params.confidence_value[confidence_label]
        confidence_text = _confidence_text(confidence_label, confidence_value)

    return Diagnosis(
        direction=direction,
        direction_key=direction_key,
        confidence_label=confidence_label,
        confidence_value=confidence_value,
        confidence_text=confidence_text,
        recommendation=outcome["recommendation"],
        summary=_summary(matches, scores, params, outcome, confidence_text),
        rows=rows,
        insufficient=outcome["insufficient"],
    )


def _row_for_match(match, facts, outcome) -> ExplanationRow:
    rule = match.rule
    effect = rule.effect_text
    if rule.effect == "napravlenie":
        effect = f"{effect}, вес {_fmt_weight(rule.weight)}"
    elif rule.effect == "ponizit_uverennost" and outcome["confidence_before"]:
        before = outcome["confidence_before"]
        after = outcome["confidence_after"]
        if before == after:
            effect = f"уверенность остаётся «{after}»"
        else:
            effect = f"уверенность понижена: {before} → {after}"
    elif rule.effect == "ponizit_uverennost":
        effect = "волатильность высокая, направление не выбрано"
    return ExplanationRow(rule.code, _conditions_text(rule, facts), effect)


def _conflict_row(matches, params) -> ExplanationRow:
    growth = _codes(matches, "rost")
    decline = _codes(matches, "snizhenie")
    condition = f"одновременно сработали правила роста ({growth}) и снижения ({decline})"
    effect = f"направление: {params.labels['bokovik']}, рекомендация: {params.rec_stop}"
    return ExplanationRow("R14", condition, effect)


def _recommendation_row(outcome, params) -> ExplanationRow:
    direction = params.labels[outcome["direction_key"]]
    confidence = outcome["confidence_after"]
    condition = f"направление: {direction}, уверенность: {confidence}"
    recommendation = outcome["recommendation"]
    previous = outcome["recommendation_before_r13"]
    if outcome["r13"] and previous != recommendation:
        effect = f"R13 заменяет рекомендацию «{previous}» на «{recommendation}»"
    else:
        effect = f"рекомендация: {recommendation}"
    return ExplanationRow("R15", condition, effect)


def _summary(matches, scores, params, outcome, confidence_text) -> str:
    recommendation = outcome["recommendation"]
    if outcome["insufficient"]:
        text = (
            f"Ни одно правило направления не сработало. {params.text_insufficient}. "
            f"Рекомендация: {recommendation}."
        )
        if outcome["r13"]:
            text += " Сработало R13: движение на низком объёме признано неустойчивым."
        return text

    if outcome["conflict"]:
        text = (
            f"Одновременно сработали правила роста ({_codes(matches, 'rost')}) "
            f"и снижения ({_codes(matches, 'snizhenie')}). "
            f"По R14 направление — {params.labels['bokovik']}, "
            f"уверенность {confidence_text}, рекомендация — {recommendation}."
        )
        return _with_r12_r13(text, outcome)

    if outcome["tie"]:
        names = [params.labels[key] for key, score in scores.items() if score == outcome["winning_weight"]]
        listed = " и ".join(f"«{name}»" for name in names)
        text = (
            f"Одинаковый вес {_fmt_weight(outcome['winning_weight'])} у направлений {listed}. "
            f"Итог — {params.labels['bokovik']}, уверенность {confidence_text}. "
            f"Рекомендация: {recommendation}."
        )
        return _with_r12_r13(text, outcome)

    label = params.labels[outcome["direction_key"]]
    text = (
        f"Наибольший вес у направления «{label}»: "
        f"{_fmt_weight(outcome['winning_weight'])} ({_codes(matches, outcome['direction_key'])}). "
    )
    if outcome["r12"] and outcome["confidence_before"] != outcome["confidence_after"]:
        text += (
            f"По весу уверенность {outcome['confidence_before']}, "
            f"R12 понизил её до {confidence_text}. "
        )
    elif outcome["r12"]:
        text += f"R12 не понизил уверенность ниже «{outcome['confidence_after']}». "
        text += f"Уверенность {confidence_text}. "
    else:
        text += f"Уверенность {confidence_text}. "
    text += f"Рекомендация: {recommendation}."
    if outcome["r13"] and outcome["recommendation_before_r13"] != recommendation:
        text += (
            f" R13 считает движение неустойчивым, поэтому вместо "
            f"«{outcome['recommendation_before_r13']}» рекомендация — {recommendation}."
        )
    elif outcome["r13"]:
        text += " Сработало R13: движение на низком объёме неустойчиво."
    return text


def _with_r12_r13(text, outcome) -> str:
    if outcome["r12"] and outcome["confidence_before"] != outcome["confidence_after"]:
        text += f" R12 дополнительно понизил уверенность: {outcome['confidence_before']} → {outcome['confidence_after']}."
    if outcome["r13"]:
        text += " Сработало R13: движение на низком объёме неустойчиво."
    return text


def _conditions_text(rule, facts) -> str:
    return " и ".join(_one_condition(cond, facts[cond.prop]) for cond in rule.conditions)


def _one_condition(cond, actual) -> str:
    unit = cond.unit or ""
    if cond.op == "gt":
        return f"{cond.label} {_fmt_actual(actual, cond)}{unit} > {_fmt_threshold(cond.porog, cond)}{unit}"
    if cond.op == "lt":
        return f"{cond.label} {_fmt_actual(actual, cond)}{unit} < {_fmt_threshold(cond.porog, cond)}{unit}"
    if cond.op == "abs_lt":
        return f"|{cond.label}| {_fmt_num(abs(float(actual)))}{unit} < {_fmt_num(cond.porog)}{unit}"
    if cond.op == "abs_gt":
        return f"|{cond.label}| {_fmt_num(abs(float(actual)))}{unit} > {_fmt_num(cond.porog)}{unit}"
    if cond.op == "between":
        return (
            f"{cond.label} {_fmt_num(actual)} в диапазоне "
            f"{_fmt_num(cond.porog)}…{_fmt_num(cond.porog2)}"
        )
    if cond.op == "eq":
        return f"{cond.label} = {actual}"
    if cond.op == "neq":
        return f"{cond.label} = {actual} (не «{cond.value}»)"
    return cond.label


def _fmt_actual(actual, cond) -> str:
    if cond.prop == "izmenenieZaDen":
        return _fmt_num(actual, signed=True)
    return _fmt_num(actual)


def _fmt_threshold(value, cond) -> str:
    if cond.prop == "izmenenieZaDen":
        return _fmt_num(value, signed=True)
    return _fmt_num(value)


def _confidence_text(label, value) -> str:
    return f"{label} ({_fmt_num(value, decimals=2)})"


def _codes(matches, group) -> str:
    picked = [
        match.rule.code
        for match in matches
        if match.rule.effect == "napravlenie" and match.rule.group == group
    ]
    return ", ".join(picked)


def _fmt_weight(value) -> str:
    return _fmt_num(value)


def _fmt_num(value, signed=False, decimals=None) -> str:
    number = float(value)
    if decimals is not None:
        text = f"{number:.{decimals}f}"
    elif abs(number - round(number)) < 1e-9:
        text = str(int(round(number)))
    else:
        text = f"{number:.4f}".rstrip("0").rstrip(".")
    text = text.replace(".", ",")
    if signed and number > 0 and not text.startswith("+"):
        text = "+" + text
    return text


def _rule_number(code: str) -> int:
    digits = "".join(ch for ch in code if ch.isdigit())
    return int(digits or 0)
