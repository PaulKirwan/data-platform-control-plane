export interface OidcRuntimeConfig {
  issuer: string;
  clientId: string;
  redirectUri: string;
  scopes: string[];
  audience?: string;
  tokenEndpoint: string;
}

export interface RuntimeConfig {
  apiBaseUrl: string;
  oidc: OidcRuntimeConfig;
}

declare global {
  interface Window {
    __CONTROL_PLANE_CONFIG__?: Partial<RuntimeConfig> & {
      oidc?: Partial<OidcRuntimeConfig>;
    };
  }
}

export function loadConfig(): RuntimeConfig {
  const runtime = typeof window !== "undefined" ? window.__CONTROL_PLANE_CONFIG__ : undefined;
  const origin = typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:8101";
  const apiBaseUrl = runtime?.apiBaseUrl ?? "http://127.0.0.1:8100";
  return {
    apiBaseUrl,
    oidc: {
      issuer: runtime?.oidc?.issuer ?? "http://127.0.0.1:5556",
      clientId: runtime?.oidc?.clientId ?? "control-plane",
      redirectUri: runtime?.oidc?.redirectUri ?? `${origin}/callback`,
      scopes: runtime?.oidc?.scopes ?? ["openid", "profile", "email", "groups"],
      audience: runtime?.oidc?.audience ?? "control-plane",
      tokenEndpoint:
        runtime?.oidc?.tokenEndpoint ?? `${apiBaseUrl}/api/v1/auth/oidc/token`,
    },
  };
}
