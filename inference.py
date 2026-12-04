from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from uuid import uuid4

from owlready2 import World, destroy_entity

from explanation import explain

OWL_PATH = Path(__file__).resolve().parent / "knowledge" / "valuta_ontology.owl"

GROUPS = ("rost", "snizhenie", "bokovik")
RANK = {"низкая": 0, "средняя": 1, "высокая": 2}
DIRECTION_CLASS = {"rost": "Rost", "snizhenie": "Snizhenie", "bokovik": "Bokovik"}
CONFIDENCE_CLASS = {"низкая": "Nizkaya", "средняя": "Srednyaya", "высокая": "Vysokaya"}
RECOMMENDATION_CLASS = {
    "не входить": "NeVhodit",
    "держать": "Derzhat",
    "готовить покупку": "GotovitPokupku",
    "готовить продажу": "GotovitProdazhu",
}
FORM_TO_PROPERTY = {
    "trend": "trend5dney",
    "volatilnost": "volatilnost",
    "obyom": "obyom",
    "stavka": "resheniePoStavke",
    "novosti": "novostnoyFon",
}


class InputError(Exception):
    pass


@dataclass
class Condition:
    prop: str
    op: str
    porog: float | None
    porog2: float | None
    value: str | None
    label: str
    unit: str
    order: int


@dataclass
class Rule:
    code: str
    order: int
    weight: float
    group: str
    effect: str
    effect_text: str
    floor: str | None
    entity: object
    conditions: list[Condition] = field(default_factory=list)


@dataclass
class Match:
    rule: Rule


@dataclass
class Params:
    porog_sredney: float
    porog_vysokoy: float
    confidence_value: dict
    labels: dict
    rec_high_rost: str
    rec_high_snizhenie: str
    rec_mid: str
    rec_stop: str
    text_insufficient: str
    text_no_confidence: str
    min_change: float
    max_change: float
    min_rsi: float
    max_rsi: float
    options: dict


class InferenceEngine:
    def __init__(self, owl_path: Path | None = None):
        path = Path(owl_path or OWL_PATH)
        if not path.is_file():
            raise FileNotFoundError(
                f"Не найден файл базы знаний {path}. Сначала выполните knowledge/build_ontology.py."
            )
        self.world = World()
        self.onto = self.world.get_ontology(path.as_uri()).load()
        self.prefix = f"PREFIX v: <{self.onto.base_iri}>\n"
        self._lock = Lock()
        self.params = self._load_params()
        self._rules_by_code: dict[str, Rule] = {}
        self._token = ""

    def input_schema(self) -> dict[str, list[str]]:
        return {
            form_name: list(self.params.options[prop])
            for form_name, prop in FORM_TO_PROPERTY.items()
        }

    def input_limits(self) -> dict[str, float]:
        return {
            "change_min": self.params.min_change,
            "change_max": self.params.max_change,
            "rsi_min": self.params.min_rsi,
            "rsi_max": self.params.max_rsi,
        }

    def rule_count(self) -> int:
        rows = self._sparql(
            """
            SELECT (COUNT(?rule) AS ?n)
            WHERE { ?rule a v:Pravilo . }
            """
        )
        return int(rows[0][0])

    def run_diagnosis(self, raw: dict) -> "Diagnosis":
        facts = self._validate(raw)
        with self._lock:
            self._token = uuid4().hex[:10]
            try:
                self._assert_facts(facts)
                stored = self._read_facts()
                self._check_roundtrip(facts, stored)
                rules = self._load_rules()
                self._rules_by_code = {rule.code: rule for rule in rules}
                diagnosis = self._infer(rules, stored)
                self._write_diagnosis(diagnosis)
                return self._read_diagnosis()
            finally:
                self._wipe()

    def _infer(self, rules, facts):
        matches = []
        for rule in rules:
            if rule.effect in {"konflikt", "rekomendaciya"} or not rule.conditions:
                continue
            if all(_holds(cond, facts) for cond in rule.conditions):
                matches.append(Match(rule))

        by_group = {group: [] for group in GROUPS}
        for match in matches:
            if match.rule.effect == "napravlenie" and match.rule.group in by_group:
                by_group[match.rule.group].append(match)
        scores = {group: sum(match.rule.weight for match in items) for group, items in by_group.items()}
        r12 = any(match.rule.effect == "ponizit_uverennost" for match in matches)
        r13 = any(match.rule.effect == "neustoychivo" for match in matches)

        outcome = {
            "conflict": False,
            "tie": False,
            "insufficient": False,
            "direction_key": None,
            "confidence_before": None,
            "confidence_after": None,
            "winning_weight": 0,
            "r12": r12,
            "r13": r13,
            "recommendation": self.params.rec_stop,
            "recommendation_before_r13": self.params.rec_stop,
        }

        if by_group["rost"] and by_group["snizhenie"]:
            outcome["conflict"] = True
            outcome["direction_key"] = "bokovik"
            outcome["confidence_before"] = "низкая"
        elif not any(by_group.values()):
            outcome["insufficient"] = True
        else:
            best = max(scores.values())
            leaders = [group for group, score in scores.items() if score == best and score > 0]
            outcome["winning_weight"] = best
            if len(leaders) > 1:
                outcome["tie"] = True
                outcome["direction_key"] = "bokovik"
                outcome["confidence_before"] = "низкая"
            else:
                direction = leaders[0]
                outcome["direction_key"] = direction
                level = _level_from_weight(best, self.params)
                for match in by_group[direction]:
                    if match.rule.floor:
                        level = _raise_to(level, match.rule.floor)
                outcome["confidence_before"] = level

        if outcome["confidence_before"]:
            after = outcome["confidence_before"]
            if r12:
                after = _lower(after)
            outcome["confidence_after"] = after
            recommendation = self._recommendation(outcome["direction_key"], after)
        else:
            recommendation = self.params.rec_stop

        outcome["recommendation_before_r13"] = recommendation
        if r13 or outcome["conflict"]:
            recommendation = self.params.rec_stop
        outcome["recommendation"] = recommendation
        return explain(matches, facts, scores, self.params, outcome)

    def _recommendation(self, direction_key, confidence) -> str:
        if direction_key == "bokovik" or confidence == "низкая":
            return self.params.rec_stop
        if confidence == "средняя":
            return self.params.rec_mid
        if confidence == "высокая" and direction_key == "rost":
            return self.params.rec_high_rost
        if confidence == "высокая" and direction_key == "snizhenie":
            return self.params.rec_high_snizhenie
        return self.params.rec_stop

    def _validate(self, raw: dict) -> dict:
        try:
            kurs = _parse_number(raw.get("kurs"))
            change = _parse_number(raw.get("izmenenie"))
            rsi = _parse_number(raw.get("rsi"))
        except (TypeError, ValueError):
            raise InputError from None
        if kurs <= 0:
            raise InputError
        if not (self.params.min_change <= change <= self.params.max_change):
            raise InputError
        if not (self.params.min_rsi <= rsi <= self.params.max_rsi):
            raise InputError

        selected = {}
        for form_name, prop in FORM_TO_PROPERTY.items():
            value = (raw.get(form_name) or "").strip()
            if value not in self.params.options[prop]:
                raise InputError
            selected[prop] = value
        return {
            "znachenieKursa": kurs,
            "izmenenieZaDen": change,
            "znachenieRSI": rsi,
            **selected,
        }

    def _nid(self, suffix: str) -> str:
        return f"Zapros_{self._token}_{suffix}"

    def _iri(self, suffix: str) -> str:
        return f"<{self.onto.base_iri}{self._nid(suffix)}>"

    def _assert_facts(self, facts: dict):
        session = self.onto.TorgovayaSessiya(self._nid("Sessiya"))
        kotirovka = self.onto.Kotirovka(
            self._nid("Kotirovka"),
            znachenieKursa=facts["znachenieKursa"],
            izmenenieZaDen=facts["izmenenieZaDen"],
        )
        tehnika = self.onto.TehnicheskayaKartina(
            self._nid("Tehnika"),
            znachenieRSI=facts["znachenieRSI"],
            trend5dney=facts["trend5dney"],
            obyom=facts["obyom"],
            volatilnost=facts["volatilnost"],
        )
        fon = self.onto.FundamentalnyFon(
            self._nid("Fon"),
            resheniePoStavke=facts["resheniePoStavke"],
            novostnoyFon=facts["novostnoyFon"],
        )
        session.imeetPokazatel = [kotirovka, tehnika, fon]

    def _read_facts(self) -> dict:
        session = self._iri("Sessiya")
        rows = self._sparql(
            f"""
            SELECT ?kurs ?delta ?rsi ?trend ?vol ?obyom ?stavka ?news
            WHERE {{
              {session} v:imeetPokazatel ?p .
              OPTIONAL {{ ?p v:znachenieKursa ?kurs }}
              OPTIONAL {{ ?p v:izmenenieZaDen ?delta }}
              OPTIONAL {{ ?p v:znachenieRSI ?rsi }}
              OPTIONAL {{ ?p v:trend5dney ?trend }}
              OPTIONAL {{ ?p v:volatilnost ?vol }}
              OPTIONAL {{ ?p v:obyom ?obyom }}
              OPTIONAL {{ ?p v:resheniePoStavke ?stavka }}
              OPTIONAL {{ ?p v:novostnoyFon ?news }}
            }}
            """
        )
        merged = {}
        keys = [
            "znachenieKursa",
            "izmenenieZaDen",
            "znachenieRSI",
            "trend5dney",
            "volatilnost",
            "obyom",
            "resheniePoStavke",
            "novostnoyFon",
        ]
        for row in rows:
            for key, value in zip(keys, row):
                if value is not None and value != "":
                    merged[key] = value
        return merged

    def _check_roundtrip(self, expected: dict, actual: dict):
        for key, value in expected.items():
            if key not in actual:
                raise RuntimeError(f"В онтологию не записалось поле {key}")
            if isinstance(value, float):
                if abs(float(actual[key]) - value) > 1e-6:
                    raise RuntimeError(f"Поле {key} прочитано иначе, чем записано")
            elif str(actual[key]) != value:
                raise RuntimeError(f"Поле {key} прочитано иначе, чем записано")

    def _load_rules(self) -> list[Rule]:
        rule_rows = self._sparql(
            """
            SELECT ?rule ?kod ?ves ?eff ?grp ?floor ?etext ?ord
            WHERE {
              ?rule a v:Pravilo .
              ?rule v:kodPravila ?kod .
              ?rule v:ves ?ves .
              ?rule v:effektKod ?eff .
              ?rule v:tekstEffekta ?etext .
              ?rule v:poryadok ?ord .
              OPTIONAL { ?rule v:gruppaNapravleniya ?grp }
              OPTIONAL { ?rule v:neNizhe ?floor }
            }
            """
        )
        rules = {}
        for entity, code, weight, effect, group, floor, effect_text, order in rule_rows:
            rules[str(code)] = Rule(
                code=str(code),
                order=int(order),
                weight=float(weight),
                group=str(group or ""),
                effect=str(effect),
                effect_text=str(effect_text),
                floor=str(floor) if floor else None,
                entity=entity,
            )
        cond_rows = self._sparql(
            """
            SELECT ?kod ?op ?prop ?porog ?porog2 ?val ?label ?unit ?ord
            WHERE {
              ?rule a v:Pravilo .
              ?rule v:kodPravila ?kod .
              ?rule v:imeetUslovie ?u .
              ?u v:operator ?op .
              ?u v:imyaPokazatelya ?prop .
              ?u v:podpis ?label .
              ?u v:poryadokUsloviya ?ord .
              OPTIONAL { ?u v:porog ?porog }
              OPTIONAL { ?u v:porog2 ?porog2 }
              OPTIONAL { ?u v:znachenieStroka ?val }
              OPTIONAL { ?u v:edinica ?unit }
            }
            """
        )
        for code, op, prop, porog, porog2, value, label, unit, order in cond_rows:
            rules[str(code)].conditions.append(
                Condition(
                    prop=str(prop),
                    op=str(op),
                    porog=None if porog is None else float(porog),
                    porog2=None if porog2 is None else float(porog2),
                    value=None if value is None else str(value),
                    label=str(label),
                    unit="" if unit is None else str(unit),
                    order=int(order),
                )
            )
        loaded = list(rules.values())
        for rule in loaded:
            rule.conditions.sort(key=lambda cond: cond.order)
        loaded.sort(key=lambda rule: rule.order)
        return loaded

    def _load_params(self) -> Params:
        row = self._sparql(
            """
            SELECT ?sred ?vys ?nizkoe ?srednee ?vysokoe ?minD ?maxD ?minR ?maxR
                   ?rost ?snizhenie ?bokovik ?net ?bez ?pokupka ?prodazha ?derzhat ?stop
            WHERE {
              ?p a v:ParametryVyvod .
              ?p v:porogSredney ?sred .
              ?p v:porogVysokoy ?vys .
              ?p v:chisloNizkaya ?nizkoe .
              ?p v:chisloSrednyaya ?srednee .
              ?p v:chisloVysokaya ?vysokoe .
              ?p v:minIzmenenie ?minD .
              ?p v:maxIzmenenie ?maxD .
              ?p v:minRSI ?minR .
              ?p v:maxRSI ?maxR .
              ?p v:podpisRost ?rost .
              ?p v:podpisSnizhenie ?snizhenie .
              ?p v:podpisBokovik ?bokovik .
              ?p v:tekstNedostatochno ?net .
              ?p v:tekstBezUverennosti ?bez .
              ?p v:rekomendaciyaVysokayaRost ?pokupka .
              ?p v:rekomendaciyaVysokayaSnizhenie ?prodazha .
              ?p v:rekomendaciyaSrednyaya ?derzhat .
              ?p v:rekomendaciyaNeVhodit ?stop .
            }
            """
        )[0]
        (
            sred, vys, nizkoe, srednee, vysokoe, min_d, max_d, min_r, max_r,
            rost, snizhenie, bokovik, net, bez, pokupka, prodazha, derzhat, stop,
        ) = row
        options = {prop: [] for prop in FORM_TO_PROPERTY.values()}
        option_rows = self._sparql(
            """
            SELECT ?prop ?val ?ord
            WHERE {
              ?z a v:DopustimoeZnachenie .
              ?z v:pokazatelFormy ?prop .
              ?z v:znachenieStroka ?val .
              ?z v:poryadokZnachenie ?ord .
            }
            """
        )
        grouped = {prop: [] for prop in options}
        for prop, value, order in option_rows:
            grouped[str(prop)].append((int(order), str(value)))
        for prop, pairs in grouped.items():
            options[prop] = [value for _, value in sorted(pairs)]
        return Params(
            porog_sredney=float(sred),
            porog_vysokoy=float(vys),
            confidence_value={
                "низкая": float(nizkoe),
                "средняя": float(srednee),
                "высокая": float(vysokoe),
            },
            labels={"rost": str(rost), "snizhenie": str(snizhenie), "bokovik": str(bokovik)},
            rec_high_rost=str(pokupka),
            rec_high_snizhenie=str(prodazha),
            rec_mid=str(derzhat),
            rec_stop=str(stop),
            text_insufficient=str(net),
            text_no_confidence=str(bez),
            min_change=float(min_d),
            max_change=float(max_d),
            min_rsi=float(min_r),
            max_rsi=float(max_r),
            options=options,
        )

    def _write_diagnosis(self, diagnosis):
        if diagnosis.direction_key in DIRECTION_CLASS:
            prog_cls = getattr(self.onto, DIRECTION_CLASS[diagnosis.direction_key])
        else:
            prog_cls = self.onto.Prognoz
        prog = prog_cls(
            self._nid("Prognoz"),
            kodNapravleniya=diagnosis.direction_key,
            naimenovanieNapravleniya=diagnosis.direction,
            uverennostTekst=diagnosis.confidence_text,
            tekstItoga=diagnosis.summary,
            nedostatochno="da" if diagnosis.insufficient else "net",
        )
        if diagnosis.confidence_label and diagnosis.confidence_value is not None:
            prog.uverennostChislo = float(diagnosis.confidence_value)
            conf_cls = getattr(self.onto, CONFIDENCE_CLASS[diagnosis.confidence_label])
            prog.imeetUverennost = conf_cls(
                self._nid("Uverennost"),
                naimenovanie=diagnosis.confidence_label,
            )
        rec_cls = getattr(self.onto, RECOMMENDATION_CLASS[diagnosis.recommendation])
        prog.imeetRekomendaciyu = rec_cls(
            self._nid("Rekomendaciya"),
            naimenovanie=diagnosis.recommendation,
        )
        lines = []
        linked = []
        for index, row in enumerate(diagnosis.rows, start=1):
            lines.append(
                self.onto.StrokaPoyasneniya(
                    self._nid(f"Stroka_{index}"),
                    nomer=index,
                    kodPravilaStroki=row.code,
                    tekstUsloviya=row.condition,
                    tekstEffektaStroki=row.effect,
                )
            )
            rule = self._rules_by_code.get(row.code)
            if rule is not None:
                linked.append(rule.entity)
        prog.imeetStroku = lines
        if linked:
            prog.osnovanNaPravile = linked
        getattr(self.onto, self._nid("Sessiya")).imeetPrognoz = prog

    def _read_diagnosis(self):
        from explanation import Diagnosis, ExplanationRow

        prog = self._iri("Prognoz")
        row = self._sparql(
            f"""
            SELECT ?napr ?kod ?confText ?itog ?flag ?rec ?confNum ?confName
            WHERE {{
              {prog} v:naimenovanieNapravleniya ?napr .
              {prog} v:kodNapravleniya ?kod .
              {prog} v:uverennostTekst ?confText .
              {prog} v:tekstItoga ?itog .
              {prog} v:nedostatochno ?flag .
              {prog} v:imeetRekomendaciyu ?r .
              ?r v:naimenovanie ?rec .
              OPTIONAL {{ {prog} v:uverennostChislo ?confNum }}
              OPTIONAL {{
                {prog} v:imeetUverennost ?u .
                ?u v:naimenovanie ?confName .
              }}
            }}
            """
        )[0]
        direction, key, conf_text, summary, flag, recommendation, conf_num, conf_name = row
        line_rows = self._sparql(
            f"""
            SELECT ?n ?kod ?usl ?eff
            WHERE {{
              {prog} v:imeetStroku ?s .
              ?s v:nomer ?n .
              ?s v:kodPravilaStroki ?kod .
              ?s v:tekstUsloviya ?usl .
              ?s v:tekstEffektaStroki ?eff .
            }}
            """
        )
        lines = [
            ExplanationRow(str(code), str(condition), str(effect))
            for _, code, condition, effect in sorted(line_rows, key=lambda item: int(item[0]))
        ]
        return Diagnosis(
            direction=str(direction),
            direction_key=str(key),
            confidence_label=None if conf_name is None else str(conf_name),
            confidence_value=None if conf_num is None else float(conf_num),
            confidence_text=str(conf_text),
            recommendation=str(recommendation),
            summary=str(summary),
            rows=lines,
            insufficient=str(flag) == "da",
        )

    def _wipe(self):
        prefix = f"Zapros_{self._token}_"
        pending = [ind for ind in list(self.onto.individuals()) if ind.name.startswith(prefix)]
        for ind in pending:
            destroy_entity(ind)

    def _sparql(self, body: str):
        return list(self.world.sparql(self.prefix + body))


def _holds(cond: Condition, facts: dict) -> bool:
    actual = facts[cond.prop]
    if cond.op == "gt":
        return float(actual) > cond.porog
    if cond.op == "lt":
        return float(actual) < cond.porog
    if cond.op == "abs_lt":
        return abs(float(actual)) < cond.porog
    if cond.op == "abs_gt":
        return abs(float(actual)) > cond.porog
    if cond.op == "between":
        return cond.porog <= float(actual) <= cond.porog2
    if cond.op == "eq":
        return str(actual) == cond.value
    if cond.op == "neq":
        return str(actual) != cond.value
    raise ValueError(f"Неизвестный оператор правила: {cond.op}")


def _parse_number(value) -> float:
    text = str(value).strip().replace(" ", "").replace(",", ".")
    if text.startswith("+"):
        text = text[1:]
    if not text:
        raise ValueError
    number = float(text)
    if number != number or number in {float("inf"), float("-inf")}:
        raise ValueError
    return number


def _level_from_weight(weight: float, params: Params) -> str:
    if weight >= params.porog_vysokoy:
        return "высокая"
    if weight >= params.porog_sredney:
        return "средняя"
    return "низкая"


def _raise_to(level: str, floor: str) -> str:
    if floor not in RANK:
        return level
    if RANK[level] < RANK[floor]:
        return floor
    return level


def _lower(level: str) -> str:
    order = ["низкая", "средняя", "высокая"]
    return order[max(0, RANK[level] - 1)]
