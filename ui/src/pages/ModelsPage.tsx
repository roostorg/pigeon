import { useEffect, useState, type FormEvent } from 'react';
import {
  Badge,
  Button,
  Card,
  CardContent,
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
  Text,
  Textarea,
  toast,
} from '@/coop-ui';
import { CopyPlus, ExternalLink, KeyRound, Plus, Settings2 } from 'lucide-react';
import {
  api,
  ApiError,
  type CredentialItem,
  type ModelCatalogItem,
} from '@/lib/api';

interface ModelsPageProps {
  canWrite: boolean;
  canReadCredentials: boolean;
}

const NO_CREDENTIAL = '__none__';

export function ModelsPage({ canWrite, canReadCredentials }: ModelsPageProps) {
  const [models, setModels] = useState<ModelCatalogItem[]>([]);
  const [credentials, setCredentials] = useState<CredentialItem[]>([]);
  const [loading, setLoading] = useState(true);

  const [editing, setEditing] = useState<ModelCatalogItem | null>(null);
  const [version, setVersion] = useState('');
  const [endpoint, setEndpoint] = useState('');
  const [credRef, setCredRef] = useState(NO_CREDENTIAL);
  const [saving, setSaving] = useState(false);
  // The API requires credentials:manage whenever credential_ref is sent, including unchanged.
  const lockedByCredential = !canReadCredentials && Boolean(editing?.credentialRef);

  const [importOpen, setImportOpen] = useState(false);
  const [importYaml, setImportYaml] = useState('');
  const [importing, setImporting] = useState(false);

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

  function openConfigure(m: ModelCatalogItem) {
    setEditing(m);
    setVersion(m.version);
    setEndpoint(m.endpoint ?? '');
    setCredRef(m.credentialRef ?? NO_CREDENTIAL);
  }

  async function handleEnable(e: FormEvent) {
    e.preventDefault();
    if (!editing) return;
    setSaving(true);
    try {
      await api.enableModel(editing.id, {
        version: version.trim(),
        endpoint: endpoint.trim() || null,
        credential_ref: credRef === NO_CREDENTIAL ? null : credRef,
      });
      toast.success(`Updated binding for ${editing.id}@${version.trim()}`);
      setEditing(null);
      await refresh();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to update binding');
    } finally {
      setSaving(false);
    }
  }

  async function openNewVersion(m: ModelCatalogItem) {
    try {
      const yamlText = await api.exportModelSpec(m.id, m.version);
      setImportYaml(yamlText);
      setImportOpen(true);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to load model YAML');
    }
  }

  async function handleImport(dryRun: boolean) {
    if (!importYaml.trim()) return;
    setImporting(true);
    try {
      const res = await api.importModelSpecs({ text: importYaml, dry_run: dryRun });
      if (dryRun) {
        toast.success(`Valid YAML (${res.count} model spec${res.count === 1 ? '' : 's'})`);
      } else {
        toast.success(`Imported ${res.count} model spec${res.count === 1 ? '' : 's'}`);
        setImportOpen(false);
        setImportYaml('');
        await refresh();
      }
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to import model spec');
    } finally {
      setImporting(false);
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
          <Button color="indigo" size="sm" onClick={() => setImportOpen(true)}>
            <Plus className="h-4 w-4" />
            Import YAML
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
                    {canWrite && <th className="px-4 py-3 font-medium text-right">Actions</th>}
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
                        <td className="px-4 py-3 text-right space-x-1 whitespace-nowrap">
                          <Button
                            variant="ghost"
                            color="gray"
                            size="icon"
                            title="New version from YAML"
                            onClick={() => void openNewVersion(m)}
                          >
                            <CopyPlus className="h-4 w-4" />
                          </Button>
                          <Button
                            variant="outline"
                            color="gray"
                            size="sm"
                            onClick={() => openConfigure(m)}
                          >
                            <Settings2 className="h-3.5 w-3.5" />
                            Configure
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

      <Dialog open={editing !== null} onOpenChange={(o) => !o && setEditing(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Configure {editing?.id}</DialogTitle>
            <DialogDescription>
              Choose which registered spec version is active and set the endpoint URL and
              API credential for your organization.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleEnable} className="space-y-4">
            <div className="space-y-2">
              <Label>Active Version</Label>
              {(editing?.versions?.length ?? 0) > 1 ? (
                <Select value={version} onValueChange={setVersion}>
                  <SelectTrigger>
                    <SelectValue placeholder="Select version" />
                  </SelectTrigger>
                  <SelectContent>
                    {editing!.versions!.map((v) => (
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
                    ? `Bound to "${editing?.credentialRef}". Changing this model requires the Credentials scope.`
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
                onClick={() => setEditing(null)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                color="indigo"
                size="sm"
                loading={saving}
                disabled={lockedByCredential}
              >
                Save Binding
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={importOpen} onOpenChange={(o) => !importing && setImportOpen(o)}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>Import ModelSpec YAML</DialogTitle>
            <DialogDescription>
              Paste a ModelSpec YAML definition (or list of specs) to add it to this
              organization&apos;s catalog.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="import-yaml">ModelSpec YAML</Label>
              <Textarea
                id="import-yaml"
                rows={12}
                className="font-mono text-xs"
                placeholder={`name: my-classifier\nversion: "1"\nmodel:\n  id: org/my-model\n  runtime: endpoint\nformat: classifier\nlabels: [safe, unsafe]`}
                value={importYaml}
                onChange={(e) => setImportYaml(e.target.value)}
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                color="gray"
                size="sm"
                disabled={importing}
                onClick={() => setImportOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="button"
                variant="outline"
                color="indigo"
                size="sm"
                disabled={importing || !importYaml.trim()}
                onClick={() => void handleImport(true)}
              >
                Validate
              </Button>
              <Button
                type="button"
                color="indigo"
                size="sm"
                loading={importing}
                disabled={!importYaml.trim()}
                onClick={() => void handleImport(false)}
              >
                Import
              </Button>
            </DialogFooter>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
