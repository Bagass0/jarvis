import Autocomplete from '@mui/material/Autocomplete';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import Divider from '@mui/material/Divider';
import FormControlLabel from '@mui/material/FormControlLabel';
import Link from '@mui/material/Link';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import Switch from '@mui/material/Switch';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useEffect, useState, type FormEvent } from 'react';

import { createAdminModel, fetchInstalledModels, updateAdminModel } from '../../api/endpoints';
import type { AdminModel, ModelCategory, ModelParams, Provider } from '../../api/types';
import { errorMessage, useNotify } from '../../stores/notify';
import { formatBytes } from '../../utils/format';

interface Props {
  open: boolean;
  model: AdminModel | null; // null = création
  providers: Provider[];
  onClose: () => void;
  onSaved: (model: AdminModel, pullNow: boolean) => void;
}

type ThinkChoice = 'auto' | 'on' | 'off';

interface FormState {
  providerId: number | '';
  tag: string;
  displayName: string;
  description: string;
  category: ModelCategory;
  temperature: string;
  numCtx: string;
  keepAlive: string;
  think: ThinkChoice;
  isEnabled: boolean;
  pullNow: boolean;
}

const CATEGORY_LABEL: Record<ModelCategory, string> = {
  chat: 'Chat (généraliste)',
  code: 'Code',
  vision: 'Vision (images)',
  embedding: 'Embeddings (indexation RAG)',
};

function initialState(model: AdminModel | null, providers: Provider[]): FormState {
  const p = model?.params ?? {};
  return {
    providerId: model?.provider_id ?? providers[0]?.id ?? '',
    tag: model?.tag ?? '',
    displayName: model?.display_name ?? '',
    description: model?.description ?? '',
    category: model?.category ?? 'chat',
    temperature: p.temperature?.toString() ?? '',
    numCtx: p.num_ctx?.toString() ?? '',
    keepAlive: p.keep_alive ?? '',
    think: p.think == null ? 'auto' : p.think ? 'on' : 'off',
    isEnabled: model?.is_enabled ?? true,
    pullNow: true,
  };
}

function toParams(form: FormState): ModelParams {
  const num = (value: string, parse: (v: string) => number) =>
    value.trim() === '' || Number.isNaN(parse(value)) ? null : parse(value);
  return {
    temperature: num(form.temperature, Number.parseFloat),
    num_ctx: num(form.numCtx, (v) => Number.parseInt(v, 10)),
    keep_alive: form.keepAlive.trim() || null,
    think: form.think === 'auto' ? null : form.think === 'on',
  };
}

export default function ModelFormDialog({ open, model, providers, onClose, onSaved }: Props) {
  const isEdit = model !== null;
  const notify = useNotify((s) => s.notify);
  const [form, setForm] = useState<FormState>(() => initialState(model, providers));

  useEffect(() => {
    if (open) setForm(initialState(model, providers));
  }, [open, model, providers]);

  const set = <K extends keyof FormState>(key: K, value: FormState[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  // Modèles déjà présents sur le serveur, pas encore déclarés dans Jarvis → suggestions
  const installed = useQuery({
    queryKey: ['admin', 'installed', form.providerId],
    queryFn: () => fetchInstalledModels(Number(form.providerId)),
    enabled: open && !isEdit && form.providerId !== '',
    retry: false,
  });
  const suggestions = (installed.data ?? []).filter((m) => !m.registered);

  const save = useMutation({
    mutationFn: () => {
      const params = toParams(form);
      if (isEdit) {
        return updateAdminModel(model.id, {
          display_name: form.displayName.trim() || model.tag,
          description: form.description,
          category: form.category,
          params,
          is_enabled: form.isEnabled,
        });
      }
      return createAdminModel({
        provider_id: Number(form.providerId),
        tag: form.tag.trim(),
        display_name: form.displayName.trim(),
        description: form.description,
        category: form.category,
        params,
        is_enabled: form.isEnabled,
      });
    },
    onSuccess: (saved) => {
      notify(isEdit ? 'Modèle mis à jour.' : `Modèle « ${saved.display_name} » ajouté.`, 'success');
      onSaved(saved, !isEdit && form.pullNow && saved.installed === false);
    },
    onError: (err) => notify(errorMessage(err), 'error'),
  });

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <form onSubmit={handleSubmit}>
        <DialogTitle>{isEdit ? `Régler ${model.display_name}` : 'Ajouter un modèle'}</DialogTitle>
        <DialogContent>
          <Stack spacing={2.5} sx={{ pt: 1 }}>
            {!isEdit && (
              <>
                <TextField
                  select
                  label="Serveur"
                  value={form.providerId}
                  onChange={(e) => set('providerId', Number(e.target.value))}
                  required
                >
                  {providers.map((p) => (
                    <MenuItem key={p.id} value={p.id}>
                      {p.name} — {p.base_url}
                    </MenuItem>
                  ))}
                </TextField>
                <Autocomplete
                  freeSolo
                  options={suggestions.map((s) => s.tag)}
                  inputValue={form.tag}
                  onInputChange={(_, value) => set('tag', value)}
                  renderOption={(props, option) => {
                    const { key, ...rest } = props;
                    const size = suggestions.find((s) => s.tag === option)?.size_bytes;
                    return (
                      <li key={key} {...rest}>
                        {option}
                        <Typography variant="caption" color="text.secondary" sx={{ ml: 'auto' }}>
                          déjà installé · {formatBytes(size)}
                        </Typography>
                      </li>
                    );
                  }}
                  renderInput={(params) => (
                    <TextField
                      {...params}
                      label="Tag Ollama"
                      required
                      placeholder="ex : qwen3.5:9b"
                      helperText={
                        <>
                          Le nom exact du modèle sur{' '}
                          <Link href="https://ollama.com/library" target="_blank" rel="noreferrer">
                            ollama.com/library
                          </Link>
                          . Capacités et taille de contexte sont détectées automatiquement.
                        </>
                      }
                    />
                  )}
                />
              </>
            )}

            <TextField
              label="Nom affiché"
              value={form.displayName}
              onChange={(e) => set('displayName', e.target.value)}
              placeholder={isEdit ? model.tag : 'ex : Qwen 3.5 9B'}
            />
            <TextField
              label="Description"
              value={form.description}
              onChange={(e) => set('description', e.target.value)}
              multiline
              minRows={2}
            />
            <TextField
              select
              label="Catégorie"
              value={form.category}
              onChange={(e) => set('category', e.target.value as ModelCategory)}
            >
              {Object.entries(CATEGORY_LABEL).map(([value, label]) => (
                <MenuItem key={value} value={value}>
                  {label}
                </MenuItem>
              ))}
            </TextField>

            <Divider textAlign="left">
              <Typography variant="caption" color="text.secondary">
                Réglages d'inférence (vide = valeur par défaut d'Ollama)
              </Typography>
            </Divider>

            <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
              <TextField
                label="Température"
                type="number"
                value={form.temperature}
                onChange={(e) => set('temperature', e.target.value)}
                helperText="0 = précis, 1+ = créatif"
                slotProps={{ htmlInput: { min: 0, max: 2, step: 0.1 } }}
                fullWidth
              />
              <TextField
                label="Contexte (tokens)"
                type="number"
                value={form.numCtx}
                onChange={(e) => set('numCtx', e.target.value)}
                helperText="Plus grand = plus de RAM"
                slotProps={{ htmlInput: { min: 512, step: 1024 } }}
                fullWidth
              />
            </Stack>
            <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
              <TextField
                label="Garder en mémoire"
                value={form.keepAlive}
                onChange={(e) => set('keepAlive', e.target.value)}
                helperText="ex : 10m, 1h, -1 (toujours)"
                fullWidth
              />
              <TextField
                select
                label="Raisonnement"
                value={form.think}
                onChange={(e) => set('think', e.target.value as ThinkChoice)}
                helperText="Modèles « thinking » uniquement"
                fullWidth
              >
                <MenuItem value="auto">Par défaut du modèle</MenuItem>
                <MenuItem value="on">Activé (plus lent, plus juste)</MenuItem>
                <MenuItem value="off">Désactivé (plus rapide)</MenuItem>
              </TextField>
            </Stack>

            <Stack>
              <FormControlLabel
                control={
                  <Switch checked={form.isEnabled} onChange={(e) => set('isEnabled', e.target.checked)} />
                }
                label="Disponible pour les utilisateurs"
              />
              {!isEdit && (
                <FormControlLabel
                  control={
                    <Checkbox checked={form.pullNow} onChange={(e) => set('pullNow', e.target.checked)} />
                  }
                  label="Télécharger maintenant s'il n'est pas encore sur le serveur"
                />
              )}
            </Stack>
          </Stack>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button onClick={onClose}>Annuler</Button>
          <Button type="submit" variant="contained" loading={save.isPending}>
            {isEdit ? 'Enregistrer' : 'Ajouter'}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}
