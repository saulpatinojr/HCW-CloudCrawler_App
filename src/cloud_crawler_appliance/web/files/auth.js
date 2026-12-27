// Signing in with Microsoft Entra: the authorization code flow with PKCE, for a public client (no password anywhere).
// The access token lives in this module's memory only. Between leaving for Microsoft and coming back, the tab keeps two
// random values (sessionStorage), which are useless to anyone else and are used once.

const PENDING = "cc.sign-in";
const KNOWN = "cc.signed-in"; // "sign in by yourself after a reload": a yes, never a token

export class SignInNeeded extends Error {}

let held = null; // { token, until, name }

const base64url = (bytes) =>
  btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
const random = () => base64url(crypto.getRandomValues(new Uint8Array(32)));
const redirectUri = () => `${location.origin}/`;

export async function challengeFor(verifier) {
  return base64url(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier))));
}

export async function leaveToSignIn(settings, { choose = false } = {}) {
  const state = random();
  const verifier = random();
  sessionStorage.removeItem(KNOWN); // set again once it worked, so a refusal never becomes a loop
  sessionStorage.setItem(PENDING, JSON.stringify({ state, verifier, tab: location.hash }));
  const query = new URLSearchParams({
    client_id: settings.clientId,
    response_type: "code",
    redirect_uri: redirectUri(),
    response_mode: "query",
    scope: `openid profile ${settings.scope}`,
    state,
    code_challenge: await challengeFor(verifier),
    code_challenge_method: "S256",
  });
  if (choose) query.set("prompt", "select_account");
  location.assign(`${settings.authority}/oauth2/v2.0/authorize?${query}`);
}

// Shown in the header only. Nothing is decided from it: the appliance checks the access token itself.
function nameIn(idToken) {
  try {
    const part = idToken.split(".")[1].replaceAll("-", "+").replaceAll("_", "/");
    const claims = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(part), (c) => c.charCodeAt(0))));
    return String(claims.name || claims.preferred_username || "");
  } catch {
    return "";
  }
}

// Coming back from Microsoft. True when this load finished a sign-in; throws with words for the person when it failed.
export async function finishSignIn(settings) {
  const answer = new URLSearchParams(location.search);
  if (!answer.has("code") && !answer.has("error")) return false;
  const pending = JSON.parse(sessionStorage.getItem(PENDING) || "null");
  sessionStorage.removeItem(PENDING);
  history.replaceState(null, "", `/${pending?.tab || ""}`); // the code leaves the address bar and the history
  if (!pending || answer.get("state") !== pending.state) {
    throw new SignInNeeded("That sign-in did not start on this page, so it was not used. Please sign in again.");
  }
  if (answer.has("error")) throw new SignInNeeded(refusal(answer.get("error_description") || answer.get("error")));
  const response = await fetch(`${settings.authority}/oauth2/v2.0/token`, {
    method: "POST",
    credentials: "omit",
    redirect: "error",
    body: new URLSearchParams({
      client_id: settings.clientId,
      grant_type: "authorization_code",
      code: answer.get("code"),
      redirect_uri: redirectUri(),
      code_verifier: pending.verifier,
      scope: `openid profile ${settings.scope}`,
    }),
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok || !result.access_token) throw new SignInNeeded(refusal(result.error_description || result.error));
  held = {
    token: result.access_token,
    until: Date.now() + (Number(result.expires_in) - 60) * 1000,
    name: nameIn(result.id_token || ""),
  };
  sessionStorage.setItem(KNOWN, "yes");
  return true;
}

export function refusal(text) {
  const code = /AADSTS\d+/.exec(text || "")?.[0];
  if (code === "AADSTS50105") {
    return "Your account is not on this deployment's list. Ask its owner to add you to sign_in_user_object_ids.";
  }
  if (text === "access_denied" || code === "AADSTS65004") return "The sign-in was cancelled.";
  return `Microsoft did not complete the sign-in${code ? ` (${code})` : ""}. Please try again.`;
}

export const wasSignedIn = () => sessionStorage.getItem(KNOWN) === "yes";
export const personName = () => held?.name || "";

export function bearer() {
  if (!held || Date.now() >= held.until) throw new SignInNeeded("Your sign-in ran out. Please sign in again.");
  return held.token;
}

export function forget() {
  held = null;
  sessionStorage.removeItem(KNOWN);
}
