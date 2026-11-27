"""Conversations et chat en streaming."""

import asyncio
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.api.sse import sse_event, sse_response
from app.db.session import SessionLocal
from app.llm.provider import ProviderError
from app.llm.registry import get_llm_provider
from app.models.conversation import (
    DEFAULT_CONVERSATION_TITLE,
    Conversation,
    Message,
    MessageRole,
)
from app.models.user import User
from app.schemas.conversation import (
    ConversationCreate,
    ConversationDetail,
    ConversationOut,
    ConversationUpdate,
    MessageOut,
    SendMessageIn,
)
from app.services.llm_service import (
    SYSTEM_PROMPT,
    ModelNotAvailableError,
    chat_options,
    resolve_chat_model,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])
logger = logging.getLogger("jarvis.chat")


async def _get_owned(db: DbSession, conversation_id: int, user: User) -> Conversation:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None or conversation.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation introuvable.")
    return conversation


def _make_title(content: str) -> str:
    first_line = content.strip().splitlines()[0] if content.strip() else DEFAULT_CONVERSATION_TITLE
    return first_line if len(first_line) <= 60 else first_line[:57].rstrip() + "…"


@router.get("", response_model=list[ConversationOut])
async def list_conversations(db: DbSession, user: CurrentUser) -> list[Conversation]:
    result = await db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc())
    )
    return list(result.all())


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    payload: ConversationCreate, db: DbSession, user: CurrentUser
) -> Conversation:
    if payload.model_id is not None:
        try:
            await resolve_chat_model(db, payload.model_id)
        except ModelNotAvailableError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    conversation = Conversation(
        user_id=user.id,
        title=payload.title or DEFAULT_CONVERSATION_TITLE,
        model_id=payload.model_id,
    )
    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)
    return conversation


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(conversation_id: int, db: DbSession, user: CurrentUser) -> ConversationDetail:
    conversation = await _get_owned(db, conversation_id, user)
    messages = await db.scalars(
        select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id)
    )
    return ConversationDetail(
        **ConversationOut.model_validate(conversation).model_dump(),
        messages=[MessageOut.model_validate(m) for m in messages.all()],
    )


@router.patch("/{conversation_id}", response_model=ConversationOut)
async def update_conversation(
    conversation_id: int, payload: ConversationUpdate, db: DbSession, user: CurrentUser
) -> Conversation:
    conversation = await _get_owned(db, conversation_id, user)
    if payload.title is not None:
        conversation.title = payload.title
    if payload.model_id is not None:
        try:
            await resolve_chat_model(db, payload.model_id)
        except ModelNotAvailableError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        conversation.model_id = payload.model_id
    await db.commit()
    await db.refresh(conversation)
    return conversation


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(conversation_id: int, db: DbSession, user: CurrentUser) -> Response:
    conversation = await _get_owned(db, conversation_id, user)
    await db.delete(conversation)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{conversation_id}/messages")
async def send_message(
    conversation_id: int, payload: SendMessageIn, db: DbSession, user: CurrentUser
):
    """Envoie un message et diffuse la réponse en continu (SSE).

    Événements : `start` → `thinking`* → `token`* → `done` (ou `error`).
    """
    conversation = await _get_owned(db, conversation_id, user)
    try:
        model = await resolve_chat_model(db, payload.model_id or conversation.model_id)
    except ModelNotAvailableError:
        # Le modèle de la conversation a pu être désactivé : on retombe sur le modèle par défaut.
        try:
            model = await resolve_chat_model(db, None)
        except ModelNotAvailableError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

    history = (
        await db.scalars(
            select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id)
        )
    ).all()

    # Enregistre le message de l'utilisateur avant de lancer la génération.
    db.add(Message(conversation_id=conversation.id, role=MessageRole.USER, content=payload.content))
    if not history and conversation.title == DEFAULT_CONVERSATION_TITLE:
        conversation.title = _make_title(payload.content)
    conversation.model_id = model.id
    conversation.updated_at = datetime.now(UTC)
    await db.commit()

    llm_messages = [
        {"role": MessageRole.SYSTEM.value, "content": SYSTEM_PROMPT},
        *({"role": m.role.value, "content": m.content} for m in history),
        {"role": MessageRole.USER.value, "content": payload.content},
    ]
    provider = get_llm_provider(model.provider)
    call_options = chat_options(model)
    model_tag, model_info = model.tag, {
        "id": model.id,
        "tag": model.tag,
        "display_name": model.display_name,
    }
    conv_id, title = conversation.id, conversation.title

    async def save_answer(content: str, thinking: str) -> int:
        async with SessionLocal() as session:
            message = Message(
                conversation_id=conv_id,
                role=MessageRole.ASSISTANT,
                content=content,
                thinking=thinking or None,
                model_tag=model_tag,
            )
            session.add(message)
            await session.commit()
            return message.id

    async def generate() -> AsyncIterator[str]:
        content: list[str] = []
        thinking: list[str] = []
        saved = False
        yield sse_event({"type": "start", "model": model_info, "title": title})
        try:
            async for chunk in provider.chat_stream(model_tag, llm_messages, **call_options):
                if chunk.thinking:
                    thinking.append(chunk.thinking)
                    yield sse_event({"type": "thinking", "content": chunk.thinking})
                if chunk.content:
                    content.append(chunk.content)
                    yield sse_event({"type": "token", "content": chunk.content})
            message_id = await save_answer("".join(content), "".join(thinking))
            saved = True
            yield sse_event({"type": "done", "message_id": message_id})
        except ProviderError as exc:
            logger.warning("Erreur LLM (%s) : %s", model_tag, exc)
            yield sse_event({"type": "error", "message": str(exc)})
        finally:
            # Génération interrompue (bouton Stop, erreur…) : on garde la réponse partielle.
            if not saved and (content or thinking):
                await asyncio.shield(save_answer("".join(content), "".join(thinking)))

    return sse_response(generate())
