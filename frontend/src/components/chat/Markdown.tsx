import Box from '@mui/material/Box';
import type { SxProps, Theme } from '@mui/material/styles';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { memo } from 'react';

const markdownSx: SxProps<Theme> = {
  wordBreak: 'break-word',
  lineHeight: 1.65,
  '& > :first-of-type': { mt: 0 },
  '& > :last-child': { mb: 0 },
  '& p': { my: 1 },
  '& h1, & h2, & h3, & h4': { mt: 2, mb: 1, lineHeight: 1.3 },
  '& h1': { fontSize: '1.4rem' },
  '& h2': { fontSize: '1.25rem' },
  '& h3': { fontSize: '1.1rem' },
  '& ul, & ol': { pl: 3, my: 1 },
  '& li': { my: 0.25 },
  '& a': { color: 'primary.main' },
  '& code': {
    fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
    fontSize: '0.88em',
  },
  '& :not(pre) > code': { px: 0.5, py: 0.25, borderRadius: 0.5, bgcolor: 'action.hover' },
  '& pre': {
    p: 1.5,
    my: 1.5,
    borderRadius: 1.5,
    overflowX: 'auto',
    bgcolor: 'action.hover',
    border: 1,
    borderColor: 'divider',
  },
  '& blockquote': {
    m: 0,
    my: 1,
    pl: 2,
    borderLeft: 3,
    borderColor: 'divider',
    color: 'text.secondary',
  },
  '& table': { borderCollapse: 'collapse', my: 1.5, display: 'block', overflowX: 'auto' },
  '& th, & td': { border: 1, borderColor: 'divider', px: 1.25, py: 0.5, textAlign: 'left' },
  '& th': { bgcolor: 'action.hover' },
  '& hr': { border: 0, borderTop: 1, borderColor: 'divider', my: 2 },
};

const PLUGINS = [remarkGfm];

// Mémoïsé : pendant qu'une réponse s'écrit, l'historique n'est pas ré-analysé à chaque mot
export default memo(function Markdown({ children }: { children: string }) {
  return (
    <Box sx={markdownSx}>
      {/* Les modèles écrivent parfois <br> dans les tableaux : le HTML n'est pas interprété
          (sécurité), on le remplace donc par un séparateur lisible. */}
      <ReactMarkdown remarkPlugins={PLUGINS}>{children.replace(/<br\s*\/?>/gi, ' · ')}</ReactMarkdown>
    </Box>
  );
});
