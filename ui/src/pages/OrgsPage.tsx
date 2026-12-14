import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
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
import { ArrowRight, Copy, Plus, ShieldOff } from 'lucide-react';
import {
  ALL_SCOPES,
  api,
  ApiError,
  formatTimestamp,
  type OrgItem,
  type TokenCreated,
  type TokenItem,
} from '@/lib/api';

interface OrgsPageProps {
  activeOrgId: string | null;
  onOpenOrg: (orgId: string) => Promise<void>;
}

export function OrgsPage({ activeOrgId, onOpenOrg }: OrgsPageProps) {
  const [orgs, setOrgs] = useState<OrgItem[]>([]);
  const [selectedOrg, setSelectedOrg] = useState<string | null>(null);
  const [tokensState, setTokensState] = useState<{
    orgId: string | null;
    tokens: TokenItem[];
  }>({ orgId: null, tokens: [] });
  const tokenReqId = useRef(0);
  const [loading, setLoading] = useState(true);

  const [orgDialog, setOrgDialog] = useState(false);
  const [orgId, setOrgId] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [savingOrg, setSavingOrg] = useState(false);

  const [tokDialog, setTokDialog] = useState(false);
  const [tokName, setTokName] = useState('');
  const [tokDesc, setTokDesc] = useState('');
  const [fullAccess, setFullAccess] = useState(true);
  const [selectedScopes, setSelectedScopes] = useState<string[]>(['classify']);
  const [savingTok, setSavingTok] = useState(false);
  const [minted, setMinted] = useState<TokenCreated | null>(null);

  async function refreshOrgs() {
    setLoading(true);
    try {
      const res = await api.listOrgs();
      setOrgs(res.orgs);
      if (!selectedOrg && res.orgs.length > 0) {
        setSelectedOrg(res.orgs[0].id);
      }
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to load organizations');
    } finally {
      setLoading(false);
    }
  }

  async function refreshTokens(id: string) {
    const reqId = ++tokenReqId.current;
    try {
      const res = await api.listAdminOrgTokens(id);
      if (tokenReqId.current === reqId) {
        setTokensState({ orgId: id, tokens: res.tokens });
      }
    } catch (err) {
      if (tokenReqId.current === reqId) {
        setTokensState({ orgId: id, tokens: [] });
        toast.error(err instanceof ApiError ? err.message : 'Failed to load org tokens');
      }
    }
  }

  const orgTokens = tokensState.orgId === selectedOrg ? tokensState.tokens : [];

  useEffect(() => {
    void refreshOrgs();
  }, []);

  useEffect(() => {
    if (selectedOrg) void refreshTokens(selectedOrg);
  }, [selectedOrg]);

  async function handleCreateOrg(e: FormEvent) {
    e.preventDefault();
    setSavingOrg(true);
    try {
      const created = await api.createOrg({
        id: orgId.trim(),
        displayName: displayName.trim(),
      });
      toast.success(`Created organization "${created.id}"`);
      setOrgDialog(false);
      setOrgId('');
      setDisplayName('');
      await refreshOrgs();
      setSelectedOrg(created.id);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to create org');
    } finally {
      setSavingOrg(false);
    }
  }

  async function handleCreateToken(e: FormEvent) {
    e.preventDefault();
    if (!selectedOrg) return;
    const scopes = fullAccess ? ['*'] : selectedScopes;
    if (scopes.length === 0) {
      toast.error('Select at least one scope');
      return;
    }
    setSavingTok(true);
    try {
      const created = await api.createAdminOrgToken(selectedOrg, {
        name: tokName.trim(),
        description: tokDesc.trim() || null,
        scopes,
      });
      setTokDialog(false);
      setTokName('');
      setTokDesc('');
      setMinted(created);
      await refreshTokens(selectedOrg);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to mint token');
    } finally {
      setSavingTok(false);
    }
  }

  async function handleRevoke(tokenId: string) {
    if (!selectedOrg) return;
    if (!window.confirm('Revoke this token? Systems using it will stop working immediately.')) {
      return;
    }
    try {
      await api.revokeAdminOrgToken(selectedOrg, tokenId);
      toast.success('Token revoked');
      await refreshTokens(selectedOrg);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to revoke token');
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <Heading as="h1" size="2XL" weight="bold">
            Organizations
          </Heading>
          <Text size="SM" className="text-muted-foreground">
            Master admin view: create organizations and bootstrap their API tokens.
          </Text>
        </div>
        <Button color="indigo" size="sm" onClick={() => setOrgDialog(true)}>
          <Plus className="h-4 w-4" />
          New Organization
        </Button>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Orgs</CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            {loading ? (
              <div className="p-4 text-sm text-muted-foreground">Loading...</div>
            ) : orgs.length === 0 ? (
              <div className="p-4 text-sm text-muted-foreground">No organizations yet.</div>
            ) : (
              <div className="divide-y">
                {orgs.map((o) => (
                  <button
                    key={o.id}
                    type="button"
                    onClick={() => setSelectedOrg(o.id)}
                    className={`w-full text-left px-4 py-3 text-sm transition-colors ${
                      selectedOrg === o.id
                        ? 'bg-indigo-50 text-indigo-700 font-semibold'
                        : 'hover:bg-slate-50'
                    }`}
                  >
                    <div>{o.displayName}</div>
                    <div className="font-mono text-xs text-muted-foreground">{o.id}</div>
                  </button>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="text-base">
              {selectedOrg ? `Tokens for ${selectedOrg}` : 'Select an organization'}
            </CardTitle>
            {selectedOrg && (
              <div className="flex items-center gap-2">
                <Button
                  variant={activeOrgId === selectedOrg ? 'outline' : 'default'}
                  color="indigo"
                  size="sm"
                  onClick={() => void onOpenOrg(selectedOrg)}
                >
                  {activeOrgId === selectedOrg ? 'Viewing Org' : 'Open Org'}
                  <ArrowRight className="h-4 w-4" />
                </Button>
                <Button
                  variant="outline"
                  color="gray"
                  size="sm"
                  onClick={() => setTokDialog(true)}
                >
                  <Plus className="h-4 w-4" />
                  Mint Token
                </Button>
              </div>
            )}
          </CardHeader>
          <CardContent className="p-0">
            {!selectedOrg ? (
              <div className="p-6 text-sm text-muted-foreground">
                Pick an organization to inspect its tokens.
              </div>
            ) : orgTokens.length === 0 ? (
              <div className="p-6 text-sm text-muted-foreground">
                No tokens for this organization yet.
              </div>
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
                    {orgTokens.map((t) => (
                      <tr key={t.id}>
                        <td className="px-4 py-3 font-medium">{t.name}</td>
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
                          <Badge
                            variant={t.revokedAt ? 'soft-destructive' : 'outline'}
                            size="sm"
                          >
                            {t.revokedAt ? 'Revoked' : 'Active'}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-right">
                          {!t.revokedAt && (
                            <Button
                              variant="ghost"
                              color="red"
                              size="icon"
                              title="Revoke token"
                              onClick={() => void handleRevoke(t.id)}
                            >
                              <ShieldOff className="h-4 w-4" />
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <Dialog open={orgDialog} onOpenChange={setOrgDialog}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Create Organization</DialogTitle>
            <DialogDescription>
              Seeds a fresh isolated model spec catalog for the new org.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreateOrg} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="org-id">Org ID</Label>
              <Input
                id="org-id"
                placeholder="e.g. acme"
                value={orgId}
                onChange={(e) => setOrgId(e.target.value)}
                required
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="org-display">Display Name</Label>
              <Input
                id="org-display"
                placeholder="e.g. Acme Corp"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                required
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                color="gray"
                size="sm"
                onClick={() => setOrgDialog(false)}
              >
                Cancel
              </Button>
              <Button type="submit" color="indigo" size="sm" loading={savingOrg}>
                Create Org
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={tokDialog} onOpenChange={setTokDialog}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Mint Token for {selectedOrg}</DialogTitle>
            <DialogDescription>
              The plaintext secret is shown once and cannot be retrieved again.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreateToken} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="mtok-name">Token Name</Label>
              <Input
                id="mtok-name"
                placeholder="e.g. admin-ui"
                value={tokName}
                onChange={(e) => setTokName(e.target.value)}
                required
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="mtok-desc">Description</Label>
              <Input
                id="mtok-desc"
                placeholder="Optional note"
                value={tokDesc}
                onChange={(e) => setTokDesc(e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label>Scopes</Label>
              <div className="rounded-lg border p-3 space-y-2">
                <label className="flex items-center gap-2 text-sm font-medium cursor-pointer">
                  <Checkbox
                    checked={fullAccess}
                    onCheckedChange={(v) => setFullAccess(Boolean(v))}
                  />
                  Full org access (*)
                </label>
                {!fullAccess &&
                  ALL_SCOPES.map((s) => (
                    <label
                      key={s.id}
                      className="flex items-center gap-2 text-sm cursor-pointer pl-1"
                    >
                      <Checkbox
                        checked={selectedScopes.includes(s.id)}
                        onCheckedChange={() =>
                          setSelectedScopes((prev) =>
                            prev.includes(s.id)
                              ? prev.filter((x) => x !== s.id)
                              : [...prev, s.id],
                          )
                        }
                      />
                      {s.label}
                    </label>
                  ))}
              </div>
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                color="gray"
                size="sm"
                onClick={() => setTokDialog(false)}
              >
                Cancel
              </Button>
              <Button type="submit" color="indigo" size="sm" loading={savingTok}>
                Mint Token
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
              Copy this token now; it will never be displayed again.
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
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(minted.token);
                    toast.success('Token copied to clipboard');
                  } catch {
                    toast.error('Clipboard copy failed — please copy the token manually.');
                  }
                }}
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
