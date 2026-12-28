import { useEffect, useState, type FormEvent } from 'react';
import {
  Badge,
  Button,
  Card,
  CardContent,
  Checkbox,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  Heading,
  Input,
  Label,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
  Switch,
  Text,
  Textarea,
  toast,
} from '@/coop-ui';
import { ExternalLink, KeyRound, Pencil, Plus } from 'lucide-react';
import {
  api,
  ApiError,
  type CredentialItem,
  type InferenceCallConfig,
  type ModelCatalogItem,
  type ModelSpecCreatePayload,
} from '@/lib/api';
import { BindingCallSettings } from './BindingCallSettings';

interface ModelsPageProps {
  canWrite: boolean;
  canReadCredentials: boolean;
}

const NO_CREDENTIAL = '__none__';

type EditTab = 'binding' | 'spec';
type SpecEditorMode = 'form' | 'yaml';

export function ModelsPage({ canWrite, canReadCredentials }: ModelsPageProps) {
  const [models, setModels] = useState<ModelCatalogItem[]>([]);
  const [credentials, setCredentials] = useState<CredentialItem[]>([]);
  const [loading, setLoading] = useState(true);

  // Unified modal state: editingModel === null means "Add Model", non-null means "Edit Model"
  const [modalOpen, setModalOpen] = useState(false);
  const [editingModel, setEditingModel] = useState<ModelCatalogItem | null>(null);
  const [editTab, setEditTab] = useState<EditTab>('binding');
  const [specMode, setSpecMode] = useState<SpecEditorMode>('form');

  // Simple (Binding) tab state
  const [version, setVersion] = useState('');
  const [endpoint, setEndpoint] = useState('');
  const [credRef, setCredRef] = useState(NO_CREDENTIAL);
  const [savingBinding, setSavingBinding] = useState(false);
  const [savingCallSettings, setSavingCallSettings] = useState(false);

  // Advanced (New Version / Add Model) Form + YAML state
  const [loadingSpec, setLoadingSpec] = useState(false);
  const [savingSpec, setSavingSpec] = useState(false);
  const [specLoadedFor, setSpecLoadedFor] = useState<string | null>(null);
  const [specName, setSpecName] = useState('');
  const [specVersion, setSpecVersion] = useState('1');
  const [specModelId, setSpecModelId] = useState('');
  const [specRuntime, setSpecRuntime] =
    useState<ModelSpecCreatePayload['model']['runtime']>('endpoint');
  const [specEndpoint, setSpecEndpoint] = useState('');
  const [specFormat, setSpecFormat] =
    useState<ModelSpecCreatePayload['format']>('chat');
  const [specParser, setSpecParser] =
    useState<ModelSpecCreatePayload['parser']['type']>('verdict');
  const [specByop, setSpecByop] = useState(true);
  const [specInputTypes, setSpecInputTypes] = useState<Array<'text' | 'image' | 'audio'>>([
    'text',
  ]);
  const [specLabels, setSpecLabels] = useState('');
  const [specSystemPrompt, setSpecSystemPrompt] = useState('');
  const [specUserPrompt, setSpecUserPrompt] = useState('{{content}}');
  const [specModelCardUrl, setSpecModelCardUrl] = useState('');
  const [yamlText, setYamlText] = useState('');

  // The API requires credentials:manage whenever credential_ref is sent, including unchanged.
  const lockedByCredential = !canReadCredentials && Boolean(editingModel?.credentialRef);
  const busy = savingBinding || savingSpec || savingCallSettings;

  function updateCallSettings(modelId: string, callConfig: InferenceCallConfig) {
    setModels((items) => items.map((item) => item.id === modelId ? { ...item, callConfig } : item));
    setEditingModel((item) => item?.id === modelId ? { ...item, callConfig } : item);
  }

  async function refresh() {
    setLoading(true);
    try {
      const [modRes, credRes] = await Promise.all([
        api.listModels(),
        canReadCredentials
          ? api.listCredentials().catch(() => ({ credentials: [] }))
          : Promise.resolve({ credentials: [] }),
      ]);
      setModels(modRes.models);
      setCredentials(credRes.credentials);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to load models');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void refresh();
  }, [canReadCredentials]);

  function resetSpecFields() {
    setSpecLoadedFor(null);
    setSpecName('');
    setSpecVersion('1');
    setSpecModelId('');
    setSpecRuntime('endpoint');
    setSpecEndpoint('');
    setSpecFormat('chat');
    setSpecParser('verdict');
    setSpecByop(true);
    setSpecInputTypes(['text']);
    setSpecLabels('');
    setSpecSystemPrompt('');
    setSpecUserPrompt('{{content}}');
    setSpecModelCardUrl('');
    setYamlText('');
  }

  function openAddModel() {
    setEditingModel(null);
    setEditTab('spec');
    setSpecMode('form');
    resetSpecFields();
    setModalOpen(true);
  }

  function openEditModel(m: ModelCatalogItem) {
    setEditingModel(m);
    setEditTab('binding');
    setSpecMode('form');
    setVersion(m.version);
    setEndpoint(m.endpoint ?? '');
    setCredRef(m.credentialRef ?? NO_CREDENTIAL);
    resetSpecFields();
    setModalOpen(true);
  }

  async function loadExistingSpec(m: ModelCatalogItem) {
    const key = `${m.id}@${m.version}`;
    if (specLoadedFor === key) return;
    setLoadingSpec(true);
    try {
      const [spec, exportedYaml] = await Promise.all([
        api.getModelSpec(m.id, m.version),
        api.exportModelSpec(m.id, m.version),
      ]);
      const numericVer = Number(spec.version);
      const nextVersion =
        Number.isInteger(numericVer) && numericVer > 0
          ? String(numericVer + 1)
          : `${spec.version}-2`;
      setSpecName(spec.name);
      setSpecVersion(nextVersion);
      setSpecModelId(spec.model.id);
      setSpecRuntime(spec.model.runtime);
      setSpecEndpoint(spec.model.endpoint ?? '');
      setSpecFormat(spec.format);
      setSpecParser(spec.parser.type);
      setSpecByop(spec.policy_argument);
      setSpecInputTypes(spec.input_types.length > 0 ? spec.input_types : ['text']);
      setSpecLabels(spec.labels.join(', '));
      setSpecSystemPrompt(spec.prompt?.system ?? '');
      setSpecUserPrompt(spec.prompt?.user ?? '{{content}}');
      setSpecModelCardUrl(spec.model_card_url ?? '');
      setYamlText(exportedYaml);
      setSpecLoadedFor(key);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to load model spec');
    } finally {
      setLoadingSpec(false);
    }
  }

  function handleSelectTab(tab: EditTab) {
    setEditTab(tab);
    if (tab === 'spec' && editingModel) {
      void loadExistingSpec(editingModel);
    }
  }

  function toggleInputType(t: 'text' | 'image' | 'audio') {
    setSpecInputTypes((prev) =>
      prev.includes(t) ? prev.filter((x) => x !== t) : [...prev, t],
    );
  }

  async function handleSaveBinding(e: FormEvent) {
    e.preventDefault();
    if (!editingModel) return;
    setSavingBinding(true);
    try {
      await api.enableModel(editingModel.id, {
        version: version.trim(),
        endpoint: endpoint.trim() || null,
        credential_ref: credRef === NO_CREDENTIAL ? null : credRef,
      });
      toast.success(`Updated binding for ${editingModel.id}@v${version.trim()}`);
      setModalOpen(false);
      await refresh();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to update binding');
    } finally {
      setSavingBinding(false);
    }
  }

  async function handleSaveSpecForm(e: FormEvent) {
    e.preventDefault();
    if (specInputTypes.length === 0) {
      toast.error('Select at least one input type');
      return;
    }
    setSavingSpec(true);
    try {
      const payload: ModelSpecCreatePayload = {
        name: specName.trim(),
        version: specVersion.trim(),
        model: {
          id: specModelId.trim(),
          runtime: specRuntime,
          endpoint: specEndpoint.trim() || null,
        },
        format: specFormat,
        policy_argument: specByop,
        input_types: specInputTypes,
        parser: { type: specParser },
        labels: specLabels
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
        model_card_url: specModelCardUrl.trim() || null,
      };
      if (specFormat === 'chat' || specFormat === 'chat-harmony') {
        payload.prompt = {
          system: specSystemPrompt.trim() || null,
          user: specUserPrompt.trim() || '{{content}}',
        };
      }
      await api.registerModelSpec(payload);
      toast.success(`Registered ${payload.name}@v${payload.version}`);
      setModalOpen(false);
      await refresh();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to save model spec');
    } finally {
      setSavingSpec(false);
    }
  }

  async function handleImportYaml(dryRun: boolean) {
    if (!yamlText.trim()) return;
    setSavingSpec(true);
    try {
      const res = await api.importModelSpecs({ text: yamlText, dry_run: dryRun });
      if (dryRun) {
        toast.success(`Valid YAML (${res.count} model spec${res.count === 1 ? '' : 's'})`);
      } else {
        toast.success(`Imported ${res.count} model spec${res.count === 1 ? '' : 's'}`);
        setModalOpen(false);
        await refresh();
      }
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to import YAML');
    } finally {
      setSavingSpec(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <Heading as="h1" size="2XL" weight="bold">
            Models &amp; Bindings
          </Heading>
          <Text size="SM" className="text-muted-foreground">
            Org model spec catalog, pinned versions, endpoints, and bound credentials.
          </Text>
        </div>
        {canWrite && (
          <Button color="indigo" size="sm" onClick={openAddModel}>
            <Plus className="h-4 w-4" />
            Add Model
          </Button>
        )}
      </div>

      <Card>
        <CardContent className="p-0">
          {loading ? (
            <div className="p-6 text-sm text-muted-foreground">Loading models...</div>
          ) : models.length === 0 ? (
            <div className="p-6 text-sm text-muted-foreground">No models in catalog.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-slate-50 text-left text-xs uppercase text-muted-foreground">
                  <tr>
                    <th className="px-4 py-3 font-medium">Model</th>
                    <th className="px-4 py-3 font-medium">Kind</th>
                    <th className="px-4 py-3 font-medium">Runtime</th>
                    <th className="px-4 py-3 font-medium">Version</th>
                    <th className="px-4 py-3 font-medium">Binding</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    {canWrite && (
                      <th className="px-4 py-3 font-medium text-right">Actions</th>
                    )}
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {models.map((m) => (
                    <tr key={m.id} className="hover:bg-slate-50/60">
                      <td className="px-4 py-3">
                        <div className="font-mono font-medium flex items-center gap-1.5">
                          {m.id}
                          {m.modelCardUrl && /^https?:\/\//i.test(m.modelCardUrl) && (
                            <a
                              href={m.modelCardUrl}
                              target="_blank"
                              rel="noreferrer"
                              className="text-indigo-500 hover:text-indigo-700"
                              title="Model card"
                            >
                              <ExternalLink className="h-3.5 w-3.5" />
                            </a>
                          )}
                        </div>
                        <div className="text-xs text-muted-foreground">{m.modelId}</div>
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant="secondary" size="sm">
                          {m.kind}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">{m.runtime}</td>
                      <td className="px-4 py-3">
                        <Badge variant="outline" size="sm">
                          v{m.version}
                        </Badge>
                      </td>
                      <td className="px-4 py-3">
                        {m.endpoint || m.credentialRef ? (
                          <div className="space-y-1">
                            {m.endpoint && (
                              <div
                                className="font-mono text-xs text-slate-700 truncate max-w-[220px]"
                                title={m.endpoint}
                              >
                                {m.endpoint}
                              </div>
                            )}
                            {m.credentialRef && (
                              <Badge variant="outline" size="sm" className="gap-1">
                                <KeyRound className="h-3 w-3" />
                                {m.credentialRef}
                              </Badge>
                            )}
                          </div>
                        ) : (
                          <span className="text-xs text-muted-foreground">Default</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={m.enabled ? 'default' : 'outline'} size="sm">
                          {m.enabled ? 'Enabled' : 'Disabled'}
                        </Badge>
                      </td>
                      {canWrite && (
                        <td className="px-4 py-3 text-right">
                          <Button
                            variant="outline"
                            color="gray"
                            size="sm"
                            onClick={() => openEditModel(m)}
                          >
                            <Pencil className="h-3.5 w-3.5" />
                            Edit
                          </Button>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <Dialog open={modalOpen} onOpenChange={(o) => !busy && setModalOpen(o)}>
        <DialogContent className="max-w-xl">
          <DialogHeader>
            <DialogTitle>
              {editingModel ? `Edit ${editingModel.id}` : 'Add Model'}
            </DialogTitle>
            <DialogDescription>
              {editingModel
                ? 'Update the model binding and call settings, or publish a new immutable spec version.'
                : 'Register a new model spec using the form or raw YAML.'}
            </DialogDescription>
          </DialogHeader>

          {editingModel && (
            <div className="flex border-b border-slate-200 gap-1">
              <button
                type="button"
                disabled={busy}
                onClick={() => handleSelectTab('binding')}
                className={`px-3 py-2 text-sm font-medium border-b-2 -mb-px transition-colors ${
                  editTab === 'binding'
                    ? 'border-indigo-600 text-indigo-700'
                    : 'border-transparent text-slate-500 hover:text-slate-800'
                }`}
              >
                Simple (Binding)
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => handleSelectTab('spec')}
                className={`px-3 py-2 text-sm font-medium border-b-2 -mb-px transition-colors ${
                  editTab === 'spec'
                    ? 'border-indigo-600 text-indigo-700'
                    : 'border-transparent text-slate-500 hover:text-slate-800'
                }`}
              >
                Advanced (New Version)
              </button>
            </div>
          )}

          {editingModel && editTab === 'binding' ? (
            <form onSubmit={handleSaveBinding} className="space-y-4">
              <div className="space-y-2">
                <Label>Active Version</Label>
                {(editingModel.versions?.length ?? 0) > 1 ? (
                  <Select value={version} onValueChange={setVersion}>
                    <SelectTrigger>
                      <SelectValue placeholder="Select version" />
                    </SelectTrigger>
                    <SelectContent>
                      {editingModel.versions!.map((v) => (
                        <SelectItem key={v} value={v}>
                          v{v}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                ) : (
                  <div className="flex items-center justify-between rounded-lg border bg-slate-50 px-3 py-2 text-sm">
                    <span className="font-mono">v{version}</span>
                    <span className="text-xs text-muted-foreground">
                      Only registered version
                    </span>
                  </div>
                )}
              </div>

              <div className="space-y-2">
                <Label htmlFor="mod-ep">Endpoint URL</Label>
                <Input
                  id="mod-ep"
                  placeholder="https://api.parasail.io/v1"
                  value={endpoint}
                  onChange={(e) => setEndpoint(e.target.value)}
                />
              </div>

              <div className="space-y-2">
                <Label>Credential Binding (optional)</Label>
                {canReadCredentials ? (
                  <Select value={credRef} onValueChange={setCredRef}>
                    <SelectTrigger>
                      <SelectValue placeholder="None (use environment default)" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value={NO_CREDENTIAL}>
                        None (use environment default)
                      </SelectItem>
                      {credentials.map((c) => (
                        <SelectItem key={c.name} value={c.name}>
                          {c.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                ) : (
                  <Text size="SM" className="text-muted-foreground">
                    {lockedByCredential
                      ? `Bound to "${editingModel.credentialRef}". Changing the version or endpoint requires the Credentials scope.`
                      : 'None. Binding a credential requires the Credentials scope.'}
                  </Text>
                )}
              </div>

              <DialogFooter>
                <Button
                  type="button"
                  variant="outline"
                  color="gray"
                  size="sm"
                  disabled={busy}
                  onClick={() => setModalOpen(false)}
                >
                  Cancel
                </Button>
                <Button
                  type="submit"
                  color="indigo"
                  size="sm"
                  loading={savingBinding}
                  disabled={lockedByCredential || savingCallSettings}
                >
                  Save Binding
                </Button>
              </DialogFooter>
            </form>
          ) : (
            <div className="space-y-4">
              <div className="inline-flex rounded-lg border bg-slate-100 p-0.5 text-xs font-medium">
                <button
                  type="button"
                  onClick={() => setSpecMode('form')}
                  className={`rounded-md px-3 py-1 transition-colors ${
                    specMode === 'form'
                      ? 'bg-white text-slate-900 shadow-sm'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Form
                </button>
                <button
                  type="button"
                  onClick={() => setSpecMode('yaml')}
                  className={`rounded-md px-3 py-1 transition-colors ${
                    specMode === 'yaml'
                      ? 'bg-white text-slate-900 shadow-sm'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  YAML
                </button>
              </div>

              {loadingSpec ? (
                <div className="py-8 text-center text-sm text-muted-foreground">
                  Loading model spec...
                </div>
              ) : specMode === 'form' ? (
                <form onSubmit={handleSaveSpecForm} className="space-y-4">
                  <div className="grid gap-4 sm:grid-cols-3">
                    <div className="space-y-2 sm:col-span-2">
                      <Label htmlFor="spec-name">Name</Label>
                      <Input
                        id="spec-name"
                        placeholder="e.g. llama-guard-3"
                        value={specName}
                        disabled={editingModel !== null}
                        onChange={(e) => setSpecName(e.target.value)}
                        required
                      />
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="spec-ver">Version</Label>
                      <Input
                        id="spec-ver"
                        placeholder="1"
                        value={specVersion}
                        onChange={(e) => setSpecVersion(e.target.value)}
                        required
                      />
                    </div>
                  </div>

                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="space-y-2">
                      <Label htmlFor="spec-model-id">Model ID</Label>
                      <Input
                        id="spec-model-id"
                        placeholder="e.g. meta-llama/Llama-Guard-3-8B"
                        value={specModelId}
                        onChange={(e) => setSpecModelId(e.target.value)}
                        required
                      />
                    </div>
                    <div className="space-y-2">
                      <Label>Runtime</Label>
                      <Select
                        value={specRuntime}
                        onValueChange={(v) =>
                          setSpecRuntime(v as ModelSpecCreatePayload['model']['runtime'])
                        }
                      >
                        <SelectTrigger>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="endpoint">
                            endpoint (OpenAI-compatible)
                          </SelectItem>
                          <SelectItem value="vllm">vllm</SelectItem>
                          <SelectItem value="ollama">ollama</SelectItem>
                          <SelectItem value="hf-inference">hf-inference</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="spec-endpoint">Default Endpoint URL (optional)</Label>
                    <Input
                      id="spec-endpoint"
                      placeholder="https://api.parasail.io/v1"
                      value={specEndpoint}
                      onChange={(e) => setSpecEndpoint(e.target.value)}
                    />
                  </div>

                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="space-y-2">
                      <Label>Format</Label>
                      <Select
                        value={specFormat}
                        onValueChange={(v) => {
                          const fmt = v as ModelSpecCreatePayload['format'];
                          setSpecFormat(fmt);
                          if (fmt === 'classifier') {
                            setSpecParser('classifier');
                            setSpecByop(false);
                          }
                        }}
                      >
                        <SelectTrigger>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="chat">chat</SelectItem>
                          <SelectItem value="chat-harmony">chat-harmony</SelectItem>
                          <SelectItem value="classifier">classifier</SelectItem>
                          <SelectItem value="systemone">systemone</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                    <div className="space-y-2">
                      <Label>Parser</Label>
                      <Select
                        value={specParser}
                        onValueChange={(v) =>
                          setSpecParser(v as ModelSpecCreatePayload['parser']['type'])
                        }
                      >
                        <SelectTrigger>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="verdict">verdict</SelectItem>
                          <SelectItem value="logprob_yesno">logprob_yesno</SelectItem>
                          <SelectItem value="classifier">classifier</SelectItem>
                          <SelectItem value="json">json</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  </div>

                  <div className="flex items-center justify-between rounded-lg border px-3 py-2.5">
                    <div>
                      <div className="text-sm font-medium">Policy-steerable (BYOP)</div>
                      <div className="text-xs text-muted-foreground">
                        Allow creating custom safety policies against this model.
                      </div>
                    </div>
                    <Switch checked={specByop} onCheckedChange={setSpecByop} />
                  </div>

                  <div className="space-y-2">
                    <Label>Input Types</Label>
                    <div className="flex items-center gap-4">
                      {(['text', 'image', 'audio'] as const).map((t) => (
                        <label
                          key={t}
                          className="flex items-center gap-2 text-sm cursor-pointer"
                        >
                          <Checkbox
                            checked={specInputTypes.includes(t)}
                            onCheckedChange={() => toggleInputType(t)}
                          />
                          {t}
                        </label>
                      ))}
                    </div>
                  </div>

                  {!specByop && (
                    <div className="space-y-2">
                      <Label htmlFor="spec-labels">Labels (comma-separated)</Label>
                      <Input
                        id="spec-labels"
                        placeholder="e.g. safe, hate, harassment"
                        value={specLabels}
                        onChange={(e) => setSpecLabels(e.target.value)}
                      />
                    </div>
                  )}

                  {(specFormat === 'chat' || specFormat === 'chat-harmony') && (
                    <div className="space-y-3">
                      <div className="space-y-2">
                        <Label htmlFor="spec-sys">System Prompt Template (optional)</Label>
                        <Textarea
                          id="spec-sys"
                          rows={2}
                          className="font-mono text-xs"
                          placeholder="Use {{policy}} to inject the policy text..."
                          value={specSystemPrompt}
                          onChange={(e) => setSpecSystemPrompt(e.target.value)}
                        />
                      </div>
                      <div className="space-y-2">
                        <Label htmlFor="spec-usr">User Prompt Template</Label>
                        <Textarea
                          id="spec-usr"
                          rows={2}
                          className="font-mono text-xs"
                          value={specUserPrompt}
                          onChange={(e) => setSpecUserPrompt(e.target.value)}
                        />
                      </div>
                    </div>
                  )}

                  <div className="space-y-2">
                    <Label htmlFor="spec-card">Model Card URL (optional)</Label>
                    <Input
                      id="spec-card"
                      placeholder="https://huggingface.co/..."
                      value={specModelCardUrl}
                      onChange={(e) => setSpecModelCardUrl(e.target.value)}
                    />
                  </div>

                  <DialogFooter>
                    <Button
                      type="button"
                      variant="outline"
                      color="gray"
                      size="sm"
                      disabled={savingSpec}
                      onClick={() => setModalOpen(false)}
                    >
                      Cancel
                    </Button>
                    <Button type="submit" color="indigo" size="sm" loading={savingSpec}>
                      {editingModel ? 'Publish New Version' : 'Register Model'}
                    </Button>
                  </DialogFooter>
                </form>
              ) : (
                <div className="space-y-4">
                  <div className="space-y-2">
                    <Label htmlFor="import-yaml">ModelSpec YAML</Label>
                    <Textarea
                      id="import-yaml"
                      rows={12}
                      className="font-mono text-xs"
                      placeholder={`name: my-classifier\nversion: "1"\nmodel:\n  id: org/my-model\n  runtime: endpoint\nformat: classifier\nlabels: [safe, unsafe]`}
                      value={yamlText}
                      onChange={(e) => setYamlText(e.target.value)}
                    />
                  </div>
                  <DialogFooter>
                    <Button
                      type="button"
                      variant="outline"
                      color="gray"
                      size="sm"
                      disabled={savingSpec}
                      onClick={() => setModalOpen(false)}
                    >
                      Cancel
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      color="indigo"
                      size="sm"
                      disabled={savingSpec || !yamlText.trim()}
                      onClick={() => void handleImportYaml(true)}
                    >
                      Validate
                    </Button>
                    <Button
                      type="button"
                      color="indigo"
                      size="sm"
                      loading={savingSpec}
                      disabled={!yamlText.trim()}
                      onClick={() => void handleImportYaml(false)}
                    >
                      {editingModel ? 'Import Version' : 'Import'}
                    </Button>
                  </DialogFooter>
                </div>
              )}
            </div>
          )}
          {editingModel && editTab === 'binding' && (
            <BindingCallSettings
              key={editingModel.id}
              model={editingModel}
              disabled={savingBinding}
              onBusyChange={setSavingCallSettings}
              onSaved={(config) => updateCallSettings(editingModel.id, config)}
            />
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
