import type { RangeKey } from '../../api/monitoring';

export const RANGE_LABEL: Record<RangeKey, string> = {
  '1h': '1 h',
  '24h': '24 h',
  '7d': '7 j',
  '30d': '30 j',
};

export function formatMs(ms: number | null | undefined): string {
  if (ms == null) return '—';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(ms < 10_000 ? 1 : 0).replace('.', ',')} s`;
}

export function formatNumber(value: number | null | undefined, digits = 0): string {
  if (value == null) return '—';
  return value.toLocaleString('fr-FR', { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

export function formatPercent(value: number | null | undefined): string {
  return value == null ? '—' : `${formatNumber(value, value < 10 && value % 1 !== 0 ? 1 : 0)} %`;
}

/** Libellé court d'un instant sur l'axe du temps, selon la période affichée. */
export function formatTick(date: Date, range: RangeKey): string {
  if (range === '1h' || range === '24h') {
    return date.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
  }
  if (range === '7d') {
    return date.toLocaleDateString('fr-FR', { weekday: 'short', day: 'numeric' }) + ` ${date.getHours()} h`;
  }
  return date.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
}

/** Libellé complet (infobulles, tableaux). */
export function formatDateTime(date: Date | string): string {
  return new Date(date).toLocaleString('fr-FR', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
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
