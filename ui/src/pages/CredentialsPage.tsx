import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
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
  Text,
  toast,
} from '@/coop-ui';
import { Plus, RotateCw, Trash2 } from 'lucide-react';
import { api, ApiError, formatTimestamp, type CredentialItem } from '@/lib/api';

export function CredentialsPage() {
  const [credentials, setCredentials] = useState<CredentialItem[]>([]);
  const [loading, setLoading] = useState(true);

  const [dialogOpen, setDialogOpen] = useState(false);
  const [name, setName] = useState('');
  const [secret, setSecret] = useState('');
  const [description, setDescription] = useState('');
  const [rotating, setRotating] = useState(false);
  const [saving, setSaving] = useState(false);
  const refreshReqId = useRef(0);

  async function refresh() {
    const reqId = ++refreshReqId.current;
    setLoading(true);
    try {
      const res = await api.listCredentials();
      if (refreshReqId.current === reqId) {
        setCredentials(res.credentials);
      }
    } catch (err) {
      if (refreshReqId.current === reqId) {
        toast.error(err instanceof ApiError ? err.message : 'Failed to load credentials');
      }
    } finally {
      if (refreshReqId.current === reqId) {
        setLoading(false);
      }
    }
  }

  useEffect(() => {
    void refresh();
  }, []);

  function openNew() {
    setRotating(false);
    setName('');
    setSecret('');
    setDescription('');
    setDialogOpen(true);
  }

  function openRotate(item: CredentialItem) {
    setRotating(true);
    setName(item.name);
    setSecret('');
    setDescription(item.description || '');
    setDialogOpen(true);
  }

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await api.upsertCredential({
        name: name.trim(),
        secret,
        description: description.trim() || null,
      });
      toast.success(
        rotating ? `Rotated credential "${name.trim()}"` : `Saved credential "${name.trim()}"`,
      );
      setDialogOpen(false);
      setSecret('');
      await refresh();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to save credential');
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(credName: string) {
    if (!window.confirm(`Delete credential "${credName}"? This cannot be undone.`)) {
      return;
    }
    try {
      await api.deleteCredential(credName);
      toast.success(`Deleted credential "${credName}"`);
      await refresh();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to delete credential');
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-6">
        <div>
          <Heading as="h1" size="2XL" weight="bold">
            Credentials
          </Heading>
          <Text size="SM" className="text-muted-foreground">
            API keys Pigeon uses to call your model endpoints (OpenAI, Parasail, vLLM,
            etc.). Bind a key to a model under Models &amp; Bindings. Stored encrypted
            and never shown again.
          </Text>
        </div>
        <Button color="indigo" size="sm" onClick={openNew}>
          <Plus className="h-4 w-4" />
          Add Credential
        </Button>
      </div>

      <Card>
        <CardContent className="p-0">
          {loading ? (
            <div className="p-6 text-sm text-muted-foreground">Loading credentials...</div>
          ) : credentials.length === 0 ? (
            <div className="p-6 text-sm text-muted-foreground">
              No credentials stored yet. Add an upstream provider key and bind it to a model
              in the Models tab.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-slate-50 text-left text-xs uppercase text-muted-foreground">
                  <tr>
                    <th className="px-4 py-3 font-medium">Name</th>
                    <th className="px-4 py-3 font-medium">Description</th>
                    <th className="px-4 py-3 font-medium">Updated</th>
                    <th className="px-4 py-3 font-medium text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {credentials.map((c) => (
                    <tr key={c.name} className="hover:bg-slate-50/60">
                      <td className="px-4 py-3 font-mono font-medium">{c.name}</td>
                      <td className="px-4 py-3 text-muted-foreground">
                        {c.description || '—'}
                      </td>
                      <td className="px-4 py-3 text-xs text-muted-foreground">
                        {formatTimestamp(c.updatedAt)}
                      </td>
                      <td className="px-4 py-3 text-right space-x-1">
                        <Button
                          variant="ghost"
                          color="gray"
                          size="icon"
                          title="Rotate secret"
                          onClick={() => openRotate(c)}
                        >
                          <RotateCw className="h-4 w-4" />
                        </Button>
                        <Button
                          variant="ghost"
                          color="red"
                          size="icon"
                          title="Delete credential"
                          onClick={() => void handleDelete(c.name)}
                        >
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <Dialog open={dialogOpen} onOpenChange={(o) => !saving && setDialogOpen(o)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{rotating ? 'Rotate Credential' : 'Add Credential'}</DialogTitle>
            <DialogDescription>
              The secret is encrypted immediately and cannot be viewed again.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleSave} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="cred-name">Credential Name</Label>
              <Input
                id="cred-name"
                placeholder="e.g. parasail-prod"
                value={name}
                disabled={rotating}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="cred-secret">API Secret</Label>
              <Input
                id="cred-secret"
                type="password"
                autoComplete="off"
                placeholder="Paste provider API key..."
                value={secret}
                onChange={(e) => setSecret(e.target.value)}
                required
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="cred-desc">Description</Label>
              <Input
                id="cred-desc"
                placeholder="Optional note (e.g. Parasail production key)"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                color="gray"
                size="sm"
                disabled={saving}
                onClick={() => setDialogOpen(false)}
              >
                Cancel
              </Button>
              <Button type="submit" color="indigo" size="sm" loading={saving}>
                {rotating ? 'Rotate Secret' : 'Save Credential'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
