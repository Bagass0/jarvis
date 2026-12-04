import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Skeleton from '@mui/material/Skeleton';
import Stack from '@mui/material/Stack';
import Tab from '@mui/material/Tab';
import Tabs from '@mui/material/Tabs';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useSearchParams } from 'react-router';

import { fetchDashboard, type RangeKey } from '../../api/monitoring';
import { ModelFitTable, VerdictCard } from '../../components/monitoring/CapacitySection';
import EventLog from '../../components/monitoring/EventLog';
import { formatSince, RANGE_LABEL } from '../../components/monitoring/format';
import HealthBanner from '../../components/monitoring/HealthBanner';
import MeasuresPanel from '../../components/monitoring/MeasuresPanel';
import MetricDetailsDialog, { type DetailsPicker } from '../../components/monitoring/MetricDetailsDialog';
import RequestsTable from '../../components/monitoring/RequestsTable';
import { errorMessage } from '../../stores/notify';

const RANGES: RangeKey[] = ['15m', '24h', '7d', '30d', '90d'];

type View = 'summary' | 'measures' | 'logs';

/** Les vues : chacune répond à une seule question. */
const VIEWS: { key: View; label: string; question: string }[] = [
  { key: 'summary', label: 'Résumé', question: 'Tout va-t-il bien ? Faut-il faire évoluer la machine ?' },
  {
    key: 'measures',
    label: 'Mesures',
    question: 'Machine et GPU en direct, IA et serveurs sur 24 h. Clique sur une mesure pour voir son historique.',
  },
  { key: 'logs', label: 'Journal', question: 'Que s’est-il passé ? Alertes, incidents et dernières requêtes à l’IA.' },
];

export default function AdminMonitoringPage() {
  const queryClient = useQueryClient();
  const [params, setParams] = useSearchParams();
  const view = VIEWS.find((v) => v.key === params.get('vue'))?.key ?? 'summary';
  const [range, setRange] = useState<RangeKey>('24h');
  const [picker, setPicker] = useState<DetailsPicker | null>(null);
  const shownRange = view === 'summary' ? range : '24h'; // Mesures : 24 h, le détail choisit sa période

  const query = useQuery({
    queryKey: ['admin', 'monitoring', 'dashboard', shownRange],
    queryFn: () => fetchDashboard(shownRange),
    placeholderData: keepPreviousData, // changer de période garde l'affichage, estompé
    refetchInterval: shownRange === '15m' ? 10_000 : 30_000,
    enabled: view !== 'logs',
  });
  const data = query.data;

  return (
    <>
      <Typography variant="h5" sx={{ fontWeight: 700 }}>
        Monitoring
      </Typography>
      <Tabs
        value={view}
        onChange={(_, v: View) => setParams(v === 'summary' ? {} : { vue: v }, { replace: true })}
        variant="scrollable"
        scrollButtons={false}
        sx={{ borderBottom: 1, borderColor: 'divider', mt: 1 }}
      >
        {VIEWS.map((v) => (
          <Tab key={v.key} value={v.key} label={v.label} />
        ))}
      </Tabs>
      <Typography color="text.secondary" sx={{ mt: 1.5, mb: 2.5 }}>
        {VIEWS.find((v) => v.key === view)?.question}
      </Typography>

      {query.error && view !== 'logs' && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {errorMessage(query.error)}
        </Alert>
      )}

      {view === 'measures' && <MeasuresPanel data={data} onDetails={(pick) => setPicker(() => pick)} />}

      {view === 'logs' && (
        <Stack spacing={3}>
          <EventLog />
          <Box>
            <Typography variant="subtitle1" sx={{ fontWeight: 600, mb: 1 }}>
              Dernières requêtes à l'IA
            </Typography>
            <RequestsTable />
          </Box>
        </Stack>
      )}

      {view === 'summary' && (
        <>
          <Stack direction="row" sx={{ alignItems: 'center', gap: 2, flexWrap: 'wrap', mb: 3 }}>
            <ToggleButtonGroup
              size="small"
              exclusive
              value={range}
              onChange={(_, v: RangeKey | null) => v && setRange(v)}
              aria-label="Période"
            >
              {RANGES.map((key) => (
                <ToggleButton key={key} value={key} sx={{ px: { xs: 1.25, sm: 1.75 }, whiteSpace: 'nowrap' }}>
                  {RANGE_LABEL[key]}
                </ToggleButton>
              ))}
            </ToggleButtonGroup>
            <Typography variant="body2" color="text.secondary">
              {data ? `Mesuré il y a ${formatSince(data.generated_at)}` : ' '}
            </Typography>
            <Box sx={{ flex: 1 }} />
            <Button
              size="small"
              startIcon={<RefreshRoundedIcon />}
              onClick={() => queryClient.invalidateQueries({ queryKey: ['admin', 'monitoring'] })}
              loading={query.isFetching && !query.isPlaceholderData}
            >
              Actualiser
            </Button>
          </Stack>
          {!data ? (
            <Stack spacing={2}>
              <Skeleton variant="rounded" height={190} />
              <Skeleton variant="rounded" height={280} />
            </Stack>
          ) : (
            <Stack spacing={2} sx={{ opacity: query.isPlaceholderData ? 0.6 : 1, transition: 'opacity 150ms' }}>
              <HealthBanner health={data.health} range={data.range} />
              <VerdictCard verdict={data.verdict} />
              <Box component="section" sx={{ pt: 2 }}>
                <Stack direction="row" sx={{ alignItems: 'baseline', gap: 1.5, mb: 1.5, flexWrap: 'wrap' }}>
                  <Typography variant="subtitle2" sx={{ fontWeight: 800, letterSpacing: 0.8 }}>
                    MODÈLES
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    Chaque modèle est-il adapté à la machine qui le fait tourner ?
                  </Typography>
                </Stack>
                <ModelFitTable models={data.models} />
              </Box>
            </Stack>
          )}
        </>
      )}

      {picker && <MetricDetailsDialog pick={picker} onClose={() => setPicker(null)} />}
    </>
  );
}
