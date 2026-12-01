import FavoriteRoundedIcon from '@mui/icons-material/FavoriteRounded';
import ListAltRoundedIcon from '@mui/icons-material/ListAltRounded';
import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Skeleton from '@mui/material/Skeleton';
import Stack from '@mui/material/Stack';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import { type ReactNode, useMemo, useState } from 'react';

import { type Dashboard, fetchDashboard, type Metric, type ProviderCard, type RangeKey } from '../../api/monitoring';
import { ModelFitTable, VerdictCard } from '../../components/monitoring/CapacitySection';
import EventLog from '../../components/monitoring/EventLog';
import { formatPercent, formatSince, formatValue, RANGE_LABEL } from '../../components/monitoring/format';
import HealthBanner from '../../components/monitoring/HealthBanner';
import MetricCard from '../../components/monitoring/MetricCard';
import MetricDetailsDialog, { type MetricDetails } from '../../components/monitoring/MetricDetailsDialog';
import RequestsTable from '../../components/monitoring/RequestsTable';
import { useSeriesColors } from '../../components/monitoring/useSeriesColors';
import { errorMessage } from '../../stores/notify';
import { formatBytes } from '../../utils/format';

const RANGES: RangeKey[] = ['15m', '24h', '7d', '30d', '90d'];

function Section({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <Box component="section" sx={{ mt: 4 }}>
      <Stack direction="row" sx={{ alignItems: 'baseline', gap: 1.5, mb: 1.5, flexWrap: 'wrap' }}>
        <Typography variant="subtitle2" sx={{ fontWeight: 800, letterSpacing: 0.8 }}>
          {title.toUpperCase()}
        </Typography>
        <Typography variant="body2" color="text.secondary">
          {subtitle}
        </Typography>
      </Stack>
      {children}
    </Box>
  );
}

const cardGrid = {
  display: 'grid',
  gap: 2,
  gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', lg: 'repeat(4, 1fr)' },
} as const;

const VALUE_HINT: Record<Metric['value_kind'], string | undefined> = {
  current: undefined,
  average: 'moyenne sur la période',
  total: 'au total sur la période',
};

const WITHIN_LABEL: Record<string, string> = {
  ttft: 'des réponses dans les seuils',
  speed: 'des réponses dans les seuils',
  errors: 'des intervalles dans les seuils',
};

/** Détails d'une mesure du catalogue (fenêtre « Détails »). */
function metricDetails(m: Metric): MetricDetails {
  const valueLabel = m.value_kind === 'current' ? 'Maintenant' : m.value_kind === 'total' ? 'Total' : 'Moyenne';
  return {
    title: m.label,
    description: m.description,
    unit: m.unit,
    kind: m.key === 'requests' ? 'bar' : 'line',
    series: [{ key: m.key, label: m.label, data: m.series }],
    stats: [
      { label: valueLabel, value: formatValue(m.value, m.unit) },
      { label: 'Moyenne', value: formatValue(m.average ?? m.value, m.unit) },
      { label: m.direction === 'below' ? 'Minimum' : 'Maximum', value: formatValue(m.extreme, m.unit) },
      { label: 'Dans les seuils', value: formatPercent(m.within_pct) },
    ],
    thresholdKey: m.direction ? m.key : undefined,
    direction: m.direction,
    warning: m.warning,
    critical: m.critical,
    defaultWarning: m.default_warning,
    defaultCritical: m.default_critical,
  };
}

function MetricCards({
  metrics,
  data,
  timestamps,
  dimmed,
  onDetails,
  hintPrefix,
}: {
  metrics: Metric[];
  data: Dashboard;
  timestamps: Date[];
  dimmed: boolean;
  onDetails: (d: MetricDetails) => void;
  hintPrefix?: string; // ex : nom du serveur pour les cartes GPU
}) {
  return (
    <>
      {metrics.map((m) => (
        <MetricCard
          key={`${hintPrefix ?? ''}${m.key}`}
          icon={m.key}
          title={m.label}
          status={m.status}
          value={m.value}
          valueHint={[hintPrefix, VALUE_HINT[m.value_kind] ?? (m.unit === 'bytes' ? 'maintenant' : undefined)]
            .filter(Boolean)
            .join(' · ') || undefined}
          unit={m.unit}
          average={m.value_kind === 'average' ? null : m.average}
          extreme={m.extreme}
          extremeLabel={m.direction === 'below' ? 'min.' : 'max.'}
          withinPct={m.within_pct}
          withinLabel={WITHIN_LABEL[m.key]}
          range={data.range}
          timestamps={timestamps}
          series={[{ key: m.key, label: m.label, data: m.series }]}
          kind={m.key === 'requests' ? 'bar' : 'line'}
          warning={m.warning}
          critical={m.critical}
          dimmed={dimmed}
          onDetails={() => onDetails(metricDetails(m))}
        />
      ))}
    </>
  );
}

/** Modèles en mémoire sur un serveur, avec leur part sur le GPU. */
function LoadedModels({ provider }: { provider: ProviderCard }) {
  return (
    <Box sx={{ mt: 1 }}>
      {provider.is_primary && <Chip size="small" color="primary" label="Utilisé par Jarvis" sx={{ mb: 1 }} />}
      <Typography variant="caption" color="text.secondary" component="div">
        {provider.loaded_models.length === 0
          ? provider.online
            ? 'Aucun modèle en mémoire pour l’instant.'
            : (provider.error ?? 'Serveur injoignable.')
          : 'En mémoire :'}
      </Typography>
      {provider.loaded_models.map((m) => {
        const gpu = m.size_bytes ? (m.vram_bytes / m.size_bytes) * 100 : 0;
        return (
          <Stack key={m.tag} direction="row" sx={{ justifyContent: 'space-between', gap: 1 }}>
            <Typography variant="caption" noWrap>
              {m.tag}
            </Typography>
            <Typography variant="caption" sx={{ fontVariantNumeric: 'tabular-nums', flexShrink: 0 }}>
              {formatBytes(m.size_bytes)} · {gpu >= 99.5 ? 'GPU' : gpu > 0 ? `GPU ${Math.round(gpu)} %` : 'processeur'}
            </Typography>
          </Stack>
        );
      })}
    </Box>
  );
}

export default function AdminMonitoringPage() {
  const queryClient = useQueryClient();
  const colors = useSeriesColors();
  const [tab, setTab] = useState<'health' | 'logs'>('health');
  const [range, setRange] = useState<RangeKey>('24h');
  const [details, setDetails] = useState<MetricDetails | null>(null);

  const query = useQuery({
    queryKey: ['admin', 'monitoring', 'dashboard', range],
    queryFn: () => fetchDashboard(range),
    placeholderData: keepPreviousData, // changer de période garde l'affichage, estompé
    refetchInterval: range === '15m' ? 10_000 : 30_000,
    enabled: tab === 'health',
  });
  const data = query.data;
  const timestamps = useMemo(() => (data ? data.timestamps.map((t) => new Date(t)) : []), [data]);
  const dimmed = query.isPlaceholderData;

  // Les cartes GPU n'apparaissent que si un GPU NVIDIA est mesuré
  const bySection = (section: Metric['section']) =>
    (data?.metrics ?? []).filter((m) => m.section === section && (m.available || !m.key.startsWith('gpu')));
  const gpuMissing = data ? data.metrics.filter((m) => m.key.startsWith('gpu')).every((m) => !m.available) : false;

  return (
    <>
      <Stack
        direction={{ xs: 'column', sm: 'row' }}
        sx={{ justifyContent: 'space-between', alignItems: { sm: 'flex-start' }, gap: 2, mb: 3 }}
      >
        <Box>
          <Typography variant="h5" sx={{ fontWeight: 700 }}>
            Monitoring
          </Typography>
          <Typography color="text.secondary">
            Les ressources de la machine, la santé de Jarvis et l'adéquation des modèles, en temps réel et dans
            le temps.
          </Typography>
        </Box>
        <ToggleButtonGroup size="small" exclusive value={tab} onChange={(_, v) => v && setTab(v)} aria-label="Vue">
          <ToggleButton value="health" sx={{ px: 2, gap: 0.75 }}>
            <FavoriteRoundedIcon fontSize="small" /> Santé
          </ToggleButton>
          <ToggleButton value="logs" sx={{ px: 2, gap: 0.75 }}>
            <ListAltRoundedIcon fontSize="small" /> Journal
          </ToggleButton>
        </ToggleButtonGroup>
      </Stack>

      {tab === 'logs' ? (
        <Stack spacing={3}>
          <EventLog />
          <Box>
            <Typography variant="subtitle1" sx={{ fontWeight: 600, mb: 1 }}>
              Dernières requêtes à l'IA
            </Typography>
            <RequestsTable />
          </Box>
        </Stack>
      ) : (
        <>
          {/* Un seul filtre, au-dessus de tout ce qu'il concerne */}
          <Stack direction="row" sx={{ alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
            <ToggleButtonGroup
              size="small"
              exclusive
              value={range}
              onChange={(_, v: RangeKey | null) => v && setRange(v)}
              aria-label="Période"
            >
              {RANGES.map((key) => (
                <ToggleButton key={key} value={key} sx={{ px: 1.75 }}>
                  {RANGE_LABEL[key]}
                </ToggleButton>
              ))}
            </ToggleButtonGroup>
            <Typography variant="body2" color="text.secondary">
              {data ? `Mesuré il y a ${formatSince(data.generated_at)} · relevé toutes les ${data.interval_seconds} s` : ' '}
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

          {query.error && (
            <Alert severity="error" sx={{ mt: 2 }}>
              {errorMessage(query.error)}
            </Alert>
          )}

          {!data ? (
            <Stack spacing={2} sx={{ mt: 3 }}>
              <Skeleton variant="rounded" height={190} />
              <Box sx={cardGrid}>
                {[0, 1, 2, 3].map((i) => (
                  <Skeleton key={i} variant="rounded" height={280} />
                ))}
              </Box>
            </Stack>
          ) : (
            <>
              <Box sx={{ mt: 3 }}>
                <HealthBanner health={data.health} range={data.range} />
              </Box>
              <Box sx={{ mt: 2 }}>
                <VerdictCard verdict={data.verdict} />
              </Box>

              <Section title="Machine" subtitle={`${data.machine_label} · ${data.cpu_count} cœurs`}>
                {data.is_docker_desktop && (
                  <Typography variant="body2" color="text.secondary" sx={{ mt: -0.5, mb: 1.5 }}>
                    Sur Mac, ce sont les chiffres de la machine virtuelle de Docker, pas du Mac entier : la mémoire
                    et le GPU qu'utilisent tes modèles sont dans « Modèles » et « Serveurs Ollama ».
                  </Typography>
                )}
                <Box sx={cardGrid}>
                  <MetricCards
                    metrics={bySection('machine')}
                    data={data}
                    timestamps={timestamps}
                    dimmed={dimmed}
                    onDetails={setDetails}
                  />
                </Box>
              </Section>

              <Section title="GPU" subtitle="Ce que l'IA demande au GPU, mesuré par Ollama">
                {data.gpu_servers.length === 0 ? (
                  <Typography variant="body2" color="text.secondary">
                    Aucun serveur Ollama n'a encore fait tourner de modèle sur un GPU. Sur Mac, bascule sur « Ollama
                    Mac (GPU) » dans Administration › Serveurs.
                  </Typography>
                ) : (
                  <>
                    <Typography variant="body2" color="text.secondary" sx={{ mt: -0.5, mb: 1.5 }}>
                      Mémoire GPU occupée par les modèles (rapportée par Ollama) et activité estimée à partir de la
                      durée des réponses.
                      {gpuMissing &&
                        " Le taux d'utilisation exact et la mémoire totale du GPU ne sont pas visibles depuis Docker sur Mac ; en production (GPU NVIDIA), ils s'affichent dans « Machine »."}
                    </Typography>
                    <Box sx={cardGrid}>
                      {data.gpu_servers.map((server) => (
                        <MetricCards
                          key={server.provider_id}
                          metrics={server.metrics}
                          data={data}
                          timestamps={timestamps}
                          dimmed={dimmed}
                          onDetails={setDetails}
                          hintPrefix={server.provider_name}
                        />
                      ))}
                    </Box>
                  </>
                )}
              </Section>

              <Section title="Modèles" subtitle="Chaque modèle est-il adapté à la machine qui le fait tourner ?">
                <ModelFitTable models={data.models} />
              </Section>

              <Section title="IA" subtitle="Ce que vivent les utilisateurs">
                <Box sx={cardGrid}>
                  <MetricCards
                    metrics={bySection('ia')}
                    data={data}
                    timestamps={timestamps}
                    dimmed={dimmed}
                    onDetails={setDetails}
                  />
                </Box>
              </Section>

              <Section title="Serveurs Ollama" subtitle="Disponibilité et temps de réponse">
                <Box sx={cardGrid}>
                  {data.providers.map((p, i) => {
                    const thresholds = data.provider_latency;
                    // La couleur suit le serveur (ordre d'affichage stable), jamais son rang de valeur
                    const series = [{ key: `p${p.id}`, label: p.name, data: p.latency_series, color: colors.series[i % 3] }];
                    return (
                      <MetricCard
                        key={p.id}
                        icon="server"
                        title={p.name}
                        status={p.status}
                        value={p.latency_ms}
                        valueHint="temps de réponse maintenant"
                        unit="ms"
                        average={p.average_latency_ms}
                        extreme={p.max_latency_ms}
                        extremeLabel="max."
                        withinPct={p.availability_pct}
                        withinLabel="du temps disponible"
                        range={data.range}
                        timestamps={timestamps}
                        series={series}
                        warning={thresholds.warning}
                        critical={thresholds.critical}
                        dimmed={dimmed}
                        extra={<LoadedModels provider={p} />}
                        onDetails={() =>
                          setDetails({
                            title: `${p.name} : temps de réponse`,
                            description:
                              'Temps de réponse du serveur Ollama à une requête simple. Un trou dans la courbe : serveur injoignable ou Jarvis arrêté.',
                            unit: 'ms',
                            series,
                            stats: [
                              { label: 'Maintenant', value: formatValue(p.latency_ms, 'ms') },
                              { label: 'Moyenne', value: formatValue(p.average_latency_ms, 'ms') },
                              { label: 'Maximum', value: formatValue(p.max_latency_ms, 'ms') },
                              { label: 'Disponibilité', value: formatPercent(p.availability_pct) },
                            ],
                            thresholdKey: thresholds.key,
                            direction: 'above',
                            warning: thresholds.warning,
                            critical: thresholds.critical,
                            defaultWarning: thresholds.default_warning,
                            defaultCritical: thresholds.default_critical,
                          })
                        }
                      />
                    );
                  })}
                </Box>
              </Section>
            </>
          )}
        </>
      )}

      <MetricDetailsDialog
        key={details?.title}
        details={details}
        range={data?.range ?? range}
        timestamps={timestamps}
        onClose={() => setDetails(null)}
      />
    </>
  );
}
