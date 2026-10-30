# SSO in Production

The protocols work. You have a login flow, you validate tokens properly, and a user from a customer's identity provider can sign in to your application.

Then you sell to a company with four thousand employees, and you find out that login was the easy third of the problem.

Accounts have to exist before anyone logs in, and stop existing when people leave. Two of your customers both use Okta, and you need to tell their users apart with certainty. Somebody signed up with a password eighteen months ago and now arrives through SSO, and you have to decide whether that is the same person. A user clicks "log out", and you have to work out what that means across three systems that each think they own the session.

This note is about the parts that only appear once SSO is real, and it ends with the end-to-end flows that tie this whole group together.

## 1. The SSO lifecycle problem

Login is the *visible* part of enterprise identity. But for an enterprise customer, login is roughly a third of what they actually need, the rest is **lifecycle**: how do users *appear* in your application in the first place, how do their permissions stay current, and how do they *disappear* cleanly when they leave the customer's organization?

What enterprise customers care about, beyond login:

| Concern | What it means for your SaaS app |
| --- | --- |
| **Just-in-time user creation** | When a new employee logs in via SSO for the first time, an account should be created automatically, with sensible defaults derived from the IdP attributes. |
| **SCIM provisioning** | The IdP pushes user create/update/delete events to the SaaS app over the SCIM protocol, so your app's user list stays in sync with the customer's directory. |
| **Group and role mapping** | The customer's directory groups map to your app's roles or permissions, with explicit rules. Group `engineering-leads` becomes role `team_admin` for the right tenants. |
| **Domain verification** | If a customer claims `example.com` as their domain, they have to *prove* it (DNS TXT record, etc.) before any login flow trusts emails from that domain as belonging to that customer. |
| **Tenant routing** | A user typing their email at the login screen should be routed to *their* tenant's configured IdP. (Beat coming up.) |
| **IdP-initiated vs SP-initiated login** | Some IdPs let users launch SaaS apps directly from a dashboard, bypassing the SP's normal login UI. Both have to be supported safely. |
| **Multiple IdPs per organization** | Mergers, acquisitions, and sub-organizations can mean one tenant has more than one trusted IdP. |
| **Break-glass local admin access** | If the IdP is down or misconfigured, the customer needs a local admin path that doesn't depend on federation, without that path becoming an everyday-use shortcut that undermines SSO. |
| **Session duration policy** | Customers want to set their own session lifetimes per tenant. |
| **MFA policy** | Some tenants require MFA; some require *specific* MFA factors; the app has to enforce what the IdP declared. |
| **Audit export** | Enterprises need to pull authentication and authorization events into their own SIEM. |
| **Emergency disablement** | An admin must be able to terminate all sessions for a user or for the entire tenant immediately. |

The dangerous failure mode, and it is *the* recurring enterprise-SSO failure mode, is this:

> [!WARNING]
> A user leaves the company. The customer's IdP correctly removes them. But the SaaS application only learns identity at login time. The user is already logged in, and their local session is still valid for 30 days. They retain access until that session naturally expires.

Mitigations for the deprovisioning gap, in roughly increasing order of investment:

| Mitigation | Effect |
| --- | --- |
| **Short local session lifetimes for enterprise tenants** | Forces re-federation often enough that IdP changes propagate. |
| **Periodic IdP group sync** | The app pulls (or receives) updated group memberships on a schedule. |
| **SCIM deprovisioning** | The IdP actively pushes `delete user` events; the app revokes sessions on receipt. |
| **User status checks on each request** | The app verifies the user is still active (from cache with invalidation, or from source-of-truth for highest-trust APIs). |
| **Tenant-level session version** | An admin "log everyone out" action bumps a version and invalidates all sessions in O(1). |
| **Admin-triggered revoke-all** | A UI button that immediately ends all sessions for a tenant. |

The framing line, worth repeating from earlier:

> [!NOTE]
> SSO authenticates. Provisioning and policy keep access current.

A SaaS application that supports SSO but doesn't support SCIM and doesn't bound local session lifetime is *technically* federated but operationally lagging, every enterprise security review will surface the deprovisioning gap, and every well-run customer will require an answer.

## 2. Logout

Logout looks simple from the UI. Behind it, in any system using federation, there are *several* sessions and credentials potentially in play:

```text
the identity provider's own session at the IdP
the application's local session
the API refresh-token family
the mobile app's own session
the browser tab's in-memory state
the service worker's cache
downstream apps that share the IdP (if true SSO is happening across multiple apps)
```

A naive "logout" button that just clears the local cookie leaves most of those alive. The user thinks they've logged out. They haven't, in any meaningful sense.

The protocols have provisions for this. SAML defines **Single Logout (SLO)**; OIDC has **front-channel** and **back-channel logout** specifications. Both let an IdP notify all participating apps when a user signs out. In practice, these are *operationally fragile*: every participant has to receive, validate, and honor logout messages, often through browser-mediated mechanisms that can break for many ordinary reasons (popup blockers, third-party cookie restrictions, network issues during the IdP call).

So design logout explicitly, rather than hoping the protocols will handle it:

| Layer | Logout behavior |
| --- | --- |
| **Local logout** | Always revokes *this* application's session, both client-side (clear cookies) and server-side (mark the session revoked or delete it). Never depends on anything else working. |
| **Global logout** | Attempts IdP logout when supported, *and* communicates the user's logout intent to the IdP (e.g., RP-initiated logout in OIDC). Treats success as best-effort. |
| **Refresh tokens** | Are *actively* revoked or rotated out, not just left to expire. A leaked refresh token after logout is the same as the user never having logged out at all. |
| **Browser cookies** | Are cleared with matching `Path` and `Domain` flags so the deletion actually takes effect. |
| **Back-channel logout** | Is treated as best-effort unless the participants are inside the same trust boundary and you've verified delivery and idempotency. |
| **High-sensitivity apps** | Require server-side revocation. "Deleting client-side storage" is not logout for them, it's logout *theater*. |

The question to ask of any "logout works" claim:

> [!TIP]
> Ask of any "logout works" claim: after the user clicks logout, which credentials can still be used, and for how long?

Honest answers include:

- "The local session is dead immediately."
- "The refresh token is revoked within 1 second."
- "Access tokens issued under that refresh token continue to work until their expiry, at most 15 minutes, because we don't have access-token revocation."
- "Other apps in the SSO group will log the user out within ~30 seconds via back-channel logout, but the IdP delivery is best-effort."

That's an *honest* logout story. "We cleared the cookie" is not.

## 3. Account linking

Account linking is the act of declaring that two identity proofs, from different sources, refer to the same person, and therefore should map to a single local account.

Examples that come up routinely:

- Link a new Google login to an existing email/password account.
- Link an enterprise SSO account to an existing SaaS user who originally signed up with a personal email.
- Link a GitHub identity to CI/CD permissions in your platform.
- Link a new IdP to an old tenant domain after a customer migrates IdPs.

The mechanism is innocuous. The *security implications* are the largest gap in many identity systems, because account linking is, in effect, an **authorization event** masquerading as a UX action.

The classic attack:

```text
1. The victim has an account at your service, using user@example.com.
2. The attacker controls *some other* identity that also reports the
   email user@example.com (e.g., a different IdP, or a social provider
   that doesn't strictly verify email ownership).
3. The attacker uses that identity to "log in" or "sign up" at your
   service.
4. Your service sees a matching email and "links" the attacker's
   external identity into the victim's account.
5. The attacker can now log in as the victim, without ever needing
   the victim's actual credentials or sessions.
```

The pivot is always "matching email is treated as proof of being the same person." Email matching is *not* a safe identity join. It is, at best, a *hint*, and only when the issuer is authoritative for the email's domain and has its own verification story.

The safer patterns:

| Practice | Why |
| --- | --- |
| Use `(issuer, subject)` as the federated identity key | Two `(issuer, subject)` tuples are never collapsed without an explicit, authorized link operation. |
| Require an existing authenticated session before linking | The user must already be logged in (via the established identity) before they can attach a new one. |
| Require proof of control of *both* accounts at link time | E.g., complete an OAuth flow with the new IdP *while* logged in with the old; both identities are confirmed in the same ceremony. |
| Verify email only when the issuer is authoritative | If the IdP is `idp.example.com` and the email is `user@example.com`, the IdP is plausibly authoritative for that domain, and even then, the email must be marked `email_verified`. |
| Require tenant-admin approval for enterprise-IdP linking | A B2B SSO link changes who can sign in as employees of a tenant; the tenant's admin, not an end user, should be the one to authorize it. |
| Audit every link and unlink event | These are security-sensitive operations; treat them as such in logs and notifications. |
| Notify affected users | Send the user an email when their account gains or loses a linked identity. This catches takeovers early. |

The framing line:

> [!IMPORTANT]
> Identity joins are authorization events, not convenience UX.

A "click here to also log in with Google" button is a convenience. The actual *join* underneath it is a permission grant that, if done sloppily, can hand attackers full account access. Design it as a permission grant, not as a UI flourish.

## 4. Tenant routing

Multi-tenant SaaS adds one more wrinkle to federation: a user typing their email at your login screen could belong to *any* of several thousand tenants, each with its own configured IdP. Your application has to figure out *which* tenant's IdP to send them to *before* it can validate anything.

The typical flow:

```text
1. User enters their email at the login screen.
2. The app extracts the email domain (or, in some cases, asks the user
   directly which organization they belong to).
3. The app discovers the tenant(s) that domain is associated with.
4. The app redirects the user to that tenant's configured IdP.
5. The IdP authenticates the user and returns an assertion (SAML) or
   an ID token (OIDC).
6. The app maps the assertion to *the right tenant's* user record.
```

Each step has a sharp edge worth naming:

| Sharp edge | Why it matters |
| --- | --- |
| **Email domain may belong to multiple tenants** | Generic domains (`gmail.com`, `outlook.com`) cannot identify a tenant. Even legitimate corporate domains can have multiple SaaS tenants (e.g., parent and subsidiary). |
| **A tenant may have multiple IdPs** | Mergers and migrations leave tenants with more than one trusted IdP. The app must let the user pick or route deterministically. |
| **Users may be guests in other tenants** | The same human might be a full employee of tenant A and a guest collaborator in tenant B. The login path has to disambiguate. |
| **IdP-initiated login may skip routing UI entirely** | Some IdPs launch SaaS apps with an assertion in hand; the SP must still validate that the assertion was meant for this tenant. |
| **An attacker may try to use a valid assertion from one tenant against another** | A perfectly cryptographically valid assertion from tenant A's IdP could be replayed at the application asserting tenant B. |

That last one is the central trust failure. Validation of a federation assertion must bind *all* of these:

```text
issuer          , which IdP signed it
subject         , which user it's about
tenant          , which tenant this assertion is asserting under
client_id /
  entity_id     , the SP/RP it was meant for
redirect_uri /
  ACS           , the endpoint it was sent to
audience        , the audience claim in the assertion
```

The discipline:

> [!WARNING]
> Never treat a signed assertion as globally valid just because the signature is good. The assertion is valid under a configured tenant relationship, and only that relationship.

In practice, this means the lookup is: given `(iss, intended audience, intended ACS)`, which tenant's configuration matches? If no tenant configuration matches, the assertion is rejected, even though the signature would have verified.

This is the federation analogue of the earlier rule that "name matching is the point of web PKI." A web certificate is only valid for the *names it covers*; a federation assertion is only valid for the *tenant relationships it is configured under*. Without that scoping, the cryptographic validity of the assertion is doing strictly less work than it appears to.

Federation is, at heart, the same trust shape as everything else in this document: a narrow cryptographic proof (the signature on an assertion or ID token), wrapped in a trust binding (configured issuer-to-tenant relationships, audience and recipient checks), tied to a policy decision (the application creates and authorizes a local session). The protocols differ, SAML in XML for legacy enterprise, OIDC in JSON for modern web, but the architecture is one architecture.

What remains is putting all of these pieces together: concrete end-to-end flows, choosing the right credential shape for a given problem, planning explicit failure modes, treating observability as part of the security boundary, and naming the final invariants that should hold across every IAM design.


## 5. End-to-end: browser web app with federated login

Four concrete flows follow, one per credential shape. Each one puts everything from the earlier sections together, with the layer separation made explicit.

A typical secure web app, fully wired up:

```text
 1. Browser opens an HTTPS connection to app.example.com.
    (TLS handshake, certificate validation, ephemeral key agreement,
     authenticated symmetric encryption.)
 2. The app redirects the browser to its OIDC provider, using Authorization
    Code with PKCE, sending state, nonce, code_challenge, etc.
 3. The IdP authenticates the user under its own policy (password, MFA,
    passkey, etc.).
 4. The browser comes back to the app's callback with ?code=...&state=...
 5. The backend validates state (matches a pending login attempt),
    then redeems the code at the IdP's token endpoint with the
    code_verifier. (PKCE check happens at the IdP.)
 6. The backend validates the ID token: signature against the IdP's
    trusted JWKS, iss/aud/exp/nbf/nonce/azp/auth_time/acr.
 7. The backend maps (iss, sub) to a local user record.
 8. The backend creates a server-side session and sets a cookie:
    Set-Cookie: __Host-sid=...; HttpOnly; Secure; SameSite=Lax
 9. Every subsequent request looks up the session by hashed sid,
    checks idle/absolute expiry, applies CSRF defenses, and
    constructs the authenticated context.
10. Logout revokes the local session and optionally initiates
    IdP-side logout.
```

What each layer is doing, and what it is not doing:

| Layer | Doing | NOT doing |
| --- | --- | --- |
| TLS | Protecting transport; authenticating the server. | Authenticating the user. |
| OIDC | Authenticating the user through the IdP. | Creating the local session. |
| ID token | Carrying the signed login result. | Acting as an API credential. |
| Local session | Powering the web app across requests. | Federating; the federation handoff is done. |
| Authorization | Enforcing policy on each request. | Trusting "the user is logged in" as license for any action. |

The whole point of laying these out separately is that each layer can fail independently, has its own controls, and gets its own audit story.

## 6. End-to-end: machine API key

A typical partner API integration:

```text
 1. The partner's backend opens an HTTPS connection to api.example.com.
 2. The partner's backend sends the API key in the Authorization header:
    Authorization: Bearer ak_live_7M4P2Q9K.cLH6xPp7dFrS0xqQ3...
 3. The gateway captures the request, with logging configured to redact
    Authorization and other credential families.
 4. The auth service runs the verification pipeline:
    extract -> parse prefix -> lookup by prefix -> status checks ->
    keyed-hash secret -> constant-time compare -> load principal/tenant.
 5. The auth service applies key-level policy:
    scopes, source-network allowlist, mTLS binding (if any),
    tenant binding, environment binding.
 6. Per-key rate limits and per-route limits apply.
 7. Authorization checks the requested action against scopes plus local
    policy (resource ownership, tenant boundary, data residency, etc.).
 8. The audit log records principal_id, tenant_id, key_id (never the
    raw key), action, decision, and reason.
 9. The system updates last_used metadata (timestamp, region, ip_hash)
    asynchronously or with sampling.
10. Rotation and revocation are self-serve for the customer through
    the dashboard, with overlap support, immediate disable, and
    notifications before expiry.
```

Layer separation worth restating:

| Layer | Doing | NOT doing |
| --- | --- | --- |
| TLS | Carrying the key safely in transit. | Authenticating the key (the bytes still need the app to validate them). |
| API key validation | Authenticating a *program*, a service account or partner integration. | Authenticating a *user* or a session. |
| Per-key policy | Bounding blast radius if the key leaks. | Replacing tenant-level or user-level authorization. |
| Rotation tooling | Letting customers safely stop trusting one key without breaking everything. | Stopping leaks from happening. That needs hygiene at every layer. |

This is the simplest credential model in the document. It is also the one most commonly misused, in browsers, in mobile apps, with scopes too broad. The API-key section's discipline exists mainly to keep "simple" from becoming "sloppy."

## 7. End-to-end: signed service request

A high-trust service-to-service request, where bearer replay is not acceptable:

```text
 1. The client service connects over HTTPS (often mTLS) to the API.
 2. The client holds a private key (asymmetric) or HMAC secret (symmetric).
    The key is not sent with the request; the request is signed with it.
 3. The client builds a canonical_request that includes:
    method, scheme, host, path, canonical query, selected headers,
    body hash, timestamp, nonce, key_id, audience.
 4. The client computes the signature and sends:
    Authorization: SIGv1 key_id=... signature=...
    X-Timestamp: ...
    X-Nonce: ...
 5. The server identifies the key by key_id and looks up the
    corresponding HMAC secret (symmetric) or registered public key
    (asymmetric).
 6. The server rebuilds canonical_request from the actual incoming
    request and verifies the signature.
 7. The server enforces a bounded timestamp skew window.
    Rejects stale or future-dated requests.
 8. The server tracks recent nonces (when exactly-once semantics matter)
    and rejects replays within the freshness window.
 9. The server maps the key to a service principal and runs
    authorization policy on (principal, action, resource, audience).
10. Audit logs include principal, key_id, audience, signature result,
    and policy decision, never the request body in full if it
    contains sensitive material, and never the signing material.
```

Layer separation:

| Layer | Doing | NOT doing |
| --- | --- | --- |
| TLS / mTLS | Confidentiality + transport integrity + (with mTLS) connection identity. | Per-request integrity or replay protection by itself. |
| Signed canonical_request | Per-request integrity tied to exact bytes. | Identity of the requester (that comes from the key registration). |
| Timestamp + nonce | Freshness; replay prevention. | Authorization. |
| Audience binding | Preventing cross-service replay. | The actual policy decision. |
| Authorization step | Deciding whether the service may take the action. | Anything else; everything else is plumbing. |

This is the most disciplined of the four shapes. It is also the most likely to break for legitimate clients if canonicalization is sloppy, which is why AWS SigV4, GitHub webhook signatures, and Stripe webhook signatures all treat canonicalization as a written spec, not folklore passed between engineers.

## 8. End-to-end: JWT access token API

An API that accepts OAuth-issued JWT access tokens:

```text
 1. The client obtains an access token from the authorization server.
 2. The client opens an HTTPS connection to the resource server.
 3. The client sends:
    Authorization: Bearer eyJhbGciOi...JWT...
 4. The resource server extracts the token.
 5. The resource server selects the verification key from a
    configured trusted issuer's JWKS cache.
 6. The resource server verifies the signature using only the
    algorithm(s) it has explicitly configured to accept.
 7. The resource server checks the claims:
    iss matches a configured trusted issuer,
    aud names this API,
    exp/nbf are within bounded skew,
    token type / profile is the expected access-token shape,
    scope grants the requested operation.
 8. The resource server applies local authorization policy:
    tenant boundary, resource ownership, user/client status,
    risk signals, step-up requirements.
 9. The resource server optionally consults revocation state:
    short token lifetime + refresh-token rotation,
    introspection cache,
    user_version / session_version claim check,
    revocation list lookup.
10. Business logic runs; audit logs record subject, client_id,
    issuer, token id (jti) where safe to include, and the
    policy decision.
```

Layer separation, by now familiar:

| Layer | Doing | NOT doing |
| --- | --- | --- |
| TLS | Transport. | Authenticating the token. |
| JWT signature | Integrity + proof that some holder of the signing key minted the bytes. | Telling the verifier *whether* to trust the signing key. |
| Issuer configuration | Telling the verifier which issuer's JWKS to consult. | Per-token freshness or revocation. |
| Audience + scope | Token-level authorization context. | The full authorization decision. |
| Local policy | The full authorization decision. | Crypto-grade integrity. |
| Revocation patterns | Putting some state back into "stateless" verification. | Free; they have a cost the design must accept. |

This is the most common shape for modern API stacks, and the easiest to get superficially right and substantively wrong. The "algorithm gate, key gate, issuer gate, audience gate, time gate, purpose gate, scope gate, then local policy" rhythm is what protects against the long tail of JWT-specific bugs covered earlier.


## 9. Choosing the credential shape

With four end-to-end flows in hand, the natural question is: *given a new system, which shape do I reach for?* The honest answer is "it depends", but the dependencies follow a stable pattern.

A starting-point table, not a law:

| Scenario | Default credential shape | Why |
| --- | --- | --- |
| Human browser web app | Server-side session cookie, after OIDC or SAML login | Revocable, ergonomic, keeps refresh tokens out of JavaScript reach. (Arcs 6 + 8.) |
| Public SPA calling APIs | Authorization Code with PKCE; short access tokens; careful storage | A public client cannot keep a secret; minimize what's in the browser. |
| Backend web app calling APIs on behalf of a user | Backend-held access/refresh tokens, plus a local session for the user | Keeps refresh tokens off the browser entirely, the BFF pattern covered earlier. |
| Server-to-server partner integration | API key, or OAuth client credentials | Simple machine authentication; choose by ecosystem fit. |
| Very-high-trust partner integration | mTLS, signed requests, or sender-constrained tokens | Reduces the value of any single leaked credential. |
| Internal service mesh | mTLS workload identity, plus a per-call authorization policy | Strong transport identity, evaluated under explicit policy. |
| Mobile app login | Authorization Code with PKCE through the *system browser* | Native apps are public clients; use the OS-trusted browser. |
| CLI | Device Code flow, or Authorization Code with PKCE through a loopback redirect | Good UX; avoids embedding user passwords; avoids fake client secrets. |
| Webhook receiver | Provider-signed payloads (HMAC or asymmetric) | Verifies sender and payload integrity at the receiver. |
| High-volume read-only public data | API key with rate limiting; consider unauthenticated where appropriate | Match the credential to the actual sensitivity of the data. |
| Cross-organization federation | OIDC / SAML between IdPs and SPs | The whole reason federation protocols exist. |

This table is a *starting point* for threat modeling, not a verdict. The right shape depends on:

- **The value of what's being protected.** Higher value justifies more friction.
- **The threat model.** Public internet vs internal mesh vs trusted partner all imply different controls.
- **The realistic key-management capability of the caller.** Don't ask CLIs to do mTLS unless your customers can run it.
- **The revocation requirements.** If "we need to kill access in 5 seconds" is a real requirement, JWT access tokens with no introspection are the wrong choice.
- **Operational maturity.** A credential shape your team cannot rotate, monitor, and revoke is *less* secure than a simpler one your team can operate well.

The recurring pattern is that **simplicity has security value**. A boring, well-operated session-cookie design with explicit lifetimes and clean revocation will outperform an exotic JWT architecture nobody on the team fully understands. Match the shape to the system and the team, not to the most impressive-sounding option.

## 10. Failure mode matrix

Every component in the identity stack eventually fails. The interesting question isn't *if*, it's *what happens when it does*, and whether that behavior is *explicit* in the design or accidental.

Two failure modes worth naming carefully:

- **Fail closed**, when a check can't be performed, *reject* the request. The user can't get in, but the attacker can't either. Authority defaults off.
- **Fail open**, when a check can't be performed, *allow* the request anyway. The user can still get in, but so can anyone. Authority defaults on.

For authentication and authorization, the strong default is **fail closed**. Accepting unauthenticated traffic during an outage is much worse than rejecting legitimate traffic, because the rejection is recoverable when the outage ends; an unauthorized action may not be.

For *non-security* personalization (recommendations, "recent activity," analytics enrichment), graceful **degradation** may be acceptable, fail to a generic experience rather than rejecting the request.

The matrix:

| Component fails | Bad fail-open outcome | Common fail-closed outcome | Design note |
| --- | --- | --- | --- |
| **Session store** (Redis, DB) | Accept unauthenticated requests because we couldn't verify the session. | Users temporarily can't authenticate; UI shows "sign in again" or an outage banner. | Auth fails closed. Personalization features may degrade gracefully. |
| **JWKS fetch** | Accept tokens without current keys; verify against stale keys forever; or stop verifying signatures. | New tokens may fail to verify briefly after cache expires; rotations may not propagate. | Cache keys with a sane TTL; refresh on unknown `kid`; support emergency rotation. |
| **Token introspection endpoint** | Accept expired or revoked tokens because we couldn't ask. | APIs reject valid tokens during the introspection outage. | Use a bounded cache only if the residual stale-trust window is acceptable for that API. |
| **Rate limiter** | Unlimited abuse and brute-force during the outage. | Legitimate clients blocked. | Auth-related endpoints typically fail closed or degrade to local limits. |
| **Revocation stream / change feed** | Revoked sessions/tokens remain accepted indefinitely. | More lookups to the source of truth; higher latency. | Define max stale window; alert when behind. |
| **IdP outage** | Login fails everywhere; new session creation impossible. | Existing local sessions continue until their natural expiry. | Decouple login availability from app session availability, short outages shouldn't sign everyone out. |
| **Clock skew (NTP failure)** | Expired tokens accepted, or future-dated tokens accepted. | Valid tokens rejected; login and API calls intermittently fail. | Monitor NTP. Allow bounded skew (minutes, not hours). |
| **Logging redaction config drift** | Credentials leak into log streams, traces, data warehouse. | Loss of debugging detail. | Redaction must *win* over debuggability when they conflict. |
| **Key management system** (HSM/KMS) | Use whatever keys are still cached, possibly past their rotation point. | Sign/verify operations fail. | Treat the KMS as a tier-1 dependency with its own SLOs. |
| **DNS / certificate validation** | Accept connections to unintended endpoints. | Connections fail until DNS or certs recover. | Pin trust stores and validate hostnames strictly. |

The habit worth building:

> [!IMPORTANT]
> Write the failure mode down in the design, before the incident. Then make sure the system actually behaves the way the design says it will.

The worst pattern is "we never decided." Systems that never decided usually fail open by accident, because the easiest code to write is the code without an `else` branch.

## 11. Observability and exfiltration

Authentication and authorization need rich observability. That's not negotiable. Without it, you cannot detect attacks, debug outages, audit who did what, or recover from incidents.

The dangerous corollary: every observability surface is a potential **credential exfiltration path**. The system must be deliberately designed so that the things operators *want* to see don't accidentally include the things attackers *would also like* to see.

The signals operators legitimately need:

| Signal | Why operators need it |
| --- | --- |
| Login success/failure | Detect attacks, outages, MFA breakage, UX regressions. |
| Token validation failures (by reason) | Spot issuer misconfig, audience confusion, expiry drift, key-rotation problems. |
| API key usage (by key id) | Attribute machine traffic; detect stale or leaked keys; drive rotation. |
| Session creation and revocation | Reconstruct account access history; debug logout. |
| Rotation events | Prove credential lifecycle actions actually happened; satisfy compliance. |
| Suspicious source changes | Feed risk engines; trigger step-up or block. |
| Rate-limit decisions | Separate abuse from legitimate throttling. |
| Authorization denials (by policy) | Debug policy; detect probing. |
| IdP errors | Distinguish your-app failures from upstream identity failures. |

And the inverse, what observability must *not* capture:

| Usually safe to log | Unsafe to log |
| --- | --- |
| Key id or prefix (`ak_live_7M4P2Q9K…`) | Raw API key |
| Token issuer (`iss`) | Session id |
| Token audience (`aud`) | Refresh token |
| Token `kid` | Access token |
| Session id hash *prefix* (a few bytes) | ID token |
| User id | Authorization code |
| Tenant id | Client secret |
| Client id | Password |
| Authorization decision reason | SAML assertion body |
| Request id (UUID) | Raw signed assertion or any credential body |

Three operating principles that turn this from a wishlist into a discipline:

- **Redaction is part of the auth boundary, not an afterthought.** It belongs in the same architecture diagrams as the validators themselves. If a gateway, app, sidecar, tracer, metrics agent, or support console can see the credential and isn't required to redact it, the security model has a hole.
- **Redact credential *families*, not specific header names.** `Authorization`, `X-API-Key`, `Cookie`, `Set-Cookie`, anything matching `*-Token` or `*-Secret`, plus type-prefixed secrets like `ak_live_`, `sk_live_`, `ghp_`. Attackers and well-meaning developers both invent new header names; the redaction has to be pattern-based, not header-name-based.
- **Treat data warehouse exports as the final boundary.** Logs flow downstream. A 30-second leak in an application log becomes a permanent searchable column in the warehouse. Design the export path to redact at every stage, and audit it the same way you audit the auth path itself.

The production-incident pattern, in one line:

> [!CAUTION]
> The system was secure until debug logging turned credentials into data warehouse rows.

Avoiding it is design discipline, not luck.

## 12. A review checklist

Pulling everything together: a single matrix to apply when you're reviewing an authentication design, yours, a colleague's, a vendor's, a system you've inherited. Each row is a question that, if it has a satisfying answer, gives you one solid piece of confidence in the design; if it doesn't, points at something to dig into.

| Review area | Questions to ask |
| --- | --- |
| **Credential meaning** | What principal does this credential authenticate? Is it user, service, device, workload, tenant, or delegated client? Is it bearer or proof-of-possession? Is it long-lived or short-lived? Which arc of this document does it live in? |
| **Trust anchor** | What does the verifier *already* trust before this request, a local database row, a root CA in the OS trust store, an OIDC issuer configuration, a SAML IdP certificate, a service-mesh CA, a customer-registered public key? Does the token get to redirect the verifier to a new anchor? (It shouldn't.) |
| **Validation** | Is signature, MAC, or secret verification performed correctly? Are issuer, audience, time, nonce, state, and purpose all checked? Are algorithms allowlisted by the verifier (not chosen by the token)? Are keys selected only from trusted metadata? Is replay prevented where it matters? |
| **Storage** | Where is the credential stored, both client-side and server-side? Does the server hold raw secrets, or only verifiers? Can JavaScript read it? Can logs, traces, metrics, support consoles, or crash dumps capture it? |
| **Scope and authorization** | What is the credential authorized to do, separately from being *authenticated*? Is tenant and resource ownership checked locally? Are scopes too broad? Is step-up authentication needed for any sensitive action? Is least privilege actually possible to express, or does the system force everything to be "admin"? |
| **Rotation and revocation** | How is routine rotation done? How is emergency rotation different? How fast does revocation take effect end-to-end (including caches)? Which caches can keep a revoked credential alive? Can customers or admins self-serve recovery without filing tickets? |
| **Failure** | What happens when each dependency fails, session store, JWKS fetch, IdP, introspection endpoint, KMS? Which paths fail closed, which fail open, which degrade gracefully? What is the maximum stale-trust window in each case? How do operators know when stale trust is being served? |
| **Audit** | Which actor, credential id (not the credential itself!), tenant, action, resource, decision, and reason are recorded? Are secrets redacted everywhere they could appear? Can an incident responder reconstruct the full decision path for any given request, after the fact? |

If a design can give clean answers to those eight rows, it's probably solid. If two or three of them are vague, it's probably load-bearing on luck.

## 13. Interview framing

If you find yourself explaining this stack in an interview, or to a new teammate, or to a security reviewer, don't start by listing technologies. Start with *trust*. Names of protocols are easy to look up. Reasoning about trust is what the stack is really *for*.

One compact way to explain it:

```text
At the transport layer, TLS uses certificate-backed public keys to authenticate
the server, authenticated key agreement to derive fresh symmetric traffic keys,
and symmetric authenticated encryption to protect the bytes themselves.

At the application layer, each request presents some credential, a session id,
an API key, a signed request, an access token. The server validates that
credential against a trust anchor it already trusts (a session record, a hashed
key record, an OIDC issuer's JWKS, a SAML IdP cert), translates it into an
authenticated context, and then authorizes the action under explicit local policy.

For browser users, I usually prefer OIDC or SAML login into a server-side
HttpOnly cookie session, because that combination is revocable, ergonomic, and
keeps refresh tokens out of JavaScript.

For machine clients, an API key with strong per-key policy is the simple
baseline. mTLS, HMAC request signing, private-key JWT client authentication,
or DPoP add proof-of-possession when bearer replay is too risky for the
data being protected.

For JWTs specifically, signature validation is only the first gate. Issuer,
audience, algorithm allowlist, key source, expiry, token type, and purpose all
have to be checked, in that order, because a perfectly verified signature
under the wrong key proves the attacker controls a key, not that the token
is trustworthy.
```

That answer demonstrates the thing interviewers actually want to see: that you can keep **primitives, protocols, products, and operations** separate, and that you know which question each layer is answering.

A few moves that consistently elevate this kind of answer:

- **Name what each layer is *not* doing.** "TLS protects transport; it does not authenticate the user." "JWT signature proves integrity and key possession; it does not prove identity." Engineers who say this out loud are unmistakably the ones who have thought through the stack.
- **Be explicit about tradeoffs.** "JWTs make distribution easier and revocation harder." "Sessions are revocable but don't scale across organizational boundaries." Anybody can list features. Naming the cost of each design choice is what shows real understanding.
- **Bring it back to operations.** "And rotation has to be a normal product action, not a special event, or you end up with immortal credentials." "Observability has to redact credential families, not specific header names, or your data warehouse becomes credential storage." Real systems live or die at the seam between cryptography and operations.

The shortest framing line you can carry around:

> [!IMPORTANT]
> Cryptography proves something narrow. The binding turns that narrow proof into identity. Policy decides what that identity is allowed to do. All three are required; none of them substitutes for any other.

That sentence is the whole document, compressed.

## 14. The final invariants

These are the lines worth defending in every IAM design, regardless of which credential shape it uses. If a design violates any of these, it has a known weakness, and that weakness will become a real incident eventually.

> [!IMPORTANT]
> **Private keys stay in trusted custody, and every verifier knows exactly which public keys it trusts.** No verifier ever takes a key from a place the token chose. Trust direction flows from configuration, not from the credential.

> [!IMPORTANT]
> **TLS is mandatory for credential transport, but credential exposure after TLS termination is part of the threat model.** Logs, traces, metrics, support tooling, and data exports must never become credential storage.

> [!IMPORTANT]
> **API keys are high-entropy bearer secrets with public handles, hashed storage, redaction, scoped authorization, rate limits, audit trails, rotation, and immediate revocation.** "We issue API keys" is not a design; "we issue API keys with all of these properties" is.

> [!IMPORTANT]
> **Sessions are random opaque handles mapped to server-side records, delivered through cookies with the right flags, rotated at trust boundaries, protected against CSRF, bounded by idle and absolute expiry, and revocable.** A "session" missing any of those properties is borrowing the word and skipping the work.

> [!IMPORTANT]
> **JWTs are validated against trusted issuer metadata, expected algorithms, signature keys, issuer, audience, expiry, token type, purpose, and replay requirements.** Signature validation alone is theater.

> [!IMPORTANT]
> **OIDC and SAML assertions are signed login results from configured issuers.** Applications validate them, map them carefully (`(iss, sub)`, not by email), and create local sessions. Federation does not remove the need for local identity design.

> [!IMPORTANT]
> **Authorization is a separate policy decision after authentication.** Tokens carry claims; services enforce policy. Authentication's output is facts; authorization's output is a decision about whether those facts permit this action.

> [!IMPORTANT]
> **Logs, traces, metrics, support tools, and data exports must never become credential storage.** Redact credential families, not individual header names. Treat the data warehouse as the final boundary, not a debug pane.

> [!IMPORTANT]
> **Failure modes are explicit.** Authentication usually fails closed. Non-security personalization may degrade. Token and key caches have bounded stale-trust windows that are named in the design. The system behaves the way the document says it will, because the team made sure it does.

> [!IMPORTANT]
> **Rotation is routine; emergency rotation is rehearsed.** A credential the team cannot rotate calmly is a credential the team cannot rotate at 3 a.m.

The bar is not:

```text
We added auth.
```

The bar is:

```text
We know exactly what each credential proves, where trust starts, where trust
ends, how the credential is scoped, how it can be replayed, how it can be
rotated or revoked, and what happens when every dependency fails, and the
on-call engineer can answer all of those questions out loud, today, without
opening a wiki.
```

Defend those lines and most of the catastrophic identity failures you will ever read about become impossible in your system. The remaining ones are interesting, narrow, and worth your attention; the obvious ones are no longer your problem.

## 15. Standards worth reading

The actual source documents pay for themselves many times over. When you're designing a real system, choosing flows, picking algorithms, debating defaults, these are the standards to revisit. They are denser than this guide, and they are correct in places where any second-hand summary (including this one) might drift.

| Area | Source |
| --- | --- |
| TLS | [TLS 1.3, RFC 8446](https://www.rfc-editor.org/rfc/rfc8446.html) |
| Certificates and PKI | [X.509 PKI certificate validation, RFC 5280](https://www.rfc-editor.org/rfc/rfc5280.html) |
| Cookies | [HTTP cookies, RFC 6265](https://www.rfc-editor.org/rfc/rfc6265.html), plus the active 6265bis drafts |
| OAuth core | [OAuth 2.0 framework, RFC 6749](https://www.rfc-editor.org/rfc/rfc6749.html) |
| Bearer tokens | [OAuth 2.0 bearer token usage, RFC 6750](https://www.rfc-editor.org/rfc/rfc6750.html) |
| OAuth security | [OAuth 2.0 Security Best Current Practice, RFC 9700](https://www.rfc-editor.org/rfc/rfc9700.html) |
| PKCE | [PKCE, RFC 7636](https://www.rfc-editor.org/rfc/rfc7636.html) |
| Native apps | [OAuth 2.0 for Native Apps, RFC 8252](https://www.rfc-editor.org/rfc/rfc8252.html) |
| mTLS / certificate-bound tokens | [OAuth 2.0 mutual TLS and certificate-bound tokens, RFC 8705](https://www.rfc-editor.org/rfc/rfc8705.html) |
| DPoP | [DPoP, RFC 9449](https://www.rfc-editor.org/rfc/rfc9449.html) |
| JWT | [JWT, RFC 7519](https://www.rfc-editor.org/rfc/rfc7519.html) |
| JWT security | [JWT Best Current Practices, RFC 8725](https://www.rfc-editor.org/rfc/rfc8725.html) |
| JWT access tokens | [JWT Profile for OAuth 2.0 Access Tokens, RFC 9068](https://www.rfc-editor.org/rfc/rfc9068.html) |

The reading habit that pays back over time:

- Read the **specification** for the protocols you actually deploy.
- Then read the **security considerations** section of each, because it documents the failure modes the working group already knew about.
- Then read the **Best Current Practice** documents (`OAuth 2.0 Security BCP`, `JWT Best Current Practices`), those are where the *current* recommended posture lives, distilled from years of incidents.
- Then revisit any of the above when you make a design change. Standards quietly evolve, and the right defaults today are not always the right defaults of five years ago.

That closes the document, from "here is the bank's public key" to "what every verifier should already trust before any request arrives." The mechanics across the eight arcs differ enormously. The trust shape, crypto proof, trust binding, policy decision, is one shape, applied in every arc, at every layer, to every credential. Hold that frame, and the rest is plumbing you can learn one piece at a time.

## 16. Quick Reference

```text
lifecycle is most of the work
  login is roughly a third. provisioning and deprovisioning are the rest
  SCIM for push provisioning · JIT on first login · and a plan for leavers
  a user who left must lose access in minutes, not at the next token expiry

logout means three different things
  local      drop your session                      (always do this)
  single     tell the IdP and the other SPs          (OIDC RP-initiated, SAML SLO)
  global     kill every session everywhere           (needs back-channel, often fails)
  a short-lived access token outlives any of them. design for that

account linking
  never link on an unverified email. that is account takeover
  link on issuer + subject, and require proof before merging an existing local account

tenant routing
  resolve tenant BEFORE the IdP, from the email domain, a subdomain, or an explicit pick
  then check the assertion came from THAT tenant's IdP. otherwise one customer's IdP
  can assert users in another customer's tenant

choosing a credential
  machine to machine, one pair      API key, or mTLS
  machine to machine, a fleet       asymmetric signing, or a token from an issuer
  browser, first party              server session in a cookie
  browser, third party              OIDC code + PKCE, local session after
  enterprise customer               SAML or OIDC, plus SCIM

the invariants
  verify the signature before you read any claim
  check who it was for, not only that it is valid
  every credential has an expiry and a revocation story, or it is a liability
  terminate TLS where you can still trust the next hop
```

## 17. Related Notes

- [OAuth, OIDC, and SAML](05-oauth-oidc-and-saml.md): the protocols this note operates.
- [Sessions and JWTs](04-sessions-and-jwts.md): the local session, and why a stateless token resists logout.
- [API Keys and Request Signing](03-api-keys-and-request-signing.md): the machine half of the same problem.
- [Public-Key Cryptography](01-public-key-cryptography.md): the primitives everything above rests on.
