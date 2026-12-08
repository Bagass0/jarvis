"""Conversations et chat en streaming."""

import asyncio
import io
import logging
import time
import zipfile
from collections.abc import AsyncIterator, Callable, Sequence
from datetime import UTC, datetime

from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import delete, select, update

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
    ForkIn,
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
from app.services import export, file_tool, knowledge, prompt_budget, web_search
from app.services.monitoring import record_llm_request

router = APIRouter(prefix="/conversations", tags=["conversations"])
logger = logging.getLogger("jarvis.chat")

SAVE_EVERY = 1.0  # secondes entre deux sauvegardes d'une réponse en cours
MAX_TOOL_ROUNDS = 4  # appels d'outils successifs au plus par réponse (recherches, fichiers)
# Générations en cours dans ce processus (réponse -> tâche) : « Stop » immédiat
GENERATIONS: dict[int, asyncio.Task[None]] = {}
_BACKGROUND: set[asyncio.Task[None]] = set()  # références fortes : une tâche non référencée peut disparaître


def _track(answer_id: int | None, task: asyncio.Task[None]) -> None:
    _BACKGROUND.add(task)
    task.add_done_callback(_BACKGROUND.discard)
    if answer_id is not None:
        GENERATIONS[answer_id] = task
        task.add_done_callback(lambda _: GENERATIONS.pop(answer_id, None))


async def _stop_generation(db: DbSession, conversation_id: int) -> None:
    """Arrête la réponse en cours : tout de suite si elle tourne ici, sinon à sa prochaine sauvegarde."""
    ids = (
        await db.scalars(
            update(Message)
            .where(Message.conversation_id == conversation_id, Message.generating_at.is_not(None))
            .values(stop_requested=True)
            .returning(Message.id)
        )
    ).all()
    await db.commit()
    for answer_id in ids:
        if task := GENERATIONS.get(answer_id):
            task.cancel()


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
async def list_conversations(
    db: DbSession, user: CurrentUser, q: Annotated[str | None, Query(max_length=200)] = None
) -> list[Conversation]:
    """Conversations de l'utilisateur, la plus récente d'abord ; `q` : celles dont le titre ou un
    message contient ce texte (sans tenir compte des majuscules)."""
    query = select(Conversation).where(Conversation.user_id == user.id)
    if q and q.strip():
        pattern = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(
            Conversation.title.ilike(pattern)
            | select(Message.id)
            .where(Message.conversation_id == Conversation.id, Message.content.ilike(pattern))
            .exists()
        )
    result = await db.scalars(query.order_by(Conversation.updated_at.desc()).limit(200 if q else None))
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


async def _get_answer(db: DbSession, conversation_id: int, message_id: int, user: User) -> tuple[Conversation, Message]:
    conversation = await _get_owned(db, conversation_id, user)
    message = await db.get(Message, message_id)
    if message is None or message.conversation_id != conversation.id or message.role != MessageRole.ASSISTANT:
        raise HTTPException(status_code=404, detail="Réponse introuvable")
    return conversation, message


def _download(data: bytes, media_type: str, name: str) -> Response:
    return Response(data, media_type=media_type, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


def _made_file(message: Message, n: int) -> tuple[bytes, str]:
    """Fichier n fabriqué par Jarvis dans une réponse, mis en page à la demande : (contenu, nom)."""
    spec = file_tool.FileSpec.model_validate(message.files[n])
    settings = get_settings()
    doc = export.ExportDoc(
        title=spec.title,
        content=spec.content,
        brand=settings.export_brand,
        color=settings.export_color,
        day=message.created_at.date(),
        style=spec.style,
    )
    return export.render(doc, spec.format), export.filename(doc.title, spec.format)


@router.get("/{conversation_id}/messages/{message_id}/files/{n}")
async def download_file(conversation_id: int, message_id: int, n: int, db: DbSession, user: CurrentUser) -> Response:
    """Fichier fabriqué par Jarvis dans une réponse (outil create_file)."""
    _, message = await _get_answer(db, conversation_id, message_id, user)
    if not 0 <= n < len(message.files or []):
        raise HTTPException(status_code=404, detail="Fichier introuvable")
    data, name = await asyncio.to_thread(_made_file, message, n)  # mise en page : calcul, hors de la boucle
    return _download(data, export.MEDIA_TYPES[name.rsplit(".", 1)[1]], name)


@router.get("/{conversation_id}/messages/{message_id}/files")
async def download_all_files(conversation_id: int, message_id: int, db: DbSession, user: CurrentUser) -> Response:
    """Tous les fichiers d'une réponse dans une archive ZIP (bouton « Tout télécharger »)."""
    _, message = await _get_answer(db, conversation_id, message_id, user)
    if not message.files:
        raise HTTPException(status_code=404, detail="Fichier introuvable")

    def archive() -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            seen: set[str] = set()
            for n in range(len(message.files)):
                data, name = _made_file(message, n)
                stem, ext = name.rsplit(".", 1)
                k = 1
                while name in seen:  # deux fichiers du même titre
                    k += 1
                    name = f"{stem}-{k}.{ext}"
                seen.add(name)
                zf.writestr(name, data)
        return buffer.getvalue()

    title = file_tool.FileSpec.model_validate(message.files[0]).title
    return _download(await asyncio.to_thread(archive), "application/zip", export.filename(title, "pdf")[:-4] + ".zip")


@router.post("/{conversation_id}/fork", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def fork_conversation(conversation_id: int, payload: ForkIn, db: DbSession, user: CurrentUser) -> Conversation:
    """Nouvelle conversation reprenant celle-ci jusqu'à un message (et sa réponse, si c'est une question)."""
    conversation = await _get_owned(db, conversation_id, user)
    messages = (
        await db.scalars(select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id))
    ).all()
    position = next((k for k, m in enumerate(messages) if m.id == payload.message_id), None)
    if position is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message introuvable")
    end = position + 1
    if messages[position].role == MessageRole.USER and end < len(messages) and messages[end].role == MessageRole.ASSISTANT:
        end += 1  # la question avec sa réponse
    copy = Conversation(user_id=user.id, title=f"{conversation.title} (suite)"[:200], model_id=conversation.model_id)
    db.add(copy)
    await db.flush()
    for m in messages[:end]:
        if m.generating:
            continue
        db.add(Message(
            conversation_id=copy.id, role=m.role, content=m.content, thinking=m.thinking, model_tag=m.model_tag,
            sources=m.sources, files=m.files, created_at=m.created_at,
        ))
    await db.commit()
    await db.refresh(copy)
    return copy


@router.patch("/{conversation_id}", response_model=ConversationOut)
async def update_conversation(
    conversation_id: int, payload: ConversationUpdate, db: DbSession, user: CurrentUser
) -> Conversation:
    conversation = await _get_owned(db, conversation_id, user)
    if payload.title is not None:
        conversation.title = payload.title
    if payload.pinned is not None and payload.pinned != (conversation.pinned_at is not None):
        conversation.pinned_at = datetime.now(UTC) if payload.pinned else None
    if payload.model_id is not None:
        try:
            await resolve_chat_model(db, payload.model_id)
        except ModelNotAvailableError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        conversation.model_id = payload.model_id
    await db.commit()
    await db.refresh(conversation)
    return conversation


@router.post("/{conversation_id}/stop", status_code=status.HTTP_204_NO_CONTENT)
async def stop_answer(conversation_id: int, db: DbSession, user: CurrentUser) -> Response:
    """Bouton « Stop » : la réponse s'arrête et sa partie déjà écrite est gardée."""
    conversation = await _get_owned(db, conversation_id, user)
    await _stop_generation(db, conversation.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(conversation_id: int, db: DbSession, user: CurrentUser) -> Response:
    conversation = await _get_owned(db, conversation_id, user)
    await _stop_generation(db, conversation.id)  # inutile de finir une réponse supprimée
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

    Événements : `start` → `status`/`sources`/`files`/`thinking`*/`token`* → `done` (ou `error`).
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

    if any(m.generating for m in history):
        raise HTTPException(status.HTTP_409_CONFLICT, "Jarvis répond encore dans cette conversation.")
    if payload.edit_from is not None:
        # Message modifié ou réponse régénérée : la conversation repart de ce message
        target = next((m for m in history if m.id == payload.edit_from), None)
        if target is None or target.role != MessageRole.USER:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Message introuvable")
        await db.execute(
            delete(Message).where(Message.conversation_id == conversation.id, Message.id >= target.id)
        )
        history = [m for m in history if m.id < target.id]

    # Enregistre le message de l'utilisateur et la réponse (vide, en cours) avant la génération :
    # la réponse se remplit au fil de l'eau, même si la page est fermée.
    db.add(Message(conversation_id=conversation.id, role=MessageRole.USER, content=payload.content))
    answer = Message(
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT,
        content="",
        model_tag=model.tag,
        generating_at=datetime.now(UTC),
    )
    db.add(answer)
    if not history and conversation.title == DEFAULT_CONVERSATION_TITLE:
        conversation.title = _make_title(payload.content)
    conversation.model_id = model.id
    conversation.updated_at = datetime.now(UTC)
    await ensure_model_info(model)  # capacités inconnues : lues une fois (réglage `think`)
    await db.flush()
    answer_id = answer.id
    await db.commit()

    provider = get_llm_provider(model.provider)
    call_options = chat_options(model)
    num_ctx = ModelParams.model_validate(model.params or {}).num_ctx or 8192
    # Internet : off / always (recherche avant chaque réponse) / auto (le modèle décide)
    web_mode = payload.web if web_search.enabled() else "off"
    if web_mode == "auto" and not web_search.can_decide(model):
        web_mode = "off"  # modèle trop petit ou sans outils : le chat ne propose pas « Auto »
    # Fichiers à télécharger : proposés aux modèles qui savent appeler un outil à bon escient
    # … et seulement si la question parle d'un fichier (ou retouche celui de la réponse précédente)
    last_answer = next((m for m in reversed(history) if m.role == MessageRole.ASSISTANT), None)
    make_files = web_search.can_decide(model) and file_tool.asked(
        payload.content, bool(last_answer and last_answer.files)
    )
    if payload.think is not None and "thinking" in (model.capabilities or []) and call_options["think"] is not False:
        call_options["think"] = payload.think  # bouton « Réflexion »
    system_prompt = f"{SYSTEM_PROMPT} Nous sommes le {today_fr()}."  # « actuel », « cette année »…
    if web_mode == "auto":
        system_prompt += " " + web_search.AUTO_INSTRUCTION
    if make_files:
        system_prompt += " " + file_tool.INSTRUCTION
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
    files: list[file_tool.FileSpec] = []
    content: list[str] = []
    thinking: list[str] = []

    async def save_answer(*, done: bool) -> bool:
        """Enregistre la réponse (en cours ou finale) ; renvoie vrai si « Stop » a été demandé."""
        text, thought = "".join(content), "".join(thinking)
        async with SessionLocal() as session:
            if done and not text and not thought:  # rien d'écrit (erreur, arrêt immédiat)
                await session.execute(delete(Message).where(Message.id == answer_id))
                await session.commit()
                return False
            stop = await session.scalar(
                update(Message)
                # Une sauvegarde « en cours » n'écrase jamais la version finale
                .where(Message.id == answer_id, Message.generating_at.is_not(None))
                .values(
                    content=text,
                    thinking=thought or None,
                    sources=sources or None,
                    files=[f.model_dump(mode="json", exclude_defaults=True) for f in files] or None,
                    generating_at=None if done else datetime.now(UTC),
                )
                .returning(Message.stop_requested)
            )
            await session.commit()
            return bool(stop)

    def make_file(arguments: dict[str, Any], emit: Callable[[dict[str, Any]], None]) -> str:
        if len(files) >= file_tool.MAX_FILES:
            return f"Fichier non créé : {file_tool.MAX_FILES} fichiers au plus par réponse."
        spec = file_tool.parse(arguments)
        if isinstance(spec, str):
            return spec
        files.append(spec)
        emit({"type": "files", "files": [{"format": f.format, "title": f.title} for f in files]})
        return (
            f"Fichier « {spec.title} » ({spec.format.upper()}) créé : il s'affiche sous ta réponse. "
            "Présente-le maintenant (son rôle, puis quelques puces sur son contenu), sans lien."
        )

    async def search_web(arguments: dict[str, Any], emit: Callable[[dict[str, Any]], None]) -> str:
        query = str(arguments.get("query") or payload.content)[:300]
        emit({"type": "status", "message": f"Recherche sur Internet : « {query} »…"})
        web = await web_search.lookup(
            query,
            first_number=len(sources) + 1,
            max_chars=int(num_ctx * 0.25 * knowledge.CHARS_PER_TOKEN),
        )
        for notice in web.notices:
            emit({"type": "notice", "message": notice})
        if web.sources:
            sources.extend(web.sources)
            emit({"type": "sources", "sources": sources})
        emit({"type": "status", "message": "Lecture des pages trouvées…"})
        return web.text or "Aucun résultat exploitable sur Internet pour cette recherche."

    async def fitted_stream(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> AsyncIterator[ChatChunk]:
        """Appel du modèle avec un prompt ramené à son contexte ; si le serveur le juge encore trop
        long (estimation dépassée), nouvel essai avec moins de documents et d'historique."""
        share = 1.0
        # Fichier possible : il s'écrit dans la réponse, qui a donc besoin de plus de place
        output_share = prompt_budget.FILE_OUTPUT_SHARE if file_tool.FILE_TOOL in tools else prompt_budget.OUTPUT_SHARE
        for attempt in range(3):
            started_output = False
            try:
                prompt = prompt_budget.fit(messages, tools, num_ctx, share, output_share)
                async for chunk in provider.chat_stream(model_tag, prompt, tools=tools or None, **call_options):
                    started_output = True
                    yield chunk
                return
            except ProviderError as exc:
                if started_output or attempt == 2 or not prompt_budget.too_long(exc):
                    raise
                logger.info("Prompt trop long pour %s, nouvel essai plus court", model_tag)
                share *= 0.7

    async def produce(emit: Callable[[dict[str, Any]], None]) -> None:
        saved = False
        started = time.perf_counter()
        first_token_ms: float | None = None
        final: ChatChunk | None = None
        outcome, error_text = RequestStatus.CANCELLED, None  # tant qu'on n'est pas allé au bout
        emit({"type": "start", "model": model_info, "title": title})
        use_web = web_mode == "always"
        # Internet : la recherche part tout de suite, pendant celle dans les documents
        web_results = (
            asyncio.create_task(web_search.search(web_search.search_query(payload.content, previous_question)))
            if use_web
            else None
        )
        if payload.use_library or use_web:
            searching = " et sur Internet" if use_web else ""
            emit({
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
                        emit({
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
            emit({"type": "sources", "sources": sources})
        for notice in context.notices:
            emit({"type": "notice", "message": notice})
        # Ce qui se passe avant le premier mot : chargement du modèle (s'il n'est pas en mémoire),
        # puis lecture du prompt, d'autant plus longue qu'il y a d'historique et de documents.
        try:
            loaded = model_tag in {m.tag for m in await provider.running_models()}
        except ProviderError:
            loaded = True  # inconnu : on ne prétend pas charger
        reading = "des sources" if texts else "de la question"
        emit({
            "type": "status",
            "message": f"Lecture {reading}…" if loaded
            else f"Chargement du modèle en mémoire, puis lecture {reading}…",
        })
        try:
            searches = 0
            for round_ in range(MAX_TOOL_ROUNDS + 1):
                # Outils proposés tant que leur limite n'est pas atteinte (au dernier tour : aucun)
                last = round_ == MAX_TOOL_ROUNDS
                tools = [] if last else [
                    *([web_search.WEB_TOOL] if web_mode == "auto" and searches < web_search.MAX_AUTO_SEARCHES else []),
                    *([file_tool.FILE_TOOL] if make_files and len(files) < file_tool.MAX_FILES else []),
                ]
                calls: list[dict[str, Any]] = []
                said: list[str] = []
                async for chunk in fitted_stream(messages, tools):
                    if first_token_ms is None and (chunk.content or chunk.thinking):
                        first_token_ms = (time.perf_counter() - started) * 1000
                    if chunk.done:
                        final = chunk
                    calls += chunk.tool_calls
                    if chunk.tool_started == file_tool.NAME:
                        emit({"type": "status", "message": "Rédaction du fichier…"})
                    if chunk.thinking:
                        thinking.append(chunk.thinking)
                        emit({"type": "thinking", "content": chunk.thinking})
                    if chunk.content:
                        content.append(chunk.content)
                        said.append(chunk.content)
                        emit({"type": "token", "content": chunk.content})
                if not calls:
                    break
                # Le modèle a appelé des outils : on les exécute, puis il reprend avec leurs résultats
                messages.append({
                    "role": MessageRole.ASSISTANT.value,
                    "content": "".join(said),
                    "tool_calls": [{"function": {"name": c["name"], "arguments": c["arguments"]}} for c in calls],
                })
                for call in calls:
                    if call["name"] == file_tool.NAME and final is not None and final.truncated:
                        # Contexte plein pendant l'écriture : le fichier est coupé, donc illisible
                        result = file_tool.TRUNCATED
                    elif call["name"] == file_tool.NAME:
                        result = make_file(call["arguments"], emit)
                    elif call["name"] == web_search.WEB_TOOL["function"]["name"]:
                        searches += 1
                        result = await search_web(call["arguments"], emit)
                    else:
                        result = f"Outil inconnu : {call['name']}."
                    messages.append({"role": "tool", "tool_name": call["name"], "content": result})
            await save_answer(done=True)
            saved = True
            outcome = RequestStatus.OK
            emit({"type": "done", "message_id": answer_id})
        except ProviderError as exc:
            logger.warning("Erreur LLM (%s) : %s", model_tag, exc)
            outcome, error_text = RequestStatus.ERROR, str(exc)
            emit({"type": "error", "message": str(exc)})
        finally:
            # Génération interrompue (bouton Stop, erreur…) : on garde la réponse partielle.
            if not saved:
                await asyncio.shield(save_answer(done=True))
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

    async def heartbeat(task: asyncio.Task[None]) -> None:
        """Enregistre la réponse en cours chaque seconde et applique un « Stop » venu d'ailleurs."""
        while not task.done():
            await asyncio.sleep(SAVE_EVERY)
            if task.done():
                break
            try:
                if await save_answer(done=False):
                    task.cancel()
            except Exception:  # base momentanément injoignable : on réessaie
                logger.exception("Sauvegarde de la réponse en cours impossible")

    # La génération tourne en tâche de fond : quitter la page ne l'interrompt pas.
    # La page lit les événements tant qu'elle est ouverte ; sinon, elle relit la réponse enregistrée.
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def run() -> None:
        try:
            await produce(lambda event: queue.put_nowait(sse_event(event)))
        except asyncio.CancelledError:
            pass  # « Stop » : la réponse partielle est déjà enregistrée
        except Exception:
            logger.exception("Génération interrompue")
            queue.put_nowait(sse_event({"type": "error", "message": "Erreur inattendue pendant la réponse."}))
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(run())
    _track(answer_id, task)
    _track(None, asyncio.create_task(heartbeat(task)))

    async def stream() -> AsyncIterator[str]:
        while (event := await queue.get()) is not None:
            yield event

    return sse_response(stream())
