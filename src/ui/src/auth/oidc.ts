// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-APICLIENT
// @arch-rel: REL-CANVAS-IDP-01
export interface OidcConfig {
  issuer: string;
  clientId: string;
  redirectUri: string;
  scopes?: string[];
  audience?: string;
  tokenEndpoint?: string;
}

export interface OidcSession {
  accessToken: string;
  tokenType: string;
  expiresAt: number;
  scope?: string;
}

export interface OidcDependencies {
  fetchImpl?: typeof fetch;
  storage?: Storage;
  now?: () => number;
  cryptoImpl?: Crypto;
}

const STATE_KEY = "cp.oidc.state";
const VERIFIER_KEY = "cp.oidc.verifier";
const REDIRECT_KEY = "cp.oidc.redirectUri";
const SESSION_KEY = "cp.oidc.session";

export function base64Url(bytes: Uint8Array): string {
  let binary = "";
  for (const byte of bytes) {
    binary += String.fromCharCode(byte);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

export async function createPkcePair(
  verifier?: string,
  cryptoImpl: Crypto = globalThis.crypto,
): Promise<{ verifier: string; challenge: string }> {
  let verifierValue = verifier;
  if (!verifierValue) {
    const random = new Uint8Array(32);
    cryptoImpl.getRandomValues(random);
    verifierValue = base64Url(random);
  }
  const digest = await cryptoImpl.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(verifierValue),
  );
  return {
    verifier: verifierValue,
    challenge: base64Url(new Uint8Array(digest)),
  };
}

function defaultStorage(): Storage {
  if (typeof window !== "undefined" && window.sessionStorage) {
    return window.sessionStorage;
  }
  throw new Error("session storage is not available");
}

function randomState(cryptoImpl: Crypto): string {
  const random = new Uint8Array(16);
  cryptoImpl.getRandomValues(random);
  return base64Url(random);
}

export function createOidcClient(config: OidcConfig, deps: OidcDependencies = {}) {
  const issuer = config.issuer.replace(/\/$/, "");
  const fetchImpl = deps.fetchImpl ?? globalThis.fetch;
  const storage = deps.storage ?? defaultStorage();
  const now = deps.now ?? (() => Date.now());
  const cryptoImpl = deps.cryptoImpl ?? globalThis.crypto;
  const scopes = config.scopes ?? ["openid", "profile", "email", "groups"];

  return {
    async beginLogin(): Promise<string> {
      const { verifier, challenge } = await createPkcePair(undefined, cryptoImpl);
      const state = randomState(cryptoImpl);
      storage.setItem(STATE_KEY, state);
      storage.setItem(VERIFIER_KEY, verifier);
      storage.setItem(REDIRECT_KEY, config.redirectUri);
      const url = new URL(`${issuer}/auth`);
      url.searchParams.set("response_type", "code");
      url.searchParams.set("client_id", config.clientId);
      url.searchParams.set("redirect_uri", config.redirectUri);
      url.searchParams.set("scope", scopes.join(" "));
      url.searchParams.set("state", state);
      url.searchParams.set("code_challenge", challenge);
      url.searchParams.set("code_challenge_method", "S256");
      if (config.audience) {
        url.searchParams.set("audience", config.audience);
      }
      return url.toString();
    },

    async completeLogin(callbackUrl?: string): Promise<OidcSession> {
      const locationUrl =
        callbackUrl ?? (typeof window !== "undefined" ? window.location.href : "");
      const url = new URL(locationUrl);
      const code = url.searchParams.get("code");
      const state = url.searchParams.get("state");
      const expectedState = storage.getItem(STATE_KEY);
      const verifier = storage.getItem(VERIFIER_KEY);
      const redirectUri = storage.getItem(REDIRECT_KEY) ?? config.redirectUri;
      if (!code) {
        throw new Error("OIDC callback is missing authorization code");
      }
      if (!state || !expectedState || state !== expectedState) {
        throw new Error("invalid OIDC state");
      }
      if (!verifier) {
        throw new Error("invalid OIDC state: missing PKCE verifier");
      }
      const response = config.tokenEndpoint
        ? await fetchImpl(config.tokenEndpoint, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Accept: "application/json",
            },
            body: JSON.stringify({
              code,
              codeVerifier: verifier,
              redirectUri,
            }),
          })
        : await fetchImpl(`${issuer}/token`, {
            method: "POST",
            headers: {
              "Content-Type": "application/x-www-form-urlencoded",
              Accept: "application/json",
            },
            body: new URLSearchParams({
              grant_type: "authorization_code",
              code,
              redirect_uri: redirectUri,
              client_id: config.clientId,
              code_verifier: verifier,
            }).toString(),
          });
      if (!response.ok) {
        throw new Error("token exchange failed");
      }
      let payload: Record<string, unknown>;
      try {
        payload = (await response.json()) as Record<string, unknown>;
      } catch {
        throw new Error("token exchange failed: invalid JSON");
      }
      const accessToken = payload.access_token;
      if (typeof accessToken !== "string" || !accessToken) {
        throw new Error("token exchange failed: missing access token");
      }
      const expiresIn =
        typeof payload.expires_in === "number" ? payload.expires_in : 300;
      const session: OidcSession = {
        accessToken,
        tokenType: typeof payload.token_type === "string" ? payload.token_type : "Bearer",
        expiresAt: now() + expiresIn * 1000,
        scope: typeof payload.scope === "string" ? payload.scope : undefined,
      };
      storage.setItem(SESSION_KEY, JSON.stringify(session));
      storage.removeItem(STATE_KEY);
      storage.removeItem(VERIFIER_KEY);
      storage.removeItem(REDIRECT_KEY);
      return session;
    },

    getSession(): OidcSession | null {
      const raw = storage.getItem(SESSION_KEY);
      if (!raw) {
        return null;
      }
      try {
        const parsed = JSON.parse(raw) as OidcSession;
        if (!parsed.accessToken || typeof parsed.expiresAt !== "number") {
          storage.removeItem(SESSION_KEY);
          return null;
        }
        if (parsed.expiresAt <= now()) {
          storage.removeItem(SESSION_KEY);
          return null;
        }
        return parsed;
      } catch {
        storage.removeItem(SESSION_KEY);
        return null;
      }
    },

    getAccessToken(): string | null {
      return this.getSession()?.accessToken ?? null;
    },

    logout(): void {
      storage.removeItem(SESSION_KEY);
      storage.removeItem(STATE_KEY);
      storage.removeItem(VERIFIER_KEY);
      storage.removeItem(REDIRECT_KEY);
    },
  };
}
