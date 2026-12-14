import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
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
import { Pencil, Play, Plus, Trash2 } from 'lucide-react';
import {
  api,
  ApiError,
  type ClassifyResultItem,
  type ModelCatalogItem,
  type PolicyItem,
} from '@/lib/api';

interface PoliciesPageProps {
  canWrite: boolean;
  canClassify: boolean;
}

export function PoliciesPage({ canWrite, canClassify }: PoliciesPageProps) {
  const [policies, setPolicies] = useState<PolicyItem[]>([]);
  const [byopBases, setByopBases] = useState<ModelCatalogItem[]>([]);
  const [loading, setLoading] = useState(true);

  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingPolicy, setEditingPolicy] = useState<PolicyItem | null>(null);
  const [name, setName] = useState('');
  const [display, setDisplay] = useState('');
  const [base, setBase] = useState('');
  const [policyText, setPolicyText] = useState('');
  const [saving, setSaving] = useState(false);

  function openNew() {
    setEditingPolicy(null);
    setName('');
    setDisplay('');
    setPolicyText('');
    setBase(byopBases[0]?.id ?? '');
    setDialogOpen(true);
  }

  function openEdit(p: PolicyItem) {
    setEditingPolicy(p);
    setName(p.id);
    setDisplay(p.display);
    setBase(p.base);
    setPolicyText(p.policyText ?? '');
    setDialogOpen(true);
  }

  const [testModel, setTestModel] = useState('');
  const [testText, setTestText] = useState('');
  const [testResults, setTestResults] = useState<ClassifyResultItem[] | null>(null);
  const [testing, setTesting] = useState(false);
  const classifyReqId = useRef(0);

  useEffect(() => {
    classifyReqId.current += 1;
    setTestResults(null);
  }, [testModel, testText]);

  async function refresh() {
    setLoading(true);
    try {
      const [polRes, modRes] = await Promise.all([
        api.listPolicies(),
        api.listModels().catch(() => ({ models: [] })),
      ]);
      setPolicies(polRes.policies);
      const bases = modRes.models.filter((m) => m.kind === 'byop');
      setByopBases(bases);
      if (!base && bases.length > 0) setBase(bases[0].id);
      setTestModel((current) =>
        polRes.policies.some((p) => p.id === current)
          ? current
          : (polRes.policies[0]?.id ?? ''),
      );
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to load policies');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void refresh();
  }, []);

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      const created = await api.upsertPolicy({
        name: name.trim(),
        base,
        policyText: policyText.trim(),
        display: display.trim() || undefined,
      });
      toast.success(`Saved policy ${created.id} (v${created.version})`);
      setDialogOpen(false);
      setName('');
      setDisplay('');
      setPolicyText('');
      await refresh();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to save policy');
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(policyId: string) {
    if (!window.confirm(`Delete policy "${policyId}" and all its versions?`)) {
      return;
    }
    try {
      await api.deletePolicy(policyId);
      toast.success(`Deleted policy ${policyId}`);
      await refresh();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to delete policy');
    }
  }

  async function handleTestClassify(e: FormEvent) {
    e.preventDefault();
    if (!testModel || !testText.trim()) return;
    const reqId = ++classifyReqId.current;
    setTestResults(null);
    setTesting(true);
    try {
      const res = await api.classify(testModel, testText);
      if (classifyReqId.current === reqId) {
        setTestResults(res.results);
      }
    } catch (err) {
      if (classifyReqId.current === reqId) {
        toast.error(err instanceof ApiError ? err.message : 'Classify request failed');
      }
    } finally {
      if (classifyReqId.current === reqId) {
        setTesting(false);
      }
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <Heading as="h1" size="2XL" weight="bold">
            Policies
          </Heading>
          <Text size="SM" className="text-muted-foreground">
            Versioned BYOP safety policies bound to policy-steerable base models.
          </Text>
        </div>
        {canWrite && (
          <Button color="indigo" size="sm" onClick={openNew}>
            <Plus className="h-4 w-4" />
            New Policy
          </Button>
        )}
      </div>

      <Card>
        <CardContent className="p-0">
          {loading ? (
            <div className="p-6 text-sm text-muted-foreground">Loading policies...</div>
          ) : policies.length === 0 ? (
            <div className="p-6 text-sm text-muted-foreground">
              No policies yet. Create one against a BYOP base model to mint a custom signal.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-slate-50 text-left text-xs uppercase text-muted-foreground">
                  <tr>
                    <th className="px-4 py-3 font-medium">Policy ID</th>
                    <th className="px-4 py-3 font-medium">Display</th>
                    <th className="px-4 py-3 font-medium">Base Model</th>
                    <th className="px-4 py-3 font-medium">Version</th>
                    {canWrite && <th className="px-4 py-3 font-medium text-right">Actions</th>}
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {policies.map((p) => (
                    <tr key={p.id} className="hover:bg-slate-50/60">
                      <td className="px-4 py-3 font-mono font-medium">{p.id}</td>
                      <td className="px-4 py-3">{p.display}</td>
                      <td className="px-4 py-3">
                        <Badge variant="secondary" size="sm">
                          {p.base}
                        </Badge>
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant="outline" size="sm">
                          v{p.version}
                        </Badge>
                      </td>
                      {canWrite && (
                        <td className="px-4 py-3 text-right space-x-1">
                          <Button
                            variant="ghost"
                            color="gray"
                            size="icon"
                            title="Edit policy"
                            onClick={() => openEdit(p)}
                          >
                            <Pencil className="h-4 w-4" />
                          </Button>
                          <Button
                            variant="ghost"
                            color="red"
                            size="icon"
                            title="Delete policy"
                            onClick={() => void handleDelete(p.id)}
                          >
                            <Trash2 className="h-4 w-4" />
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

      {canClassify && policies.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Test Classify</CardTitle>
            <CardDescription>
              Run sample text through a bound policy to verify scoring.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleTestClassify} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-3">
                <div className="space-y-2">
                  <Label>Policy</Label>
                  <Select value={testModel} onValueChange={setTestModel}>
                    <SelectTrigger>
                      <SelectValue placeholder="Choose policy" />
                    </SelectTrigger>
                    <SelectContent>
                      {policies.map((p) => (
                        <SelectItem key={p.id} value={p.id}>
                          {p.id} (v{p.version})
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-2 sm:col-span-2">
                  <Label htmlFor="test-text">Sample Text</Label>
                  <Input
                    id="test-text"
                    placeholder="Enter text to score..."
                    value={testText}
                    onChange={(e) => setTestText(e.target.value)}
                  />
                </div>
              </div>
              <div className="flex items-center gap-4">
                <Button type="submit" color="indigo" size="sm" loading={testing}>
                  <Play className="h-4 w-4" />
                  Run Classify
                </Button>
                {testResults && (
                  <div className="flex flex-wrap gap-2">
                    {testResults.map((r) => (
                      <Badge key={r.label} variant="secondary" size="sm">
                        {r.label}: {r.score.toFixed(3)}
                      </Badge>
                    ))}
                  </div>
                )}
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <Dialog open={dialogOpen} onOpenChange={(o) => !saving && setDialogOpen(o)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              {editingPolicy
                ? `Edit Policy "${editingPolicy.id}"`
                : 'Create Policy'}
            </DialogTitle>
            <DialogDescription>
              {editingPolicy
                ? `Publishing changes creates v${Number(editingPolicy.version) + 1} for this policy.`
                : 'Create a versioned BYOP safety policy bound to a policy-steerable base model.'}
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleSave} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="pol-name">Policy Name</Label>
              <Input
                id="pol-name"
                placeholder="e.g. harassment-v1"
                value={name}
                disabled={editingPolicy !== null}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="pol-display">Display Label</Label>
              <Input
                id="pol-display"
                placeholder="e.g. Harassment"
                value={display}
                onChange={(e) => setDisplay(e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label>Base Model</Label>
              <Select value={base} onValueChange={setBase}>
                <SelectTrigger>
                  <SelectValue placeholder="Select a BYOP base model" />
                </SelectTrigger>
                <SelectContent>
                  {byopBases.map((m) => (
                    <SelectItem key={m.id} value={m.id}>
                      {m.id} ({m.modelId})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="pol-text">Policy Text</Label>
              <Textarea
                id="pol-text"
                rows={4}
                placeholder="Describe what content violates this policy..."
                value={policyText}
                onChange={(e) => setPolicyText(e.target.value)}
                required
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                color="gray"
                size="sm"
                onClick={() => setDialogOpen(false)}
              >
                Cancel
              </Button>
              <Button type="submit" color="indigo" size="sm" loading={saving}>
                Save Policy
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
