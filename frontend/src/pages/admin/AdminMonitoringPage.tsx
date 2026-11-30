import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Skeleton from '@mui/material/Skeleton';
import Stack from '@mui/material/Stack';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import { type ReactNode, useMemo, useState } from 'react';

import { fetchHistory, fetchOverview, type RangeKey } from '../../api/monitoring';
import PageHeader from '../../components/admin/PageHeader';
import EventLog from '../../components/monitoring/EventLog';
import { formatMs, formatNumber, formatPercent, formatSince, RANGE_LABEL } from '../../components/monitoring/format';
import RequestsTable from '../../components/monitoring/RequestsTable';
import StatusSection from '../../components/monitoring/StatusSection';
import TimeSeriesCard from '../../components/monitoring/TimeSeriesCard';
import { ModelPerformanceTable, UsageTiles } from '../../components/monitoring/UsageSection';
import { useSeriesColors } from '../../components/monitoring/useSeriesColors';
import { errorMessage } from '../../stores/notify';

const REFRESH_MS = 30_000; // même rythme que les relevés du worker

function Section({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <Box component="section" sx={{ mt: 4 }}>
      <Typography variant="h6" sx={{ fontWeight: 700 }}>
        {title}
      </Typography>
      {subtitle && (
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          {subtitle}
        </Typography>
      )}
      {!subtitle && <Box sx={{ mb: 2 }} />}
      {children}
    </Box>
  );
}

export default function AdminMonitoringPage() {
  const queryClient = useQueryClient();
  const [range, setRange] = useState<RangeKey>('24h');
  const colors = useSeriesColors();

  const overview = useQuery({
    queryKey: ['admin', 'monitoring', 'overview', range],
    queryFn: () => fetchOverview(range),
    placeholderData: keepPreviousData, // changer de période ne vide pas la page
    refetchInterval: REFRESH_MS,
  });
  const history = useQuery({
    queryKey: ['admin', 'monitoring', 'history', range],
    queryFn: () => fetchHistory(range),
    placeholderData: keepPreviousData,
    refetchInterval: REFRESH_MS,
  });

  const h = history.data;
  const timestamps = useMemo(() => (h ? h.timestamps.map((t) => new Date(t)) : []), [h]);
  const chartRange = h?.range ?? range;
  const dimmed = history.isPlaceholderData || (history.isFetching && history.isPlaceholderData);

  const refreshAll = () => queryClient.invalidateQueries({ queryKey: ['admin', 'monitoring'] });

  return (
    <>
      <PageHeader
        title="Monitoring"
        description="État de Jarvis en direct et historique : services, serveurs Ollama, machine et utilisation de l'IA."
      />

      {/* Un seul filtre, au-dessus de tout ce qu'il concerne */}
      <Stack direction="row" sx={{ alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
        <ToggleButtonGroup
          size="small"
          exclusive
          value={range}
          onChange={(_, value: RangeKey | null) => value && setRange(value)}
          aria-label="Période"
        >
          {(Object.keys(RANGE_LABEL) as RangeKey[]).map((key) => (
            <ToggleButton key={key} value={key} sx={{ px: 2 }}>
              {RANGE_LABEL[key]}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
        <Typography variant="body2" color="text.secondary">
          {overview.data ? `Mis à jour il y a ${formatSince(overview.data.generated_at)} · actualisation toutes les 30 s` : ' '}
        </Typography>
        <Box sx={{ flex: 1 }} />
        <Button size="small" startIcon={<RefreshRoundedIcon />} onClick={refreshAll} loading={overview.isFetching && !overview.isPlaceholderData}>
          Actualiser
        </Button>
      </Stack>

      {(overview.error || history.error) && (
        <Alert severity="error" sx={{ mt: 2 }}>
          {errorMessage(overview.error ?? history.error)}
        </Alert>
      )}

      {!overview.data ? (
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', md: 'repeat(3, 1fr)' }, mt: 3 }}>
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} variant="rounded" height={220} />
          ))}
        </Box>
      ) : (
        <>
          <Section title="État actuel" subtitle="Vérifié à chaque actualisation de la page.">
            <StatusSection data={overview.data} />
          </Section>

          <Section
            title="Utilisation de l'IA"
            subtitle={`Sur les dernières ${RANGE_LABEL[range]}. Une requête = une réponse générée.`}
          >
            <UsageTiles usage={overview.data.usage} />
            {h && (
              <Box
                sx={{
                  display: 'grid',
                  gap: 2,
                  mt: 2,
                  gridTemplateColumns: { xs: '1fr', lg: 'repeat(2, 1fr)' },
                }}
              >
                <TimeSeriesCard
                  title="Requêtes"
                  subtitle="Réponses générées par intervalle"
                  kind="bar"
                  range={chartRange}
                  timestamps={timestamps}
                  dimmed={dimmed}
                  format={(v) => formatNumber(v)}
                  series={[
                    {
                      key: 'ok',
                      label: 'Sans erreur',
                      data: h.requests.map((n, i) => n - h.errors[i]),
                      color: colors.series[0],
                      stack: 'total',
                    },
                    { key: 'errors', label: 'Erreurs', data: h.errors, color: colors.critical, stack: 'total' },
                  ]}
                />
                <TimeSeriesCard
                  title="Vitesse de génération"
                  subtitle="En tokens par seconde, moyenne des réponses réussies"
                  kind="line"
                  range={chartRange}
                  timestamps={timestamps}
                  dimmed={dimmed}
                  format={(v) => `${formatNumber(v, 1)} tok/s`}
                  axisFormat={(v) => formatNumber(v)}
                  series={[{ key: 'tps', label: 'Vitesse', data: h.tokens_per_second, color: colors.series[0] }]}
                />
              </Box>
            )}
            <Typography variant="subtitle1" sx={{ fontWeight: 600, mt: 3, mb: 1 }}>
              Performance par modèle
            </Typography>
            <ModelPerformanceTable usage={overview.data.usage} />
          </Section>

          {h && (
            <Section
              title="Historique de l'infrastructure"
              subtitle="Un relevé toutes les 30 s, conservé 30 jours. Un trou dans une courbe = aucun relevé (Jarvis arrêté)."
            >
              <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', lg: 'repeat(2, 1fr)' } }}>
                <TimeSeriesCard
                  title="Processeur et mémoire"
                  subtitle={overview.data.machine?.label ?? 'Machine'}
                  kind="line"
                  range={chartRange}
                  timestamps={timestamps}
                  dimmed={dimmed}
                  yMax={100}
                  format={(v) => formatPercent(v)}
                  series={[
                    { key: 'cpu', label: 'Processeur', data: h.cpu_percent, color: colors.series[0] },
                    { key: 'mem', label: 'Mémoire', data: h.mem_percent, color: colors.series[1] },
                  ]}
                />
                <TimeSeriesCard
                  title="Temps de réponse des serveurs Ollama"
                  subtitle="En millisecondes, moyenne par intervalle (un trou = serveur injoignable ou pas de relevé)"
                  kind="line"
                  range={chartRange}
                  timestamps={timestamps}
                  dimmed={dimmed}
                  format={(v) => formatMs(v)}
                  axisFormat={(v) => formatNumber(v)}
                  // La couleur suit le serveur (ordre d'identifiant), jamais son rang
                  series={h.providers.slice(0, 3).map((p, i) => ({
                    key: `p${p.id}`,
                    label: p.name,
                    data: p.latency_ms,
                    color: colors.series[i],
                  }))}
                />
              </Box>
            </Section>
          )}

          <Section title="Dernières requêtes" subtitle="Les 30 dernières réponses générées, tous utilisateurs confondus.">
            <RequestsTable />
          </Section>

          <Section title="Événements">
            <EventLog />
          </Section>
        </>
      )}
    </>
  );
}
