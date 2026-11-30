import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import LinearProgress from '@mui/material/LinearProgress';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

import type { MachineInfo, MonitoringOverview } from '../../api/monitoring';
import { formatBytes } from '../../utils/format';
import { formatMs, formatPercent, formatSince } from './format';
import { SERVICE_LABEL, serviceTone, StatusBadge } from './StatusBadge';

const cardSx = { p: 2, height: '100%' } as const;

function Line({ label, value }: { label: string; value: string }) {
  return (
    <Stack direction="row" sx={{ justifyContent: 'space-between', gap: 2 }}>
      <Typography variant="body2" color="text.secondary">
        {label}
      </Typography>
      <Typography variant="body2" sx={{ fontVariantNumeric: 'tabular-nums', textAlign: 'right' }}>
        {value}
      </Typography>
    </Stack>
  );
}

/** Jauge : ratio par rapport à une limite ; la couleur passe à l'alerte au-delà des seuils. */
function Meter({ label, percent, detail }: { label: string; percent: number; detail: string }) {
  const color = percent >= 90 ? 'error' : percent >= 75 ? 'warning' : 'primary';
  return (
    <Box>
      <Stack direction="row" sx={{ justifyContent: 'space-between', mb: 0.5 }}>
        <Typography variant="body2">{label}</Typography>
        <Typography variant="body2" sx={{ fontWeight: 600 }}>
          {formatPercent(percent)}
        </Typography>
      </Stack>
      <LinearProgress
        variant="determinate"
        value={Math.min(100, percent)}
        color={color}
        sx={{ height: 8, borderRadius: 4 }}
        aria-label={`${label} : ${Math.round(percent)} %`}
      />
      <Typography variant="caption" color="text.secondary">
        {detail}
      </Typography>
    </Box>
  );
}

function MachineCard({ machine }: { machine: MachineInfo | null }) {
  if (!machine) {
    return (
      <Paper variant="outlined" sx={cardSx}>
        <Typography sx={{ fontWeight: 600 }}>Machine</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
          Aucun relevé : le worker n'a pas encore tourné.
        </Typography>
      </Paper>
    );
  }
  const mem = (machine.mem_used_bytes / machine.mem_total_bytes) * 100;
  const disk = (machine.disk_used_bytes / machine.disk_total_bytes) * 100;
  return (
    <Paper variant="outlined" sx={cardSx}>
      <Typography sx={{ fontWeight: 600 }}>{machine.label}</Typography>
      <Typography variant="caption" color="text.secondary">
        {machine.cpu_count} cœurs · relevé il y a {formatSince(machine.sampled_at)}
      </Typography>
      <Stack spacing={1.5} sx={{ mt: 1.5 }}>
        <Meter label="Processeur" percent={machine.cpu_percent} detail="Moyenne depuis le relevé précédent" />
        <Meter
          label="Mémoire"
          percent={mem}
          detail={`${formatBytes(machine.mem_used_bytes)} / ${formatBytes(machine.mem_total_bytes)}`}
        />
        <Meter
          label="Disque"
          percent={disk}
          detail={`${formatBytes(machine.disk_used_bytes)} / ${formatBytes(machine.disk_total_bytes)}`}
        />
      </Stack>
      {machine.is_docker_desktop && (
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1.5 }}>
          Sur Mac, ce sont les chiffres de la machine virtuelle de Docker, pas du Mac entier. La
          mémoire utilisée par l'Ollama du Mac apparaît dans sa carte.
        </Typography>
      )}
    </Paper>
  );
}

/** État en direct : services de Jarvis, serveurs Ollama, machine. */
export default function StatusSection({ data }: { data: MonitoringOverview }) {
  return (
    <Box
      sx={{
        display: 'grid',
        gap: 2,
        gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', lg: 'repeat(3, 1fr)' },
      }}
    >
      <Paper variant="outlined" sx={cardSx}>
        <Typography sx={{ fontWeight: 600, mb: 1.5 }}>Services de Jarvis</Typography>
        <Stack spacing={1.75}>
          {data.services.map((s) => (
            <Box key={s.key}>
              <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center' }}>
                <Typography variant="body2">{s.name}</Typography>
                <StatusBadge tone={serviceTone(s.status)} label={SERVICE_LABEL[s.status]} />
              </Stack>
              <Typography variant="caption" color="text.secondary">
                {s.detail}
                {s.key === 'api' && s.since && ` · depuis ${formatSince(s.since)}`}
                {s.key === 'worker' && s.since && ` · dernier relevé il y a ${formatSince(s.since)}`}
                {s.latency_ms != null && ` · ${formatMs(s.latency_ms)}`}
              </Typography>
            </Box>
          ))}
          {data.database_size_bytes != null && (
            <Line label="Taille de la base" value={formatBytes(data.database_size_bytes)} />
          )}
        </Stack>
      </Paper>

      {data.providers.map((p) => (
        <Paper key={p.id} variant="outlined" sx={cardSx}>
          <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'flex-start', gap: 1 }}>
            <Box sx={{ minWidth: 0 }}>
              <Typography sx={{ fontWeight: 600 }} noWrap>
                {p.name}
              </Typography>
              {p.is_primary && <Chip size="small" color="primary" label="Utilisé par Jarvis" sx={{ mt: 0.5 }} />}
            </Box>
            <StatusBadge tone={p.online ? 'ok' : 'down'} label={p.online ? 'En ligne' : 'Hors ligne'} />
          </Stack>
          <Stack spacing={0.75} sx={{ mt: 1.5 }}>
            <Line label="Temps de réponse" value={formatMs(p.latency_ms)} />
            <Line label="Disponibilité (période)" value={formatPercent(p.availability_pct)} />
            {p.version && <Line label="Version d'Ollama" value={p.version} />}
          </Stack>
          <Typography variant="body2" sx={{ mt: 1.5, mb: 0.5 }}>
            Modèles en mémoire
          </Typography>
          {p.loaded_models.length === 0 ? (
            <Typography variant="caption" color="text.secondary">
              {p.online ? 'Aucun (chargés à la première question, puis libérés après inactivité).' : '—'}
            </Typography>
          ) : (
            <Stack spacing={0.5}>
              {p.loaded_models.map((m) => (
                <Line
                  key={m.tag}
                  label={m.tag}
                  value={`${formatBytes(m.size_bytes)} · ${
                    m.vram_bytes >= m.size_bytes * 0.95
                      ? 'GPU'
                      : m.vram_bytes > 0
                        ? `GPU ${Math.round((m.vram_bytes / m.size_bytes) * 100)} %`
                        : 'processeur'
                  }`}
                />
              ))}
            </Stack>
          )}
          {!p.online && p.error && (
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
              {p.error}
            </Typography>
          )}
        </Paper>
      ))}

      <MachineCard machine={data.machine} />
    </Box>
  );
}
