import MenuRoundedIcon from '@mui/icons-material/MenuRounded';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Container from '@mui/material/Container';
import Drawer from '@mui/material/Drawer';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import useMediaQuery from '@mui/material/useMediaQuery';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import type { DragEvent } from 'react';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Link as RouterLink, useNavigate, useParams } from 'react-router';

import { streamSSE } from '../api/client';
import { createConversation, fetchConversation, fetchModels, loadModel } from '../api/endpoints';
import {
  deleteAttachment,
  fetchAttachments,
  fetchLibraryStats,
  isPending,
  type Source,
  uploadAttachments,
} from '../api/knowledge';
import type { ChatEvent } from '../api/types';
import ChatInput from '../components/chat/ChatInput';
import ConversationSidebar from '../components/chat/ConversationSidebar';
import MessageBubble, { type DisplayMessage } from '../components/chat/MessageBubble';
import ModelSelector from '../components/chat/ModelSelector';
import JarvisLogo from '../components/layout/JarvisLogo';
import { hasRole, useAuthStore } from '../stores/auth';
import { useChatPrefs } from '../stores/chatPrefs';
import { errorMessage, useNotify } from '../stores/notify';

/** Réponse en cours de génération (affichée avant d'être relue depuis le serveur). */
interface LiveExchange {
  convId: number;
  userContent: string;
  content: string;
  thinking: string;
  modelTag: string | null;
  sources: Source[];
  notices: string[];
  status: string | null;
}

const SUGGESTIONS = [
  'Explique-moi simplement ce qu’est un LLM',
  'Écris un script Python qui renomme des fichiers',
  'Aide-moi à organiser ma semaine',
];

export default function ChatPage() {
  const { conversationId } = useParams();
  const activeId = conversationId ? Number(conversationId) : null;
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const theme = useTheme();
  const isMobile = useMediaQuery(theme.breakpoints.down('md'));
  const [drawerOpen, setDrawerOpen] = useState(false);
  const notify = useNotify((s) => s.notify);
  const { webMode, setWebMode } = useChatPrefs();
  const [uploading, setUploading] = useState(0);
  const [dragging, setDragging] = useState(false);

  const modelsQuery = useQuery({ queryKey: ['models'], queryFn: fetchModels });
  const conversationQuery = useQuery({
    queryKey: ['conversation', activeId],
    queryFn: () => fetchConversation(activeId!),
    enabled: activeId !== null,
  });
  // Pièces jointes de la conversation (suivies pendant leur lecture)
  const attachmentsQuery = useQuery({
    queryKey: ['attachments', activeId],
    queryFn: () => fetchAttachments(activeId!),
    enabled: activeId !== null,
    refetchInterval: (q) => (q.state.data?.some(isPending) ? 1500 : false),
  });
  const attachments = activeId !== null ? (attachmentsQuery.data ?? []) : [];
  // La base de connaissances contient-elle des documents ? (sinon, pas d'interrupteur)
  const libraryStats = useQuery({
    queryKey: ['library', 'stats'],
    queryFn: fetchLibraryStats,
  });
  const libraryAvailable = (libraryStats.data?.ready ?? 0) > 0;

  const [selectedModelId, setSelectedModelId] = useState<number | null>(null);
  const [live, setLive] = useState<LiveExchange | null>(null);
  const [error, setError] = useState<{
    convId: number | null;
    message: string;
  } | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  // Changement de conversation : on remet à zéro le choix de modèle.
  // (L'erreur, elle, est liée à sa conversation via `convId` : pas besoin de l'effacer ici,
  // la navigation étant appliquée en transition, elle pourrait arriver après l'erreur.)
  useEffect(() => {
    setSelectedModelId(null);
  }, [activeId]);

  // ---------------------------------------------------------------- modèle effectif
  const models = modelsQuery.data;
  const isAvailable = (id: number | null | undefined): id is number =>
    id != null && !!models?.models.some((m) => m.id === id);
  const effectiveModelId =
    [selectedModelId, conversationQuery.data?.model_id, models?.default_strong_id, models?.models[0]?.id].find(
      isAvailable,
    ) ?? null;
  // Internet « Auto » : seulement avec un modèle qui sait décider seul (sinon, pas de recherche)
  const webAutoAvailable = !!models?.models.find((m) => m.id === effectiveModelId)?.web_auto;
  const effectiveWebMode = !models?.web_search || (webMode === 'auto' && !webAutoAvailable) ? 'off' : webMode;

  // Le modèle choisi se charge en mémoire tout de suite : le premier message n'attend pas.
  useEffect(() => {
    if (effectiveModelId != null) loadModel(effectiveModelId).catch(() => undefined);
  }, [effectiveModelId]);

  // ---------------------------------------------------------------- messages affichés
  const serverMessages = activeId !== null ? (conversationQuery.data?.messages ?? []) : [];
  const items: DisplayMessage[] = serverMessages
    .filter((m) => m.role !== 'system')
    .map((m) => ({
      key: `m${m.id}`,
      role: m.role as 'user' | 'assistant',
      content: m.content,
      thinking: m.thinking,
      modelTag: m.model_tag,
      sources: m.sources,
      exportPath:
        m.role === 'assistant' && m.content ? `/conversations/${activeId}/messages/${m.id}/export` : undefined,
    }));
  if (live && live.convId === activeId) {
    const last = serverMessages.at(-1);
    // Le serveur enregistre le message utilisateur dès l'envoi : on évite de l'afficher deux fois.
    if (!(last?.role === 'user' && last.content === live.userContent)) {
      items.push({
        key: 'live-user',
        role: 'user',
        content: live.userContent,
        thinking: null,
        modelTag: null,
      });
    }
    items.push({
      key: 'live-assistant',
      role: 'assistant',
      content: live.content,
      thinking: live.thinking || null,
      modelTag: live.modelTag,
      streaming: true,
      sources: live.sources,
      notices: live.notices,
      status: live.status,
    });
  }
  const streaming = live !== null;

  // Défilement automatique vers le bas (si l'utilisateur est déjà en bas de la conversation).
  const lastLength = (live?.content.length ?? 0) + (live?.thinking.length ?? 0);
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 160;
    if (nearBottom || !live) el.scrollTop = el.scrollHeight;
  }, [items.length, lastLength, activeId, live]);

  // ---------------------------------------------------------------- pièces jointes
  /** Conversation courante, créée si besoin (une pièce jointe peut précéder le premier message). */
  async function ensureConversation(): Promise<number> {
    if (activeId !== null) return activeId;
    const conversation = await createConversation({
      model_id: effectiveModelId,
    });
    navigate(`/chat/${conversation.id}`);
    queryClient.invalidateQueries({ queryKey: ['conversations'] });
    return conversation.id;
  }

  async function attach(files: File[]) {
    if (files.length === 0) return;
    setUploading((n) => n + files.length);
    try {
      const convId = await ensureConversation();
      const result = await uploadAttachments(convId, files);
      if (result.skipped.length) {
        notify(result.skipped.map((s) => `${s.path} : ${s.reason}`).join(' — '), 'warning');
      } else if (result.duplicates.length) {
        notify('Ce fichier est déjà joint à la conversation.', 'info');
      }
      await queryClient.invalidateQueries({
        queryKey: ['attachments', convId],
      });
    } catch (err) {
      notify(errorMessage(err), 'error');
    } finally {
      setUploading((n) => n - files.length);
    }
  }

  async function removeAttachment(id: number) {
    if (activeId === null) return;
    try {
      await deleteAttachment(activeId, id);
      await queryClient.invalidateQueries({
        queryKey: ['attachments', activeId],
      });
    } catch (err) {
      notify(errorMessage(err), 'error');
    }
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    attach(Array.from(event.dataTransfer.files));
  }

  // ---------------------------------------------------------------- envoi
  async function send(text: string) {
    if (streaming) return;
    setError(null);
    let convId = activeId;
    let aborted = false;
    try {
      if (convId === null) {
        const conversation = await createConversation({
          model_id: effectiveModelId,
        });
        convId = conversation.id;
        navigate(`/chat/${conversation.id}`);
      }
      setLive({
        convId,
        userContent: text,
        content: '',
        thinking: '',
        modelTag: null,
        sources: [],
        notices: [],
        status: null,
      });

      const controller = new AbortController();
      abortRef.current = controller;
      const events = streamSSE<ChatEvent>(
        `/conversations/${convId}/messages`,
        {
          content: text,
          model_id: effectiveModelId,
          use_library: libraryAvailable,
          web: effectiveWebMode,
        },
        controller.signal,
      );
      for await (const event of events) {
        if (event.type === 'start') {
          setLive((s) => s && { ...s, modelTag: event.model.tag });
          queryClient.invalidateQueries({ queryKey: ['conversations'] });
        } else if (event.type === 'sources') {
          setLive((s) => s && { ...s, sources: event.sources });
        } else if (event.type === 'status') {
          setLive((s) => s && { ...s, status: event.message });
        } else if (event.type === 'notice') {
          setLive((s) => s && { ...s, notices: [...s.notices, event.message] });
        } else if (event.type === 'thinking') {
          setLive((s) => s && { ...s, thinking: s.thinking + event.content, status: null });
        } else if (event.type === 'token') {
          setLive((s) => s && { ...s, content: s.content + event.content });
        } else if (event.type === 'error') {
          setError({ convId, message: event.message });
        }
      }
    } catch (err) {
      aborted = err instanceof DOMException && err.name === 'AbortError';
      if (!aborted) setError({ convId, message: errorMessage(err) });
    } finally {
      abortRef.current = null;
      if (convId !== null) {
        // Après un « Stop », le serveur enregistre la réponse partielle : on lui laisse un instant.
        if (aborted) await new Promise((resolve) => setTimeout(resolve, 400));
        await queryClient.refetchQueries({
          queryKey: ['conversation', convId],
        });
        queryClient.invalidateQueries({ queryKey: ['conversations'] });
      }
      setLive(null);
    }
  }

  // ---------------------------------------------------------------- rendu
  const noModel = modelsQuery.isSuccess && models?.models.length === 0;
  const effectiveModel = models?.models.find((m) => m.id === effectiveModelId);
  const isSuperAdmin = hasRole(user, 'superadmin');
  const manageButton = isSuperAdmin ? (
    <Button component={RouterLink} to="/admin/providers" color="inherit" size="small">
      Gérer
    </Button>
  ) : undefined;
  const title = activeId !== null ? (conversationQuery.data?.title ?? '…') : 'Nouvelle conversation';
  const empty = items.length === 0 && !conversationQuery.isLoading;

  const sidebar = <ConversationSidebar activeId={activeId} onNavigate={() => setDrawerOpen(false)} />;

  return (
    <Box sx={{ display: 'flex', flex: 1, minWidth: 0 }}>
      {isMobile ? (
        <Drawer open={drawerOpen} onClose={() => setDrawerOpen(false)}>
          {sidebar}
        </Drawer>
      ) : (
        <Box
          sx={{
            borderRight: 1,
            borderColor: 'divider',
            bgcolor: 'background.paper',
          }}
        >
          {sidebar}
        </Box>
      )}

      <Box
        sx={{
          flex: 1,
          minWidth: 0,
          display: 'flex',
          flexDirection: 'column',
          position: 'relative',
        }}
        onDragOver={(e) => {
          if (Array.from(e.dataTransfer.types).includes('Files')) {
            e.preventDefault();
            setDragging(true);
          }
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragging(false);
        }}
        onDrop={onDrop}
      >
        {dragging && (
          <Box
            sx={{
              position: 'absolute',
              inset: 8,
              zIndex: 10,
              border: 2,
              borderStyle: 'dashed',
              borderColor: 'primary.main',
              borderRadius: 3,
              bgcolor: 'background.paper',
              opacity: 0.95,
              display: 'grid',
              placeItems: 'center',
              pointerEvents: 'none',
            }}
          >
            <Typography variant="h6">Dépose tes fichiers pour les joindre à la conversation</Typography>
          </Box>
        )}
        {/* En-tête : titre + choix du modèle */}
        <Stack
          direction="row"
          sx={{
            px: 2,
            py: 1,
            gap: 1,
            alignItems: 'center',
            flexWrap: 'wrap',
            borderBottom: 1,
            borderColor: 'divider',
          }}
        >
          {isMobile && (
            <IconButton onClick={() => setDrawerOpen(true)} edge="start" aria-label="Conversations">
              <MenuRoundedIcon />
            </IconButton>
          )}
          <Typography noWrap sx={{ flex: 1, minWidth: 120, fontWeight: 600 }}>
            {title}
          </Typography>
          <ModelSelector data={models} value={effectiveModelId} onChange={setSelectedModelId} disabled={streaming} />
        </Stack>

        {/* Messages */}
        <Box ref={scrollRef} sx={{ flex: 1, overflowY: 'auto' }}>
          <Container maxWidth="md" sx={{ py: 3 }}>
            {empty ? (
              <Stack
                spacing={2}
                sx={{
                  alignItems: 'center',
                  textAlign: 'center',
                  mt: { xs: 4, md: 10 },
                }}
              >
                <JarvisLogo size={56} />
                <Typography variant="h5" sx={{ fontWeight: 700 }}>
                  Bonjour
                  {user?.full_name ? ` ${user.full_name.split(' ')[0]}` : ''}, que puis-je faire pour toi ?
                </Typography>
                <Typography color="text.secondary">
                  Choisis <b>Fort</b> pour les questions difficiles, <b>Rapide</b> pour les réponses instantanées.
                </Typography>
                <Stack
                  direction="row"
                  sx={{
                    gap: 1,
                    flexWrap: 'wrap',
                    justifyContent: 'center',
                    pt: 1,
                  }}
                >
                  {SUGGESTIONS.map((suggestion) => (
                    <Chip
                      key={suggestion}
                      label={suggestion}
                      variant="outlined"
                      onClick={() => send(suggestion)}
                      disabled={noModel || streaming}
                    />
                  ))}
                </Stack>
              </Stack>
            ) : (
              <Stack spacing={3}>
                {items.map((message) => (
                  <MessageBubble key={message.key} message={message} />
                ))}
              </Stack>
            )}
            {error && error.convId === activeId && (
              <Alert severity="error" sx={{ mt: 3 }} onClose={() => setError(null)}>
                {error.message}
              </Alert>
            )}
          </Container>
        </Box>

        {/* Saisie */}
        <Box sx={{ px: 2, pb: 2, pt: 1 }}>
          <Container maxWidth="md" disableGutters>
            {effectiveModel?.installed === false && (
              <Alert severity="warning" sx={{ mb: 1 }} action={manageButton}>
                « {effectiveModel.display_name} » n'est pas encore téléchargé sur le serveur
                {isSuperAdmin ? '.' : ' : un administrateur doit l’installer.'}
              </Alert>
            )}
            {effectiveModel?.installed === null && (
              <Alert severity="error" sx={{ mb: 1 }} action={manageButton}>
                Le serveur de « {effectiveModel.display_name} » est injoignable.
              </Alert>
            )}
            {noModel && (
              <Alert severity="warning" sx={{ mb: 1 }}>
                Aucun modèle n'est disponible. Un superAdmin doit en activer un dans Administration › Modèles.
              </Alert>
            )}
            <ChatInput
              onSend={send}
              onStop={() => abortRef.current?.abort()}
              streaming={streaming}
              disabled={noModel}
              attachments={attachments}
              uploading={uploading}
              onAttach={attach}
              onRemoveAttachment={removeAttachment}
              webMode={webMode}
              onWebModeChange={setWebMode}
              webAvailable={!!models?.web_search}
              webAutoAvailable={webAutoAvailable}
            />
          </Container>
        </Box>
      </Box>
    </Box>
  );
}
