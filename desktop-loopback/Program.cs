// A desktop app that signs the user in through the system browser (authorization code with PKCE on a loopback
// redirect, RFC 8252) and calls the FireBIM API as that user. OidcClient handles PKCE, state, token validation and
// refresh; this file only opens the browser and listens for the redirect.

using System.Diagnostics;
using System.Net;
using System.Net.Http.Json;
using System.Net.Sockets;
using System.Text.Json;
using Duende.IdentityModel.Client;
using Duende.IdentityModel.OidcClient;
using Duende.IdentityModel.OidcClient.Browser;

var issuer = Environment.GetEnvironmentVariable("FIREBIM_ISSUER") ?? "https://auth.firebim.org/realms/firebim";
var apiUrl = Environment.GetEnvironmentVariable("FIREBIM_API_URL") ?? "https://api.firebim.org";
var clientId = Environment.GetEnvironmentVariable("FIREBIM_CLIENT_ID")
    ?? throw new InvalidOperationException("Set FIREBIM_CLIENT_ID to your app's client id.");
var scope = Environment.GetEnvironmentVariable("FIREBIM_SCOPE") ?? "openid models:read";

var browser = new LoopbackBrowser();
var oidc = new OidcClient(new OidcClientOptions
{
    Authority = issuer,
    ClientId = clientId,
    Scope = scope,
    RedirectUri = browser.RedirectUri,
    PostLogoutRedirectUri = browser.RedirectUri,
    Browser = browser,
    // The handler that adds the token and refreshes it on a 401 sends the requests through this one.
    RefreshTokenInnerHttpHandler = new SocketsHttpHandler(),
});

var login = await SignIn();
if (login is null) return 1;
var api = ApiClient(login);

while (true)
{
    try
    {
        var me = await ApiGet(api, "/users/me");
        if (me is { } user)
        {
            var scopes = string.Join(", ", user.GetProperty("scopes").EnumerateArray());
            Console.WriteLine($"Signed in as {user.GetProperty("username")} with the scopes {scopes}.");
        }
        var models = await ApiGet(api, "/ifc-models");
        Console.WriteLine(models is { } list
            ? $"{list.GetArrayLength()} IFC models: {string.Join(", ", list.EnumerateArray().Select(m => m.GetProperty("filename")))}"
            : "This app may not read your IFC models.");
        // Needs demo:approved, a scope only approved apps can get: an unapproved app sees the refusal.
        var demo = await ApiGet(api, "/demo/approved");
        Console.WriteLine(demo is { } body
            ? $"Approved apps only: {body.GetProperty("message")}"
            : "The approved-apps demo needs the scope demo:approved, which only approved apps can get.");
    }
    catch (SignInAgainException)
    {
        // The refresh failed: the user withdrew this app's access, or their FireBIM session ended.
        Console.WriteLine("Your FireBIM session has ended. Please sign in again.");
        login = await SignIn();
        if (login is null) return 1;
        api = ApiClient(login);
        continue;
    }
    catch (CompanySignInExpiredException error)
    {
        // Authorize again with max_age, and with the user's address as login_hint: without it the user lands on a
        // password page instead of their company's sign-in. While they are signed in at their company, no page shows.
        Console.WriteLine("FireBIM needs a more recent sign-in through your company.");
        var fresh = new Parameters { { "max_age", error.MaxAge.ToString() } };
        fresh.AddOptional("login_hint", login.User.FindFirst("email")?.Value);
        login = await SignIn(fresh);
        if (login is null) return 1;
        api = ApiClient(login);
        continue;
    }

    Console.Write("Press Enter to call the API again, or type q and Enter to sign out: ");
    if (Console.ReadLine() is null or "q") break;
}

// Ends the session at FireBIM too; the browser comes back to the loopback address.
await oidc.LogoutAsync(new LogoutRequest { IdTokenHint = login.IdentityToken });
Console.WriteLine("Signed out.");
return 0;

async Task<LoginResult?> SignIn(Parameters? extra = null)
{
    var result = await oidc.LoginAsync(new LoginRequest { FrontChannelExtraParameters = extra ?? new Parameters() });
    if (!result.IsError) return result;
    Console.Error.WriteLine(result.Error switch
    {
        "access_denied" => "You did not allow this app to use your FireBIM account.",
        // The app asked for a scope it has not been granted, for example one that needs approval.
        "invalid_scope" => $"FireBIM refused a scope: {result.ErrorDescription}",
        _ => $"Sign-in failed: {result.Error} {result.ErrorDescription}",
    });
    return null;
}

// The handler adds the access token to each request. On a 401 (the token has expired) it gets a new one with the
// refresh token and sends the request again.
HttpClient ApiClient(LoginResult result) => new(result.RefreshTokenHandler);

// Returns the response body, or null when the API refuses (403): the token lacks a scope this endpoint needs, or
// the user may not see the data.
async Task<JsonElement?> ApiGet(HttpClient api, string path)
{
    using var response = await api.GetAsync($"{apiUrl}{path}");
    if (response.StatusCode == HttpStatusCode.Unauthorized)
    {
        // A sign-in through the user's company is accepted for a day, and refreshing does not help (see the README).
        // The API's refusals have a JSON body with "detail" and a "code" that says why.
        var error = response.Content.Headers.ContentType?.MediaType == "application/json"
            ? await response.Content.ReadFromJsonAsync<JsonElement>()
            : default;
        if (error.ValueKind == JsonValueKind.Object && error.TryGetProperty("code", out var code)
            && code.GetString() == "REAUTH_REQUIRED")
        {
            var maxAge = error.TryGetProperty("max_age", out var value) ? value.GetInt32() : 86400;
            throw new CompanySignInExpiredException(maxAge);
        }
        throw new SignInAgainException();
    }
    if (response.StatusCode == HttpStatusCode.Forbidden) return null;
    response.EnsureSuccessStatusCode();
    return await response.Content.ReadFromJsonAsync<JsonElement>();
}

sealed class SignInAgainException : Exception;

sealed class CompanySignInExpiredException(int maxAge) : Exception
{
    public int MaxAge { get; } = maxAge;
}

// Opens the system browser and waits for it to come back to http://127.0.0.1:<port>/callback/. The port is chosen
// freely at start; FireBIM accepts any port on a registered loopback redirect URI, as RFC 8252 requires.
sealed class LoopbackBrowser : IBrowser
{
    public string RedirectUri { get; } = $"http://127.0.0.1:{FreePort()}/callback/";

    public async Task<BrowserResult> InvokeAsync(BrowserOptions options, CancellationToken cancellationToken = default)
    {
        using var listener = new HttpListener();
        listener.Prefixes.Add(RedirectUri);
        listener.Start();
        Console.WriteLine($"Continue in your browser. If it did not open, go to {options.StartUrl}");
        Process.Start(new ProcessStartInfo(options.StartUrl) { UseShellExecute = true });
        try
        {
            var context = await listener.GetContextAsync().WaitAsync(options.Timeout, cancellationToken);
            context.Response.ContentType = "text/plain; charset=utf-8";
            await context.Response.OutputStream.WriteAsync("You can close this window and return to the app."u8.ToArray(), cancellationToken);
            context.Response.Close();
            return new BrowserResult { ResultType = BrowserResultType.Success, Response = context.Request.Url!.ToString() };
        }
        catch (TimeoutException)
        {
            return new BrowserResult { ResultType = BrowserResultType.Timeout };
        }
    }

    static int FreePort()
    {
        using var socket = new TcpListener(IPAddress.Loopback, 0);
        socket.Start();
        return ((IPEndPoint)socket.LocalEndpoint).Port;
    }
}
