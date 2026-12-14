import { useState, type FormEvent } from 'react';
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Heading,
  Input,
  Label,
  Text,
} from '@/coop-ui';
import { KeyRound } from 'lucide-react';
import { api, ApiError, type SessionInfo } from '@/lib/api';

interface LoginPageProps {
  onSignedIn: (session: SessionInfo) => void;
}

export function LoginPage({ onSignedIn }: LoginPageProps) {
  const [token, setToken] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!token.trim()) return;
    setError(null);
    setLoading(true);
    try {
      const session = await api.createSession(token.trim());
      setToken('');
      onSignedIn(session);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to sign in');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center p-6">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center space-y-2">
          <div className="inline-flex h-12 w-12 items-center justify-center rounded-xl bg-indigo-500 text-white">
            <KeyRound className="h-6 w-6" />
          </div>
          <Heading as="h1" size="2XL" weight="bold">
            Pigeon Admin
          </Heading>
          <Text size="SM" className="text-muted-foreground">
            Sign in with an organization API token or the master admin token.
          </Text>
        </div>

        <Card>
          <CardHeader>
            <CardTitle className="text-lg">API Token Sign-In</CardTitle>
            <CardDescription>
              Your session is stored in an HttpOnly cookie and never saved to browser
              storage.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="pigeon-token">Bearer Token</Label>
                <Input
                  id="pigeon-token"
                  type="password"
                  autoComplete="off"
                  placeholder="Paste your API token..."
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  required
                />
              </div>
              {error && (
                <div className="rounded-md bg-red-50 border border-red-200 px-3 py-2 text-sm text-red-700">
                  {error}
                </div>
              )}
              <Button
                type="submit"
                color="indigo"
                className="w-full justify-center"
                loading={loading}
              >
                Sign in
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
