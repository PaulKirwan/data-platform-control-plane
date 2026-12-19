// Runtime public configuration. Override in a deployment-specific config.js.
window.__CONTROL_PLANE_CONFIG__ = {
  apiBaseUrl: "http://127.0.0.1:8100",
  oidc: {
    issuer: "http://127.0.0.1:5556",
    clientId: "control-plane",
    redirectUri: window.location.origin + "/callback",
    scopes: ["openid", "profile", "email", "groups"],
    audience: "control-plane",
    tokenEndpoint: "http://127.0.0.1:8100/api/v1/auth/oidc/token",
  },
};
