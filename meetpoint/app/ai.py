"""Claude-powered analysis. One structured call per meeting; the schema adapts to the meeting type."""
from typing import Literal, Optional

import anthropic
from pydantic import BaseModel, Field

from .classifier import TYPES
from .config import settings


# ---------- Output schema ----------
class ActionItem(BaseModel):
    text: str = Field(description="Конкретна дія, починається з дієслова")
    owner: Optional[str] = Field(description="Відповідальний (ім'я) або null")
    due: Optional[str] = Field(description="Дедлайн YYYY-MM-DD, якщо прозвучав, інакше null")


class SalesInsights(BaseModel):
    company: Optional[str]
    contacts: list[str] = Field(description="Ім'я — посада клієнта")
    pains: list[str] = Field(description="Біль/задача клієнта його словами")
    use_case: Optional[str] = Field(description="Що саме хочуть від GIS-Point (послуга/продукт)")
    interest_level: Literal["low", "medium", "high"]
    budget: Optional[str]
    timeline: Optional[str]
    decision_makers: list[str]
    competitors: list[str]
    objections: list[str]
    next_step: Optional[str] = Field(description="Узгоджений наступний крок з датою, якщо є")
    suggested_stage: Literal["New", "Qualified", "Booked Meeting", "Proposal", "Negotiation", "Won", "Lost", "Partner/Other"]
    crm_note: str = Field(description="Готова нотатка для Odoo, 3–6 рядків")


class Competency(BaseModel):
    name: str
    score: int = Field(description="1–5")
    evidence: str = Field(description="Цитата або факт з розмови")


class InterviewScore(BaseModel):
    candidate: Optional[str]
    role: Optional[str]
    competencies: list[Competency]
    strengths: list[str]
    concerns: list[str]
    culture_fit: str
    salary_expectations: Optional[str]
    recommendation: Literal["strong_hire", "hire", "maybe", "no_hire"]
    follow_up_questions: list[str] = Field(description="Що перевірити на наступному етапі / в референсах")


class HuddleUpdate(BaseModel):
    person: str
    done: str
    today: str
    stuck: Optional[str]


class HuddleView(BaseModel):
    updates: list[HuddleUpdate]
    metric_of_the_day: Optional[str]
    problem_solving_happened: bool = Field(description="Чи хадл перетворився на вирішення проблем (антипатерн за Харнішем)")


class OneOnOneView(BaseModel):
    commitments: list[str] = Field(description="Що співробітник пообіцяв зробити")
    manager_commitments: list[str] = Field(description="Що пообіцяв керівник")
    blockers: list[str]
    kpis_discussed: list[str]
    morale: Literal["low", "neutral", "high"]
    coaching_notes: str = Field(description="Порада керівнику для наступного 1:1")


class Analysis(BaseModel):
    title: str = Field(description="Коротка змістовна назва зустрічі")
    summary: str = Field(description="3–5 речень: суть і результат")
    key_points: list[str]
    decisions: list[str]
    action_items: list[ActionItem]
    risks: list[str]
    open_questions: list[str]
    sentiment: Literal["negative", "neutral", "positive"]
    effectiveness_score: int = Field(description="1–10: чи була мета, рішення, власники, дотримання часу")
    could_be_async: bool = Field(description="Чи можна було замінити апдейтом у чаті (тест на бюрократію)")
    async_reason: str
    scaling_up_zone: Literal["people", "strategy", "execution", "cash", "mixed"]
    sales: Optional[SalesInsights] = Field(description="Лише для зустрічей з клієнтами/партнерами, інакше null")
    interview: Optional[InterviewScore] = Field(description="Лише для співбесід, інакше null")
    huddle: Optional[HuddleView] = Field(description="Лише для щоденних хадлів, інакше null")
    one_on_one: Optional[OneOnOneView] = Field(description="Лише для 1:1, інакше null")


SYSTEM = """Ти — AI-аналітик зустрічей компанії GIS-Point (~50 людей, ріст до 100; геоінформаційні \
системи, BIM, навігація/FlyBy, лідогенерація B2B). Компанія працює за методологією Scaling Up (Verne Harnish): \
4 зони рішень — Люди, Стратегія, Виконання, Гроші; ритм нарад Rockefeller Habits; без зайвої бюрократії.

Правила:
- Пиши українською, коротко і по суті. Імена, компанії, назви продуктів — як у розмові.
- Нічого не вигадуй: якщо факту немає в транскрипті — null або порожній список.
- Задачі (action_items) — тільки реально озвучені домовленості, з власником, якщо його названо.
- Заповнюй спеціальний блок (sales / interview / huddle / one_on_one) лише коли він відповідає типу зустрічі.
- Оцінюй нараду чесно за тестом Харніша: мета, рішення, власник кожної дії, час."""


TYPE_HINTS = {
    "sales": "Це зустріч із зовнішнім клієнтом/партнером. Заповни блок sales (кваліфікація як для Odoo CRM).",
    "interview": "Це співбесіда. Заповни блок interview: компетенції під роль, бали 1–5 з доказами.",
    "huddle": "Це щоденний хадл. Заповни блок huddle за форматом: зробив / сьогодні / де застряг + метрика дня.",
    "one_on_one": "Це 1:1 керівника зі співробітником. Заповни блок one_on_one.",
    "weekly": "Це тижнева нарада: фокус на прогресі квартальних пріоритетів і рішеннях.",
    "leadgen": "Це нарада з лідогенерації/маркетингу: фокус на гіпотезах, ICP, кампаніях, метриках воронки.",
    "finance": "Це фінансова нарада: фокус на cash, рішеннях щодо витрат/доходів, ризиках ліквідності.",
    "internal": "Внутрішня робоча зустріч.",
}


class AIError(RuntimeError):
    pass


def _client() -> anthropic.Anthropic:
    if not settings.anthropic_key:
        raise AIError("ANTHROPIC_API_KEY не задано (див. .env)")
    return anthropic.Anthropic(api_key=settings.anthropic_key)


def analyze(meeting: dict) -> dict:
    transcript = (meeting.get("transcript") or "").strip()
    if not transcript:
        raise AIError("Немає транскрипту для аналізу")
    people = ", ".join(f"{p['name']} <{p['email']}>" for p in meeting.get("participants", []))
    user = (
        f"Тип зустрічі: {TYPES.get(meeting['mtype'], meeting['mtype'])}. {TYPE_HINTS.get(meeting['mtype'], '')}\n"
        f"Назва: {meeting['name']}\nДата: {meeting['happened_at']}\n"
        f"Тривалість: {round((meeting.get('duration_sec') or 0) / 60)} хв\nУчасники: {people or 'невідомо'}\n\n"
        f"<transcript>\n{transcript}\n</transcript>"
    )
    try:
        resp = _client().beta.messages.parse(
            model=settings.model,
            max_tokens=16000,
            system=SYSTEM,
            messages=[{"role": "user", "content": user}],
            output_format=Analysis,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.RateLimitError as e:
        raise AIError("Ліміт запитів Claude — спробуйте за хвилину") from e
    except anthropic.APIStatusError as e:
        raise AIError(f"Claude API помилка {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise AIError("Немає з'єднання з Claude API") from e
    if resp.stop_reason == "refusal":
        raise AIError("Claude відмовився аналізувати цю зустріч")
    if resp.stop_reason == "max_tokens" or resp.parsed_output is None:
        raise AIError("Відповідь обрізано — спробуйте ще раз")
    return resp.parsed_output.model_dump()


def ask(question: str, meetings: list[dict]) -> str:
    """Q&A across meetings, grounded in stored analyses (cheap) — not raw transcripts."""
    ctx = []
    for m in meetings:
        a = m.get("analysis") or {}
        ctx.append(
            f"### {m['name']} — {m['happened_at'][:10]} ({TYPES.get(m['mtype'])})\n"
            f"Підсумок: {a.get('summary', '—')}\nРішення: {'; '.join(a.get('decisions', []))}\n"
            f"Задачі: {'; '.join(x['text'] + (' → ' + x['owner'] if x.get('owner') else '') for x in a.get('action_items', []))}\n"
            f"Ризики: {'; '.join(a.get('risks', []))}"
            + (f"\nПродажі: {a['sales']}" if a.get("sales") else "")
        )
    try:
        resp = _client().beta.messages.create(
            model=settings.model,
            max_tokens=8000,
            system=SYSTEM + "\nВідповідай лише на основі наданих зустрічей; посилайся на назву і дату зустрічі.",
            messages=[{"role": "user", "content": "\n\n".join(ctx) + f"\n\nПитання: {question}"}],
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.APIStatusError as e:
        raise AIError(f"Claude API помилка {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise AIError("Немає з'єднання з Claude API") from e
    if resp.stop_reason == "refusal":
        raise AIError("Claude відмовився відповідати")
    return "".join(b.text for b in resp.content if b.type == "text")
