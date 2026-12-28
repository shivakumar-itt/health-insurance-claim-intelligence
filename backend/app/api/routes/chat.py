"""The chat: about a finished analysis, and about the plans on the website."""

from __future__ import annotations

import uuid
from http import HTTPStatus
from typing import Final

from fastapi import APIRouter

from app.api.dependencies import ChatServiceDep, PlanChatServiceDep
from app.api.schemas.chat import (
    AskPlanQuestionRequest,
    AskQuestionRequest,
    ChatHistoryOut,
    ChatMessageOut,
    chat_message_out,
)

router = APIRouter(tags=["chat"])

CASE_CHAT: Final = "/cases/{case_id}/chat"
CONVERSATION: Final = "/chat/{conversation_id}"


@router.get(CASE_CHAT, response_model=ChatHistoryOut)
def get_chat(case_id: uuid.UUID, service: ChatServiceDep) -> ChatHistoryOut:
    """The latest messages of the case, oldest first (at most CHAT_LIST_LIMIT)."""
    return ChatHistoryOut(
        messages=[chat_message_out(message) for message in service.history(case_id)],
        question_max_chars=service.question_max_chars,
    )


@router.post(CASE_CHAT, response_model=ChatMessageOut, status_code=HTTPStatus.CREATED)
def ask_question(
    case_id: uuid.UUID, body: AskQuestionRequest, service: ChatServiceDep
) -> ChatMessageOut:
    """Answer one question from the case's report and policy; the question and answer are stored."""
    return chat_message_out(service.ask(case_id, body.question))


@router.get(CONVERSATION, response_model=ChatHistoryOut)
def get_conversation(conversation_id: uuid.UUID, service: PlanChatServiceDep) -> ChatHistoryOut:
    """The latest messages of a conversation about plans; empty for a new one."""
    return ChatHistoryOut(
        messages=[chat_message_out(message) for message in service.history(conversation_id)],
        question_max_chars=service.question_max_chars,
    )


@router.post(CONVERSATION, response_model=ChatMessageOut, status_code=HTTPStatus.CREATED)
def ask_about_plans(
    conversation_id: uuid.UUID, body: AskPlanQuestionRequest, service: PlanChatServiceDep
) -> ChatMessageOut:
    """Answer one question from the approved plans' documents. The browser chooses the random
    conversation id; the first question creates the conversation."""
    return chat_message_out(service.ask(conversation_id, body.question, body.plan_id))


@router.delete(CONVERSATION, status_code=HTTPStatus.NO_CONTENT)
def clear_conversation(conversation_id: uuid.UUID, service: PlanChatServiceDep) -> None:
    """Delete the conversation and its messages."""
    service.clear(conversation_id)
