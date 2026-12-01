"""Synthetic demo data (fictional people & companies) so the app is explorable without API keys."""
from datetime import datetime, timedelta, timezone

from . import db

D = "gis-point.com"


def _p(name, email):
    return {"name": name, "email": email}


def _ago(days, hour=10):
    t = (datetime.now(timezone.utc) - timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _base(**kw):
    a = dict(title="", summary="", key_points=[], decisions=[], action_items=[], risks=[], open_questions=[],
             sentiment="neutral", effectiveness_score=7, could_be_async=False, async_reason="", scaling_up_zone="execution",
             sales=None, interview=None, huddle=None, one_on_one=None)
    a.update(kw)
    return a


def _due(days):
    return (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%d")


DEMO = [
    dict(id="demo:1", name="GIS-Point x NordRoad Survey", days=1, dur=2700, mtype="sales",
         people=[_p("CEO", f"ceo@{D}"), _p("Sales Lead", f"sales@{D}"), _p("Jan Novak", "jan@nordroad.example")],
         ext=["nordroad.example"],
         a=_base(title="NordRoad: оцифрування дорожньої мережі", sentiment="positive", effectiveness_score=9,
                 scaling_up_zone="cash",
                 summary="NordRoad шукає підрядника для оцифрування 1 200 км доріг (LiDAR → GIS-шари). Цікавить швидкість "
                         "і якість QA. Бюджет на рік погоджено, рішення — до кінця кварталу. Домовились про пілот на 50 км.",
                 key_points=["Обсяг 1 200 км, пілот 50 км", "Критично: QA і строки", "Конкурент — локальна студія"],
                 decisions=["Робимо платний пілот на 50 км"],
                 action_items=[{"text": "Надіслати пропозицію на пілот", "owner": "Sales Lead", "due": _due(2)},
                               {"text": "Підготувати приклад QA-звіту", "owner": "CEO", "due": _due(4)}],
                 risks=["Ціновий тиск від локального конкурента"],
                 sales={"company": "NordRoad Survey", "contacts": ["Jan Novak — Head of Data"],
                        "pains": ["Внутрішня команда не встигає обробляти LiDAR", "Нестабільна якість підрядників"],
                        "use_case": "Оцифрування LiDAR у GIS-шари + QA", "interest_level": "high",
                        "budget": "Річний бюджет погоджено", "timeline": "Рішення до кінця кварталу",
                        "decision_makers": ["Jan Novak", "CFO NordRoad"], "competitors": ["Локальна студія"],
                        "objections": ["Ціна вища за локальних"], "next_step": "Пропозиція на пілот за 2 дні",
                        "suggested_stage": "Proposal",
                        "crm_note": "Пілот 50 км з 1 200. Біль — якість і швидкість обробки LiDAR. Бюджет є, "
                                    "рішення до кінця кварталу. Конкурент — локальна студія, заперечення по ціні."})),
    dict(id="demo:2", name="Meeting GIS-Point | Terra Metrics", days=3, dur=1800, mtype="sales",
         people=[_p("CEO", f"ceo@{D}"), _p("Anna Berg", "anna@terrametrics.example")], ext=["terrametrics.example"],
         a=_base(title="Terra Metrics: партнерство по сенсорах", effectiveness_score=6, scaling_up_zone="strategy",
                 summary="Знайомство з виробником сенсорів. Обговорили партнерство: GIS-Point обробляє дані їхніх клієнтів. "
                         "Конкретики щодо обсягів немає, наступний крок не зафіксовано.",
                 key_points=["Можлива партнерська модель revenue share"], risks=["Немає наступного кроку з датою"],
                 open_questions=["Хто з їхнього боку приймає рішення?"],
                 action_items=[{"text": "Надіслати follow-up з кейсами", "owner": "CEO", "due": _due(-1)}],
                 sales={"company": "Terra Metrics", "contacts": ["Anna Berg — Partnerships"], "pains": ["Клієнти просять готові GIS-дані, а не сирі"],
                        "use_case": "Партнерство: обробка даних сенсорів", "interest_level": "medium", "budget": None,
                        "timeline": None, "decision_makers": [], "competitors": [], "objections": [],
                        "next_step": None, "suggested_stage": "Partner/Other",
                        "crm_note": "Партнер-виробник сенсорів. Інтерес середній, наступний крок не узгоджено."})),
    dict(id="demo:3", name="GIS-Point/ Final Interv/ Олена К./ Marketing Specialist", days=2, dur=3000, mtype="interview",
         people=[_p("CEO", f"ceo@{D}"), _p("HR", f"hr@{D}"), _p("Олена К.", "olena.k@gmail.com")], ext=["gmail.com"],
         a=_base(title="Фінальна співбесіда: Marketing Specialist", scaling_up_zone="people", effectiveness_score=8,
                 summary="Сильний досвід B2B-контенту та LinkedIn, слабше — performance-маркетинг. Мотивація висока, "
                         "очікування по зарплаті в межах бюджету.",
                 action_items=[{"text": "Зібрати референси з двох попередніх місць", "owner": "HR", "due": _due(3)}],
                 interview={"candidate": "Олена К.", "role": "Marketing Specialist",
                            "competencies": [{"name": "B2B контент", "score": 5, "evidence": "Вела блог SaaS-компанії, 3 кейси з лідами"},
                                             {"name": "Performance / аналітика", "score": 2, "evidence": "Не працювала з GA4 і бюджетами реклами"},
                                             {"name": "Самостійність", "score": 4, "evidence": "Сама запускала кампанії без керівника"},
                                             {"name": "Англійська", "score": 4, "evidence": "Вільно відповідала англійською"}],
                            "strengths": ["Пише сильно", "Розуміє B2B-цикл"], "concerns": ["Немає досвіду з платним трафіком"],
                            "culture_fit": "Добрий: проактивна, без бюрократії", "salary_expectations": "В межах вилки",
                            "recommendation": "hire", "follow_up_questions": ["Як швидко освоїть рекламні кабінети?"]})),
    dict(id="demo:4", name="dayli meet _ FlyBy", days=1, dur=1500, mtype="huddle",
         people=[_p("CEO", f"ceo@{D}"), _p("Андрій Н.", f"andrii@{D}")], ext=[],
         a=_base(title="FlyBy хадл", effectiveness_score=5, could_be_async=False,
                 async_reason="Хадл потрібен, але 25 хв замість 15 — пішли у вирішення проблеми",
                 summary="Статус по оптичній навігації. Половину часу обговорювали баг калібрування — це варто було винести окремо.",
                 action_items=[{"text": "Окрема сесія по калібруванню камери", "owner": "Андрій Н.", "due": _due(1)}],
                 huddle={"updates": [{"person": "Андрій Н.", "done": "Інтеграція IMU", "today": "Тести калібрування", "stuck": "Дрейф після 10 хв польоту"},
                                     {"person": "CEO", "done": "Дзвінок з потенційним партнером", "today": "Комерційна пропозиція", "stuck": None}],
                         "metric_of_the_day": "Похибка позиціонування 4.2 м", "problem_solving_happened": True})),
    dict(id="demo:5", name="weekly 121 _ Sales", days=2, dur=2400, mtype="one_on_one",
         people=[_p("CEO", f"ceo@{D}"), _p("Sales Lead", f"sales@{D}")], ext=[],
         a=_base(title="1:1 з Sales Lead", scaling_up_zone="people", effectiveness_score=8,
                 summary="Воронка росте, але конверсія з Booked Meeting у Proposal просіла. Домовились про скрипт кваліфікації.",
                 action_items=[{"text": "Оновити скрипт кваліфікації дзвінків", "owner": "Sales Lead", "due": _due(5)},
                               {"text": "Дати доступ до кейсів по BIM", "owner": "CEO", "due": _due(1)}],
                 one_on_one={"commitments": ["Скрипт кваліфікації до п'ятниці", "5 нових Booked Meetings"],
                             "manager_commitments": ["Доступ до кейсів BIM"], "blockers": ["Немає свіжих кейсів для презентацій"],
                             "kpis_discussed": ["Booked Meetings/тиждень", "Конверсія в Proposal"], "morale": "high",
                             "coaching_notes": "Наступного разу розібрати 2 записи дзвінків разом."})),
    dict(id="demo:6", name="Weekly sync Gis-point _", days=1, dur=4500, mtype="weekly",
         people=[_p("CEO", f"ceo@{D}"), _p("Finance", f"finance@{D}"), _p("HR", f"hr@{D}"), _p("Office", f"office@{D}"), _p("Sales Lead", f"sales@{D}")], ext=[],
         a=_base(title="Тижнева нарада компанії", effectiveness_score=4, could_be_async=True,
                 async_reason="75 хв, більшість — статуси по колу без рішень; статуси можна писати в канал",
                 summary="Статуси відділів. Одне рішення — запуск найму BIM Team Lead. Решта — інформування.",
                 decisions=["Відкриваємо вакансію BIM Team Lead"],
                 action_items=[{"text": "Опублікувати вакансію BIM Team Lead", "owner": "HR", "due": _due(2)}],
                 risks=["Нарада займає 6 людино-годин щотижня"])),
    dict(id="demo:7", name="Фінанси", days=4, dur=3100, mtype="finance",
         people=[_p("CEO", f"ceo@{D}"), _p("Finance", f"finance@{D}")], ext=[],
         a=_base(title="Фінанси: cash і дебіторка", scaling_up_zone="cash", effectiveness_score=7,
                 summary="Дебіторка зросла на 18%, двоє клієнтів платять із затримкою 45+ днів. Вирішили ввести передоплату 30% для нових проєктів.",
                 decisions=["Передоплата 30% для нових проєктів"],
                 action_items=[{"text": "Нагадування двом боржникам", "owner": "Finance", "due": _due(-2)},
                               {"text": "Оновити шаблон договору (передоплата)", "owner": "Finance", "due": _due(6)}],
                 risks=["Касовий розрив у наступному місяці при поточній дебіторці"])),
    dict(id="demo:8", name="GIS-point lead generation", days=5, dur=4200, mtype="leadgen",
         people=[_p("CEO", f"ceo@{D}"), _p("Lead Gen", f"leadgen@{D}"), _p("Marketing", f"marketing@{D}")], ext=[],
         a=_base(title="Лідген: нові ICP", scaling_up_zone="strategy", effectiveness_score=6, could_be_async=True,
                 async_reason="Звіт по кампаніях можна читати в дашборді; зустріч — лише для вибору ICP",
                 summary="Вибрали 2 портрети клієнтів (дорожні інспекції, геодезичні компанії ЄС). Кампанія LinkedIn по старому ICP зупиняється.",
                 decisions=["Фокус на 2 ICP", "Зупинити стару кампанію"],
                 action_items=[{"text": "Запустити кампанію на геодезичні компанії ЄС", "owner": "Lead Gen", "due": _due(3)}])),
    dict(id="demo:9", name="GIS-Point - Core Partners intro", days=0, dur=1500, mtype="sales",
         people=[_p("CEO", f"ceo@{D}"), _p("Mark Lee", "mark@corepartners.example")], ext=["corepartners.example"], a=None,
         transcript="CEO: Дякую, що знайшли час. Розкажіть, яку задачу ви зараз вирішуєте?\n"
                    "Mark Lee: We need to digitize utility networks for three cities, about 4,000 km. Our timeline is Q2.\n"
                    "CEO: Зрозумів. Ми робили подібне для дорожніх мереж, можемо показати кейс.\n"
                    "Mark Lee: Great. Budget is approved for phase one. Can you send a proposal by next Friday?\n"
                    "CEO: Так, надішлемо пропозицію до п'ятниці і запропонуємо пілот на одне місто."),
]


def load(path: str | None = None) -> int:
    db.init(path)
    n = 0
    with db.session(path) as c:
        for d in DEMO:
            m = {"id": d["id"], "source": "demo", "name": d["name"], "happened_at": _ago(d["days"]),
                 "duration_sec": d["dur"], "organizer": d["people"][0]["name"], "participants": d["people"],
                 "external_domains": d["ext"], "url": None, "mtype": d["mtype"],
                 "transcript": d.get("transcript") or "(демо — транскрипт не збережено)"}
            if db.upsert_meeting(c, m):
                n += 1
                if d["a"]:
                    db.save_analysis(c, d["id"], d["a"])
    return n
