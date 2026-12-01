// Lecture des fichiers et dossiers glissés-déposés ou choisis, avec leur chemin relatif.
import type { FileToSend } from '../api/knowledge';

const SKIPPED = (name: string) => name.startsWith('.') || name.startsWith('~$') || name === 'Thumbs.db';

/** Fichiers choisis via <input> (avec `webkitdirectory`, le chemin du dossier est conservé). */
export function filesFromInput(list: FileList | null): FileToSend[] {
  return Array.from(list ?? [])
    .filter((file) => !SKIPPED(file.name))
    .map((file) => ({ file, path: file.webkitRelativePath || file.name }));
}

function readEntries(reader: FileSystemDirectoryReader): Promise<FileSystemEntry[]> {
  return new Promise((resolve, reject) => reader.readEntries(resolve, reject));
}

async function walk(entry: FileSystemEntry, prefix: string, out: FileToSend[]): Promise<void> {
  if (SKIPPED(entry.name)) return;
  if (entry.isFile) {
    const file = await new Promise<File>((resolve, reject) =>
      (entry as FileSystemFileEntry).file(resolve, reject),
    );
    out.push({ file, path: `${prefix}${entry.name}` });
    return;
  }
  if (entry.isDirectory) {
    const reader = (entry as FileSystemDirectoryEntry).createReader();
    // readEntries renvoie les éléments par paquets : on lit jusqu'à épuisement
    for (;;) {
      const entries = await readEntries(reader);
      if (entries.length === 0) break;
      for (const child of entries) await walk(child, `${prefix}${entry.name}/`, out);
    }
  }
}

/** Fichiers ET dossiers déposés : les dossiers sont parcourus récursivement. */
export async function filesFromDrop(data: DataTransfer): Promise<FileToSend[]> {
  const entries = Array.from(data.items)
    .map((item) => (item.kind === 'file' ? item.webkitGetAsEntry() : null))
    .filter((entry): entry is FileSystemEntry => entry !== null);
  if (entries.length === 0) return filesFromInput(data.files);
  const out: FileToSend[] = [];
  for (const entry of entries) await walk(entry, '', out);
  return out;
}

/** Paquets d'envoi : quelques fichiers par requête, sans dépasser ~40 Mo. */
export function batches(files: FileToSend[], maxFiles = 10, maxBytes = 40 * 1024 * 1024): FileToSend[][] {
  const result: FileToSend[][] = [];
  let current: FileToSend[] = [];
  let size = 0;
  for (const item of files) {
    if (current.length && (current.length >= maxFiles || size + item.file.size > maxBytes)) {
      result.push(current);
      current = [];
      size = 0;
    }
    current.push(item);
    size += item.file.size;
  }
  if (current.length) result.push(current);
  return result;
}

export const ACCEPTED_EXTENSIONS = '.pdf,.docx,.pptx,.xlsx,.xlsm,.csv,.txt,.md';
