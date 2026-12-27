import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import {
  SignInNeeded, bearer, challengeFor, finishSignIn, forget, leaveToSignIn, personName, refusal, wasSignedIn,
} from "../../../src/cloud_crawler_appliance/web/files/auth.js";

const settings = { authority: "https://login.microsoftonline.com/tenant", clientId: "client", scope: "api://x/access_as_user" };
let went;
let asked;

beforeEach(() => {
  const kept = new Map();
  globalThis.sessionStorage = { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v), removeItem: (k) => kept.delete(k), kept };
  globalThis.location = { origin: "https://app.example.test", hash: "#found", search: "", assign: (url) => { went = new URL(url); } };
  globalThis.history = { replaceState: (_, __, url) => { location.shown = url; } };
  globalThis.fetch = async (url, options) => {
    asked = { url, body: options.body };
    const claims = Buffer.from(JSON.stringify({ name: "Sample Përson" })).toString("base64url");
    return new Response(JSON.stringify({ access_token: "secret-token", expires_in: 3600, id_token: `a.${claims}.c` }));
  };
  asked = null;
  forget();
});

test("the verifier's challenge is the one RFC 7636 gives (appendix B)", async () => {
  assert.equal(await challengeFor("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"), "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM");
});

test("there and back: the code is used once, with its verifier, and the token is never stored", async () => {
  await leaveToSignIn(settings);
  assert.equal(went.searchParams.get("redirect_uri"), "https://app.example.test/");
  assert.equal(went.searchParams.get("code_challenge_method"), "S256");
  location.search = `?code=abc&state=${went.searchParams.get("state")}`;
  assert.equal(await finishSignIn(settings), true);
  assert.equal(await challengeFor(asked.body.get("code_verifier")), went.searchParams.get("code_challenge"));
  assert.equal(location.shown, "/#found");
  assert.equal(bearer(), "secret-token");
  assert.equal(personName(), "Sample Përson");
  assert.ok(wasSignedIn());
  assert.ok(![...sessionStorage.kept.values()].join().includes("secret-token"));
  await assert.rejects(finishSignIn(settings), SignInNeeded); // the same address opened again
  forget();
  assert.throws(bearer, SignInNeeded);
});

test("an answer this page did not ask for is not used", async () => {
  location.search = "?code=abc&state=theirs";
  await assert.rejects(finishSignIn(settings), /did not start on this page/);
  await leaveToSignIn(settings);
  await assert.rejects(finishSignIn(settings), /did not start on this page/);
  assert.equal(asked, null);
});

test("a refusal is said in words, and does not sign in again by itself", async () => {
  await leaveToSignIn(settings);
  location.search = `?error=access_denied&error_description=AADSTS50105%3A+not+assigned&state=${went.searchParams.get("state")}`;
  await assert.rejects(finishSignIn(settings), /not on this deployment's list/);
  assert.equal(wasSignedIn(), false);
  assert.equal(refusal("access_denied"), "The sign-in was cancelled.");
  assert.equal(refusal("AADSTS90001: <b>x</b>"), "Microsoft did not complete the sign-in (AADSTS90001). Please try again.");
});

test("no answer in the address: nothing to finish", async () => {
  assert.equal(await finishSignIn(settings), false);
});
