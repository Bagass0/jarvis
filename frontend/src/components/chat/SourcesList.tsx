import DescriptionOutlinedIcon from '@mui/icons-material/DescriptionOutlined';
import PublicRoundedIcon from '@mui/icons-material/PublicRounded';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Collapse from '@mui/material/Collapse';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { openDocument, type Source } from '../../api/knowledge';
import { errorMessage, useNotify } from '../../stores/notify';

/** Numéros cités dans la réponse : [1], [2][3], [1, 4]… */
function citedNumbers(content: string): Set<number> {
  const cited = new Set<number>();
  for (const match of content.matchAll(/\[(\d+(?:\s*[,;]\s*\d+)*)\]/g)) {
    for (const n of match[1].split(/[,;]/)) cited.add(Number(n.trim()));
  }
  return cited;
}

function SourceChip({ source }: { source: Source }) {
  const notify = useNotify((s) => s.notify);
  if (source.kind === 'web') {
    return (
      <Tooltip title={`${source.name} : ouvrir la page (${source.site})`}>
        <Chip
          size="small"
          variant="outlined"
          icon={<PublicRoundedIcon />}
          label={`[${source.n}] ${source.site} · ${source.name}`}
          component="a"
          href={source.url}
          target="_blank"
          rel="noopener noreferrer"
          clickable
          sx={{ maxWidth: '100%' }}
        />
      </Tooltip>
    );
  }
  const folder = source.path.split('/').slice(0, -1).join(' › ');
  const label = `[${source.n}] ${source.name}${source.location ? ` · ${source.location}` : ''}`;
  return (
    <Tooltip title={source.scope === 'conversation' ? 'Pièce jointe : cliquer pour ouvrir' : `${folder || 'Racine'} : cliquer pour ouvrir`}>
      <Chip
        size="small"
        variant="outlined"
        icon={<DescriptionOutlinedIcon />}
        label={label}
        onClick={() => openDocument(source.document_id).catch((e) => notify(errorMessage(e), 'error'))}
        sx={{ maxWidth: '100%' }}
      />
    </Tooltip>
  );
}

/** Sources d'une réponse : celles citées d'abord, les autres passages consultés repliés. */
export default function SourcesList({ sources, content, streaming }: { sources: Source[]; content: string; streaming?: boolean }) {
  const [open, setOpen] = useState(false);
  const cited = citedNumbers(content);
  const used = sources.filter((s) => cited.has(s.n));
  const others = sources.filter((s) => !cited.has(s.n));

  return (
    <Box sx={{ mt: 1.25 }}>
      {used.length > 0 && (
        <>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>
            Sources
          </Typography>
          <Stack direction="row" sx={{ gap: 0.75, flexWrap: 'wrap' }}>
            {used.map((s) => (
              <SourceChip key={s.n} source={s} />
            ))}
          </Stack>
        </>
      )}
      {others.length > 0 && !streaming && (
        <>
          <Button size="small" onClick={() => setOpen((v) => !v)} sx={{ mt: 0.5, px: 0.5 }}>
            {open ? 'Masquer' : used.length ? `+ ${others.length} autre(s) passage(s) consulté(s)` : `${others.length} passage(s) consulté(s)`}
          </Button>
          <Collapse in={open}>
            <Stack direction="row" sx={{ gap: 0.75, flexWrap: 'wrap', mt: 0.5 }}>
              {others.map((s) => (
                <SourceChip key={s.n} source={s} />
              ))}
            </Stack>
          </Collapse>
        </>
      )}
    </Box>
  );
}
