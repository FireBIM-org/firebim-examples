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

// The bodies of the API responses this example reads.
type Me = { username: string; scopes: string[] };
type IfcModel = { filename: string };
type Demo = { message: string };
// Every refusal from the API has this body; "code" says why.
type ApiError = { detail: string; code?: string; max_age?: number };

class SignInAgain extends Error {}
// The user signed in through their company more than a day ago; refreshing does not help (see the README).
class CompanySignInExpired extends Error {
  constructor(readonly maxAge: number) {
    super();
  }
}
// The API refused the request, for example because this app is suspended or has reached its user limit.
class Refused extends Error {
  constructor(readonly error: ApiError) {
    super(error.detail);
  }
}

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

async function errorOf(response: Response): Promise<ApiError> {
  return response.json().catch(() => ({ detail: `${response.status} ${response.statusText}` }));
}

// Returns the response body. Throws SignInAgain, CompanySignInExpired, or Refused when the API refuses the request.
async function apiGet<T>(path: string): Promise<T> {
  const get = async (token: string) => fetch(`${apiUrl}${path}`, { headers: { Authorization: `Bearer ${token}` } });
  let response = await get(await getAccessToken());
  if (response.ok) return response.json();
  let error = await errorOf(response);
  if (response.status === 401 && error.code !== "REAUTH_REQUIRED") {
    // Refused although it had not expired by our clock (for example, revoked): refresh and try once more.
    response = await get(await getAccessToken(true));
    if (response.ok) return response.json();
    error = await errorOf(response);
  }
  if (response.status === 401 && error.code === "REAUTH_REQUIRED") {
    throw new CompanySignInExpired(error.max_age ?? 86400);
  }
  if (response.status === 401) throw new SignInAgain();
  if (response.status === 403) throw new Refused(error);
  throw new Error(`GET ${path}: ${response.status} ${error.detail}`);
}

// Returns null when the token lacks a scope this endpoint needs, so that part of the app is not available. Any other
// refusal concerns the whole app or account, and is thrown.
async function apiGetIfAllowed<T>(path: string): Promise<T | null> {
  try {
    return await apiGet<T>(path);
  } catch (error) {
    if (error instanceof Refused && error.error.code === "INSUFFICIENT_SCOPE") return null;
    throw error;
  }
}

// Set when the user must sign in through their company again: the next sign-in asks for a fresh one.
let freshSignIn: { max_age: number; login_hint?: string } | undefined;

async function showUser() {
  try {
    const me = await apiGet<Me>("/users/me");
    element("user").textContent = `Signed in as ${me.username} with the scopes ${me.scopes.join(", ")}.`;
    const models = await apiGetIfAllowed<IfcModel[]>("/ifc-models");
    element("models").textContent = models
      ? `${models.length} IFC models: ${models.map((model) => model.filename).join(", ")}`
      : "This app may not read your IFC models.";
    // Needs demo:approved, a scope only approved apps can get: an unapproved app sees the refusal.
    const demo = await apiGetIfAllowed<Demo>("/demo/approved");
    element("demo").textContent = demo
      ? `Approved apps only: ${demo.message}`
      : "The approved-apps demo needs the scope demo:approved, which only approved apps can get.";
    show("", true);
  } catch (error) {
    if (error instanceof CompanySignInExpired) {
      // Authorize again with max_age, and with the user's address as login_hint: without it the user lands on a
      // password page instead of their company's sign-in. While they are signed in at their company, there is no page.
      const user = await userManager.getUser();
      freshSignIn = { max_age: error.maxAge, login_hint: user?.profile.email };
      await userManager.removeUser();
      return show("FireBIM needs a more recent sign-in through your company. Please sign in again.");
    }
    if (error instanceof Refused) {
      // For example "This app is suspended": signing in again does not help, so show what the API said.
      for (const id of ["user", "models", "demo"]) element(id).textContent = "";
      return show(`FireBIM refused this app: ${error.message}`, true);
    }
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

element("sign-in").onclick = () => userManager.signinRedirect(freshSignIn);
element("reload").onclick = () => showUser();
// Ends the session at FireBIM too, then comes back to post_logout_redirect_uri.
element("sign-out").onclick = () => userManager.signoutRedirect();

if (location.pathname === "/callback") {
  await handleCallback();
} else {
  show("");
}
