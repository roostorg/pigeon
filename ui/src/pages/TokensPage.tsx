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
  Text,
  toast,
} from '@/coop-ui';
import { Copy, Plus, ShieldOff } from 'lucide-react';
import {
  ALL_SCOPES,
  api,
  ApiError,
  formatTimestamp,
  type TokenCreated,
  type TokenItem,
} from '@/lib/api';

export function TokensPage() {
  const [tokens, setTokens] = useState<TokenItem[]>([]);
  const [loading, setLoading] = useState(true);

  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [fullAccess, setFullAccess] = useState(false);
  const [selectedScopes, setSelectedScopes] = useState<string[]>(['classify']);
  const [saving, setSaving] = useState(false);

  const [minted, setMinted] = useState<TokenCreated | null>(null);

  async function refresh() {
    setLoading(true);
    try {
      const res = await api.listTokens();
      setTokens(res.tokens);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to load tokens');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void refresh();
  }, []);

  function toggleScope(scopeId: string) {
    setSelectedScopes((prev) =>
      prev.includes(scopeId) ? prev.filter((s) => s !== scopeId) : [...prev, scopeId],
    );
  }

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    const scopes = fullAccess ? ['*'] : selectedScopes;
    if (scopes.length === 0) {
      toast.error('Select at least one scope');
      return;
    }
    setSaving(true);
    try {
      const created = await api.createToken({
        name: name.trim(),
        description: description.trim() || null,
        scopes,
      });
      setCreateOpen(false);
      setName('');
      setDescription('');
      setFullAccess(false);
      setSelectedScopes(['classify']);
      setMinted(created);
      await refresh();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to create token');
    } finally {
      setSaving(false);
    }
  }

  async function handleRevoke(tokenId: string, tokenName: string) {
    if (
      !window.confirm(
        `Revoke token "${tokenName}"? Systems using it will stop working immediately.`,
      )
    ) {
      return;
    }
    try {
      await api.revokeToken(tokenId);
      toast.success(`Revoked token "${tokenName}"`);
      await refresh();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to revoke token');
    }
  }

  async function copyMinted() {
    if (!minted) return;
    try {
      await navigator.clipboard.writeText(minted.token);
      toast.success('Token copied to clipboard');
    } catch {
      toast.error('Clipboard copy failed — please copy the token manually.');
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <Heading as="h1" size="2XL" weight="bold">
            API Tokens
          </Heading>
          <Text size="SM" className="text-muted-foreground">
            Issue least-privilege bearer tokens per calling system (Coop, Osprey, CI).
          </Text>
        </div>
        <Button color="indigo" size="sm" onClick={() => setCreateOpen(true)}>
          <Plus className="h-4 w-4" />
          New Token
        </Button>
      </div>

      <Card>
        <CardContent className="p-0">
          {loading ? (
            <div className="p-6 text-sm text-muted-foreground">Loading tokens...</div>
          ) : tokens.length === 0 ? (
            <div className="p-6 text-sm text-muted-foreground">No tokens found.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-slate-50 text-left text-xs uppercase text-muted-foreground">
                  <tr>
                    <th className="px-4 py-3 font-medium">Name</th>
                    <th className="px-4 py-3 font-medium">Scopes</th>
                    <th className="px-4 py-3 font-medium">Last Used</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3 font-medium text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {tokens.map((t) => {
                    const revoked = Boolean(t.revokedAt);
                    return (
                      <tr key={t.id} className="hover:bg-slate-50/60">
                        <td className="px-4 py-3">
                          <div className="font-medium">{t.name}</div>
                          {t.description && (
                            <div className="text-xs text-muted-foreground">
                              {t.description}
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex flex-wrap gap-1">
                            {t.scopes.map((s) => (
                              <Badge key={s} variant="secondary" size="sm">
                                {s === '*' ? 'full access' : s}
                              </Badge>
                            ))}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-xs text-muted-foreground">
                          {formatTimestamp(t.lastUsedAt)}
                        </td>
                        <td className="px-4 py-3">
                          {revoked ? (
                            <Badge variant="soft-destructive" size="sm">
                              Revoked
                            </Badge>
                          ) : (
                            <Badge variant="outline" size="sm">
                              Active
                            </Badge>
                          )}
                        </td>
                        <td className="px-4 py-3 text-right">
                          {!revoked && (
                            <Button
                              variant="ghost"
                              color="red"
                              size="icon"
                              title="Revoke token"
                              onClick={() => void handleRevoke(t.id, t.name)}
                            >
                              <ShieldOff className="h-4 w-4" />
                            </Button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Create API Token</DialogTitle>
            <DialogDescription>
              The plaintext token is shown once after creation and cannot be retrieved later.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreate} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="tok-name">Token Name</Label>
              <Input
                id="tok-name"
                placeholder="e.g. osprey-prod"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="tok-desc">Description</Label>
              <Input
                id="tok-desc"
                placeholder="What system uses this token?"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label>Scopes</Label>
              <div className="rounded-lg border p-3 space-y-2.5">
                <label className="flex items-center gap-2 text-sm font-medium cursor-pointer">
                  <Checkbox
                    checked={fullAccess}
                    onCheckedChange={(v) => setFullAccess(Boolean(v))}
                  />
                  Full org access (*)
                </label>
                {!fullAccess && (
                  <div className="grid gap-2 pt-1 pl-1">
                    {ALL_SCOPES.map((s) => (
                      <label
                        key={s.id}
                        className="flex items-start gap-2 text-sm cursor-pointer"
                      >
                        <Checkbox
                          checked={selectedScopes.includes(s.id)}
                          onCheckedChange={() => toggleScope(s.id)}
                        />
                        <div>
                          <div className="font-medium leading-none">{s.label}</div>
                          <div className="text-xs text-muted-foreground mt-0.5">
                            {s.hint}
                          </div>
                        </div>
                      </label>
                    ))}
                  </div>
                )}
              </div>
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                color="gray"
                size="sm"
                onClick={() => setCreateOpen(false)}
              >
                Cancel
              </Button>
              <Button type="submit" color="indigo" size="sm" loading={saving}>
                Create Token
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={minted !== null} onOpenChange={(o) => !o && setMinted(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Save your new token</DialogTitle>
            <DialogDescription>
              Copy this token now. Pigeon only stores a hash and will never display it again.
            </DialogDescription>
          </DialogHeader>
          {minted && (
            <div className="space-y-3">
              <div className="rounded-md bg-slate-100 border p-3 font-mono text-xs break-all">
                {minted.token}
              </div>
              <Button
                type="button"
                color="indigo"
                size="sm"
                className="w-full justify-center"
                onClick={() => void copyMinted()}
              >
                <Copy className="h-4 w-4" />
                Copy Token
              </Button>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
