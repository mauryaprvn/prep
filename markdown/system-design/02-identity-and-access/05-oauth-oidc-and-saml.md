# OAuth, OIDC, and SAML

Your application can log a user in and keep them logged in. That holds right up until an enterprise customer explains that their four thousand employees will not be creating passwords in your system, and that when somebody leaves the company, that person must lose access to your application in minutes, without anyone phoning your support desk.

What they are asking for is **federation**: your application trusts a login that somebody else's system performed. You stop being the place identity lives and become a consumer of it.

Three protocols do this, they get confused with each other constantly, and they do not answer the same question. SAML and OIDC answer *who is this person*. OAuth answers *what may this application do on their behalf*. Mixing those two up is the single most common design error in this area, and it has a name, which section 4 gets to.

## 1. Why SAML and OIDC exist if sessions already work

A session answers a local question: has this application already authenticated this browser? Federation answers a different one: can this application trust a login that some other system performed?

A session cookie from `app.example.com` means nothing to `salesforce.com`. Partly because cookies are scoped, but mostly because a random session id from a random app should never become an enterprise-wide identity credential.

> [!IMPORTANT]
> A JWT is a *format*. SAML and OIDC are *protocols*. OIDC's ID token **is** a JWT; SAML's assertion is signed XML instead. "Should we use JWT or OIDC?" is a malformed question, like asking whether to use JSON or REST.

Both protocols mint the same kind of thing, a signed login result from a configured issuer, and differ in how they serialize and sign it:

| | SAML | OIDC |
| --- | --- | --- |
| Login result | Assertion | ID token |
| Format | XML | JWT, carried in a JWS |
| Signature | XML DSig | JWS signature |
| Key discovery | Metadata XML with a pinned certificate | JWKS endpoint |
| Also mints |, | Access token (JWT or opaque), refresh token |
| What the app does with it | Validate, then create a local session | Validate, then create a local session |

The last row is identical. The artifact is consumed once, at login, and thrown away. What survives is the application's own session.

Before federation, every application owned its own login:

| Local-login world | What broke at scale |
| --- | --- |
| Each app stores or verifies passwords | Users collected dozens of passwords, and every app became a password-handling risk. |
| Each app implements MFA separately | Policy fragmented. Some apps had MFA, some did not, and the experience was incoherent. |
| Each app has its own user lifecycle | Employees kept access after leaving unless someone disabled them app by app. |
| Each app has its own login UX | SSO, conditional access, device posture and audit fragmented per app. |
| Each app integrates every identity source directly | Enterprise integrations became bespoke and brittle for both sides. |

The flow both protocols standardized:

```text
1. The application starts a login.
2. It redirects the user to a trusted identity provider (IdP).
3. The IdP authenticates the user under its own central policy.
4. The IdP returns a signed assertion or ID token.
5. The application verifies that signature against a key it already trusts,
   then checks issuer, audience, time window, and the request it started.
6. The application creates its own local session.
```

Step 5 hides the part that matters. The application has to already hold the verification key, or be able to fetch it from somewhere it was configured to trust. It never takes the key from the token.

| | OIDC | SAML |
| --- | --- | --- |
| Configured out of band | Issuer URL, client id, client secret | IdP metadata XML: entity id, endpoints, signing certificate |
| Where the key comes from | `jwks_uri`, read from `{issuer}/.well-known/openid-configuration` | `<KeyDescriptor use="signing">` inside that metadata |
| Which key | `kid` in the JWT header picks among keys already fetched | The certificate pinned from metadata |
| Rotation | Re-fetch JWKS; cache by `kid` | Refresh metadata from its URL, or an admin re-uploads the file |

Both start from something an administrator configured. The issuer URL is typed into config, not read off a token. Everything else follows from it.

> [!WARNING]
> Never take a verification key from the credential being verified. A JWT's `jku` and `x5u` headers name a URL to fetch keys from, and an attacker who controls that URL signs their own forgery. `kid` is safe because it only selects among keys the configured issuer already published.

Step 6 matters too. Federation does not remove local session design, it bootstraps it. The application still owns logout, idle timeout, tenant mapping, authorization, audit and step-up. SSO changes how login happens, from "the app checked the password" to "the app validated a signed login result from an authority it was configured to trust."

## 2. What SAML gave you, and what it left out

SAML arrived in 2005 for one job: enterprise web SSO. Before it, SaaS vendors collected employees' corporate passwords directly. SAML let the customer's IdP do the authenticating and hand the app a signed assertion, this user authenticated here, these are their attributes, this is meant for you, valid until then.

It did that job, and still does. Its limits are what pushed the industry elsewhere:

| SAML cannot | Why |
| --- | --- |
| Log in a mobile app, an SPA, or a CLI | The flow needs a browser that follows redirects and posts hidden forms. A native app has no comfortable place in it. |
| Let an app call an API as the user | An assertion says who you are and stops. There is no token, no scope, no consent for data. |
| Onboard thousands of apps cheaply | Metadata XML and certificates move out of band, per integration, by an administrator. Fine for fifty enterprise apps. Hopeless for "Sign in with Google." |
| Be implemented safely by a small team | XML DSig signs a subtree, which needs canonicalization first, and the gap between what got verified and what got parsed produced its own attack family. |

The second row is the one that matters here. SAML tells an application **who you are**. It has nothing to say about what that application may then *do* on your behalf, because that was never its problem.

OAuth was built for exactly that problem, and it turned out to have nothing to say about who you are.

![Each protocol answers half the question](assets/oauth-oidc-and-saml/saml-vs-oauth-questions.svg)

That gap on the right is the whole reason OIDC exists. The next three sections build it up in order: what OAuth is, how one delegation actually runs, and the single thing OIDC adds.

## 3. OAuth: four parties and a delegation

Set login aside completely. OAuth solves a different problem, and it is easier to see on its own.

You use a photo printing site, `printly.com`. You want it to print pictures out of your Google Photos.

The obvious arrangement is the wrong one:

```text
printly.com:  "Enter your Google email and password"
```

Hand over the password and Printly has your whole Google account, not your photos. You cannot narrow it. You cannot take it back without changing a password you use everywhere else. Your MFA is bypassed. And a company that prints photographs is now storing Google passwords.

What you want is a key cut for one drawer: it opens photos and nothing else, it expires, you can take it back on its own, and it was never your password.

OAuth cuts that key. To do it, the spec splits what people casually call "the app and the service" into **four separate roles**, and keeping them apart is most of understanding OAuth:

| Role | In this story | Its job |
| --- | --- | --- |
| Resource owner | You | Owns the photos. The only one who can grant access to them. |
| Client | `printly.com` | Wants access. Must never see your password. |
| Authorization server | `accounts.google.com` | Authenticates you, asks your consent, issues tokens. |
| Resource server | `photoslibrary.googleapis.com` | Holds the photos. Accepts or rejects a token. |

The last two are usually the same company and are almost never the same system. The authorization server knows about identity and consent. The resource server knows about photos. They meet only through the token.

![The four parties, and one delegation](assets/oauth-oidc-and-saml/oauth-four-parties.svg)

Follow the arrows and one design choice explains most of the rest. Steps 1 to 4 run **through the browser**, where the user can see everything and a malicious page can interfere. Steps 5 and 6 run **server to server**, where nothing in the browser can reach.

So OAuth sends the cheap thing through the dangerous channel and the valuable thing through the safe one. The authorization code is the cheap thing: one-time, expires in seconds, useless to anyone who cannot also prove they are Printly. The access token is the valuable thing, and it never touches the browser at all.

> [!NOTE]
> Front channel and back channel are worth naming, because most OAuth hardening is about one or the other. `state` protects the front channel. PKCE proves that whoever redeems the code on the back channel is whoever started the flow.

What Printly ends up holding:

```text
access_token  ya29.a0AfB_by7...
scope         photos.readonly
expires_in    3599
```

A key to one drawer, for one hour, revocable from Google's account page without touching the password.

## 4. Why OAuth alone cannot log you in

Printly now wants a "Sign in with Google" button, and it already has all this OAuth machinery. Tempting to reuse it: get an access token, call Google's profile API with it, read back an email address, and call that person logged in.

That was exactly what everyone did before 2014. It does not work, for a reason worth being precise about.

Look again at who the access token is addressed to. Its audience is the **resource server**, the Photos API. It is a message from Google to Google, and Printly is only the courier. Nothing in it is a statement *to Printly* about a person.

And Printly's question is narrow and specific:

> Did the person sitting in front of me right now, in the login I just started, prove who they are?

An access token has no claim that answers any part of that. It does not say when a human authenticated, or whether a human was involved at all, it might have come from a refresh token, or from `client_credentials` with no user anywhere near it.

That is a modelling failure. Here is the security failure it becomes:

```text
1. An attacker gets hold of an access token belonging to the victim.
   A malicious app the victim once authorized, a token leaked in a log,
   a client with a sloppy redirect URI, any of these will do.
2. The attacker starts a login at printly.com in their own browser.
3. Where Printly expects an access token, the attacker supplies the victim's.
4. Printly calls the profile API with it, gets the victim's profile back,
   and creates a session for the victim.
5. The attacker is now logged in as the victim.
```

> [!WARNING]
> Step 4 is where bearer semantics turn from a bounded risk into account takeover. A stolen access token used *as a token* gets an attacker scope-limited API access. The same token used *as a login* gets them the account, at every app that follows this pattern.

Printly cannot reject that token, because it has no way to ask the one question that would catch it: **was this issued for the login I just started?** Nothing links the token to Printly's redirect.

Fixing this needs an artifact addressed to Printly, carrying a value Printly chose.

## 5. What OIDC adds

Everything else about login was already solved. The user authenticates at Google, not at Printly. Printly never sees the password. The result comes back through a browser redirect. Registered client, one-time code, back-channel exchange, all of it specified, deployed, and hardened for a decade.

So OIDC did not write a new protocol. It is a **profile** of OAuth: same endpoints, same flow, one extra scope out and one extra artifact back.

The request gains two parameters:

```diff
  GET https://accounts.google.com/o/oauth2/v2/auth
      ?client_id=printly
      &redirect_uri=https://printly.com/callback
      &response_type=code
      &state=xyz
-     &scope=photos.readonly
+     &scope=openid email profile
+     &nonce=n-8fH2kQ
```

And the token response gains one field:

```diff
  {
    "access_token": "ya29.a0Af...",
    "token_type": "Bearer",
    "expires_in": 3599,
+   "id_token": "eyJhbGciOiJSUzI1NiIsImtpZCI6IjA5..."
  }
```

`scope=openid` is the trigger. Ask for it and the authorization server also acts as an **OpenID Provider** and returns an ID token. Decoded, it holds what the access token never did:

```text
{
  "iss": "https://accounts.google.com",   who issued it
  "aud": "printly",                       who it is FOR
  "sub": "108422...",                     stable id for this user at this issuer
  "nonce": "n-8fH2kQ",                    the value printly generated
  "auth_time": 1747900000,                when the user actually authenticated
  "iat": 1747900012, "exp": 1747903612,
  "email": "user@example.com",
  "amr": ["pwd", "mfa"]                   how they authenticated
}
```

Two claims close the hole from the last section. `aud` is Printly's own `client_id`, so a token minted for a different app is rejected outright. `nonce` is the value Printly generated and sent in the authorization request, which Google copied into the token. A harvested ID token from any other login cannot carry it, so injection fails.

![OIDC adds one artifact, and it goes the other way](assets/oauth-oidc-and-saml/oidc-adds-the-id-token.svg)

The two tokens now go in opposite directions, and swapping them is the mistake behind most OAuth login bugs:

```text
access_token  ->  out to the Photos API on every call.
                  Printly never opens it. It is addressed to Google.

id_token      ->  nowhere. Printly verifies it, reads sub and nonce,
                  creates a local session, and drops it.
```

> [!IMPORTANT]
> OIDC is a profile of OAuth 2.0, not an alternative to it. "Should we use OAuth or OIDC for login?" has the same shape as "should we use HTTP or REST?" If you are using OIDC, you are using OAuth.

Which leaves the three protocols in their places:

```text
SAML   who you are                      no API story
OAuth  what an app may do for you       no identity story
OIDC   OAuth, plus who you are          one extra scope, one extra token
```


## 6. OIDC and your local session

Federation changes exactly one thing: *primary authentication*. The application stops collecting passwords and delegates that proof to an IdP, which returns a signed login result the application validates.

The "single" in single sign-on comes from the IdP keeping a session of its own. Having authenticated you once, it sets a cookie on its own domain. When a second application redirects your browser there, the IdP sees that cookie, decides you are already authenticated, and redirects straight back with a fresh code.

```text
First app   ->  IdP: no session yet  ->  prompt for password + MFA  ->  code
Second app  ->  IdP: session found   ->  no prompt at all          ->  code
```

So a user types a password once per *IdP* session, not once per application. Both round trips are full protocol exchanges with their own `state`, `nonce`, code and validation. The second one is just invisible. An application that needs certainty that no prompt happened can send `prompt=none` and handle the error if the IdP would have had to ask.

Two things follow from that. The IdP's session lifetime becomes an upper bound on how often anyone re-proves identity anywhere in the estate, and a compromised IdP session is a compromise of every application behind it.

Everything the application owned *after* login, it still owns:

| The IdP now owns | The application still owns |
| --- | --- |
| Primary authentication: password, MFA, passkey | Local session lifetime: idle, absolute, step-up |
| MFA enforcement policy | Local logout, browser-side and server-side |
| User lifecycle in the identity directory | Tenant mapping and tenant membership |
| Per-user risk signals | The authorization model |
| Single sign-on across applications | Account linking when federation reaches an existing user |
| IdP-level audit | Per-application audit: which assertion led to which action |
| Conditional access: device, network, posture | What happens locally when someone is deprovisioned upstream |

"We have SSO" usually means only the left column changed. The right column is still local engineering.

The hardest item in it is deprovisioning. An employee leaves, the IdP deactivates them correctly, and nothing happens, because the application only learns about identity at login time, and this user logged in three days ago with a 30-day session. They keep their access until that session expires on its own, unless the application syncs user status from the IdP (SCIM), re-checks IdP authority per request, or keeps local sessions short.

> [!IMPORTANT]
> SSO authenticates. Provisioning and policy keep access current.

## 7. Authorization Code with PKCE

For browser and native-app login through OAuth/OIDC, the modern default, for both consumer and enterprise apps, is the **Authorization Code flow with PKCE** (Proof Key for Code Exchange). PKCE adds proof that the party redeeming an authorization code is the same party that started the flow. That property turns out to matter enormously for any client that cannot safely keep a secret, which is every browser and every native app.

![OIDC code flow with PKCE](assets/oauth-oidc-and-saml/05-oidc-code-pkce-flow.svg)

The flow at a high level:

```text
[ Login start, in the client ]
generate state                 , random per-attempt anti-CSRF value
generate nonce                 , random per-attempt anti-replay value
generate code_verifier         , random high-entropy secret kept by the client
code_challenge = base64url(SHA-256(code_verifier))

redirect the browser to the authorization endpoint with:
    response_type=code
    client_id
    redirect_uri
    scope=openid ...
    state
    nonce
    code_challenge
    code_challenge_method=S256

[ User authenticates at the IdP, on the IdP's own domain. ]
Password, MFA, passkey. This happens in the browser, at the IdP's origin.
The client application never sees any of it, and never handles the
credential that proved the user's identity. This is the property the
whole redirect dance exists to buy.

[ Callback to the client. ]
GET /callback?code=abc&state=original_state

[ Backend exchanges the code for tokens. ]
validate state matches the pending login attempt
POST /token at the authorization server with:
    grant_type=authorization_code
    code
    redirect_uri
    client_id
    code_verifier           , the original secret, now revealed
receive id_token, access_token, optionally refresh_token

[ Backend validates the ID token. ]
verify signature with the IdP's JWKS
check iss, aud, exp, nbf, nonce, azp, auth_time, acr/amr
map (iss, sub) to a local user account
create a local server-side session

[ Browser receives the session cookie. ]
Set-Cookie: __Host-sid=...; HttpOnly; Secure; SameSite=Lax
```

The PKCE check happens at the authorization server when the code is redeemed:

```text
SHA-256(code_verifier) must equal the stored code_challenge
```

Three identities are floating around in this flow and it's worth being precise about each one:

- **The authorization code** is *not* the login result. It is a one-time, short-lived ticket that proves "this party completed an authentication at the IdP." It's exchangeable for tokens, and only by the party that started the flow (that's what PKCE proves).
- **The ID token** is the signed login result. Its claims describe the authentication event. The relying party validates it and uses it to derive the local user identity.
- **The local session** is how the application remembers the user across subsequent requests. It is not an OAuth artifact; it's the ordinary server-side session the application owns.

If the local session step is skipped, if the application keeps redirecting to the IdP on every page load, or worse, stuffs the ID token into client-readable storage and pretends *that* is the session, the design is missing an entire layer. The federation gave the application what it needs to *start* a session; the application still has to actually *have* one.

## 8. `state` and `nonce`

Both `state` and `nonce` are random per-login-attempt values, but they protect different parts of the flow against different attacks, and using one and assuming the other is "for free" is a common mistake.

**`state`** binds the *redirect response* to the login *attempt* the client started. It's the OAuth-level CSRF defense for the login flow itself.

```text
Without state:
  Attacker sends a victim a link that looks like a callback URL from
  some IdP, containing an authorization code the attacker obtained
  (perhaps from their own account). Victim's browser hits the callback.
  Application redeems the code, gets tokens for the *attacker's* account,
  and the victim is now logged in to the application, *as the attacker*.
  Anything the victim now stores in that session goes into the attacker's
  account.

With state:
  Application generates a fresh state at the start of every login attempt
  and stores it server-side. On the callback, application verifies that
  the state matches a *pending* login attempt it started. The attacker
  can't fabricate this.
```

**`nonce`** binds the *ID token* to the login *attempt*. It defends against ID-token replay across login attempts.

```text
Without nonce:
  An attacker captures a legitimate ID token from one login attempt
  (e.g., from logs, from an intermediary, from a debug pane) and
  replays it into a different login attempt, possibly against a
  different relying party that trusts the same IdP, to impersonate
  the original user.

With nonce:
  Application generates a fresh nonce at the start of every login
  attempt, sends it to the IdP in the authorization request, and the
  IdP echoes it into the ID token's nonce claim. The application
  rejects any ID token whose nonce does not match a *pending* login
  attempt's nonce.
```

The two work at different layers, `state` at the OAuth redirect/code layer, `nonce` at the OIDC ID-token layer, and you need both. A useful login-attempt record:

```text
login_attempt_id
state_hash
nonce_hash
code_verifier_encrypted_or_server_side
redirect_uri
issuer
client_id
created_at
expires_at
```

On the callback, the application performs every one of these checks:

```text
state matches a pending login attempt
issuer / client / redirect_uri all match the expected flow
code is redeemed with the original code_verifier (PKCE)
ID token's nonce matches the pending login attempt's nonce
```

Each of those defends a different edge of the protocol. Skipping any one creates a class of attacks the others don't cover. They are *layered*, not interchangeable.

The sections to come, ID-token validation, access-token validation, client types, deprecated shapes, scopes, sender-constrained tokens, extend this protocol-edge discipline into the rest of the flow. The recurring theme: at every edge where data crosses a trust boundary, *something* has to be bound to the originating attempt, the intended recipient, or the specific request. Crypto alone is never enough; the binding is what makes the crypto mean anything.

## 9. Validating an ID token

An ID token is a JWT with OIDC-specific semantics. It's the *signed login result*, the IdP saying "I authenticated this subject, here, using this method, at this time." The relying party (your application) is the audience.

Validating an ID token is more than running a JWT validator. It's a small ceremony that combines the JWT validation gates covered earlier with several OIDC-specific checks tied to the login flow.

The full check list a serious relying party runs on an inbound ID token:

| Check | Purpose |
| --- | --- |
| `iss` is exactly the configured issuer for this IdP | Trust direction flows from configuration, not from the token. |
| Signature validates under one of the issuer's *trusted* JWKS keys | Keys come from a trusted source, not from a token hint. |
| `aud` contains *this client's* `client_id` | The token was minted for this client, not another. |
| `azp` is the expected authorized party where multiple `aud` values exist | OIDC's tie-breaker for multi-audience tokens. |
| `exp` and `iat` are within acceptable bounds (with bounded skew) | The token hasn't expired and wasn't issued absurdly in the past or future. |
| `nonce` matches the pending login attempt's nonce | Prevents ID-token replay across attempts. |
| `auth_time` satisfies `max_age` if the client requested one | If the client said "I want a recent authentication," the IdP must have honored that. |
| `acr` / `amr` satisfy the application's authentication-context policy if required | Some applications require specific authentication strengths (e.g., MFA) for some users or flows. |
| The token was received through the *expected flow* | An ID token returned via the wrong channel is suspicious, was it expected from the code redemption, or from the front channel? |

Once those gates pass, the application maps the verified identity to a local account:

```text
(iss, sub)  ->  local user / account
```

That mapping is more subtle than it looks. The combination `(issuer, subject)` is the **stable federated identity key**. The subject identifier `sub` is stable *within* one issuer, the same human always gets the same `sub` from the same IdP. Across issuers, the same human will get *different* `sub` values. So `(iss, sub)` together is the right unique key for a federated identity.

What is **not** a safe primary key is the user's email address. Two reasons:

- **Same email, different issuers.** The same email string can appear in multiple IdPs. Just because `alice@example.com` shows up from `google.com` and from `okta.com` does not mean those are necessarily the same Alice with the same organizational authority. The trust meaning is different.
- **Email ownership changes.** Domains change hands; employees leave and rejoin; corporate mail rules change. An email is an *attribute*, often a useful one, but it is not the foundation of identity.

The safe pattern is:

```text
Primary key:        (iss, sub)
Display attribute:  email, name, picture
Verification:       trust the email only if the issuer is authoritative
                    for that email's domain, AND the email is marked verified
Linking:            see the account-linking section coming up
```

The ID-token ceremony is the federated equivalent of "validating a password" in the local-login world. Once it succeeds, the application proceeds to the part it always owned: create a session, attach the authenticated context, decide what the user can do.

## 10. Validating an access token

If the ID token's audience is the *client* (the application), the access token's audience is the **resource server**, the API the client is going to call on the user's behalf (or on its own behalf, for client-credentials flows).

A common mistake is for the *client* to "validate" the access token before calling the API. The client *can't* meaningfully validate it in the security sense: the client isn't the audience, doesn't enforce the API's policy, and isn't the trust authority for "should this token be accepted at this endpoint?"

That decision belongs to the API. Always.

The resource server's validation pipeline:

| Step | Why it matters |
| --- | --- |
| Identify the token's issuer (`iss`) and confirm it is a configured-trusted issuer for this RS | The verifier trusts a finite set of issuers; the token doesn't get to introduce a new one. |
| Validate signature (for JWT access tokens) or call introspection (for opaque tokens) | The integrity / freshness check, whichever shape the token has. |
| Verify `aud` (or resource indicator) names *this* API | Prevent audience confusion: a token minted for service A should not be honored by service B. |
| Verify `exp`, `nbf` with bounded clock skew | The token is currently valid. |
| Verify token *type* / profile | Reject ID tokens presented as access tokens; reject refresh tokens used directly. |
| Validate `scope` against the requested operation | The scope grants the operation, or the request is rejected. |
| Apply client-level constraints (e.g., allowed `client_id`, sender-constrained binding) | Some tokens are bound to a specific client identity or a specific key/cert. |
| Apply tenant boundary checks | The token's tenant claim must match the tenant of the resource being accessed. |
| Evaluate local authorization policy | Scopes are a part of authorization, not the whole of it, covered next. |

The rule worth saying out loud:

> [!WARNING]
> Do not let a frontend client decide that an access token is valid for an API. The API is the relying party for access tokens, the browser is never the authority on API authorization.

Frontend clients can decide *when to send a token* and *how to refresh it*, but they cannot decide whether the API should honor it. The browser is not the authority on API authorization, ever, under any circumstance.

The same discipline applies between services. Service B does not get to skip validation just because Service A "already validated it." Every service that accepts a token is its own audience, runs its own pipeline, makes its own policy decision, and produces its own audit log entry.

## 11. OAuth client types

OAuth divides clients into two categories: **confidential** clients can keep secrets; **public** clients cannot. That binary distinction drives which flows are safe to use, what kind of credentials the client can present, and what the deployment shape has to look like.

| Client type | Can keep a long-term secret? | Examples | Typical authentication pattern |
| --- | --- | --- | --- |
| **Server-rendered web app** | Yes (the backend holds the secret) | Traditional MVC apps, Rails/Django/Spring web apps | Authorization Code, with a backend client secret or private-key JWT; sessions for the user. |
| **Backend-for-Frontend** | Yes (BFF holds the secret server-side) | A small server that fronts a SPA | Authorization Code, HttpOnly session, tokens held server-side. |
| **SPA only (no backend)** | **No** | A pure JS app served from a CDN, no app-owned backend | Authorization Code with PKCE; careful token storage; no client secret. |
| **Native mobile app** | **No, in the OAuth sense** | iOS / Android apps with bundled code | Authorization Code with PKCE using the *system browser* (not an embedded webview). |
| **CLI tool** | Usually no | `gh`, `aws`, dev tooling | Device Code flow, or Authorization Code with PKCE through a local loopback. |
| **Backend service** (no user) | Yes | Microservices, cron jobs, integration backends | Client Credentials grant, with private-key JWT or mTLS for stronger client authentication. |

Two anti-patterns this table is explicitly aiming to prevent:

- **Treating a SPA's "client secret" as a secret.** It is in the browser. It is not a secret. A "client secret" in a SPA gives the same authority as no secret at all, but with a misleading name attached. Don't issue one.
- **Asking a native app to protect a shared secret as if it were a backend.** Decompilers exist. Attackers extract secrets routinely. Mobile apps are public clients; treat them as such.

The choice of flow follows from the choice of client type:

- Confidential clients can use the full Authorization Code flow with a client secret, can do Client Credentials for service-to-service, and can be issued strong client authentication (mTLS, private-key JWT).
- Public clients should use Authorization Code with PKCE, must not be issued client secrets, and must rely on flow-level proof (PKCE) and short token lifetimes.

When a system mixes these up, "we issued our SPA a client secret because OAuth said clients have client secrets", it creates a category error that no amount of crypto can paper over. Choose the client type honestly, then choose the flow that fits.

## 12. Deprecated OAuth shapes

OAuth and OIDC are old enough that a number of patterns that were once acceptable are now known to be unsafe or replaced by better alternatives. New designs should not adopt them.

The patterns to actively avoid:

| Avoid | Why | Use instead |
| --- | --- | --- |
| **Implicit flow** for browser apps | Tokens delivered in URL fragments; vulnerable to leakage through history, referrers, browser extensions. | Authorization Code with PKCE. |
| **Resource Owner Password Credentials** ("password grant") | The app collects the user's password directly, exactly what federation exists to *prevent*. | OIDC/Authorization Code flows. |
| **Long-lived bearer tokens** in JavaScript-accessible storage | A single XSS bug or supply-chain compromise leaks them broadly. | Short-lived access tokens with refresh-token rotation; HttpOnly sessions where possible. |
| **Wildcard redirect URIs** at the authorization server | Lets an attacker register a similar-looking path and capture authorization codes. | Exact, allowlisted redirect URIs only. |
| **Open redirectors** in login callbacks | Attackers chain open redirects with phishing or with OAuth flows to redirect users to attacker-controlled pages. | No open redirectors; allowlist post-login destinations. |
| **Accepting tokens from arbitrary issuers** | Lets an attacker present a perfectly-valid token from an issuer you don't trust and have it accepted. | Pin the trusted issuer set in configuration. |
| **Accepting access tokens without audience checks** | The audience-confusion bug covered earlier. | Require `aud` to name this API. |
| **Using ID tokens as API access tokens** | The misuse pattern covered earlier. | Use the access token. |

The modern baseline for new systems:

- **Authorization Code with PKCE** for browser and native interactive flows.
- **Client Credentials** for service-to-service where no user delegation is involved.
- **mTLS or private-key JWT** for stronger confidential-client authentication.
- **DPoP or mTLS-bound tokens** when bearer replay is too risky.
- **Refresh-token rotation** when refresh tokens are issued to public clients.

This list is current as of writing, but it *will* change. Security guidance evolves; algorithm choices age; new attacks teach new lessons. Design for *algorithm agility*, make it possible to add and retire flows, algorithms, and key types without rewriting the application. The systems that age best are the ones that planned, from the start, to be moved off whatever today's choices are.

## 13. Scopes and authorization

OAuth scopes are *useful*, they let the token carry a coarse statement of *delegated permission*. An access token might say:

```text
scope: invoices:read invoices:write
```

That tells the resource server: "the user (or the client) consented to this client doing these things." Good information. Not sufficient.

What scopes do not, on their own, tell the resource server:

- Which **tenant** the user belongs to, and whether *this resource* belongs to that tenant.
- Which **resource owner** owns the specific resource being acted on.
- Whether the user has a *direct relationship* to the resource (membership, role, ownership).
- The **environment** (production vs sandbox, region, residency).
- The **data classification** of the resource (does this action move regulated data?).
- The user's current **account status** (suspended, locked, under risk review).
- The client's current **status** (compromised, deprecated, throttled).
- Whether **step-up authentication** is required for this action.
- Current **risk signals** (anomalous source, impossible travel, novel device).
- The current **policy version** the system is enforcing.

A realistic authorization decision combines the token's scopes with all of that local context:

```text
token grants invoices:read
   AND user belongs to tenant acme
   AND invoice belongs to tenant acme
   AND account is not suspended
   AND user has 'invoices.view' role in tenant acme
   AND export of more than 10MB requires MFA within last 5 minutes
   AND data residency: invoice's region matches user's allowed regions
```

Each of those clauses is a *local policy* check that the resource server has to perform. The scope is *necessary*, without `invoices:read`, the token doesn't grant the operation at all, but not *sufficient*.

The rule:

> [!IMPORTANT]
> Tokens carry claims. Services enforce policy.

The temptation to push more and more authorization data into the token's claims ("just put the full role map in the JWT!") is real and common, and it always breaks against two walls:

- **Freshness.** Claims in the token are *frozen at issuance*. The real authorization state can change before the token expires.
- **Size and exposure.** Every claim added to the JWT increases its size, increases what's exposed if the token is captured, and increases the surface area of the issuer-to-resource-server contract.

The mature pattern is to put *identity facts and coarse capabilities* in the token (subject, issuer, scopes, audience, client) and to keep *fine-grained authorization decisions* in the resource server's local policy engine, reading from its own up-to-date data.

## 14. Sender-constrained tokens

A bearer access token, as we've said several times now, is exactly what it says: *whoever holds it can use it*. That model is fine when the threat of token theft is low and bearer replay is acceptable. It is not fine for high-value APIs where a leaked token would mean substantial damage.

The fix is to make the token *bound to something the legitimate caller has*, and to require the caller to *prove* that binding at use time:

> [!IMPORTANT]
> A sender-constrained token is bound to a key or certificate, and the caller must prove possession of that key or certificate when using the token.

There are two production patterns for this, both of which we've foreshadowed earlier:

**mTLS-bound (certificate-bound) access tokens.** The token is bound to the client certificate that authenticated the TLS connection it was issued on. The resource server checks both that the token is valid *and* that the TLS connection presenting the token uses a certificate matching the binding.

**DPoP-bound access tokens.** The token is bound to a key the client controls. With every API call, the client signs a small JWT (a *DPoP proof*) covering the HTTP method, URL, timestamp, and a hash of the token, using the bound key. The resource server validates the DPoP proof in addition to the token.

Either way, the resource server now checks *two* things instead of one:

```text
1. The access token itself is valid (signature, claims, audience, scopes, expiry).
2. The presenter proves possession of the key/certificate that the token is bound to.
```

This dramatically reduces the value of a leaked token. A leaked DPoP-bound token is useless without the corresponding private key, and the key was supposed to stay on the original client. A leaked mTLS-bound token is useless without the corresponding client cert and private key. The exfiltration target widens from "one token" to "token *and* key material," and key material is usually held in places that are much harder to exfiltrate from than logs or memory dumps.

The honest caveats:

- **The private key can still be stolen.** Hardware-backed keys (TPMs, secure enclaves) raise the bar, but determined attackers with code execution on the client can still abuse keys *in place*.
- **The client runtime can be compromised.** A compromised browser or device can simply *use* the bound key to make calls the user didn't ask for.
- **Replay windows still need controls.** DPoP proofs include a timestamp; the server must enforce a bounded skew window and may need to track recent proofs to prevent replay within that window.
- **Resource servers must actually enforce the binding.** A bound token that the resource server treats as a plain bearer because nobody implemented the binding check is no safer than a bearer.

Use sender-constrained tokens when:

- The data is high-value (financial, identity, admin).
- The bearer replay window (hours of access token lifetime) is unacceptable.
- The client population can realistically implement the binding (which is true for backends and modern browsers, less true for very long-tail legacy integrations).

The recurring trade is the same one seen with API keys and request signing: **bearer is the default because it's ergonomic; sender-constrained is the upgrade when bearer replay becomes an unacceptable blast radius.** Federation just adds new ways to apply the same principle.

## 15. Implementing OAuth and OIDC login, step by step

The flow diagram earlier showed the choreography. Here is the build, split by the two cases people actually implement: a **user logging in** (OIDC) and a **service calling an API with no user** (OAuth client credentials).

**Case A, OIDC login (Authorization Code + PKCE).** You are the *relying party* (RP). Register the app with the IdP first to get a `client_id`, a `client_secret` (only if you're a confidential client with a backend), and to allowlist your exact `redirect_uri`.

Step 1, start the login. Generate and stash three per-attempt values, then redirect the browser to the IdP:

```text
state          = random()                      # CSRF defense for the redirect
nonce          = random()                      # replay defense for the ID token
code_verifier  = random(high-entropy)          # PKCE secret, kept server-side
code_challenge = base64url(SHA-256(code_verifier))
store {state, nonce, code_verifier} keyed by a temp login_attempt_id

redirect -> https://idp.example.com/authorize
              ?response_type=code
              &client_id=...&redirect_uri=https://app.example.com/callback
              &scope=openid%20profile%20email
              &state=...&nonce=...
              &code_challenge=...&code_challenge_method=S256
```

Step 2, handle the callback. The IdP sends `?code=...&state=...`:

```text
assert state matches the stored login attempt          # else reject (CSRF)
POST https://idp.example.com/token
   grant_type=authorization_code
   code=...&redirect_uri=...&client_id=...
   code_verifier=...                                    # PKCE: proves we started this flow
   (client_secret=...  only if confidential client)
-> { id_token, access_token, refresh_token? }
```

Two different credentials are in play here and they are easy to conflate. The user's password went to the IdP in step 1 and never came near your servers. The `client_secret` in step 2 is *yours*, and it authenticates the application to the IdP, it says "this really is the registered client," not "this really is the user."

Step 3, validate the ID token (the login ceremony). This is the JWT gate pipeline plus OIDC specifics:

```text
verify id_token signature via the IdP's JWKS (kid from the configured issuer)
assert iss   == "https://idp.example.com"
assert aud   contains our client_id
assert exp / iat within bounded skew
assert nonce == the stored login attempt's nonce        # else reject (replay)
(check auth_time / acr / amr if you required them)
```

Step 4, turn the verified identity into *your* session. Map `(iss, sub)` to a local user (never by email), then issue a normal server-side session cookie:

```text
user = lookup_or_link(iss="https://idp.example.com", sub=id_token.sub)
sid  = create_session(user)
Set-Cookie: __Host-sid=<sid>; HttpOnly; Secure; SameSite=Lax
```

That last step is the one people skip, and it's the one that matters: federation *bootstraps* a session; it doesn't replace it. After step 4 you're back in ordinary session-land, logout, idle/absolute expiry, step-up, and authorization are all yours again.

**Case B, OAuth client credentials (machine-to-machine, no user).** No browser, no redirect, no ID token. A backend service authenticates *as itself* to get an access token:

```text
POST https://idp.example.com/token
   grant_type=client_credentials
   scope=settlements:write
   # client authentication, strongest available:
   #   client_secret (basic)  |  private_key_jwt  |  mTLS client certificate
-> { access_token, expires_in }

# then call the API:
GET https://api.example.com/v1/settlements
Authorization: Bearer <access_token>
```

The resource server then runs the access-token validation pipeline from the JWT arc (issuer, audience, expiry, scope, then local policy). Note who validates what: the *client* never validates its own access token, only the *resource server* does, because the API is the audience.

**The decisions that actually matter when you implement this:**

| Decision | The right default |
| --- | --- |
| Flow for browser / native login | Authorization Code **with PKCE**. Never implicit, never password grant. |
| Where browser tokens live | Backend-for-frontend: a server-side session cookie; tokens stay server-side. |
| `redirect_uri` matching | Exact allowlist at the IdP. No wildcards. |
| `state` and `nonce` | Both, always, validated against the pending attempt. They defend different layers. |
| Client auth (Case B) | `private_key_jwt` or mTLS over a shared `client_secret` when the data is high-value. |
| Which token does what | ID token = login result for the RP. Access token = API credential for the resource server. Don't cross them. |

Use a certified OIDC RP library, `openid-client` (Node), `authlib` (Python), `coreos/go-oidc` (Go), rather than assembling these HTTP calls by hand; it handles discovery, JWKS, and the validation gates correctly. The value of knowing the steps above is that when the library throws "nonce mismatch" or "audience invalid," you know exactly which gate fired and why.


## 16. SAML SSO

We've spent most of this arc inside OIDC's plumbing, because it's where most new design happens. SAML is still everywhere in enterprise SSO, though, and it deserves its own short pass, not on its syntax (which is well-documented elsewhere) but on the trust shape, because the shape turns out to be identical to OIDC's, just written in XML.

In SAML's vocabulary:

- The **Service Provider** (SP) is the application, the relying party.
- The **Identity Provider** (IdP) is the trusted authentication authority.
- The **Assertion** is the signed login result (analogous to the ID token).
- The **AssertionConsumerService (ACS)** is the SP's callback endpoint.

The flow:

```text
1. SP starts or receives a login request.
2. IdP authenticates the user under its own policy.
3. IdP returns a signed SAML Response (containing one or more Assertions)
   to the SP's ACS endpoint, typically as an HTTP POST with an
   auto-submitted form, because assertions are too large for redirects.
4. SP validates the Response/Assertion.
5. SP creates a local session.
```

A conceptual assertion, simplified:

```text
issuer:                  https://idp.example.com
subject:                 user_123
audience:                https://app.example.com/saml/metadata
recipient:               https://app.example.com/saml/acs
not_before:              valid-from timestamp
not_on_or_after:         valid-until timestamp
in_response_to:          original SAML request id
authn_context:           how the user authenticated (e.g., MFA class)
attributes:              email, name, roles, group memberships, ...
signature:               XML signature, signed by IdP private key
```

The SP's validation pipeline:

| Check | Purpose |
| --- | --- |
| Validate the **XML signature** with the configured IdP certificate | The same JWT lesson in XML form: the signing certificate comes from configuration, not from the assertion. |
| Verify **issuer** | Matches the configured trusted IdP entity ID. |
| Verify **audience restriction** | This assertion was intended for this SP. |
| Verify **destination** and **recipient** | The assertion was meant for this SP's ACS URL. |
| Verify the **time window** | Within `NotBefore` and `NotOnOrAfter`, allowing bounded clock skew. |
| Verify **`InResponseTo`** for SP-initiated login | Matches a pending SAML request the SP issued. |
| Validate **subject confirmation method** | Confirms how the bearer of this assertion is supposed to prove it (bearer is the common form). |
| Apply **replay protections** | Track recently-seen assertion IDs to reject reuse. |
| Validate **attribute mapping** | Convert the IdP's attributes to local user properties under explicit rules. |

Then the SP creates a local session, and the rest of the application's identity model proceeds exactly as with any other session.

The trust shape, stripped of XML:

```text
configured-trusted issuer signs the assertion
  ->  application validates the assertion against that configured trust
  ->  application creates a local session
```

That is exactly the OIDC shape. Different format, same architecture. Different sharp edges, though, and SAML's sharp edges are different enough from JWT's to deserve their own section.

## 17. SAML's sharp edges

Most SAML production incidents have not been failures of the trust shape; they've been failures of *implementation*, often around XML parsing, signature placement, or attribute trust. Worth naming them, because they reappear with disturbing regularity.

| Failure | What it looks like |
| --- | --- |
| **XML signature wrapping** | The attacker rewrites the assertion so that one node is signed but a *different* node is the one the SP actually reads, typically by duplicating elements and exploiting parser quirks. Defeated by libraries that compute the canonicalized signed bytes and verify they correspond exactly to the parsed nodes the application acts on. |
| **Trusting unsigned attributes** | An assertion is signed, but the SP reads attributes from the unsigned `<Response>` wrapper, or from extension elements that fall outside the signed scope. Anything the SP trusts must be inside what the signature covers. |
| **Not requiring signed assertions/responses per policy** | Some configurations allow either the `<Response>` or the `<Assertion>` to be signed; an attacker can present an assertion signed by one party while the response wrapper carries claims from elsewhere. Pin which element *must* be signed for your trust model. |
| **Weak audience or recipient checks** | The assertion validates cryptographically, but no one checks that the `Audience` is this SP and the `Recipient` is this SP's ACS URL. A cross-tenant or cross-SP replay then succeeds. |
| **Missing `InResponseTo` validation** | For SP-initiated login, the assertion should reference the SAML request id the SP sent. Skipping this check opens the SAML equivalent of the missing-`nonce` attack on ID tokens. |
| **Accepting assertions outside time bounds** | `NotBefore` / `NotOnOrAfter` violations get tolerated as "minor clock skew" by overly forgiving implementations. Bounded skew, yes; unbounded, no. |
| **Reusing request IDs** | Replay protection requires unique, tracked request IDs and assertion IDs. Implementations that don't track recent IDs accept the same assertion twice. |
| **Confusing entity IDs and endpoint URLs** | SAML has multiple identifiers (entity ID, ACS URL, SLO URL, metadata URL); designs that conflate them produce subtle trust mismatches. |
| **Failing open during metadata rotation** | An IdP rotates its signing certificate; the SP doesn't have the new cert yet; the SP either rejects valid logins or, worse, accepts unsigned/unvalidated assertions to "keep things working." Plan rotations with overlap, like JWKS rotation. |

SAML **metadata** is *configuration with security meaning*, and should be treated with the same discipline as JWT issuer configuration:

| Practice | Why |
| --- | --- |
| Pin the expected IdP **entity ID** | Don't accept an assertion just because the signature verifies; verify the issuer is exactly the configured one. |
| Store the expected **signing certificate(s)** | Pin them; don't auto-fetch arbitrary metadata over the network without integrity checks. |
| Support **certificate rollover with overlap** | Same shape as JWKS rotation: publish the new cert, wait, swap, retire the old. |
| Validate **destination** and **ACS URL** in every assertion | Stops assertions intended for one SP being replayed at another. |
| Keep **clock skew bounded** | A few minutes, not unbounded. |
| Log **assertion IDs and request IDs** safely | Useful for incident reconstruction; don't log raw assertion bodies, which contain credentials. |

The XML shape can feel heavier than JSON, but the invariant is the same as for any signed credential:

> [!WARNING]
> Never trust an identity assertion until the signature, issuer, audience, time window, recipient, and replay context all line up.

Six lines on a checklist. Skipping any one of them is how SAML failures happen.

## 18. Implementing SAML SSO, step by step

SAML feels heavier than OIDC, but if you've internalized the trust shape, the implementation is the same five moves, written in XML. You are building the **Service Provider** (SP); the customer brings the **Identity Provider** (IdP).

```mermaid
sequenceDiagram
    participant U as User (browser)
    participant SP as Your app (SP)
    participant IdP as Customer IdP
    U->>SP: 1. Visit protected page
    SP->>U: 2. Redirect with AuthnRequest + RelayState
    U->>IdP: 3. Follow redirect to IdP SSO URL
    IdP->>IdP: 4. Authenticate user (password, MFA)
    IdP->>U: 5. Auto-POST signed SAMLResponse
    U->>SP: 6. POST assertion to ACS URL
    SP->>SP: 7. Validate sig, issuer, audience, recipient, time, InResponseTo, replay
    SP->>U: 8. Set session cookie, logged in
```

**Step 1, exchange metadata (the trust binding).** Before any login, you and the IdP swap metadata XML. From the IdP you must pin two things: its **entityID** (its issuer name) and its **signing certificate** (the public key you'll verify assertions with). You publish your own metadata: your entityID, your **ACS URL** (AssertionConsumerService, where the IdP POSTs the response), and whether you sign requests. This metadata exchange *is* the configured trust; treat the IdP signing certificate with the same discipline as a pinned JWKS.

**Step 2, send an AuthnRequest (SP-initiated).** When an unauthenticated user hits a protected page, redirect them to the IdP's SSO URL with a (usually signed) `AuthnRequest`. Generate and store its `ID`, you'll match it later, and carry a `RelayState` for "where to send the user after login."

**Step 3, receive the response at your ACS.** The IdP authenticates the user under its own policy and auto-POSTs a signed `SAMLResponse` (the assertion is too big for a redirect) to your ACS URL.

**Step 4, validate, in this exact order.** This is the SAML analogue of the ID-token ceremony, and skipping any line is a known CVE class:

```text
1. Verify the XML signature with the IdP's PINNED certificate.
   Confirm what is signed is what you READ (defeats signature wrapping).
2. issuer            == the configured IdP entityID
3. audience          == your SP entityID             (AudienceRestriction)
4. recipient / ACS   == your ACS URL                 (SubjectConfirmationData)
5. time window       within NotBefore / NotOnOrAfter (bounded skew)
6. InResponseTo      == the AuthnRequest ID you stored (SP-initiated)
7. assertion ID      not seen before                  (replay protection)
8. map attributes    (NameID / email / groups) to a local user, under explicit rules
```

The single most dangerous SAML bug is **trusting unsigned data**: reading attributes from the `<Response>` wrapper or from extension elements that fall *outside* what the signature covers. Anything you act on must be inside the signed scope, let a vetted library compute the canonicalized signed bytes and tell you exactly which nodes are covered.

**Step 5, create your local session.** Exactly as with OIDC: map the verified subject to a local account (use the IdP's stable `NameID`, not raw email), then issue your own session cookie. From here the application's identity model is the ordinary session model again.

**Don't hand-roll any of this.** XML signature verification is a minefield of canonicalization bugs, signature wrapping, and entity-expansion attacks. Use a maintained SP library (`python3-saml`, `ruby-saml`, `passport-saml` for Node, `crewjam/saml` for Go) and keep it patched, because SAML CVEs land in exactly these libraries. Your job is to *configure* it correctly, pin the certificate, set the audience, require signed assertions, enforce `InResponseTo`, and to wire steps 1 and 5, which the library can't do for you.

The takeaway that ties OIDC and SAML together: **both are "a configured-trusted issuer signs a login result; you validate it and start a local session."** OIDC validates a JWT against a JWKS; SAML validates an XML assertion against a pinned certificate. Same architecture, different serialization, which is exactly why this document keeps insisting the trust shape, not the protocol, is the thing worth memorizing.

## 19. Quick Reference

```text
which protocol answers what
  SAML   who is this person          XML, POST binding, enterprise, still everywhere
  OIDC   who is this person          JSON, JWT, built on OAuth, the modern default
  OAuth  what may this app do        DELEGATION ONLY. it is not a login protocol

the four parties (OAuth)
  resource owner (user) · client (app) · authorization server · resource server

why OAuth alone cannot log you in
  an access token says "this app may call that API". it does not say who the user is
  and the client cannot tell who it was issued to. that is the confused deputy

what OIDC adds
  the id token: a signed JWT ABOUT THE USER, issued TO THE CLIENT
  plus a userinfo endpoint and discovery at /.well-known/openid-configuration

the flow to use, always
  Authorization Code with PKCE, for every client type including confidential ones
  code_verifier -> code_challenge -> code -> token, binds the code to this client

state and nonce are different things
  state  anti-CSRF on the redirect. you generated this request
  nonce  anti-replay inside the id token. this token is for this request

validating an id token
  signature by kid from the JWKS, iss, aud = your client_id, exp, nonce, azp if present

dead shapes, do not propose them
  implicit flow, resource owner password credentials

sender-constrained tokens
  DPoP or mTLS binding, so a stolen token is useless without the key

SAML sharp edges
  XML signature wrapping, canonicalisation, sign the assertion AND check what is signed
  always validate Destination, Audience, NotBefore/NotOnOrAfter, and InResponseTo
```

## 20. Related Notes

- [Sessions and JWTs](04-sessions-and-jwts.md): the local session you create once federation hands you an identity.
- [SSO in Production](06-sso-in-production.md): provisioning, logout, account linking and tenant routing.
- [Public-Key Cryptography](01-public-key-cryptography.md): the signatures every assertion and token here depends on.
- [Certificates and TLS](02-certificates-and-tls.md): how the signing keys get bound to an issuer you trust.
