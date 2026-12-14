import { useEffect, useMemo, useState } from 'react';
import { Badge, Button, Separator, Toast, toast } from '@/coop-ui';
import {
  Building2,
  Cpu,
  FileText,
  KeyRound,
  Lock,
  LogOut,
  X,
} from 'lucide-react';
import pigeonLogo from '@/assets/pigeon_logo.svg';
import {
  api,
  ApiError,
  hasAnyScope,
  UNAUTHORIZED_EVENT,
  type SessionInfo,
} from '@/lib/api';
import { CredentialsPage } from '@/pages/CredentialsPage';
import { LoginPage } from '@/pages/LoginPage';
import { ModelsPage } from '@/pages/ModelsPage';
import { OrgsPage } from '@/pages/OrgsPage';
import { PoliciesPage } from '@/pages/PoliciesPage';
import { TokensPage } from '@/pages/TokensPage';

type TabId = 'policies' | 'models' | 'tokens' | 'credentials' | 'orgs';

export function App() {
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [checking, setChecking] = useState(true);
  const [activeTab, setActiveTab] = useState<TabId>('policies');

  useEffect(() => {
    api
      .getSession()
      .then((s) => setSession(s))
      .catch(() => setSession(null))
      .finally(() => setChecking(false));
  }, []);

  useEffect(() => {
    const onUnauthorized = () => setSession(null);
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  const navItems = useMemo(() => {
    if (!session) return [];
    const items: Array<{ id: TabId; label: string; icon: typeof FileText }> = [];
    if (session.kind === 'master') {
      items.push({ id: 'orgs', label: 'Organizations', icon: Building2 });
    }
    if (session.orgId) {
      if (hasAnyScope(session, 'policies:read', 'policies:write')) {
        items.push({ id: 'policies', label: 'Policies', icon: FileText });
      }
      if (hasAnyScope(session, 'models:read', 'models:write', 'classify')) {
        items.push({ id: 'models', label: 'Models & Bindings', icon: Cpu });
      }
      if (hasAnyScope(session, 'tokens:manage')) {
        items.push({ id: 'tokens', label: 'API Tokens', icon: KeyRound });
      }
      if (hasAnyScope(session, 'credentials:manage')) {
        items.push({ id: 'credentials', label: 'Credentials', icon: Lock });
      }
    }
    return items;
  }, [session]);

  async function handleSwitchOrg(orgId: string | null) {
    try {
      const updated = await api.switchSessionOrg(orgId);
      setSession(updated);
      if (orgId) {
        setActiveTab('models');
        toast.success(`Switched to organization "${orgId}"`);
      } else {
        setActiveTab('orgs');
      }
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Failed to switch organization');
    }
  }

  useEffect(() => {
    if (navItems.length > 0 && !navItems.some((n) => n.id === activeTab)) {
      setActiveTab(navItems[0].id);
    }
  }, [navItems, activeTab]);

  async function handleSignOut() {
    await api.deleteSession().catch(() => undefined);
    setSession(null);
  }

  if (checking) {
    return (
      <div className="min-h-screen flex items-center justify-center text-sm text-muted-foreground">
        Loading Pigeon Admin...
      </div>
    );
  }

  if (!session) {
    return (
      <>
        <LoginPage onSignedIn={setSession} />
        <Toast />
      </>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 flex">
      <aside className="sticky top-0 h-screen w-60 shrink-0 border-r bg-white flex flex-col justify-between p-4 overflow-y-auto">
        <div className="space-y-6">
          <div className="px-2 space-y-2">
            <img src={pigeonLogo} alt="Pigeon" className="h-8 w-auto" />
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge variant="secondary" size="sm">
                {session.kind === 'master' ? 'Master Admin' : session.orgId}
              </Badge>
              {session.kind === 'master' && session.orgId && (
                <Badge variant="outline" size="sm" className="gap-1 pr-1">
                  {session.orgId}
                  <button
                    type="button"
                    title="Exit org view"
                    onClick={() => void handleSwitchOrg(null)}
                    className="hover:text-slate-900"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </Badge>
              )}
            </div>
          </div>

          <nav className="space-y-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveTab(item.id)}
                  className={`w-full flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                    active
                      ? 'bg-indigo-50 text-indigo-700'
                      : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                </button>
              );
            })}
          </nav>
        </div>

        <div className="space-y-3">
          <Separator />
          <Button
            variant="outline"
            color="gray"
            size="sm"
            className="w-full justify-start"
            onClick={() => void handleSignOut()}
          >
            <LogOut className="h-4 w-4" />
            Sign out
          </Button>
        </div>
      </aside>

      <main className="flex-1 p-8 max-w-5xl">
        {activeTab === 'orgs' && session.kind === 'master' && (
          <OrgsPage
            activeOrgId={session.orgId}
            onOpenOrg={(orgId) => handleSwitchOrg(orgId)}
          />
        )}
        {activeTab === 'policies' && session.orgId && (
          <PoliciesPage
            key={`policies-${session.orgId}`}
            canWrite={hasAnyScope(session, 'policies:write')}
            canClassify={hasAnyScope(session, 'classify')}
          />
        )}
        {activeTab === 'models' && session.orgId && (
          <ModelsPage
            key={`models-${session.orgId}`}
            canWrite={hasAnyScope(session, 'models:write')}
            canReadCredentials={hasAnyScope(session, 'credentials:manage')}
          />
        )}
        {activeTab === 'tokens' && session.orgId && (
          <TokensPage key={`tokens-${session.orgId}`} />
        )}
        {activeTab === 'credentials' && session.orgId && (
          <CredentialsPage key={`credentials-${session.orgId}`} />
        )}
      </main>
      <Toast />
    </div>
  );
}
