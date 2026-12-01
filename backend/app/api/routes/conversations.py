"""Conversations et chat en streaming."""

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime

from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.api.sse import sse_event, sse_response
from app.db.session import SessionLocal
from app.llm.provider import ChatChunk, ProviderError
from app.llm.registry import get_llm_provider
from app.models.conversation import (
    DEFAULT_CONVERSATION_TITLE,
    Conversation,
    Message,
    MessageRole,
)
from app.models.knowledge import Document, DocumentScope
from app.models.monitoring import LLMRequest, RequestStatus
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
    ensure_model_info,
    resolve_chat_model,
)
from app.api.routes.library import report_out
from app.schemas.knowledge import DocumentOut, UploadResultOut
from app.schemas.llm import ModelParams
from app.services import knowledge
from app.services.monitoring import record_llm_request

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
    keys = set(
        (await db.scalars(select(Document.storage_key).where(Document.conversation_id == conversation.id))).all()
    )
    await db.delete(conversation)
    await db.commit()
    await knowledge.delete_files_if_unused(db, keys)  # fichiers des pièces jointes
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- pièces jointes
@router.get("/{conversation_id}/attachments", response_model=list[DocumentOut])
async def list_attachments(conversation_id: int, db: DbSession, user: CurrentUser) -> list[Document]:
    conversation = await _get_owned(db, conversation_id, user)
    return list(
        (
            await db.scalars(
                select(Document).where(Document.conversation_id == conversation.id).order_by(Document.id)
            )
        ).all()
    )


@router.post("/{conversation_id}/attachments", response_model=UploadResultOut)
async def add_attachments(
    conversation_id: int,
    db: DbSession,
    user: CurrentUser,
    files: Annotated[list[UploadFile], File()],
    modified: Annotated[list[str], Form()] = [],  # noqa: B006
) -> UploadResultOut:
    """Joint des fichiers à la conversation : ils sont lus en priorité par le worker."""
    conversation = await _get_owned(db, conversation_id, user)
    report = await knowledge.add_uploads(
        db, files, [], modified, scope=DocumentScope.CONVERSATION, user_id=user.id,
        conversation_id=conversation.id,
    )
    await db.commit()
    return report_out(report)


@router.delete("/{conversation_id}/attachments/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_attachment(
    conversation_id: int, document_id: int, db: DbSession, user: CurrentUser
) -> Response:
    conversation = await _get_owned(db, conversation_id, user)
    document = await db.get(Document, document_id)
    if document is None or document.conversation_id != conversation.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pièce jointe introuvable.")
    key = document.storage_key
    await db.delete(document)
    await db.commit()
    await knowledge.delete_files_if_unused(db, {key})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- chat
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
    await ensure_model_info(model)  # capacités inconnues : lues une fois (réglage `think`)
    await db.commit()

    llm_messages = [
        {"role": MessageRole.SYSTEM.value, "content": SYSTEM_PROMPT},
        *({"role": m.role.value, "content": m.content} for m in history),
        {"role": MessageRole.USER.value, "content": payload.content},
    ]
    provider = get_llm_provider(model.provider)
    call_options = chat_options(model)
    num_ctx = ModelParams.model_validate(model.params or {}).num_ctx or 8192
    previous_question = next(
        (m.content for m in reversed(history) if m.role == MessageRole.USER), None
    )
    model_tag, model_info = model.tag, {
        "id": model.id,
        "tag": model.tag,
        "display_name": model.display_name,
    }
    conv_id, title = conversation.id, conversation.title
    # Pour le monitoring (une ligne par génération dans monitoring_llm_requests)
    request_info = {
        "user_id": user.id,
        "model_id": model.id,
        "model_tag": model.tag,
        "provider_id": model.provider.id,
        "provider_name": model.provider.name,
    }

    sources: list[dict[str, Any]] = []

    async def save_answer(content: str, thinking: str) -> int:
        async with SessionLocal() as session:
            message = Message(
                conversation_id=conv_id,
                role=MessageRole.ASSISTANT,
                content=content,
                thinking=thinking or None,
                model_tag=model_tag,
                sources=sources or None,
            )
            session.add(message)
            await session.commit()
            return message.id

    async def generate() -> AsyncIterator[str]:
        content: list[str] = []
        thinking: list[str] = []
        saved = False
        started = time.perf_counter()
        first_token_ms: float | None = None
        final: ChatChunk | None = None
        outcome, error_text = RequestStatus.CANCELLED, None  # tant qu'on n'est pas allé au bout
        yield sse_event({"type": "start", "model": model_info, "title": title})
        # Documents : pièces jointes de la conversation + recherche dans la base de connaissances
        async with SessionLocal() as session:
            context = await knowledge.build_chat_context(
                session,
                conversation_id=conv_id,
                question=payload.content,
                previous_question=previous_question,
                use_library=payload.use_library,
                num_ctx=num_ctx,
            )
        messages = list(llm_messages)
        if context.text:
            # Juste avant la question : le modèle lit les documents puis la question
            messages.insert(len(messages) - 1, {"role": MessageRole.SYSTEM.value, "content": context.text})
        sources.extend(context.sources)
        if sources:
            yield sse_event({"type": "sources", "sources": sources})
        for notice in context.notices:
            yield sse_event({"type": "notice", "message": notice})
        try:
            async for chunk in provider.chat_stream(model_tag, messages, **call_options):
                if first_token_ms is None and (chunk.content or chunk.thinking):
                    first_token_ms = (time.perf_counter() - started) * 1000
                if chunk.done:
                    final = chunk
                if chunk.thinking:
                    thinking.append(chunk.thinking)
                    yield sse_event({"type": "thinking", "content": chunk.thinking})
                if chunk.content:
                    content.append(chunk.content)
                    yield sse_event({"type": "token", "content": chunk.content})
            message_id = await save_answer("".join(content), "".join(thinking))
            saved = True
            outcome = RequestStatus.OK
            yield sse_event({"type": "done", "message_id": message_id})
        except ProviderError as exc:
            logger.warning("Erreur LLM (%s) : %s", model_tag, exc)
            outcome, error_text = RequestStatus.ERROR, str(exc)
            yield sse_event({"type": "error", "message": str(exc)})
        finally:
            # Génération interrompue (bouton Stop, erreur…) : on garde la réponse partielle.
            if not saved and (content or thinking):
                await asyncio.shield(save_answer("".join(content), "".join(thinking)))
            speed = None
            if final and final.completion_tokens and final.eval_ms:
                speed = final.completion_tokens / (final.eval_ms / 1000)
            await asyncio.shield(
                record_llm_request(
                    LLMRequest(
                        **request_info,
                        status=outcome,
                        prompt_tokens=final.prompt_tokens if final else None,
                        completion_tokens=final.completion_tokens if final else None,
                        ttft_ms=first_token_ms,
                        duration_ms=(time.perf_counter() - started) * 1000,
                        tokens_per_second=speed,
                        load_ms=final.load_ms if final else None,
                        error=error_text,
                    )
                )
            )

    return sse_response(generate())
