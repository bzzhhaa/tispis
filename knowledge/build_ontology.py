"""Сборка OWL-базы знаний экспертной системы прогноза USD/BYN.

Классы и свойства предметной области взяты из лабораторной работы 3.
Правила R1–R15 — из лабораторной работы 2.

Веса (в лабораторных явных чисел нет, они нужны, чтобы выбрать
направление «с наибольшим весом» из постановки лабораторной 1):
- 2 — правило прямо задаёт направление (R1, R2, R3, R6, R7);
- 1 — риск или фон (R4, R5, R8, R9, R10, R11).

Уверенность по суммарному весу победившей стороны:
- меньше 2 → низкая (0,40);
- от 2 до 4, не включая 4 → средняя (0,60);
- 4 и больше → высокая (0,80).
R12 понижает эту ступень на одну.

R15 уточнён отдельно: «держать» при средней уверенности,
«готовить покупку/продажу» только при высокой.
"""

from pathlib import Path

from owlready2 import DataProperty, FunctionalProperty, ObjectProperty, Thing, get_ontology

ONTOLOGY_IRI = "http://www.semanticweb.org/tispis/valuta#"
OUT_PATH = Path(__file__).resolve().parent / "valuta_ontology.owl"

RULES = [
    {
        "code": "R1",
        "weight": 2,
        "group": "rost",
        "effect": "napravlenie",
        "effect_text": "направление: рост",
        "comment": "ЕСЛИ изменение за день > +0.4% И тренд = рост ТО направление = рост.",
        "conditions": [
            {"prop": "izmenenieZaDen", "op": "gt", "porog": 0.4, "label": "изменение за день", "unit": "%"},
            {"prop": "trend5dney", "op": "eq", "value": "рост", "label": "тренд 5 дней"},
        ],
    },
    {
        "code": "R2",
        "weight": 2,
        "group": "snizhenie",
        "effect": "napravlenie",
        "effect_text": "направление: снижение",
        "comment": "ЕСЛИ изменение за день < −0.4% И тренд = снижение ТО направление = снижение.",
        "conditions": [
            {"prop": "izmenenieZaDen", "op": "lt", "porog": -0.4, "label": "изменение за день", "unit": "%"},
            {"prop": "trend5dney", "op": "eq", "value": "снижение", "label": "тренд 5 дней"},
        ],
    },
    {
        "code": "R3",
        "weight": 2,
        "group": "bokovik",
        "effect": "napravlenie",
        "effect_text": "направление: боковой тренд",
        "comment": "ЕСЛИ |изменение| < 0.15% И RSI от 45 до 55 ТО направление = боковик.",
        "conditions": [
            {"prop": "izmenenieZaDen", "op": "abs_lt", "porog": 0.15, "label": "изменение за день", "unit": "%"},
            {"prop": "znachenieRSI", "op": "between", "porog": 45, "porog2": 55, "label": "RSI (14)"},
        ],
    },
    {
        "code": "R4",
        "weight": 1,
        "group": "snizhenie",
        "effect": "napravlenie",
        "effect_text": "риск снижения (перекупленность)",
        "comment": "ЕСЛИ RSI > 70 ТО риск снижения (перекупленность).",
        "conditions": [
            {"prop": "znachenieRSI", "op": "gt", "porog": 70, "label": "RSI (14)"},
        ],
    },
    {
        "code": "R5",
        "weight": 1,
        "group": "rost",
        "effect": "napravlenie",
        "effect_text": "риск роста (перепроданность)",
        "comment": "ЕСЛИ RSI < 30 ТО риск роста (перепроданность).",
        "conditions": [
            {"prop": "znachenieRSI", "op": "lt", "porog": 30, "label": "RSI (14)"},
        ],
    },
    {
        "code": "R6",
        "weight": 2,
        "group": "rost",
        "effect": "napravlenie",
        "effect_text": "направление: рост",
        "floor": "средняя",
        "comment": "ЕСЛИ тренд = рост И RSI < 70 И объём = выше ТО направление = рост, уверенность средняя/высокая.",
        "conditions": [
            {"prop": "trend5dney", "op": "eq", "value": "рост", "label": "тренд 5 дней"},
            {"prop": "znachenieRSI", "op": "lt", "porog": 70, "label": "RSI (14)"},
            {"prop": "obyom", "op": "eq", "value": "выше", "label": "объём торгов"},
        ],
    },
    {
        "code": "R7",
        "weight": 2,
        "group": "snizhenie",
        "effect": "napravlenie",
        "effect_text": "направление: снижение",
        "floor": "средняя",
        "comment": "ЕСЛИ тренд = снижение И RSI > 30 И объём = выше ТО направление = снижение, уверенность средняя/высокая.",
        "conditions": [
            {"prop": "trend5dney", "op": "eq", "value": "снижение", "label": "тренд 5 дней"},
            {"prop": "znachenieRSI", "op": "gt", "porog": 30, "label": "RSI (14)"},
            {"prop": "obyom", "op": "eq", "value": "выше", "label": "объём торгов"},
        ],
    },
    {
        "code": "R8",
        "weight": 1,
        "group": "snizhenie",
        "effect": "napravlenie",
        "effect_text": "давление на USD/BYN вниз",
        "comment": "ЕСЛИ ставку повысили ТО давление на USD/BYN вниз (поддержка рубля).",
        "conditions": [
            {"prop": "resheniePoStavke", "op": "eq", "value": "повысили", "label": "решение по ставке НБ"},
        ],
    },
    {
        "code": "R9",
        "weight": 1,
        "group": "rost",
        "effect": "napravlenie",
        "effect_text": "давление на USD/BYN вверх",
        "comment": "ЕСЛИ ставку снизили ТО давление на USD/BYN вверх.",
        "conditions": [
            {"prop": "resheniePoStavke", "op": "eq", "value": "снизили", "label": "решение по ставке НБ"},
        ],
    },
    {
        "code": "R10",
        "weight": 1,
        "group": "rost",
        "effect": "napravlenie",
        "effect_text": "сценарий роста USD/BYN",
        "comment": "ЕСЛИ новостной фон = негатив (risk-off) ТО усиливается сценарий роста USD/BYN.",
        "conditions": [
            {"prop": "novostnoyFon", "op": "eq", "value": "негатив", "label": "новостной фон"},
        ],
    },
    {
        "code": "R11",
        "weight": 1,
        "group": "snizhenie",
        "effect": "napravlenie",
        "effect_text": "ослабление доллара",
        "comment": "ЕСЛИ новостной фон = позитив И тренд ≠ снижение ТО вероятнее стабильность или ослабление доллара.",
        "conditions": [
            {"prop": "novostnoyFon", "op": "eq", "value": "позитив", "label": "новостной фон"},
            {"prop": "trend5dney", "op": "neq", "value": "снижение", "label": "тренд 5 дней"},
        ],
    },
    {
        "code": "R12",
        "weight": 0,
        "group": "",
        "effect": "ponizit_uverennost",
        "effect_text": "понизить уверенность на одну ступень",
        "comment": "ЕСЛИ волатильность = высокая ТО понизить уверенность любого направления на одну ступень.",
        "conditions": [
            {"prop": "volatilnost", "op": "eq", "value": "высокая", "label": "волатильность"},
        ],
    },
    {
        "code": "R13",
        "weight": 0,
        "group": "",
        "effect": "neustoychivo",
        "effect_text": "движение неустойчиво, рекомендация: не входить",
        "comment": "ЕСЛИ объём = ниже И |изменение| > 0.5% ТО движение считать неустойчивым, рекомендация = не входить.",
        "conditions": [
            {"prop": "obyom", "op": "eq", "value": "ниже", "label": "объём торгов"},
            {"prop": "izmenenieZaDen", "op": "abs_gt", "porog": 0.5, "label": "изменение за день", "unit": "%"},
        ],
    },
    {
        "code": "R14",
        "weight": 0,
        "group": "",
        "effect": "konflikt",
        "effect_text": "направление: боковой тренд, рекомендация: не входить",
        "comment": "ЕСЛИ правила роста и снижения сработали одновременно ТО направление = боковик, рекомендация = не входить.",
        "conditions": [],
    },
    {
        "code": "R15",
        "weight": 0,
        "group": "",
        "effect": "rekomendaciya",
        "effect_text": "сформировать рекомендацию по направлению и уверенности",
        "comment": (
            "Уточнение к R15: при высокой уверенности рост → готовить покупку, "
            "снижение → готовить продажу; при средней уверенности → держать; "
            "при низкой уверенности, боковом тренде, конфликте R14 или неустойчивости R13 → не входить."
        ),
        "conditions": [],
    },
]

OPTIONS = {
    "trend5dney": ["рост", "снижение", "боковик"],
    "volatilnost": ["низкая", "средняя", "высокая"],
    "obyom": ["ниже", "норма", "выше"],
    "resheniePoStavke": ["повысили", "без изменений", "снизили"],
    "novostnoyFon": ["позитив", "нейтральный", "негатив"],
}


def build():
    onto = get_ontology(ONTOLOGY_IRI)
    with onto:
        class ValutnayaPara(Thing):
            pass

        class TorgovayaSessiya(Thing):
            pass

        class Pokazatel(Thing):
            pass

        class Kotirovka(Pokazatel):
            pass

        class TehnicheskayaKartina(Pokazatel):
            pass

        class FundamentalnyFon(Pokazatel):
            pass

        class Prognoz(Thing):
            pass

        class Rost(Prognoz):
            pass

        class Snizhenie(Prognoz):
            pass

        class Bokovik(Prognoz):
            pass

        class Uverennost(Thing):
            pass

        class Nizkaya(Uverennost):
            pass

        class Srednyaya(Uverennost):
            pass

        class Vysokaya(Uverennost):
            pass

        class Rekomendaciya(Thing):
            pass

        class NeVhodit(Rekomendaciya):
            pass

        class Derzhat(Rekomendaciya):
            pass

        class GotovitPokupku(Rekomendaciya):
            pass

        class GotovitProdazhu(Rekomendaciya):
            pass

        class Polzovatel(Thing):
            pass

        class ChastnyInvestor(Polzovatel):
            pass

        class StazherAnalitik(Polzovatel):
            pass

        class Pravilo(Thing):
            pass

        class Uslovie(Thing):
            pass

        class DopustimoeZnachenie(Thing):
            pass

        class ParametryVyvod(Thing):
            pass

        class StrokaPoyasneniya(Thing):
            pass

        class imeetSessiyu(ObjectProperty):
            domain = [ValutnayaPara]
            range = [TorgovayaSessiya]

        class imeetPokazatel(ObjectProperty):
            domain = [TorgovayaSessiya]
            range = [Pokazatel]

        class imeetPrognoz(ObjectProperty, FunctionalProperty):
            domain = [TorgovayaSessiya]
            range = [Prognoz]

        class imeetUverennost(ObjectProperty, FunctionalProperty):
            domain = [Prognoz]
            range = [Uverennost]

        class imeetRekomendaciyu(ObjectProperty, FunctionalProperty):
            domain = [Prognoz]
            range = [Rekomendaciya]

        class vvoditDannye(ObjectProperty):
            domain = [Polzovatel]
            range = [TorgovayaSessiya]

        class imeetUslovie(ObjectProperty):
            domain = [Pravilo]
            range = [Uslovie]

        class osnovanNaPravile(ObjectProperty):
            domain = [Prognoz]
            range = [Pravilo]

        class imeetStroku(ObjectProperty):
            domain = [Prognoz]
            range = [StrokaPoyasneniya]

        class kodPary(DataProperty, FunctionalProperty):
            domain = [ValutnayaPara]
            range = [str]

        class znachenieKursa(DataProperty, FunctionalProperty):
            domain = [Kotirovka]
            range = [float]

        class izmenenieZaDen(DataProperty, FunctionalProperty):
            domain = [Kotirovka]
            range = [float]

        class znachenieRSI(DataProperty, FunctionalProperty):
            domain = [TehnicheskayaKartina]
            range = [float]

        class trend5dney(DataProperty, FunctionalProperty):
            domain = [TehnicheskayaKartina]
            range = [str]

        class obyom(DataProperty, FunctionalProperty):
            domain = [TehnicheskayaKartina]
            range = [str]

        class volatilnost(DataProperty, FunctionalProperty):
            domain = [TehnicheskayaKartina]
            range = [str]

        class resheniePoStavke(DataProperty, FunctionalProperty):
            domain = [FundamentalnyFon]
            range = [str]

        class novostnoyFon(DataProperty, FunctionalProperty):
            domain = [FundamentalnyFon]
            range = [str]

        class uverennostChislo(DataProperty, FunctionalProperty):
            domain = [Prognoz]
            range = [float]

        class kodPravila(DataProperty, FunctionalProperty):
            domain = [Pravilo]
            range = [str]

        class ves(DataProperty, FunctionalProperty):
            domain = [Pravilo]
            range = [float]

        class gruppaNapravleniya(DataProperty, FunctionalProperty):
            domain = [Pravilo]
            range = [str]

        class effektKod(DataProperty, FunctionalProperty):
            domain = [Pravilo]
            range = [str]

        class tekstEffekta(DataProperty, FunctionalProperty):
            domain = [Pravilo]
            range = [str]

        class neNizhe(DataProperty, FunctionalProperty):
            domain = [Pravilo]
            range = [str]

        class poryadok(DataProperty, FunctionalProperty):
            domain = [Pravilo]
            range = [int]

        class imyaPokazatelya(DataProperty, FunctionalProperty):
            domain = [Uslovie]
            range = [str]

        class operator(DataProperty, FunctionalProperty):
            domain = [Uslovie]
            range = [str]

        class porog(DataProperty, FunctionalProperty):
            domain = [Uslovie]
            range = [float]

        class porog2(DataProperty, FunctionalProperty):
            domain = [Uslovie]
            range = [float]

        class znachenieStroka(DataProperty, FunctionalProperty):
            domain = [Uslovie]
            range = [str]

        class podpis(DataProperty, FunctionalProperty):
            domain = [Uslovie]
            range = [str]

        class edinica(DataProperty, FunctionalProperty):
            domain = [Uslovie]
            range = [str]

        class poryadokUsloviya(DataProperty, FunctionalProperty):
            domain = [Uslovie]
            range = [int]

        class naimenovanie(DataProperty, FunctionalProperty):
            domain = [Thing]
            range = [str]

        class kodNapravleniya(DataProperty, FunctionalProperty):
            domain = [Prognoz]
            range = [str]

        class naimenovanieNapravleniya(DataProperty, FunctionalProperty):
            domain = [Prognoz]
            range = [str]

        class uverennostTekst(DataProperty, FunctionalProperty):
            domain = [Prognoz]
            range = [str]

        class tekstItoga(DataProperty, FunctionalProperty):
            domain = [Prognoz]
            range = [str]

        class nedostatochno(DataProperty, FunctionalProperty):
            domain = [Prognoz]
            range = [str]

        class nomer(DataProperty, FunctionalProperty):
            domain = [StrokaPoyasneniya]
            range = [int]

        class kodPravilaStroki(DataProperty, FunctionalProperty):
            domain = [StrokaPoyasneniya]
            range = [str]

        class tekstUsloviya(DataProperty, FunctionalProperty):
            domain = [StrokaPoyasneniya]
            range = [str]

        class tekstEffektaStroki(DataProperty, FunctionalProperty):
            domain = [StrokaPoyasneniya]
            range = [str]

        class pokazatelFormy(DataProperty, FunctionalProperty):
            domain = [DopustimoeZnachenie]
            range = [str]

        class poryadokZnachenie(DataProperty, FunctionalProperty):
            domain = [DopustimoeZnachenie]
            range = [int]

        class porogSredney(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [float]

        class porogVysokoy(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [float]

        class chisloNizkaya(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [float]

        class chisloSrednyaya(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [float]

        class chisloVysokaya(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [float]

        class minIzmenenie(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [float]

        class maxIzmenenie(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [float]

        class minRSI(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [float]

        class maxRSI(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [float]

        class podpisRost(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [str]

        class podpisSnizhenie(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [str]

        class podpisBokovik(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [str]

        class tekstNedostatochno(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [str]

        class tekstBezUverennosti(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [str]

        class rekomendaciyaVysokayaRost(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [str]

        class rekomendaciyaVysokayaSnizhenie(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [str]

        class rekomendaciyaSrednyaya(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [str]

        class rekomendaciyaNeVhodit(DataProperty, FunctionalProperty):
            domain = [ParametryVyvod]
            range = [str]

        imeetSessiyu.comment = ["у пары есть день"]
        imeetPokazatel.comment = ["у дня есть входы"]
        imeetPrognoz.comment = ["у дня есть вывод"]
        imeetUverennost.comment = ["насколько уверены"]
        imeetRekomendaciyu.comment = ["что делать"]
        vvoditDannye.comment = ["кто ввёл сессию"]

        Rost.label = ["рост"]
        Snizhenie.label = ["снижение"]
        Bokovik.label = ["боковой тренд"]

        for prop_name, values in OPTIONS.items():
            for index, value in enumerate(values, start=1):
                DopustimoeZnachenie(
                    f"Znachenie_{prop_name}_{index}",
                    pokazatelFormy=prop_name,
                    znachenieStroka=value,
                    poryadokZnachenie=index,
                )

        for index, spec in enumerate(RULES, start=1):
            rule = Pravilo(
                f"Pravilo_{spec['code']}",
                kodPravila=spec["code"],
                ves=float(spec["weight"]),
                gruppaNapravleniya=spec["group"],
                effektKod=spec["effect"],
                tekstEffekta=spec["effect_text"],
                poryadok=index,
            )
            rule.comment = [spec["comment"]]
            if spec.get("floor"):
                rule.neNizhe = spec["floor"]
            conditions = []
            for cond_index, cond in enumerate(spec["conditions"], start=1):
                kwargs = {
                    "imyaPokazatelya": cond["prop"],
                    "operator": cond["op"],
                    "podpis": cond["label"],
                    "poryadokUsloviya": cond_index,
                }
                if "porog" in cond:
                    kwargs["porog"] = float(cond["porog"])
                if "porog2" in cond:
                    kwargs["porog2"] = float(cond["porog2"])
                if "value" in cond:
                    kwargs["znachenieStroka"] = cond["value"]
                if cond.get("unit"):
                    kwargs["edinica"] = cond["unit"]
                conditions.append(Uslovie(f"Uslovie_{spec['code']}_{cond_index}", **kwargs))
            if conditions:
                rule.imeetUslovie = conditions

        ParametryVyvod(
            "ParametryPoUmolchaniyu",
            porogSredney=2.0,
            porogVysokoy=4.0,
            chisloNizkaya=0.40,
            chisloSrednyaya=0.60,
            chisloVysokaya=0.80,
            minIzmenenie=-10.0,
            maxIzmenenie=10.0,
            minRSI=0.0,
            maxRSI=100.0,
            podpisRost="рост",
            podpisSnizhenie="снижение",
            podpisBokovik="боковой тренд",
            tekstNedostatochno="неопределённость: недостаточно данных",
            tekstBezUverennosti="не оценивается",
            rekomendaciyaVysokayaRost="готовить покупку",
            rekomendaciyaVysokayaSnizhenie="готовить продажу",
            rekomendaciyaSrednyaya="держать",
            rekomendaciyaNeVhodit="не входить",
        )

        para = ValutnayaPara("Para_USD_BYN", kodPary="USD/BYN")
        investor = ChastnyInvestor("Investor_01")
        StazherAnalitik("Stazher_01")
        session = TorgovayaSessiya("Sessiya_Rost_01")
        kotirovka = Kotirovka("Kotirovka_Primer", znachenieKursa=3.25, izmenenieZaDen=0.6)
        tehnika = TehnicheskayaKartina(
            "Tehnika_Primer",
            znachenieRSI=55,
            trend5dney="рост",
            obyom="выше",
            volatilnost="средняя",
        )
        fon = FundamentalnyFon(
            "Fon_Primer",
            resheniePoStavke="без изменений",
            novostnoyFon="нейтральный",
        )
        para.imeetSessiyu = [session]
        session.imeetPokazatel = [kotirovka, tehnika, fon]
        investor.vvoditDannye = [session]

    onto.save(file=str(OUT_PATH), format="rdfxml")
    print(f"Сохранено {OUT_PATH}")
    print(f"Правил: {len(RULES)}")


if __name__ == "__main__":
    build()
