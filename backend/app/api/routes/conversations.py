"""Conversations et chat en streaming."""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime

from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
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
from app.services import export, knowledge, web_search
from app.services.monitoring import record_llm_request

router = APIRouter(prefix="/conversations", tags=["conversations"])
logger = logging.getLogger("jarvis.chat")


async def _get_owned(db: DbSession, conversation_id: int, user: User) -> Conversation:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None or conversation.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation introuvable.")
    return conversation


HISTORY_SHARE = 0.25  # part du contexte du modèle laissée à l'historique de la conversation


def recent_history(history: Sequence[Message], num_ctx: int) -> Sequence[Message]:
    """Derniers messages de la conversation qui tiennent dans le budget de l'historique.

    Le modèle relit tout le prompt avant le premier mot : un historique sans limite ralentit
    chaque réponse (les longues réponses précédentes surtout). Le dernier échange est toujours gardé.
    """
    budget = int(num_ctx * HISTORY_SHARE * knowledge.CHARS_PER_TOKEN)
    start = max(0, len(history) - 2)
    used = sum(len(m.content) for m in history[start:])
    while start > 0 and used + len(history[start - 1].content) <= budget:
        start -= 1
        used += len(history[start].content)
    return history[start:]


def today_fr() -> str:
    return export.french_date(datetime.now(UTC).date())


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


@router.get("/{conversation_id}/messages/{message_id}/export")
async def export_message(
    conversation_id: int, message_id: int, format: export.ExportFormat, db: DbSession, user: CurrentUser
) -> Response:
    """Une réponse de Jarvis en PDF ou en Word, aux couleurs de l'agence."""
    conversation = await _get_owned(db, conversation_id, user)
    message = await db.get(Message, message_id)
    if message is None or message.conversation_id != conversation.id or message.role != MessageRole.ASSISTANT:
        raise HTTPException(status_code=404, detail="Réponse introuvable")
    settings = get_settings()
    doc = export.ExportDoc(
        title=conversation.title,
        content=message.content,
        brand=settings.export_brand,
        color=settings.export_color,
        day=message.created_at.date(),
        sources=message.sources or [],
    )
    data = await asyncio.to_thread(export.render, doc, format)  # mise en page : calcul, hors de la boucle
    name = export.filename(conversation.title, format)
    return Response(
        data,
        media_type=export.MEDIA_TYPES[format],
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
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

    provider = get_llm_provider(model.provider)
    call_options = chat_options(model)
    num_ctx = ModelParams.model_validate(model.params or {}).num_ctx or 8192
    # Internet : off / always (recherche avant chaque réponse) / auto (le modèle décide)
    web_mode = payload.web if web_search.enabled() else "off"
    if web_mode == "auto" and not web_search.can_decide(model):
        web_mode = "off"  # modèle trop petit ou sans outils : le chat ne propose pas « Auto »
    system_prompt = f"{SYSTEM_PROMPT} Nous sommes le {today_fr()}."  # « actuel », « cette année »…
    if web_mode == "auto":
        system_prompt += " " + web_search.AUTO_INSTRUCTION
    llm_messages = [
        {"role": MessageRole.SYSTEM.value, "content": system_prompt},
        *({"role": m.role.value, "content": m.content} for m in recent_history(history, num_ctx)),
        {"role": MessageRole.USER.value, "content": payload.content},
    ]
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
        use_web = web_mode == "always"
        # Internet : la recherche part tout de suite, pendant celle dans les documents
        web_results = (
            asyncio.create_task(web_search.search(web_search.search_query(payload.content, previous_question)))
            if use_web
            else None
        )
        if payload.use_library or use_web:
            searching = " et sur Internet" if use_web else ""
            yield sse_event({
                "type": "status",
                "message": f"Recherche dans les documents{searching}…" if payload.use_library
                else "Recherche sur Internet…",
            })
        # Documents : pièces jointes de la conversation + recherche dans la base de connaissances
        async with SessionLocal() as session:
            context = await knowledge.build_chat_context(
                session,
                conversation_id=conv_id,
                question=payload.content,
                previous_question=previous_question,
                use_library=payload.use_library,
                num_ctx=num_ctx,
                library_share=0.2 if use_web else 0.35,  # place laissée aux pages web
            )
            texts = [context.text] if context.text else []
            if web_results is not None:
                try:
                    results = await web_results
                    if results:
                        yield sse_event({
                            "type": "status",
                            "message": f"Lecture de {min(len(results), web_search.PAGES_TO_READ)} pages web…",
                        })
                    web = await web_search.read(
                        session,
                        web_search.search_query(payload.content, previous_question),
                        results,
                        first_number=len(context.sources) + 1,
                        max_chars=int(num_ctx * 0.25 * knowledge.CHARS_PER_TOKEN),
                    )
                except web_search.WebSearchError as exc:
                    web = knowledge.ChatContext(notices=[f"Recherche sur Internet impossible : {exc}"])
                texts += [web.text] if web.text else []
                context.sources += web.sources
                context.notices += web.notices
        messages = list(llm_messages)
        if texts:
            # Juste avant la question : le modèle lit les documents puis la question
            messages.insert(len(messages) - 1, {"role": MessageRole.SYSTEM.value, "content": "\n\n".join(texts)})
        sources.extend(context.sources)
        if sources:
            yield sse_event({"type": "sources", "sources": sources})
        for notice in context.notices:
            yield sse_event({"type": "notice", "message": notice})
        # Ce qui se passe avant le premier mot : chargement du modèle (s'il n'est pas en mémoire),
        # puis lecture du prompt, d'autant plus longue qu'il y a d'historique et de documents.
        try:
            loaded = model_tag in {m.tag for m in await provider.running_models()}
        except ProviderError:
            loaded = True  # inconnu : on ne prétend pas charger
        reading = "des sources" if texts else "de la question"
        yield sse_event({
            "type": "status",
            "message": f"Lecture {reading}…" if loaded
            else f"Chargement du modèle en mémoire, puis lecture {reading}…",
        })
        try:
            searches = 0
            while True:
                # Mode « Auto » : l'outil de recherche est proposé tant que la limite n'est pas atteinte
                offer = web_mode == "auto" and searches < web_search.MAX_AUTO_SEARCHES
                calls: list[dict[str, Any]] = []
                said: list[str] = []
                stream = provider.chat_stream(
                    model_tag, messages, tools=[web_search.WEB_TOOL] if offer else None, **call_options
                )
                async for chunk in stream:
                    if first_token_ms is None and (chunk.content or chunk.thinking):
                        first_token_ms = (time.perf_counter() - started) * 1000
                    if chunk.done:
                        final = chunk
                    calls += chunk.tool_calls
                    if chunk.thinking:
                        thinking.append(chunk.thinking)
                        yield sse_event({"type": "thinking", "content": chunk.thinking})
                    if chunk.content:
                        content.append(chunk.content)
                        said.append(chunk.content)
                        yield sse_event({"type": "token", "content": chunk.content})
                if not calls:
                    break
                # Le modèle a demandé une recherche : on la fait, puis il reprend avec les pages
                searches += 1
                call = calls[0]
                query = str(call["arguments"].get("query") or payload.content)[:300]
                yield sse_event({"type": "status", "message": f"Recherche sur Internet : « {query} »…"})
                web = await web_search.lookup(
                    query,
                    first_number=len(sources) + 1,
                    max_chars=int(num_ctx * 0.25 * knowledge.CHARS_PER_TOKEN),
                )
                for notice in web.notices:
                    yield sse_event({"type": "notice", "message": notice})
                if web.sources:
                    sources.extend(web.sources)
                    yield sse_event({"type": "sources", "sources": sources})
                messages.append({
                    "role": MessageRole.ASSISTANT.value,
                    "content": "".join(said),
                    "tool_calls": [{"function": {"name": call["name"], "arguments": call["arguments"]}}],
                })
                messages.append({
                    "role": "tool",
                    "tool_name": call["name"],
                    "content": web.text or "Aucun résultat exploitable sur Internet pour cette recherche.",
                })
                yield sse_event({"type": "status", "message": "Lecture des pages trouvées…"})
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
