"""Recognises the plans of the settings file in what people (and the model) write."""

from __future__ import annotations

from app.domain.plan_config import PlanSettings
from app.domain.plan_mentions import NameMatching, PlanNames, mentioned_plans


class PlanRecogniser:
    def __init__(self, settings: PlanSettings) -> None:
        chat = settings.chat
        self._plans = settings.plans
        self._matching = NameMatching(
            chat.name_match_threshold, chat.exact_below_letters, chat.everyday_words
        )
        self._names = tuple(
            PlanNames(p.id, p.insurer, chat.plan_names[p.id], chat.insurer_names[p.insurer])
            for p in settings.plans.values()
        )
        self.never_say = chat.never_say
        self.never_say_except = chat.never_say_except
        self.ask_words = chat.ask_words
        self.never_promise = chat.never_promise
        self.urgent_help = chat.urgent_help
        self.urgent_leave_out = chat.urgent_leave_out

    def mentioned(self, text: str) -> tuple[str, ...]:
        return mentioned_plans(text, self._names, self._matching)

    def full_name(self, plan_id: str) -> str:
        plan = self._plans[plan_id]
        return f"{plan.name} ({plan.insurer})"
