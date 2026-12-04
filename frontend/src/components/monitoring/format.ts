import type { RangeKey, Unit } from '../../api/monitoring';

export const RANGE_LABEL: Record<RangeKey, string> = {
  '15m': '15 min',
  '24h': '24 h',
  '7d': '7 jours',
  '30d': '30 jours',
  '90d': '90 jours',
};

/** « sur 24 h », « sur 7 jours »… */
export const RANGE_PHRASE = Object.fromEntries(
  Object.entries(RANGE_LABEL).map(([key, label]) => [key, `sur ${label}`]),
) as Record<RangeKey, string>;

export function formatNumber(value: number | null | undefined, digits = 0): string {
  if (value == null) return '—';
  return value.toLocaleString('fr-FR', { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

export function formatMs(ms: number | null | undefined): string {
  if (ms == null) return '—';
  if (ms < 1) return '< 1 ms';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${formatNumber(ms / 1000, ms < 10_000 ? 1 : 0)} s`;
}

export function formatPercent(value: number | null | undefined): string {
  if (value == null) return '—';
  if (value > 0 && value < 1) return '< 1 %';
  return `${formatNumber(value, value < 10 && value % 1 !== 0 ? 1 : 0)} %`;
}

export function formatRate(bytesPerSecond: number | null | undefined): string {
  if (bytesPerSecond == null) return '—';
  const units = ['o/s', 'Ko/s', 'Mo/s', 'Go/s'];
  let value = bytesPerSecond;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i += 1;
  }
  return `${formatNumber(value, value < 10 && i > 0 ? 1 : 0)} ${units[i]}`;
}

/** Valeur complète, avec son unité (cartes, infobulles, tableaux). */
export function formatValue(value: number | null | undefined, unit: Unit): string {
  switch (unit) {
    case 'percent':
      return formatPercent(value);
    case 'ms':
      return formatMs(value);
    case 'tps':
      return value == null ? '—' : `${formatNumber(value, 1)} tok/s`;
    case 'bytes':
      return formatSize(value);
    case 'bytes_per_s':
      return formatRate(value);
    case 'celsius':
      return value == null ? '—' : `${formatNumber(value)} °C`;
    default:
      return formatNumber(value);
  }
}

export function formatSize(bytes: number | null | undefined): string {
  if (bytes == null) return '—';
  if (bytes === 0) return '0 Go';
  const gb = bytes / 1024 ** 3;
  return gb >= 1 ? `${formatNumber(gb, gb < 10 ? 1 : 0)} Go` : `${formatNumber(bytes / 1024 ** 2)} Mo`;
}

/** Graduation d'axe : courte (l'unité figure dans le titre ou l'infobulle). */
export function formatAxis(value: number, unit: Unit): string {
  switch (unit) {
    case 'percent':
      return `${formatNumber(value)} %`;
    case 'ms':
      return value >= 1000 ? `${formatNumber(value / 1000)} s` : `${formatNumber(value)} ms`;
    case 'bytes':
      return `${formatNumber(value / 1024 ** 3, value < 10 * 1024 ** 3 && value % 1024 ** 3 !== 0 ? 1 : 0)} Go`;
    case 'bytes_per_s':
      return formatRate(value).replace('/s', '');
    case 'celsius':
      return `${formatNumber(value)}°`;
    default:
      return formatNumber(value);
  }
}

/** Libellé court d'un instant sur l'axe du temps, selon la période affichée. */
export function formatTick(date: Date, range: RangeKey): string {
  if (range === '15m' || range === '24h') {
    return date.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
  }
  if (range === '7d') return date.toLocaleDateString('fr-FR', { weekday: 'short', day: 'numeric' });
  return date.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
}

/** Libellé complet (infobulles, tableaux). */
export function formatDateTime(date: Date | string, withSeconds = false): string {
  return new Date(date).toLocaleString('fr-FR', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
    ...(withSeconds ? { second: '2-digit' } : {}),
  });
}

export function formatSince(iso: string | null): string {
  if (!iso) return '—';
  const seconds = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${hours} h`;
  return `${Math.round(hours / 24)} j`;
}

/** Part d'un modèle chargé qui tient sur le GPU, en %. */
export function gpuShare(model: { size_bytes: number; vram_bytes: number }): number {
  return model.size_bytes ? (model.vram_bytes / model.size_bytes) * 100 : 0;
}
