import CheckCircleRoundedIcon from '@mui/icons-material/CheckCircleRounded';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Collapse from '@mui/material/Collapse';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import FormControlLabel from '@mui/material/FormControlLabel';
import Link from '@mui/material/Link';
import MenuItem from '@mui/material/MenuItem';
import Radio from '@mui/material/Radio';
import RadioGroup from '@mui/material/RadioGroup';
import Stack from '@mui/material/Stack';
import Switch from '@mui/material/Switch';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useMutation } from '@tanstack/react-query';
import { useState, type FormEvent, type ReactNode } from 'react';

import {
  browseSource,
  createSource,
  INTERVALS,
  type SyncSource,
  type SyncSourceInput,
  updateSource,
} from '../../api/sources';
import { errorMessage } from '../../stores/notify';
import FolderPicker from './FolderPicker';

interface Props {
  source: SyncSource | null; // null = ajout
  onClose: () => void;
  onSaved: (source: SyncSource) => void;
}

interface FormState {
  name: string;
  host: string;
  share: string;
  username: string;
  password: string;
  domain: string;
  port: string;
  scope: 'all' | 'some';
  folders: string[];
  interval: number;
  enabled: boolean;
}

function initialState(source: SyncSource | null): FormState {
  return {
    name: source?.name ?? '',
    host: source?.host ?? '',
    share: source?.share ?? '',
    username: source?.username ?? '',
    password: '',
    domain: source?.domain ?? '',
    port: String(source?.port ?? 445),
    scope: source && source.folders.length === 0 ? 'all' : 'some',
    folders: source?.folders ?? [],
    interval: source?.interval_minutes ?? 60,
    enabled: source?.enabled ?? true,
  };
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Box>
      <Typography variant="subtitle2" sx={{ mb: 1.25 }}>
        {title}
      </Typography>
      {children}
    </Box>
  );
}

/** Ajout ou modification d'un NAS : connexion, test, choix des dossiers, fréquence. */
export default function SourceDialog({ source, onClose, onSaved }: Props) {
  const [form, setForm] = useState<FormState>(() => initialState(source));
  const [advanced, setAdvanced] = useState(Boolean(source?.domain) || (source?.port ?? 445) !== 445);
  const [tree, setTree] = useState<Record<string, string[]> | null>(null);
  const editing = source !== null;

  // Changer un paramètre de connexion oblige à retester
  const setConnection = (patch: Partial<FormState>) => {
    setForm((f) => ({ ...f, ...patch }));
    setTree(null);
    test.reset();
  };

  const browseInput = (path: string) => ({
    source_id: source?.id ?? null,
    host: form.host.trim(),
    port: Number(form.port) || 445,
    share: form.share.trim(),
    username: form.username.trim(),
    password: form.password || null,
    domain: form.domain.trim(),
    path,
  });

  const test = useMutation({
    mutationFn: () => browseSource(browseInput('')),
    onSuccess: (result) => setTree({ '': result.folders }),
  });

  async function loadFolder(path: string) {
    const result = await browseSource(browseInput(path));
    setTree((t) => ({ ...(t ?? {}), [path]: result.folders }));
  }

  const save = useMutation({
    mutationFn: () => {
      const input: SyncSourceInput = {
        name: form.name.trim(),
        host: form.host.trim(),
        port: Number(form.port) || 445,
        share: form.share.trim(),
        username: form.username.trim(),
        password: form.password || null,
        domain: form.domain.trim(),
        folders: form.scope === 'all' ? [] : form.folders,
        interval_minutes: form.interval,
        enabled: form.enabled,
      };
      return source ? updateSource(source.id, input) : createSource(input);
    },
    onSuccess: onSaved,
  });

  const canTest = form.host.trim() && form.share.trim() && form.username.trim() && (form.password || editing);
  const valid =
    form.name.trim() && canTest && (form.scope === 'all' || form.folders.length > 0);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (valid) save.mutate();
  }

  const rootCount = tree?.['']?.length ?? 0;

  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth slotProps={{ paper: { component: 'form', onSubmit: submit } as object }}>
      <DialogTitle>{editing ? `Modifier « ${source.name} »` : 'Synchroniser un NAS'}</DialogTitle>
      <DialogContent>
        <Stack spacing={3} sx={{ pt: 1 }}>
          <Typography variant="body2" color="text.secondary">
            Jarvis relit le NAS régulièrement : les nouveaux fichiers et les modifications arrivent tout seuls dans la
            base. Il est en <strong>lecture seule</strong> : rien n'est jamais modifié ni supprimé sur le NAS.
          </Typography>

          <TextField
            label="Nom dans la base"
            placeholder="ex. : NAS Agence"
            required
            value={form.name}
            onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
            helperText="Dossier sous lequel les fichiers du NAS apparaîtront dans la base."
            slotProps={{ htmlInput: { maxLength: 100 } }}
          />

          <Section title="Connexion au NAS">
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
              <TextField
                label="Adresse IP du NAS"
                placeholder="ex. : 192.168.1.20"
                required
                value={form.host}
                onChange={(e) => setConnection({ host: e.target.value })}
                helperText="Plutôt l'adresse IP que le nom « .local »"
              />
              <TextField
                label="Nom du partage"
                placeholder="ex. : Documents"
                required
                value={form.share}
                onChange={(e) => setConnection({ share: e.target.value })}
                helperText="Le dossier partagé, tel qu'il apparaît dans le Finder"
              />
              <TextField
                label="Identifiant"
                required
                autoComplete="off"
                value={form.username}
                onChange={(e) => setConnection({ username: e.target.value })}
              />
              <TextField
                label="Mot de passe"
                type="password"
                required={!editing}
                autoComplete="new-password"
                placeholder={editing ? 'Inchangé' : undefined}
                value={form.password}
                onChange={(e) => setConnection({ password: e.target.value })}
                helperText={editing ? 'Laisse vide pour garder le mot de passe enregistré' : 'Chiffré sur le serveur Jarvis'}
              />
            </Box>
            <Link component="button" type="button" variant="body2" onClick={() => setAdvanced((a) => !a)} sx={{ mt: 1 }}>
              {advanced ? 'Masquer les options avancées' : 'Options avancées (domaine, port)'}
            </Link>
            <Collapse in={advanced}>
              <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: '2fr 1fr' }, mt: 2 }}>
                <TextField
                  label="Domaine"
                  value={form.domain}
                  onChange={(e) => setConnection({ domain: e.target.value })}
                  helperText="Seulement si le NAS est relié à un domaine Windows"
                />
                <TextField
                  label="Port"
                  type="number"
                  value={form.port}
                  onChange={(e) => setConnection({ port: e.target.value })}
                  helperText="445 par défaut"
                />
              </Box>
            </Collapse>
            <Stack direction="row" sx={{ alignItems: 'center', gap: 1.5, mt: 2, flexWrap: 'wrap' }}>
              <Button variant="outlined" disabled={!canTest} loading={test.isPending} onClick={() => test.mutate()}>
                Tester la connexion
              </Button>
              {tree && (
                <Stack direction="row" sx={{ alignItems: 'center', gap: 0.75, color: 'success.main' }}>
                  <CheckCircleRoundedIcon fontSize="small" />
                  <Typography variant="body2">
                    Connexion réussie · {rootCount} dossier{rootCount > 1 ? 's' : ''} à la racine du partage
                  </Typography>
                </Stack>
              )}
            </Stack>
            {test.error && (
              <Alert severity="error" sx={{ mt: 1.5 }}>
                {errorMessage(test.error)}
              </Alert>
            )}
          </Section>

          <Section title="Que synchroniser ?">
            <RadioGroup
              value={form.scope}
              onChange={(e) => setForm((f) => ({ ...f, scope: e.target.value as FormState['scope'] }))}
            >
              <FormControlLabel value="some" control={<Radio size="small" />} label="Seulement certains dossiers (recommandé)" />
              <FormControlLabel value="all" control={<Radio size="small" />} label="Tout le partage" />
            </RadioGroup>
            {form.scope === 'some' && (
              <Box sx={{ mt: 1 }}>
                {tree ? (
                  <FolderPicker
                    tree={tree}
                    loadFolder={loadFolder}
                    selected={form.folders}
                    onChange={(folders) => setForm((f) => ({ ...f, folders }))}
                  />
                ) : (
                  <Typography variant="body2" color="text.secondary">
                    Teste la connexion pour parcourir le NAS et cocher les dossiers.
                  </Typography>
                )}
                {form.folders.length > 0 && (
                  <Stack direction="row" sx={{ gap: 0.75, flexWrap: 'wrap', mt: 1.5 }}>
                    {form.folders.map((folder) => (
                      <Chip
                        key={folder}
                        size="small"
                        label={folder.split('/').join(' › ')}
                        onDelete={() => setForm((f) => ({ ...f, folders: f.folders.filter((x) => x !== folder) }))}
                      />
                    ))}
                  </Stack>
                )}
              </Box>
            )}
            <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
              Évite les dossiers sensibles (RH, salaires…) : toute la base est consultable par l'ensemble des utilisateurs.
              Formats lus : PDF, Word, PowerPoint, Excel, CSV, texte.
            </Typography>
          </Section>

          <Section title="Fréquence">
            <Stack direction={{ xs: 'column', sm: 'row' }} sx={{ gap: 2, alignItems: { sm: 'center' } }}>
              <TextField
                select
                size="small"
                label="Relire le NAS"
                value={form.interval}
                onChange={(e) => setForm((f) => ({ ...f, interval: Number(e.target.value) }))}
                sx={{ minWidth: 240 }}
              >
                {INTERVALS.map((i) => (
                  <MenuItem key={i.value} value={i.value}>
                    {i.label}
                  </MenuItem>
                ))}
              </TextField>
              <FormControlLabel
                control={<Switch checked={form.enabled} onChange={(e) => setForm((f) => ({ ...f, enabled: e.target.checked }))} />}
                label="Synchronisation automatique"
              />
            </Stack>
          </Section>

          {save.error && <Alert severity="error">{errorMessage(save.error)}</Alert>}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Annuler</Button>
        <Button type="submit" variant="contained" disabled={!valid} loading={save.isPending}>
          {editing ? 'Enregistrer' : 'Ajouter et synchroniser'}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
