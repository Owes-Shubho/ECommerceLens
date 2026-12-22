import { useEffect, useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { LogIn } from "lucide-react";
import { Alert, Button, Field } from "@/components/ui";
import { BrandLogo } from "@/layouts/Sidebar";
import { useAuth } from "@/store/auth";

/** Sign-in page shown before the dashboard. */
export default function LoginPage() {
  const { user, login } = useAuth();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const next = params.get("next") || "/";
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    document.title = "Sign in · ECommerceLens";
  }, []);

  if (user) return <Navigate to={next} replace />;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (login(name, password)) navigate(next, { replace: true });
    else setError("The user ID or password is not correct.");
  };

  return (
    <main className="grid min-h-full place-items-center bg-surface-sunken p-space-4">
      <form onSubmit={submit} className="grid w-full max-w-[380px] gap-space-5 rounded-md border border-line bg-surface-raised p-space-6 shadow-sm" noValidate>
        <div className="grid gap-space-3">
          <BrandLogo />
          <div>
            <h1 className="font-display text-title text-ink">Sign in</h1>
            <p className="text-body-sm text-ink-muted">AI-powered e-commerce analytics</p>
          </div>
        </div>
        {error ? <Alert tone="critical" title="Sign-in failed">{error}</Alert> : null}
        <Field label="User ID" value={name} onChange={(v) => { setName(v); setError(null); }} />
        <Field label="Password" type="password" value={password} onChange={(v) => { setPassword(v); setError(null); }} />
        <Button variant="primary" type="submit" icon={<LogIn aria-hidden />} disabled={!name || !password}>
          Sign in
        </Button>
      </form>
    </main>
  );
}
