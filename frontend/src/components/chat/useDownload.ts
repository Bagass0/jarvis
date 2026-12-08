import { useState } from 'react';

import { download } from '../../api/client';

/** Téléchargement d'un fichier de l'API, avec son état (en cours, erreur). */
export function useDownload() {
  const [busy, setBusy] = useState<string | null>(null); // chemin en cours de téléchargement
  const [error, setError] = useState<string | null>(null);

  const start = async (path: string) => {
    setBusy(path);
    setError(null);
    try {
      await download(path);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Téléchargement impossible');
    } finally {
      setBusy(null);
    }
  };

  return { busy, error, start };
}
