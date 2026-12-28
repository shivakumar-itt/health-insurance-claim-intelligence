"""What a visitor told the chatbot about the insurance they are looking for."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum


class PersonKind(StrEnum):
    ADULT = "ADULT"
    CHILD = "CHILD"  # a son or daughter of the person who buys the policy


class Need(StrEnum):
    PEOPLE = "PEOPLE"
    COVER = "COVER"
    BUDGET = "BUDGET"
    ILLNESS = "ILLNESS"
    PREFERENCES = "PREFERENCES"


@dataclass(frozen=True, slots=True)
class Person:
    kind: PersonKind
    age: int | None = None  # None: not told


@dataclass(frozen=True, slots=True)
class PlanNeeds:
    """``None`` or empty: not told, so nothing is assumed."""

    people: tuple[Person, ...] = ()
    cover: int | None = None  # rupees
    budget: int | None = None  # rupees a year
    illness: bool | None = None  # someone has an existing illness; never which one
    preferences: tuple[str, ...] = ()  # codes from the settings

    def told(self) -> frozenset[Need]:
        known = {
            Need.PEOPLE: bool(self.people),
            Need.COVER: self.cover is not None,
            Need.BUDGET: self.budget is not None,
            Need.ILLNESS: self.illness is not None,
            Need.PREFERENCES: bool(self.preferences),
        }
        return frozenset(need for need, is_known in known.items() if is_known)

    def updated(self, newer: PlanNeeds) -> PlanNeeds:
        """What was told last counts; what the newer message does not mention stays."""
        return replace(
            self,
            people=newer.people or self.people,
            cover=self.cover if newer.cover is None else newer.cover,
            budget=self.budget if newer.budget is None else newer.budget,
            illness=self.illness if newer.illness is None else newer.illness,
            preferences=tuple(dict.fromkeys((*self.preferences, *newer.preferences))),
        )
