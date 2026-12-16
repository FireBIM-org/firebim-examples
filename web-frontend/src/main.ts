import { ErrorResponse, InMemoryWebStorage, type User, UserManager, WebStorageStateStore } from "oidc-client-ts";

const env = import.meta.env;
const issuer = env.VITE_FIREBIM_ISSUER ?? "https://auth.firebim.org/realms/firebim";
const apiUrl = env.VITE_FIREBIM_API_URL ?? "https://api.firebim.org";
const scope = env.VITE_FIREBIM_SCOPE ?? "openid models:read";

// Authorization code with PKCE: the library creates the code verifier and checks the state.
const userManager = new UserManager({
  authority: issuer,
  client_id: env.VITE_FIREBIM_CLIENT_ID,
  redirect_uri: `${location.origin}/callback`,
  post_logout_redirect_uri: `${location.origin}/`,
  scope,
  // Tokens live in memory only, never in localStorage. After a reload the user signs in again, which is a quick
  // redirect while their FireBIM session lasts.
  userStore: new WebStorageStateStore({ store: new InMemoryWebStorage() }),
  // Refreshing happens only in refresh() below.
  automaticSilentRenew: false,
});

class SignInAgain extends Error {}

const element = (id: string) => document.getElementById(id)!;

function show(message: string, signedIn = false) {
  element("message").textContent = message;
  element("sign-in").hidden = signedIn;
  element("signed-in").hidden = !signedIn;
}

// FireBIM rotates refresh tokens: each works once, and using one twice ends the session. So only one refresh runs at
// a time, and callers that need one meanwhile wait for it. oidc-client-ts does not de-duplicate refreshes, and its
// renewal timer would run beside this one, so the timer is off.
let refreshing: Promise<User> | null = null;
function refresh(): Promise<User> {
  refreshing ??= userManager
    .signinSilent()
    .then((user) => user ?? Promise.reject(new SignInAgain()))
    .finally(() => (refreshing = null));
  return refreshing;
}

async function getAccessToken(forceRefresh = false): Promise<string> {
  try {
    let user = await userManager.getUser();
    if (!user) throw new SignInAgain();
    // Refresh when the access token has less than 30 seconds left, or when the API refused it.
    if (forceRefresh || (user.expires_in ?? 0) < 30) user = await refresh();
    return user.access_token;
  } catch (error) {
    // invalid_grant: the refresh token no longer works, because the user withdrew this app's access or their
    // FireBIM session ended.
    if (error instanceof ErrorResponse && error.error === "invalid_grant") throw new SignInAgain();
    throw error;
  }
}

// Returns the response body, or null when the API refuses (403): the token lacks a scope this endpoint needs,
// or the user may not see the data.
async function apiGet(path: string): Promise<any> {
  const get = async (token: string) => fetch(`${apiUrl}${path}`, { headers: { Authorization: `Bearer ${token}` } });
  let response = await get(await getAccessToken());
  if (response.status === 401) {
    // Refused although it had not expired by our clock (for example, revoked): refresh and try once more.
    response = await get(await getAccessToken(true));
  }
  if (response.status === 401) throw new SignInAgain();
  if (response.status === 403) return null;
  if (!response.ok) throw new Error(`GET ${path}: ${response.status}`);
  return response.json();
}

async function showUser() {
  try {
    const me = await apiGet("/users/me");
    element("user").textContent = `Signed in as ${me.username} with the scopes ${me.scopes.join(", ")}.`;
    const models = await apiGet("/ifc-models");
    element("models").textContent = models
      ? `${models.length} IFC models: ${models.map((model: { filename: string }) => model.filename).join(", ")}`
      : "This app may not read your IFC models.";
    // Needs demo:approved, a scope only approved apps can get: an unapproved app sees the refusal.
    const demo = await apiGet("/demo/approved");
    element("demo").textContent = demo
      ? `Approved apps only: ${demo.message}`
      : "The approved-apps demo needs the scope demo:approved, which only approved apps can get.";
    show("", true);
  } catch (error) {
    if (!(error instanceof SignInAgain)) throw error;
    await userManager.removeUser();
    show("Your FireBIM session has ended. Please sign in again.");
  }
}

async function handleCallback() {
  try {
    await userManager.signinRedirectCallback();
  } catch (error) {
    if (!(error instanceof ErrorResponse)) throw error;
    if (error.error === "access_denied") return show("You did not allow this app to use your FireBIM account.");
    // invalid_scope: the app asked for a scope it has not been granted, for example one that needs approval.
    if (error.error === "invalid_scope") return show(`FireBIM refused a scope: ${error.error_description}`);
    throw error;
  } finally {
    history.replaceState(null, "", "/");
  }
  await showUser();
}

element("sign-in").onclick = () => userManager.signinRedirect();
element("reload").onclick = () => showUser();
// Ends the session at FireBIM too, then comes back to post_logout_redirect_uri.
element("sign-out").onclick = () => userManager.signoutRedirect();

if (location.pathname === "/callback") {
  await handleCallback();
} else {
  show("");
}
