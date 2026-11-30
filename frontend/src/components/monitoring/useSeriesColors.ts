import { useColorScheme } from '@mui/material/styles';

// Palette catégorielle validée (skill dataviz, script validate_palette.js) :
// 3 premiers emplacements, sûrs pour les daltonismes dans les deux thèmes.
// En thème clair, l'orange et le vert d'eau sont sous 3:1 de contraste : chaque graphique
// a donc une légende et une vue tableau.
const LIGHT = ['#257de0', '#f47230', '#00b894'];
const DARK = ['#338ced', '#e76624', '#00a888'];
// Couleur de statut « critique » (erreurs), distincte des séries.
const CRITICAL = '#dc3c3d';

export function useSeriesColors() {
  const { mode, systemMode } = useColorScheme();
  const dark = (mode === 'system' ? systemMode : mode) === 'dark';
  return { series: dark ? DARK : LIGHT, critical: CRITICAL };
}
