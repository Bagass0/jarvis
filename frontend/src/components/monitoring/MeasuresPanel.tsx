import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import { keyframes } from '@mui/material/styles';
import Typography from '@mui/material/Typography';
import { type ReactNode, useEffect, useMemo, useState } from 'react';

import {
  type Dashboard,
  type LiveReading,
  type Metric,
  type ProviderCard,
  type Status,
  streamLive,
} from '../../api/monitoring';
import { formatPercent, formatRate, formatSize, formatValue, gpuShare, RANGE_PHRASE } from './format';
import { type DetailsPicker, metricDetails } from './MetricDetailsDialog';
import Tile from './Tile';
import { useSeriesColors } from './useSeriesColors';

const MAX_READINGS = 90; // 3 min à une mesure toutes les 2 s
const PERIOD = RANGE_PHRASE['24h']; // mesures non suivies en direct : dernières 24 h

const pulse = keyframes`
  0% { box-shadow: 0 0 0 0 currentColor; }
  70% { box-shadow: 0 0 0 6px transparent; }
  100% { box-shadow: 0 0 0 0 transparent; }
`;

/** Flux des mesures en direct, avec reconnexion automatique. */
function useLiveReadings() {
  const [readings, setReadings] = useState<LiveReading[]>([]);
  const [connected, setConnected] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    let retry: number | undefined;
    const connect = async () => {
      try {
        for await (const event of streamLive(controller.signal)) {
          setConnected(true);
          if (event.type === 'history') setReadings(event.readings.slice(-MAX_READINGS));
          else setReadings((previous) => [...previous.slice(-(MAX_READINGS - 1)), event.reading]);
        }
      } catch {
        // page fermée, API redémarrée, réseau coupé : on réessaie
      }
      setConnected(false);
      if (!controller.signal.aborted) retry = window.setTimeout(connect, 3000);
    };
    void connect();
    return () => {
      controller.abort();
      window.clearTimeout(retry);
    };
  }, []);
  return { readings, connected };
}

/** Horloge : pour détecter que les mesures n'arrivent plus. */
function useNow(everyMs: number) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), everyMs);
    return () => window.clearInterval(id);
  }, [everyMs]);
  return now;
}

function statusOf(value: number | null, metric: Metric | undefined): Status {
  if (value == null) return 'unknown';
  if (metric?.critical != null && value >= metric.critical) return 'critical';
  if (metric?.warning != null && value >= metric.warning) return 'warning';
  return 'ok';
}

const pct = (used: number | null, total: number | null) => (used == null || !total ? null : (used / total) * 100);
const sum = (a: number | null, b: number | null) => (a == null ? null : a + (b ?? 0));

/** Grille qui remplit ses lignes : autant de colonnes que de tuiles (5 au plus sur grand écran). */
const grid = (count: number) => ({
  display: 'grid',
  gap: 1.5,
  gridTemplateColumns: {
    xs: '1fr',
    sm: `repeat(${Math.min(count, 2)}, 1fr)`,
    md: `repeat(${Math.min(count, 3)}, 1fr)`,
    lg: `repeat(${Math.min(count, 5)}, 1fr)`,
  },
});

function Group({ title, subtitle, live, children }: { title: string; subtitle: ReactNode; live?: boolean; children: ReactNode }) {
  return (
    <Box component="section" sx={{ '& + &': { mt: 4 } }}>
      <Stack direction="row" sx={{ alignItems: 'center', gap: 1.25, mb: 1.5, flexWrap: 'wrap' }}>
        <Typography variant="subtitle2" sx={{ fontWeight: 800, letterSpacing: 0.8 }}>
          {title.toUpperCase()}
        </Typography>
        {live !== undefined && (
          <Box
            sx={{
              width: 8,
              height: 8,
              borderRadius: '50%',
              color: live ? 'success.main' : 'text.disabled',
              bgcolor: 'currentColor',
              animation: live ? `${pulse} 2s infinite` : 'none',
            }}
          />
        )}
        <Typography variant="body2" color="text.secondary">
          {subtitle}
        </Typography>
      </Stack>
      {children}
    </Box>
  );
}

/** Caption d'une mesure sur 24 h : « moyenne sur 24 h · max. 129 s ». */
function periodCaption(m: Metric): string {
  const extreme = m.extreme == null ? null : `${m.direction === 'below' ? 'min.' : 'max.'} ${formatValue(m.extreme, m.unit)}`;
  if (m.value_kind === 'total') return PERIOD;
  if (m.value_kind === 'average') return [`moyenne ${PERIOD}`, extreme].filter(Boolean).join(' · ');
  return [extreme && `${extreme} ${PERIOD}`, m.average != null && `moy. ${formatValue(m.average, m.unit)}`]
    .filter(Boolean)
    .join(' · ');
}

function providerDetails(p: ProviderCard, d: Dashboard) {
  return {
    title: `${p.name} : temps de réponse`,
    description:
      'Temps de réponse du serveur Ollama à une requête simple. Un trou dans la courbe : serveur injoignable ou Jarvis arrêté.',
    unit: 'ms' as const,
    series: [{ key: `p${p.id}`, label: p.name, data: p.latency_series }],
    stats: [
      { label: 'Maintenant', value: formatValue(p.latency_ms, 'ms') },
      { label: 'Moyenne', value: formatValue(p.average_latency_ms, 'ms') },
      { label: 'Maximum', value: formatValue(p.max_latency_ms, 'ms') },
      { label: 'Disponibilité', value: formatPercent(p.availability_pct) },
    ],
    direction: 'above' as const,
    warning: d.provider_latency.warning,
    critical: d.provider_latency.critical,
  };
}

interface Props {
  data: Dashboard | undefined; // dernières 24 h : seuils, et mesures non suivies en direct
  onDetails: (pick: DetailsPicker) => void;
}

/**
 * Toutes les mesures, au même format : la machine et le GPU en direct (toutes les 2 s, 3 dernières
 * minutes), l'IA et les serveurs sur 24 h. Un clic sur une tuile ouvre son historique.
 */
export default function MeasuresPanel({ data, onDetails }: Props) {
  const { readings, connected } = useLiveReadings();
  const now = useNow(1000);
  const colors = useSeriesColors();
  const metric = (key: string) => data?.metrics.find((m) => m.key === key);
  const details = (keys: string[], title?: string) => () =>
    onDetails((d) => metricDetails(keys.map((k) => d.metrics.find((m) => m.key === k)), title));
  const timestamps = useMemo(() => (data ? data.timestamps.map((t) => new Date(t)) : []), [data]);

  const last = readings.at(-1);
  const interval = last?.interval_seconds ?? 2;
  const live = connected && !!last && now - new Date(last.at).getTime() < interval * 1000 * 3 + 2000;
  const dates = useMemo(() => readings.map((r) => new Date(r.at)), [readings]);
  const series = (pick: (r: LiveReading) => number | null) => readings.map(pick);
  const isDockerDesktop = data?.is_docker_desktop ?? false;

  // GPU : mesuré directement (NVIDIA, ou Mac via l'agent), sinon ce qu'en dit Ollama
  const gpuMeasured = last?.gpu_util_percent != null;
  const loaded = last?.loaded_models ?? [];
  const modelsVram = loaded.reduce((total, m) => total + m.vram_bytes, 0);
  const memPct = pct(last?.mem_used_bytes ?? null, last?.mem_total_bytes ?? null);
  const pressure = last?.memory_pressure_percent ?? null;
  const gpuMemPct = pct(last?.gpu_mem_used_bytes ?? null, last?.gpu_mem_total_bytes ?? null);
  const gpuActivity = gpuMeasured
    ? []
    : (data?.gpu_servers ?? []).flatMap((server) =>
        server.metrics.filter((m) => m.key === 'gpu_activity').map((m) => ({ server, m })),
      );
  const gpuTiles =
    Number(gpuMeasured) +
    Number(last?.gpu_mem_used_bytes != null || loaded.length > 0) +
    Number(last?.gpu_temp_c != null) +
    gpuActivity.length;
  const aiKeys = ['ttft', 'speed', 'errors', 'requests'].filter((key) => metric(key)?.available);
  const dbShown = !!metric('db_latency')?.available;
  const machine = last ? (last.host ? last.machine_label : isDockerDesktop ? 'Machine virtuelle de Docker' : 'Serveur') : null;
  const liveSubtitle = live
    ? `${machine} · en direct, toutes les ${interval} s`
    : connected
      ? 'En attente des mesures… (le worker est-il démarré ?)'
      : 'Connexion…';

  /** Tuile d'une mesure suivie sur 24 h (pas en direct). */
  const periodTile = (m: Metric, color: string, pick: DetailsPicker, hint?: string) => (
    <Tile
      key={`${hint ?? ''}${m.key}`}
      icon={m.key}
      title={hint ? `${m.label} · ${hint}` : m.label}
      value={formatValue(m.value, m.unit)}
      caption={periodCaption(m)}
      status={m.status}
      data={m.series}
      dates={timestamps}
      unit={m.unit}
      max={m.unit === 'percent' ? 100 : undefined}
      color={color}
      bar={m.key === 'requests'}
      withDate
      help={m.description}
      onDetails={() => onDetails(pick)}
    />
  );
  const catalogTile = (key: string, color: string) => {
    const m = metric(key);
    return m?.available ? periodTile(m, color, (d) => metricDetails([d.metrics.find((x) => x.key === key)])) : null;
  };

  return (
    <>
      {last && !last.host && isDockerDesktop && (
        <Alert severity="info" variant="outlined" sx={{ mb: 3 }}>
          Ces chiffres sont ceux de la <b>machine virtuelle de Docker</b>, pas du Mac : le GPU et la vraie mémoire du
          Mac n'y sont pas visibles. Pour les mesurer, lance l'agent de mesure du Mac : <code>make host-agent</code>{' '}
          (fait automatiquement par <code>make dev</code> et <code>make prod</code>).
        </Alert>
      )}

      <Group title="Machine" live={live} subtitle={liveSubtitle}>
        <Box sx={grid(5)}>
          <Tile
            icon="cpu"
            title="Processeur"
            value={formatPercent(last?.cpu_percent)}
            caption={last?.cpu_count ? `${last.cpu_count} cœurs` : ' '}
            status={statusOf(last?.cpu_percent ?? null, metric('cpu'))}
            data={series((r) => r.cpu_percent)}
            dates={dates}
            unit="percent"
            max={100}
            color={colors.series[0]}
            help="Charge moyenne de tous les cœurs."
            onDetails={details(['cpu'])}
          />
          <Tile
            icon="memory"
            title="Mémoire"
            value={formatPercent(memPct)}
            caption={
              last?.mem_total_bytes
                ? `${formatSize(last.mem_used_bytes)} / ${formatSize(last.mem_total_bytes)}` +
                  (pressure != null ? ` · pression ${formatPercent(pressure)}` : '')
                : ' '
            }
            // Sur Mac, une mémoire très remplie est normale : l'état suit la pression mémoire
            status={pressure != null ? statusOf(pressure, metric('memory_pressure')) : statusOf(memPct, metric('memory'))}
            data={series((r) => pct(r.mem_used_bytes, r.mem_total_bytes))}
            dates={dates}
            unit="percent"
            max={100}
            color={colors.series[0]}
            help="Mémoire vive utilisée. Sur Mac, la « pression mémoire » (comme dans le Moniteur d'activité) dit si elle manque vraiment : au-dessus de 80 %, ça ralentit."
            onDetails={details(pressure != null ? ['memory_pressure', 'memory'] : ['memory'], 'Mémoire')}
          />
          <Tile
            icon="swap"
            title="Écriture du swap"
            value={formatRate(last?.swap_out_bytes_per_s)}
            caption={last?.swap_used_bytes != null ? `${formatSize(last.swap_used_bytes)} occupés (pics passés)` : ' '}
            status={statusOf(last?.swap_out_bytes_per_s ?? null, metric('swap_activity'))}
            data={series((r) => r.swap_out_bytes_per_s)}
            dates={dates}
            unit="bytes_per_s"
            color={colors.series[0]}
            help="Mémoire poussée sur le disque en ce moment : à zéro, la RAM suffit, même si du swap est occupé (le système ne le libère que peu à peu)."
            onDetails={details(['swap_activity'])}
          />
          <Tile
            icon="disk"
            title="Espace disque"
            value={formatPercent(pct(last?.disk_used_bytes ?? null, last?.disk_total_bytes ?? null))}
            caption={last?.disk_total_bytes ? `${formatSize(last.disk_used_bytes)} / ${formatSize(last.disk_total_bytes)}` : ' '}
            status={statusOf(pct(last?.disk_used_bytes ?? null, last?.disk_total_bytes ?? null), metric('disk'))}
            data={series((r) => pct(r.disk_used_bytes, r.disk_total_bytes))}
            dates={dates}
            unit="percent"
            max={100}
            color={colors.series[0]}
            help="Modèles, documents et base de données. Au-delà de 90 %, les téléchargements de modèles peuvent échouer."
            onDetails={details(['disk'])}
          />
          <Tile
            icon="network"
            title="Réseau"
            value={formatRate(sum(last?.net_rx_bytes_per_s ?? null, last?.net_tx_bytes_per_s ?? null))}
            caption={
              last?.net_rx_bytes_per_s != null
                ? `↓ ${formatRate(last.net_rx_bytes_per_s)} · ↑ ${formatRate(last.net_tx_bytes_per_s)}`
                : ' '
            }
            status="ok"
            data={series((r) => sum(r.net_rx_bytes_per_s, r.net_tx_bytes_per_s))}
            dates={dates}
            unit="bytes_per_s"
            color={colors.series[0]}
            help="Débit entrant + sortant : téléchargements de modèles, synchronisation du NAS, utilisateurs."
            onDetails={details(['network'])}
          />
        </Box>
      </Group>

      <Group title="GPU" live={live} subtitle={gpuMeasured ? (last?.gpu_name ?? 'GPU') : 'non mesuré directement'}>
        <Box sx={grid(gpuTiles)}>
          {gpuMeasured && (
            <Tile
              icon="gpu_util"
              title="Utilisation du GPU"
              value={formatPercent(last?.gpu_util_percent)}
              caption="état jugé sur 5 min"
              // ~100 % pendant chaque réponse : normal ; l'état porte sur la moyenne des 5 dernières minutes
              status={metric('gpu_util')?.status ?? 'ok'}
              data={series((r) => r.gpu_util_percent)}
              dates={dates}
              unit="percent"
              max={100}
              color={colors.series[1]}
              help="Part du temps où le GPU calcule, mesurée sur le GPU lui-même. Proche de 100 % pendant qu'une réponse s'écrit, puis redescend : c'est normal."
              onDetails={details(['gpu_util'])}
            />
          )}
          {(last?.gpu_mem_used_bytes != null || loaded.length > 0) && (
            <Tile
              icon="gpu_memory"
              title={last?.host ? 'RAM utilisée par le GPU' : 'Mémoire vidéo (VRAM)'}
              value={formatSize(last?.gpu_mem_used_bytes ?? modelsVram)}
              caption={
                last?.gpu_mem_used_bytes != null
                  ? [
                      loaded.length ? `dont modèles d'IA ${formatSize(modelsVram)}` : null,
                      last.host
                        ? `sur les ${formatSize(last.gpu_mem_total_bytes)} partagés du Mac`
                        : `${formatPercent(gpuMemPct)} de ${formatSize(last.gpu_mem_total_bytes)}`,
                    ]
                      .filter(Boolean)
                      .join(' · ')
                  : 'Modèles chargés, selon Ollama'
              }
              status={last?.host ? 'ok' : statusOf(gpuMemPct, metric('gpu_memory'))}
              data={series((r) => r.gpu_mem_used_bytes ?? (r.loaded_models.length ? r.loaded_models.reduce((t, m) => t + m.vram_bytes, 0) : null))}
              dates={dates}
              unit="bytes"
              max={last?.gpu_mem_total_bytes ?? undefined}
              color={colors.series[1]}
              help={
                last?.host
                  ? 'Sur un Mac, il n’y a pas de mémoire vidéo séparée : le GPU prend sa mémoire dans la RAM, la même que le processeur. Ce chiffre est la part de RAM qu’il occupe en ce moment, surtout le modèle d’IA chargé. Ce n’est pas un problème tant que la pression mémoire reste verte.'
                  : 'Mémoire propre à la carte graphique, occupée surtout par le modèle d’IA chargé. Pleine n’est pas un problème ; un modèle qui ne tient pas déborde sur le processeur (voir « Modèles » dans le Résumé).'
              }
              onDetails={details(gpuMeasured ? ['gpu_memory'] : ['gpu_vram'])}
            />
          )}
          {last?.gpu_temp_c != null && (
            <Tile
              icon="gpu_temp"
              title="Température GPU"
              value={formatValue(last.gpu_temp_c, 'celsius')}
              caption=" "
              status={statusOf(last.gpu_temp_c, metric('gpu_temp'))}
              data={series((r) => r.gpu_temp_c)}
              dates={dates}
              unit="celsius"
              color={colors.series[1]}
              help="Au-delà de ~85 °C, le GPU ralentit pour se protéger."
              onDetails={details(['gpu_temp'])}
            />
          )}
          {/* Sans mesure directe : l'activité estimée d'après Ollama, sur 24 h */}
          {gpuActivity.map(({ server, m }) =>
            periodTile(
              m,
              colors.series[1],
              (d) =>
                metricDetails([d.gpu_servers.find((s) => s.provider_id === server.provider_id)?.metrics.find((x) => x.key === m.key)]),
              server.provider_name,
            ),
          )}
        </Box>
        {last && (
          <Stack direction="row" sx={{ alignItems: 'center', gap: 1, flexWrap: 'wrap', mt: 1.5 }}>
            <Typography variant="body2" sx={{ fontWeight: 600 }}>
              Modèles en mémoire{last.server ? ` sur « ${last.server} »` : ''} :
            </Typography>
            {!last.server_online ? (
              <Typography variant="body2" color="error.main">
                serveur injoignable
              </Typography>
            ) : loaded.length === 0 ? (
              <Typography variant="body2" color="text.secondary">
                aucun pour l'instant : il sera chargé dès qu'un modèle est choisi dans le chat.
              </Typography>
            ) : (
              loaded.map((m) => {
                const share = gpuShare(m);
                return (
                  <Chip
                    key={m.tag}
                    size="small"
                    variant="outlined"
                    label={`${m.tag} · ${formatSize(m.size_bytes)} · ${
                      share >= 99.5 ? '100 % GPU' : share > 0 ? `${Math.round(share)} % GPU, reste sur le processeur` : 'processeur seul (lent)'
                    }`}
                  />
                );
              })
            )}
          </Stack>
        )}
      </Group>

      {data && (
        <>
          <Group title="IA" subtitle={`ce que vivent les utilisateurs, ${PERIOD}`}>
            <Box sx={grid(aiKeys.length)}>{aiKeys.map((key) => catalogTile(key, colors.series[2]))}</Box>
          </Group>

          <Group title="Serveurs" subtitle={`temps de réponse, ${PERIOD}`}>
            <Box sx={grid(data.providers.length + Number(dbShown))}>
              {data.providers.map((p) => (
                <Tile
                  key={p.id}
                  icon="server"
                  title={p.name}
                  value={p.online ? formatValue(p.latency_ms, 'ms') : 'Injoignable'}
                  caption={[
                    p.is_primary ? 'utilisé par Jarvis' : null,
                    p.availability_pct != null ? `disponible ${formatPercent(p.availability_pct)}` : null,
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                  status={p.status}
                  data={p.latency_series}
                  dates={timestamps}
                  unit="ms"
                  color={colors.series[0]}
                  withDate
                  help="Temps de réponse du serveur Ollama à une requête simple."
                  onDetails={() =>
                    onDetails((d) => {
                      const current = d.providers.find((x) => x.id === p.id);
                      return current ? providerDetails(current, d) : null;
                    })
                  }
                />
              ))}
              {catalogTile('db_latency', colors.series[0])}
            </Box>
          </Group>
        </>
      )}
    </>
  );
}
