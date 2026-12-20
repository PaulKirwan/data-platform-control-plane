// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import { ThemeSwitcher } from "./ThemeSwitcher";

export interface LoginScreenProps {
  error: string | null;
  issuer: string;
  onLogin: () => void;
}

export function LoginScreen({ error, issuer, onLogin }: LoginScreenProps) {
  return (
    <main className="cp-login">
      <section className="cp-login-card" aria-labelledby="login-heading">
        <h1 id="login-heading">Alembic Control Plane</h1>
        <p>
          Sign in with your OIDC identity to author governed data products, request approvals and
          deploy to the data platform. Browser sessions never hold product service-principal
          credentials.
        </p>
        {error ? (
          <p role="alert" className="cp-alert">
            {error}
          </p>
        ) : null}
        <button type="button" className="cp-button cp-button-primary" onClick={onLogin}>
          Sign in with OIDC
        </button>
        <p className="cp-muted">
          Local reference users are provisioned in the platform Dex provider; use the configured
          OIDC issuer <code>{issuer}</code>.
        </p>
        <ThemeSwitcher />
      </section>
    </main>
  );
}
