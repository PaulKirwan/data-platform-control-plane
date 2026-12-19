import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, createApiClient } from "../src/api/client";
import { createOidcClient, createPkcePair, base64Url } from "../src/auth/oidc";
import { hasPermission } from "../src/model/permissions";

describe("permission helpers", () => {
  it("fails closed for missing or unknown permissions", () => {
    expect(hasPermission(["asset.read", "catalog.read"], "catalog.read")).toBe(true);
    expect(hasPermission(["asset.read"], "deployment.apply")).toBe(false);
    expect(hasPermission(undefined, "asset.read")).toBe(false);
  });
});

describe("OIDC PKCE client", () => {
  const storage = new Map<string, string>();
  const sessionStorageMock = {
    getItem: (key: string) => storage.get(key) ?? null,
    setItem: (key: string, value: string) => { storage.set(key, value); },
    removeItem: (key: string) => { storage.delete(key); },
    clear: () => storage.clear(),
    key: (index: number) => Array.from(storage.keys())[index] ?? null,
    get length() { return storage.size; },
  } as Storage;

  beforeEach(() => storage.clear());

  it("creates URL-safe PKCE verifier and S256 challenge", async () => {
    const pair = await createPkcePair("test-verifier-value");
    expect(pair.verifier).toBe("test-verifier-value");
    expect(pair.challenge).not.toContain("=");
    expect(pair.challenge).not.toContain("+");
    expect(pair.challenge).not.toContain("/");
    const random = await createPkcePair();
    expect(random.verifier.length).toBeGreaterThanOrEqual(43);
    const bytes = new TextEncoder().encode("hello");
    expect(base64Url(bytes)).toBe("aGVsbG8");
  });

  it("builds login URL and exchanges code without client secret", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      expect(String(url)).toBe("http://idp.test/token");
      expect(init?.method).toBe("POST");
      const body = String(init?.body);
      expect(body).toContain("grant_type=authorization_code");
      expect(body).toContain("code=abc123");
      expect(body).toContain("code_verifier=");
      expect(body).not.toContain("client_secret");
      return new Response(
        JSON.stringify({ access_token: "user-token", token_type: "Bearer", expires_in: 300 }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    const oidc = createOidcClient(
      {
        issuer: "http://idp.test",
        clientId: "control-plane-ui",
        redirectUri: "http://ui.test/callback",
        scopes: ["openid", "profile", "groups"],
        audience: "control-plane",
      },
      { fetchImpl: fetchMock as unknown as typeof fetch, storage: sessionStorageMock, now: () => 1000 },
    );
    const loginUrl = await oidc.beginLogin();
    const parsed = new URL(loginUrl);
    expect(parsed.origin + parsed.pathname).toBe("http://idp.test/auth");
    expect(parsed.searchParams.get("response_type")).toBe("code");
    expect(parsed.searchParams.get("code_challenge_method")).toBe("S256");
    expect(parsed.searchParams.get("client_id")).toBe("control-plane-ui");
    const state = parsed.searchParams.get("state");
    expect(state).toBeTruthy();
    await expect(
      oidc.completeLogin(`http://ui.test/callback?code=abc123&state=wrong`),
    ).rejects.toThrow(/state/i);
    const session = await oidc.completeLogin(
      `http://ui.test/callback?code=abc123&state=${encodeURIComponent(state ?? "")}`,
    );
    expect(session.accessToken).toBe("user-token");
    expect(oidc.getAccessToken()).toBe("user-token");
    expect(JSON.stringify(sessionStorageMock)).not.toContain("client_secret");
    expect(JSON.stringify(Array.from(storage.entries()))).not.toContain("service");
    oidc.logout();
    expect(oidc.getAccessToken()).toBeNull();
  });

  it("rejects missing code/state and token endpoint errors", async () => {
    const failingFetch = vi.fn(async () => new Response("nope", { status: 401 }));
    const oidc = createOidcClient(
      { issuer: "http://idp.test", clientId: "ui", redirectUri: "http://ui.test/callback", scopes: ["openid"] },
      { fetchImpl: failingFetch as unknown as typeof fetch, storage: sessionStorageMock, now: () => 1 },
    );
    await expect(oidc.completeLogin("http://ui.test/callback")).rejects.toThrow(/code|state/i);
    const url = await oidc.beginLogin();
    const state = new URL(url).searchParams.get("state");
    await expect(
      oidc.completeLogin(`http://ui.test/callback?code=x&state=${encodeURIComponent(state ?? "")}`),
    ).rejects.toThrow(/token exchange failed/i);
  });

  it("exchanges PKCE code through configured API token backchannel", async () => {
    const storage = new Map<string, string>();
    const storageMock = {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => {
        storage.set(key, value);
      },
      removeItem: (key: string) => {
        storage.delete(key);
      },
      clear: () => storage.clear(),
      key: (index: number) => Array.from(storage.keys())[index] ?? null,
      get length() {
        return storage.size;
      },
    } as Storage;
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).endsWith("/auth")) {
        return new Response("login", { status: 200 });
      }
      expect(String(url)).toBe("http://api.test/api/v1/auth/oidc/token");
      expect(init?.method).toBe("POST");
      expect((init?.headers as Record<string, string>)["Content-Type"]).toBe(
        "application/json",
      );
      const requestBody = JSON.parse(String(init?.body)) as Record<string, string>;
      expect(requestBody.code).toBe("code-from-dex");
      expect(requestBody.redirectUri).toBe("http://ui.test/callback");
      expect(requestBody.codeVerifier.length).toBeGreaterThanOrEqual(43);
      expect(JSON.stringify(requestBody)).not.toContain("client_secret");
      return new Response(
        JSON.stringify({
          access_token: "backchannel-user-token",
          token_type: "Bearer",
          expires_in: 300,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    const oidc = createOidcClient(
      {
        issuer: "http://idp.test",
        clientId: "control-plane",
        redirectUri: "http://ui.test/callback",
        tokenEndpoint: "http://api.test/api/v1/auth/oidc/token",
      },
      {
        fetchImpl: fetchMock as unknown as typeof fetch,
        storage: storageMock,
        now: () => 1000,
      },
    );
    const loginUrl = await oidc.beginLogin();
    const state = new URL(loginUrl).searchParams.get("state");
    const session = await oidc.completeLogin(
      `http://ui.test/callback?code=code-from-dex&state=${encodeURIComponent(state ?? "")}`,
    );
    expect(session.accessToken).toBe("backchannel-user-token");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("typed API client", () => {
  it("sends bearer token, encodes query params and parses JSON", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      expect(String(url)).toContain("/api/v1/catalog/assets?q=orders+db&freshnessStatus=stale");
      expect((init?.headers as Record<string, string>).Authorization).toBe("Bearer user-token");
      return new Response(JSON.stringify([{ assetId: "orders-db", freshnessStatus: "stale" }]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    const client = createApiClient({
      baseUrl: "http://api.test",
      getAccessToken: () => "user-token",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });
    const cards = await client.listCatalogAssets({ q: "orders db", freshnessStatus: "stale" });
    expect(cards[0]?.assetId).toBe("orders-db");
  });

  it("maps error envelopes to ApiError without leaking tokens", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify({ error: { code: "forbidden", message: "denied", details: { role: "viewer" } } }), {
        status: 403,
        headers: { "Content-Type": "application/json" },
      }),
    );
    const client = createApiClient({
      baseUrl: "http://api.test",
      getAccessToken: () => "super-secret-token",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });
    await expect(client.getPermissions()).rejects.toMatchObject({
      name: "ApiError",
      status: 403,
      code: "forbidden",
      message: "denied",
    });
    try {
      await client.completeWorkflowTask("task-1", { decision: "approve" });
    } catch (error) {
      const apiError = error as ApiError;
      expect(String(apiError)).not.toContain("super-secret-token");
    }
  });
});
