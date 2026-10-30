# Sessions and JWTs

A human has just typed a password and tapped a hardware key. That proof was expensive: it needed a person, a device, and several seconds of their attention. You are not going to ask for it again on the next page load.

So the server has to remember the login, and the browser has to carry something that points back at that memory. There are exactly two ways to build it, and choosing between them is one of the more consequential decisions in application security.

You can keep the state on the server and hand the browser a meaningless handle. Or you can put the state inside the credential itself, sign it, and store nothing. The first is a **session**. The second is a **JWT**. They trade the same two properties against each other in opposite directions, which is why this note covers both: you cannot sensibly pick one without understanding what the other buys.

## 1. What a session is

When a human logs in, *something happened* that the server now wants to remember across many subsequent requests. The user typed a password, completed MFA, used a passkey, came back through OIDC, clicked a magic link, or recovered an account through some explicit ceremony. Whatever the initial proof was, the system doesn't want to repeat it on every page load. It needs to *remember* the login.

That memory is called a **session**, and its most important property is also its most misunderstood: a session lives *on the server*. What the browser holds is just a *handle*, an opaque token that tells the server which session record to look up.

The login form is not the session. The cookie is not the session. The session is the server-side fact:

```text
the server holds session record S, where:
    session_id_hash   = sha256(S.id)
    user_id           = U
    tenant_id         = T
    auth_time         = when the user actually proved identity
    auth_strength     = password, passkey, mfa level, etc.
    idle_expires_at   = drop the session if quiet for this long
    absolute_expires_at = drop the session no matter what at this time
    revoked_at        = null or set
```

The browser holds nothing more than the random handle pointing to that record. That asymmetry (meaning lives on the server, the handle lives on the client) is what makes sessions safe to design and operate. The handle is high-entropy and meaningless on its own; it gives an attacker no leverage to forge a session. Compromise of the handle is bad, since it grants access for as long as the session is valid, but it is recoverable: the server can invalidate the record, and every copy of the handle becomes useless instantly.

That recoverability is what distinguishes server-side sessions from self-contained tokens, covered next, and from any credential that carries authority *in its bytes*.

For the session id itself, the design rules are short and absolute:

- **Random.** Generated from a cryptographic RNG, not a counter or timestamp.
- **Opaque.** It does not encode `user_id`, role, tenant, or anything else. It's a meaningless string.
- **High entropy.** Enough bits (128+) that brute-force enumeration of valid session ids is infeasible.
- **Unpredictable.** No structure an attacker can guess from any other observable.
- **Hashed in storage when feasible.** The database stores `sha256(session_id)`, not the id itself, so a database read can't directly hand back live session handles to an attacker.

Now: how does that handle actually travel between the browser and the server on every request? That's a delivery problem, and the browser solves it with **cookies**, a credential delivery system worth its own section.

## 2. Cookies as credential delivery

After login, the server sets a cookie:

```http
Set-Cookie: __Host-sid=<random_session_id>; Path=/; HttpOnly; Secure; SameSite=Lax
```

The browser then attaches that cookie to subsequent requests automatically, at least to requests the browser considers "same-site" enough to send it, which is exactly the SameSite logic the cookie's flags control.

On each request, the server runs a pipeline that mirrors the API-key pipeline structurally:

```text
1.  Extract the sid cookie from the request.
2.  Hash the sid.
3.  Look up the session record by hashed sid.
4.  Reject if missing, expired (idle or absolute), revoked,
    tenant-disabled, or user-disabled.
5.  Load user and tenant context.
6.  Check that auth strength satisfies the action's requirement
    (e.g., recent MFA for sensitive operations).
7.  Refresh idle expiry if the policy says to.
8.  Attach authenticated context to the request.
```

What the cookie *proves*, narrowly, is exactly one thing:

> [!IMPORTANT]
> A session cookie proves exactly one thing, narrowly: this browser request carried a currently accepted session id. Nothing more.

Read that carefully. It does *not* prove:

- That the original human is still present at the keyboard. They may have walked away.
- That the request reflects the user's intent. A malicious site may have caused the browser to make the request (CSRF, coming up shortly).
- That the user's account is still in the state it was at login. They might have been disabled in the time between page loads.
- That the user's MFA satisfies *this* action. Login MFA was for "starting the session"; some actions need fresher proof.

Each of those gaps is a real failure mode, and each one drives a specific design move:

- **Idle and absolute expiry** address the abandoned-browser case. (Coming up.)
- **CSRF protections** address the malicious-site case. (Coming up.)
- **User-version checks** address the disabled-account case. (Coming up.)
- **Step-up authentication** addresses the stale-MFA case. (Coming up.)

The cookie machinery is the *transport*. It says nothing about *trust*. That trust gets layered on top, and most of the next several sections are about that layering. The first layer is the cookie's own flags, which are small but consequential security boundaries in their own right.

## 3. Cookie flags

A `Set-Cookie` header has a small set of optional flags. Each one materially changes the security posture of the cookie. None of them is decoration.

| Flag | What it means | Where it bites |
| --- | --- | --- |
| `HttpOnly` | JavaScript cannot read the cookie through normal browser APIs (no `document.cookie` access). | Reduces token theft via XSS, but does *not* stop XSS from making authenticated requests, since the browser still attaches the cookie automatically. |
| `Secure` | The browser only sends the cookie over HTTPS. | A network downgrade attack can't grab the cookie over plain HTTP. Required for any serious auth cookie. |
| `SameSite=Lax` | The browser withholds the cookie on most cross-site subrequests, but sends it on top-level navigations. | Good default for most web apps; cuts most CSRF without breaking normal user flows. |
| `SameSite=Strict` | Stronger same-site restriction, withheld on top-level navigations too. | Better for highly sensitive cookies but can break login-after-link, deep links, and federation callbacks. |
| `SameSite=None` | The cookie is sent on cross-site requests. | Must be paired with `Secure`. Necessary for explicit cross-site auth use cases, dangerous when chosen by accident. |
| `Path` | Limits which URL paths the cookie is attached to. | Narrower is generally better, a cookie scoped to `/admin` is less exposed than one scoped to `/`. |
| `Domain` | Controls which hosts/subdomains the cookie is sent to. | Broad parent-domain cookies leak across every subdomain; usually leave `Domain` unset so the cookie sticks to the issuing host. |

A small but useful piece of cookie machinery worth knowing: the `__Host-` prefix on a cookie name. Browsers that support it enforce three extra constraints on cookies whose names start with `__Host-`: the cookie *must* be `Secure`, *must not* have a `Domain` attribute, and *must* have `Path=/`. In return, you get a strong guarantee that the cookie is bound to exactly *this* host and could not have been planted by some other path or subdomain. For high-value session cookies, prefer `__Host-`-prefixed names.

The underlying principle:

> [!IMPORTANT]
> Credential scope is exposure scope.

A cookie scoped to `*.example.com` is reachable from every subdomain, including any low-trust subdomain that someone spins up for marketing or experiments. A cookie scoped narrowly to one host, one path, with `HttpOnly`, `Secure`, and `SameSite=Lax`, has a much smaller blast radius if any single piece of the system gets compromised.

Cookies, with all the right flags set, give the browser a workable credential delivery mechanism. But the act of *automatically* sending cookies on the user's behalf, which is exactly what makes them ergonomic, creates a new threat the bearer model didn't have. That threat is **CSRF**, covered next.

## 4. The XSS and CSRF trade

Cookies have one design property that powers all their ergonomics: **the browser sends them automatically, on the user's behalf, to the matching origin, on every relevant request.** That's why a logged-in user can navigate around your app without re-authenticating on every page. The browser is being helpful.

It is also being helpful when a *different* site causes the user's browser to make a request to your origin. The browser still attaches the cookie. From the server's point of view, the request looks authenticated. From the user's point of view, they never asked for it to happen. That gap is **Cross-Site Request Forgery (CSRF)**.

A classic CSRF scenario:

```text
1. The user is logged in to bank.example, so their browser holds
   a valid session cookie for bank.example.
2. The user visits malicious-blog.example in another tab.
3. The blog's page contains:
       <img src="https://bank.example/transfer?to=attacker&amount=1000">
   or a hidden auto-submitted form, or a fetch() call.
4. The browser issues the request to bank.example.
5. The browser, being helpful, attaches the session cookie.
6. bank.example sees an authenticated request to transfer funds
   and, if nothing else stops it, processes the transfer.
```

The attacker never read the cookie. They didn't need to. They just *triggered* the cookie's use.

The defenses against CSRF are layered, and a real system uses several:

| Defense | What it does |
| --- | --- |
| `SameSite=Lax` (or `Strict`) | The browser refuses to attach the cookie to most cross-site subrequests. Cuts off a large class of CSRF without any application-level work. |
| CSRF tokens on state-changing forms | A per-session (or per-request) secret the server gave the page; the request must echo it, and a cross-origin attacker can't read it. |
| `Origin` / `Referer` header checks on sensitive writes | Reject requests where the origin doesn't match the expected one. |
| Forbidding state changes on `GET` | `GET` should be safe and idempotent by design; nothing important should mutate via `GET`. |
| Re-authentication on high-risk actions | The user has to actively re-prove identity for transfers, role changes, account deletion. |
| Idempotency keys on sensitive submissions | A duplicate request, replay or genuine retry, produces the same outcome, not double the outcome. |

The trade is worth naming explicitly:

> [!NOTE]
> Session cookies optimize browser ergonomics. CSRF protection is the bill paid for that ergonomics.

Some teams react to this by saying "fine, let's store the session token in `localStorage` or memory instead, and attach it manually with `Authorization: Bearer ...`. Then CSRF goes away." Which is true: a manually attached header isn't sent by the browser automatically, so CSRF stops being a concern.

But the tradeoff just flipped. A JavaScript-readable token is now at the mercy of any script that runs in the page, meaning XSS escalates from "the attacker can act as the user *while* the page is loaded" to "the attacker can steal the token and act as the user *whenever they want*, from anywhere." The credential is now portable in a way the cookie wasn't.

There is no free browser credential store. Each option has a different threat model:

| Storage | Strength | Weakness |
| --- | --- | --- |
| `HttpOnly` `Secure` `SameSite` cookie | Not directly readable from JS; survives reload. | CSRF must be designed for. |
| In-memory only (JS variable) | Not persisted; reduced theft window. | Lost on reload; XSS still acts while page is loaded. |
| `localStorage` | Survives reload; easy to use. | Trivially stolen by XSS. |
| `sessionStorage` | Per-tab lifetime is narrower. | Still stolen by XSS. |
| IndexedDB | Async, holds more data. | Still stolen by XSS. |

For most web applications, the strongest available shape is the `HttpOnly Secure SameSite` cookie, paired with explicit CSRF defenses, plus a Content Security Policy strict enough to make XSS hard in the first place. That combination optimizes for "compromise of any single piece is recoverable," which is the disposition you want for a credential that gates the user's whole account.

## 5. XSS and the session threat model

`HttpOnly` is sometimes oversold as "the XSS fix." It is not. It is a *specific, useful, narrow* defense against *one* class of XSS damage.

Specifically: `HttpOnly` prevents JavaScript on the page from *reading* the session cookie. It does **not** prevent malicious JavaScript on the page from:

- Making authenticated requests, because the browser still attaches the cookie automatically.
- Reading the responses to those requests (full account data, balances, settings, profile info).
- Changing account state, emails, passwords, MFA recovery, linked devices.
- Initiating token refresh flows and capturing the new tokens via the page DOM.
- Reading CSRF tokens from the page and replaying them on its own requests.
- Exfiltrating data via DOM-readable surfaces that aren't the cookie itself.

So when XSS lands on your page, an `HttpOnly` cookie reduces *exfiltration of the credential*, which is real and worth protecting against. It does not reduce *abuse of the credential while the page is open*. The attacker gets to act as the user for the lifetime of the compromise.

That changes which controls actually matter against XSS:

- **Use `HttpOnly` cookies for session ids.** Cheap. Useful. Stops one common exfiltration path.
- **Maintain a strict Content Security Policy.** A CSP that restricts script sources, disallows inline scripts, and forbids `eval` makes XSS dramatically harder to land in the first place.
- **Avoid injecting untrusted HTML.** Treat any user-supplied string as data, not as markup. Use frameworks' built-in escaping. Audit any place that calls `innerHTML` or its equivalents.
- **Sanitize rich content carefully.** If users genuinely need to author HTML (comments, articles, custom emails), run it through a vetted sanitizer with an allowlist of safe tags and attributes, not a denylist.
- **Protect high-risk actions with step-up authentication.** Transfers, password changes, MFA changes, account deletion, new device additions should require a fresh proof of identity *at the time of the action*, even if the session is valid.
- **Bind sensitive operations to recent auth time or phishing-resistant MFA.** A 30-day-old session shouldn't be sufficient to authorize a wire transfer; require recent MFA in the last few minutes.

The mental shift is: **XSS makes the *page* hostile, regardless of who is logged in.** Your defense in depth has to assume that at some point, a script with the user's authority will run, and limit what it can do without further proof.

`HttpOnly` is one item on that list. Calling it "the XSS fix" sells the rest of the list short, and lets the wrong things into production.

## 6. Session ID rotation

There is a class of attack called **session fixation** that works like this:

```text
1. The attacker obtains a valid session id from the application
   (just by visiting the site as an anonymous user, in many cases).
2. The attacker tricks the victim into adopting that session id
  , via a URL parameter, a planted cookie, a subdomain weakness,
   or whatever foothold they have.
3. The victim then logs in.
4. If the application keeps the *same* session id across the login
   boundary, the attacker, who already knows the session id , 
   now has access to the victim's authenticated session.
```

The fix is simple, surgical, and absolute: **whenever the meaning of "trust" attached to a session changes, rotate the session id.** The old id becomes invalid. A fresh, unpredictable id replaces it. The attacker's pre-known id no longer points to anything useful.

Login is the clearest case, but it's not the only one. Any moment where the session's authority level *increases* deserves a rotation:

| Trust boundary | Why rotate |
| --- | --- |
| Login | Anonymous → authenticated. The single most important rotation point. |
| MFA completion | Authenticated → MFA-strong. Subsequent requests can rely on a stronger proof. |
| Privilege elevation | User → admin (e.g., entering an admin console with a re-auth). |
| Account recovery | Account-recovery flows often grant access, the post-recovery session should be fresh. |
| Password reset | The session that completes a reset should not be the session that initiated it. |
| Tenant switch | The user is now acting under different organizational authority. |
| Admin role activation | A staff "act as customer" or "elevate to incident responder" mode should get a fresh handle. |
| Device trust upgrade | Adding device trust changes what subsequent sessions can rely on. |

What about state the user accumulated *before* login, cart items, preferences, draft work, partial form data? Don't preserve the *id*; *migrate the state*. Move the anonymous session's contents into the freshly-issued authenticated session, then discard the old id. The user loses nothing. The attacker's foothold dies.

The invariant to defend:

> [!IMPORTANT]
> More-trusted state always gets a fresh, unpredictable handle.

If a single session id ever spans a privilege boundary, the system has the exposure even if no one ever exploits it.

## 7. Idle and absolute expiry

Sessions don't last forever. Every session needs *two* clocks ticking on it.

**Idle timeout** answers:

```text
How long since this session was actively used?
```

If the user walks away from their laptop for an hour, the session should die quietly. Idle timeouts limit damage from abandoned-browser scenarios, shared computers, unlocked screens, "I left it logged in at the coffee shop." Each authenticated request resets the clock.

**Absolute timeout** answers:

```text
How long since this session was created, regardless of activity?
```

A user who keeps a tab open for three months should not have an immortal session. Absolute timeouts cap the total lifetime of any single session, so that even continuous activity eventually forces re-authentication. The clock does not reset.

Use both. Idle alone lets active-but-stale sessions live forever. Absolute alone makes a single distraction expire a productive session unnecessarily.

Beyond those two, real sessions usually track several additional clocks, because *what authentication actually demonstrated* changes meaning over time:

| Clock | What it tells you |
| --- | --- |
| `auth_time` | When the user last authenticated (any factor). |
| `mfa_time` | When MFA last completed. |
| `password_changed_at` | When the user's password last changed, sessions issued before that change should die. |
| `account_disabled_at` | The user has been disabled; any session that predates this is dead. |
| `tenant_membership_version` | If the user's tenant membership changed, sessions from before the change should be re-evaluated. |
| `risk_reviewed_at` | When the session last passed a risk check. |
| `device_trust_expires_at` | When the device's trusted-status lapses. |

For high-risk actions, the policy isn't just "valid session", it's:

```text
require auth_time within the last N minutes
require mfa_level >= phishing_resistant
require session risk score below threshold
```

That's step-up authentication made concrete: certain actions don't accept "you logged in last week." They require fresher proof, then and there.

One thing **not** to do: tie session identity to source IP. Mobile networks change IPs constantly. Corporate egress IPs change with infrastructure churn. Privacy relays (Apple's iCloud Private Relay, VPNs, Tor) deliberately shift IPs to protect user privacy. Pinning sessions to IP addresses produces a steady drumbeat of false rejections and customer support load. Use network signals as *risk inputs*, "this session jumped from a residential ISP in Toronto to a datacenter in Lithuania in 30 seconds" is worth a step-up, but not as session-identifying facts.

## 8. The session store

Every authenticated request, in a server-side session model, needs to look up the session record. That makes the session store a production dependency on the same hot path as your application's most important traffic.

The tradeoff matrix:

| Store | Strength | Weakness |
| --- | --- | --- |
| **Process memory** | Simple, fast, no extra system. | Breaks multi-instance deployments; sessions vanish on restart. Only usable for trivial single-process deployments. |
| **Redis (or similar cache)** | Sub-millisecond reads, natural TTL, the standard web-scale choice. | Operational dependency; failover behavior must be designed for. |
| **Relational database** | Strong durability, easy audit trails, transactionality with related data. | Higher latency; write pressure can become a problem on high-traffic apps. |
| **Hybrid (cache in front of DB)** | Cache absorbs read load; DB is the source of truth. | Invalidation gets complex; the staleness window has to be reasoned about. |

A typical session record:

```text
session_id_hash
user_id
tenant_id
created_at
last_seen_at
idle_expires_at
absolute_expires_at
revoked_at
auth_time
mfa_level
device_id
risk_state
session_version       -- for revoke-all flows
```

What matters more than the storage choice is the **failure mode**. The session store is on the critical path; eventually it will fail or slow down. What does the application do then?

For authentication, the default should be **fail closed**:

```text
If we cannot verify the session, the request is treated as unauthenticated.
```

That's a hard answer: it means a Redis outage takes down login-required traffic. But the alternative, accepting requests as authenticated when you can't actually verify them, is much worse. The blast radius is unlimited.

For *non-security* personalization, **graceful degradation** may be acceptable: show generic recommendations instead of personalized ones, defer "recent activity" display, etc. The principle is to fail closed for *authority* and to degrade for *experience*.

Whichever choice gets made, **name it explicitly in the design**. The worst pattern is "we never thought about it", which usually means "we accidentally fail open under some conditions and accidentally fail closed under others, and nobody can predict which."

## 9. Session revocation

A session that exists must be killable, quickly, for any of these reasons:

| Trigger | Why fast revocation matters |
| --- | --- |
| User clicks logout | The user has explicitly said "stop trusting this session." |
| Password changed | Any session that predates the change must die. |
| Account compromise detected | Every session for that user must die immediately, on every device. |
| Device loss | "Sign out of my phone" must take effect before someone unlocks it. |
| Admin disables user | The user's authority disappears at that moment, not on next renewal. |
| Tenant membership removed | The user no longer belongs to the tenant; ongoing sessions there must end. |
| Risk engine action | An anomaly score crossed a threshold; the system reacts proactively. |
| Legal or compliance lock | A regulator, court order, or compliance event requires immediate cut-off. |

The mechanisms divide into two flavors:

**Direct revocation**, modify the session record itself:

- Delete the record. (Hardest, simplest, most absolute.)
- Set `revoked_at`. (Keeps audit data; the next lookup rejects.)

**Indirect revocation**, change something the session is compared *against*:

- Maintain a per-user `session_version`. Every session stores the version it was created at. Bump the user's current version; every existing session now fails its version check on the next lookup.
- Same idea for tenant membership: `tenant_membership_version` lets you revoke every session that depended on a now-stale membership state.
- "Revoke all sessions for device X." Indexed by device id at the session-record level.
- "Revoke all sessions except current." A useful UX action; revokes everything except the one the user is currently using.

Version-based revocation is particularly powerful because it scales: bumping a single user-level counter invalidates *all* of that user's sessions in O(1), without enumerating them. The trade-off is that the check `session.user_version == user.current_session_version` has to happen on every authenticated request, which means the user record (or a cached version of it) needs to be hot.

The question worth asking:

> [!TIP]
> Ask: how long after revocation can an old session still be accepted by some part of the system? Name the worst-case stale window in the design, don't discover it during an incident.

If the session-store reads go through a cache, the answer is not zero. The cache TTL is the worst-case stale-trust window. Whether that's acceptable depends on what's being protected, for low-risk personalization, seconds of staleness are fine; for high-trust admin actions, the window needs to be near-zero, which usually means cache invalidation on revocation events or direct reads to the source of truth.

Either way: name the worst-case stale window in the design. Don't discover it during an incident.

## 10. Multi-device sessions

Showing users and administrators which sessions exist, on which devices, and giving them a way to end one, gets treated as polish. It is a security control.

When a user thinks "I might have left myself logged in somewhere," the recovery path runs through this UI. If the path doesn't exist, the user has no way to recover from a compromise short of changing their password, which is heavyweight, breaks every other device, and may not even fully evict the attacker if the system isn't disciplined about post-password-change session invalidation.

A good multi-device session view typically surfaces, per session:

- Device name (Chrome on macOS, Safari on iPhone, the official mobile app).
- Browser or app identifier and version.
- Approximate location (city / region, never a precise GPS coordinate).
- Last active time.
- Created time.
- Whether this is the *current* session, clearly marked.
- A "sign out" action for this single session.
- A "sign out everywhere else" action that revokes all except current.

For the security team, the same data, plus more, should be available:

- Audit events for session creation and revocation.
- Risk signals attached to each session (was it scored anomalous?).
- Impossible-travel detection where the product supports it.
- The source of the session (which IdP, which flow, which client).
- MFA status at session creation.
- IP / ASN history, with appropriate privacy safeguards.

This isn't UI polish for its own sake. It is the *operational interface* for recovering from a credential incident, the user's own self-service "kill switch" plus the security team's instrument panel. A system that can revoke a session in microseconds but gives no one the UI to *trigger* the revocation is missing the human half of incident response.

Sessions are the workhorse credential for human web users: a server-side record with a short, opaque, recoverable handle, delivered through a cookie with the right flags, defended against CSRF and XSS by layered controls, rotated at trust boundaries, bounded by idle and absolute expiry, looked up from a hot-path store with explicit failure modes, killable on demand through versioned revocation, and visible to users and admins through an honest multi-device UI.

The recurring shape is the same one the opening frame set up: the cookie is a narrow cryptographic-grade handle; the session record is the trust binding; and the per-action policy is the authorization decision. Sessions are simply that pattern applied to "a human signed in to a web app."

The next arc, **JWTs**, asks the obvious follow-up question: *if server-side sessions work this well, why do signed tokens like JWTs exist at all?*


## 11. Why JWTs exist if sessions already work

Server-side sessions, as the previous section laid out, are excellent when:

- One application owns the login.
- That application can cheaply ask its own session store what a browser cookie means.
- The session is meaningful to exactly that one application.

That model is perfect for a monolith, or for a web app that owns its session backend. It starts to strain the moment identity needs to cross a boundary, service, team, region, product, company, partner, that the session store doesn't naturally extend across.

With a classic session, the credential is *only* a handle:

```text
sid=sess_abc  ->  "ask the session service what this means"
```

If ten APIs, an API gateway, a mobile backend, and three partner services all need to make local authorization decisions, every one of them has to be able to call (and trust) that same session service on every request. That's an enormous coupling, operational, organizational, and architectural. And it scales badly: the session service becomes a critical-path dependency for *every* hop in *every* fleet.

JWTs were created for the other shape:

```text
token = signed envelope of claims
verifier checks the signature and the claims locally,
without calling back to the issuer
```

That isn't because sessions are bad. It's because sessions are a *local-memory* design, and distributed systems sometimes need *portable, verifiable statements*, facts that can be carried with the request and validated by anyone the issuer has shared a public key with.

The pressures that push a design from session-style to JWT-style:

| Pressure | Session-style answer | JWT-style answer | Price paid |
| --- | --- | --- | --- |
| Many resource servers | Every service calls the session/introspection service. | Services verify signed claims locally. | Revocation and claim freshness become harder. |
| Cross-team APIs | Teams share session infrastructure or trust a single gateway. | Teams trust the issuer's keys and the token contract. | Token validation discipline becomes critical. |
| Federation | Local session id means nothing outside the issuing app. | Issuer signs claims that other parties can verify. | Issuer, audience, and key trust have to be configured carefully. |
| Mobile and API clients | Cookies don't always fit API boundaries cleanly. | Access tokens travel in `Authorization: Bearer`. | Bearer-token theft becomes a major risk. |
| Edge / gateway enforcement | Gateway needs identity facts before app lookup. | Gateway validates the token and routes with the claims. | Gateway must handle key rotation and validation rules. |

The right mental model:

```text
Session id  =  opaque pointer to server-side state.
JWT         =  portable signed envelope of claims.
```

If every request goes to one web app, a server-side session is usually simpler, more revocable, and safer. If many independent verifiers need to trust the same issuer without calling the issuer on every request, a signed token becomes attractive.

This is the choice point: it isn't "sessions vs JWTs" as a religious war. It's "where does the verifier live, and what is it willing to pay to verify locally?"

## 12. Distribution versus revocation

JWTs made one thing dramatically easier:

```text
local verification without a central lookup on every request
```

They made another thing dramatically harder:

```text
changing your mind before the token expires
```

That asymmetry is the single most important thing to understand about JWTs, because nearly every "we had a JWT incident" story in the wild is some flavor of "we couldn't revoke fast enough."

With a session, revocation is straightforward:

```text
delete session record  ->  the very next request fails its lookup
```

With a self-contained JWT:

```text
the token remains cryptographically valid until exp,
unless the verifier consults extra state on every request
```

If the verifier doesn't consult extra state, then "I revoked your access" doesn't actually take effect until the token expires on its own. Short token lifetimes help (we'll see this pattern many times), but a 15-minute access token is still 15 minutes of authority an attacker can exercise after you tried to take it away.

That's why mature systems often combine both models rather than picking one:

```text
browser  ->  HttpOnly server-side session  (revocable, low latency for app)
backend  ->  short-lived access tokens     (for calling other APIs)
refresh tokens  ->  stored server-side or held under strong protection
```

The browser gets the revocable, ergonomic model. APIs get the portable, locally-verifiable model. Refresh tokens, which are long-lived by nature, get the strongest protection because they can mint new access tokens on demand.

So: JWTs weren't invented to replace sessions everywhere. They were invented to standardize a compact, signed envelope of claims that:

- Can be passed through HTTP-friendly channels (headers, URL fragments).
- Can be verified by any party who trusts the issuer's public key.
- Can carry arbitrary claims agreed between issuer and audience.
- Can optionally be encrypted when confidentiality of the claims matters.

That's a useful primitive. It just isn't a universal credential, and the revocation tradeoff is the line that decides which problem it actually fits.

## 13. Inside a JWT

To make all of this concrete, let's open a JWT up.

A server-side session says, in effect:

> Here is an opaque handle. Ask my session store what it means.

A JWT says:

> Here is an encoded envelope of claims. Verify its cryptographic protection and its claims before trusting it.

The wire format is three URL-safe Base64 segments joined by dots:

```text
base64url(header) . base64url(payload) . base64url(signature)
```

A representative header:

```json
{
  "typ": "JWT",
  "alg": "RS256",
  "kid": "2026-05-key-a"
}
```

A representative payload:

```json
{
  "iss": "https://idp.example.com",
  "sub": "user_123",
  "aud": "api://billing",
  "exp": 1770000000,
  "iat": 1769996400,
  "jti": "token-id-123",
  "scope": "invoices:read invoices:write"
}
```

The signature is computed over the exact bytes of `base64url(header) + "." + base64url(payload)`, the signing-input rule again, faithfully applied. Change a single byte of the header or payload, and the signature fails to verify.

Two things about this format are easy to get wrong:

**Base64url is encoding, not encryption.** Anyone holding a JWT can decode the header and payload trivially, paste it into a debugger, paste it into [jwt.io](https://jwt.io/), or just `base64url -d` from the command line. The signature protects *integrity*, not *secrecy*. If a claim is sensitive, it should not be in a signed-only JWT in plaintext. Use an encrypted JWT (JWE, covered next) or don't put the data there at all.

**The token tells the verifier nothing the verifier should trust *blindly*.** The `iss` claim says where the token claims to be from. The `alg` header says how it was signed. The `kid` header says which key was used. Every one of those is a *hint*, not a *fact*. The verifier must independently decide that the `iss` is a configured-trusted issuer, that the `alg` is an algorithm the verifier allows, and that the `kid` selects a key from a *trusted* key set, not from anywhere the token cares to point. (covered in more depth shortly, but worth flagging now)

Useful standard claims to know:

| Claim | Purpose |
| --- | --- |
| `iss` | Issuer, who signed the token. |
| `sub` | Subject, who the token is about. |
| `aud` | Audience, who is allowed to accept it. |
| `exp` | Expiration time (UNIX seconds). |
| `nbf` | Not-before time. Some flows set this. |
| `iat` | Issued-at time. |
| `jti` | A unique token id, useful for replay detection. |
| `scope` | OAuth scopes granted. |
| `azp` | Authorized party (for some OIDC profiles). |
| `nonce` | Anti-replay value bound to a login attempt. |

Anything beyond those is application-specific. Issuers and verifiers agree on the schema by contract.

## 14. JWT, JWS, and JWE

People say "JWT" loosely to mean three things that the standards keep separate. Pulling them apart pays off when you read RFCs, library docs, or other people's code.

| Thing | What it is |
| --- | --- |
| **JWT** | A *claims format*. A JSON object holding standard and custom claims. Just a data shape. |
| **JWS** | A *signed object format*. The thing that wraps some payload in a signature. |
| **JWE** | An *encrypted object format*. The thing that wraps some payload in encryption. |

The everyday "JWT" you see, three Base64 chunks separated by dots, signed but readable, is a JWT *carried inside* a JWS. The claims are the JWT; the signed envelope is the JWS. Almost all OAuth access tokens, OIDC ID tokens, and identity assertions in the wild are this combination.

A less common but legitimate shape is a JWT carried inside a JWE: an *encrypted* envelope, where only the intended recipient can decrypt and read the claims. Same JWT data shape inside; different protection.

The two protections answer different questions:

**Signed (JWS), not encrypted:**

```text
Verifiers can see all the claims.
Tampering is detectable.
Anyone with the public key can verify.
```

**Encrypted (JWE):**

```text
Only intended decryptors can read the claims.
Tampering is detectable.
Decryptors are a narrower set than verifiers.
```

The two can be combined, sign-then-encrypt, encrypt-then-sign, but in practice almost nobody does, because the operational overhead is high and the common need is signing. When privacy of the claims actually matters, the cleaner pattern is usually to put the sensitive data *out* of the token (in the server's own database) and use a token id to look it up.

The trap to avoid:

> [!WARNING]
> Do not rely on JWT opacity for confidentiality unless you are actually using encryption.

Anyone who can capture a signed JWT can read its claims. If a claim is in there, treat it as visible to whoever holds the token. That isn't a flaw of JWTs, it's a clear-eyed reading of what signing-vs-encryption mean.

## 15. JWT signing algorithms

Verifying a JWT signature is exactly the sign/verify primitive from earlier, applied to a specific signing input.

The signing input, fixed by the standard, is:

```text
base64url(header) + "." + base64url(payload)
```

For asymmetric algorithms (`RS256`, `ES256`, `EdDSA`):

```text
issuer private key    signs    signing_input  ->  signature
verifier public key   verifies signature over signing_input
```

For the symmetric `HS256`:

```text
HMAC(shared_secret, signing_input)
```

Both work. The wire format and the validation pipeline look almost identical. But they have different trust shapes, the same distinction as MACs versus signatures, and that difference reshapes who can mint tokens.

| Algorithm | Trust shape | Implication |
| --- | --- | --- |
| `HS256` (symmetric) | Verifier and producer hold the same secret. | Every verifier can also forge tokens. |
| `RS256` / `ES256` / `EdDSA` (asymmetric) | Verifier holds the public key; only the issuer holds the private key. | Verifiers can verify but not forge. |

For a single tightly-controlled service that mints and verifies its own tokens, `HS256` may be fine, the verifier is also legitimately the producer, so the shape isn't a problem.

For federation, multi-service verification, or anywhere the verifier population is large and the issuer population should be tiny, asymmetric signing is dramatically cleaner:

```text
identity provider  ->  keeps the private signing key
resource servers   ->  receive only the public verification keys
                  ->  can verify tokens
                  ->  cannot mint tokens
```

A compromise of one resource server doesn't allow that server to issue identity tokens for the whole organization. That's the MAC-versus-signature lesson, now operationalized for OAuth and OIDC.

There's a notorious failure mode worth naming here as a foreshadowing: **algorithm confusion**. If a verifier is configured to accept *whatever algorithm the token says it used*, an attacker can sign a token with `HS256` using the issuer's *public key* as the HMAC secret (since the public key is public), set `alg: HS256` in the header, and trick a misconfigured verifier into accepting it. Real libraries used to be vulnerable to exactly this; the fix is "the verifier, not the token, decides which algorithm is allowed." That's the first item in the validation-gate checklist coming up.

## 16. Validating a JWT

A valid signature on a JWT proves *only* that:

> [!IMPORTANT]
> A valid JWT signature proves, narrowly: some holder of the matching signing key produced this exact byte sequence.

That's necessary, but far from sufficient. The verifier still has to decide whether *this* token is acceptable for *this* purpose, right now, in this context. That decision is best designed as a *sequence of gates*, each one rejecting the token if it fails.

| Gate | What it checks | Common failure if skipped |
| --- | --- | --- |
| **Parse gate** | Parse the token safely. Reject malformed structure. Reject anything outside operational size limits. | Resource exhaustion, weird inputs reaching crypto code. |
| **Algorithm gate** | Accept only the algorithms this verifier explicitly configures. Never let the *token* choose. | Algorithm confusion: attacker sets `alg: HS256` and signs with the issuer's public key. |
| **Key gate** | Select the verification key only from a *trusted* key set tied to the configured issuer. Verify the signature *before* trusting any claim, including `iss`. | Attacker-controlled `jku` / `x5u` / embedded keys pointing at an attacker's JWKS. |
| **Issuer gate** | Require `iss` to be exactly the expected issuer. | Tokens minted by an unrelated issuer accepted as if they were yours. |
| **Audience gate** | Require `aud` to name *this* API / client. | Token minted for service A accepted by service B, "audience confusion." |
| **Time gate** | Enforce `exp`. Enforce `nbf` if present. Allow only bounded clock skew (typically a few minutes). | Expired tokens still working, or future-dated tokens accepted. |
| **Purpose gate** | Validate token *type* (ID token vs access token vs refresh token), profile, intended purpose. | ID token used as an access token, a classic OAuth misuse. |
| **Claim gate** | Validate `scope`, `roles`, or entitlements under your local policy. | Authorization smuggled into the token; verifier accepts whatever claims arrive. |
| **Login-flow gate** | Validate `nonce` and `azp` where the flow requires them. | Login replay; ID token from one login attempt accepted in another. |
| **Replay gate** | For replay-sensitive uses, track `jti` and reject reuse. | Captured token replayed indefinitely within its lifetime. |

The two failures that show up most often in incident reports:

**Algorithm confusion.** Verifier accepts an algorithm the application did not intend. Almost always because the verifier was passing `alg` from the token into the library instead of pinning it.

**Audience confusion.** Token minted for one service is accepted by another service that shares the same issuer. Almost always because `aud` was never checked, or was checked against a too-broad set.

The compressed rule:

> [!IMPORTANT]
> Signature first. Claims second. Purpose always.

A signature without a claim check is integrity for the wrong content. A claim check without a signature is trust without verification. A purpose check ties the validated, verified token to a *specific intended use*. All three matter. That last one, purpose, is where the next section reanchors this whole arc back to the opening frame.

## 17. What a JWT signature proves

Time to come back to the very start of this document. *"Here is the bank's public key"*, remember? Hand someone a public key, and they've learned almost nothing. They certainly haven't learned that the key belongs to the bank.

The same thing is true of JWTs, and almost every catastrophic JWT misuse is some flavor of forgetting it.

A JWT signature check proves a narrow, mechanical fact:

> [!IMPORTANT]
> A JWT signature check proves, narrowly: the token bytes were signed by the private key matching this public key, and the header and payload were not altered after signing.

That gives you integrity, and proof that someone holding the private key for this public key produced the token. It does **not**, by itself, give you any reason to *trust* the token.

The reason this is dangerous in practice is that JWTs come with a small built-in mechanism for telling you *which public key signed them*. The header carries a `kid` ("key id") and sometimes more aggressive hints like `jku` (a URL to a JWKS) or `x5u` (a URL to certificates) or even an embedded certificate. If a verifier blindly follows those hints, fetches a key from wherever the token says, then uses it to verify the signature, the attacker wins immediately:

```text
1. Attacker generates a new key pair.
2. Attacker mints a token signed with their new private key.
3. Attacker sets `jku` in the token header to a JWKS the attacker controls.
4. Verifier fetches the attacker's JWKS.
5. Verifier verifies the signature with the attacker's public key.
6. Signature is valid. Token is "authentic."
```

The token's signature is mathematically perfect. The verifier has *learned only* that the attacker controls the matching private key, which we already knew. The token has not become trustworthy.

This is the same bank-key trap, now in a JWT.

The correct trust direction is the opposite of "trust the token's hints":

```text
1. The verifier has a *configured* trusted issuer
   (configuration, not something in the token).
2. The verifier knows that issuer's trusted *discovery metadata*
   or pinned JWKS URI (configuration).
3. The verifier fetches the public key set from that trusted source.
4. The token's `kid` *selects* a key from that *trusted* key set.
5. The signature verifies against that key.
6. The token's claims are checked: iss matches the configured issuer,
   aud names this API, exp/nbf are in range, purpose fits.
```

Notice where trust *originates*: in *configuration*, not in the token. The token is allowed to point at a `kid` *within* a key set the verifier already trusts. It is not allowed to redirect the verifier to a different key set entirely.

So the wrong question to ask of a JWT is:

```text
Does some public key verify this token?
```

The right question is:

```text
Does a public key that *this verifier trusts for this issuer* verify this token,
and do the claims say the token was meant for *this* use?
```

This is the same lesson as certificates, restated for application tokens. A certificate chain binds a public key to a DNS name through a chain of pre-trusted CAs. JWT issuer configuration binds a public-key set to a token issuer through the verifier's pre-configured trust. The signature then proves *integrity* under that trusted key.

In one line:

> [!IMPORTANT]
> Signature verification gives integrity and proof of key possession. Issuer configuration gives identity binding. Claim validation gives purpose. All three are required; none substitutes for any other.

That separation maps cleanly back onto the opening frame:

- **Crypto proof** → the signature verifies.
- **Trust binding** → the key came from a trusted source for a configured issuer.
- **Policy decision** → the claims say this token is meant for this use, and the verifier's policy accepts it.

Get any one of those wrong and the verification is theater.

## 18. JWKS and key discovery

The standard way for an issuer to publish its public verification keys is a **JSON Web Key Set**, a JSON document containing one or more keys, each with a `kid`. A typical OIDC issuer serves it at a well-known URL:

```text
https://idp.example.com/.well-known/jwks.json
```

A representative JWKS, simplified:

```json
{
  "keys": [
    { "kid": "2026-05-key-a", "kty": "RSA", "alg": "RS256", "use": "sig", "n": "...", "e": "AQAB" },
    { "kid": "2026-04-key-z", "kty": "RSA", "alg": "RS256", "use": "sig", "n": "...", "e": "AQAB" }
  ]
}
```

The verifier reads the token's `kid`, finds the key with that id in the JWKS, and uses that key to verify the signature. Clean and standard.

But, sharpening the previous section's lesson, the verifier's trust path has to be:

```text
trusted issuer  (configured)
  ->  trusted discovery metadata for that issuer  (configured)
  ->  JWKS URI listed in that metadata
  ->  fetch the JWKS over HTTPS
  ->  pick the key matching the token's kid
```

Trust enters at the *first* line. Not from the token. Not from `jku`. Not from an embedded certificate.

The headers that are genuinely dangerous if accepted without strict allowlisting:

| Header | What it suggests | Why it's dangerous |
| --- | --- | --- |
| `jku` | A URL to fetch the JWKS from. | If the verifier follows it, the attacker chooses the key set. |
| `x5u` | A URL to fetch an X.509 cert from. | Same problem, attacker-controlled trust material. |
| `x5c` | An embedded X.509 certificate chain. | Same problem at the inline level. |
| `kid` pointing into an unknown key set | The `kid` could be matched across *all* known issuers if the verifier is sloppy. | The token might verify under a *different* issuer's key. |
| Token-provided issuer discovery from an unknown `iss` | Following `iss` blindly to discover an unknown issuer's keys. | Same trap: the verifier walks itself into the attacker's trust island. |

The safe posture is: **the verifier knows up front which issuers it trusts, and for each one, where its keys come from. The token may select *which* key from *that* trusted set, and nothing more.**

JWKS answers a narrow question:

```text
Which public key is this trusted issuer currently publishing for verification?
```

It does *not* answer:

```text
Should I trust this issuer in the first place?
```

That second question is configuration. It belongs in deployment, in the IaC, in the secret store, in the platform settings, not in the token.

## 19. JWKS rotation

Issuers rotate signing keys for the same reasons everyone rotates everything: keys age, sometimes leak, and routine rotation is the only way to make emergency rotation tolerable. Because JWTs are verified by parties the issuer does not directly control, rotation can't be instant, there's a *dance* between issuer and verifiers that has to be done in the right order.

The safe routine-rotation sequence:

```text
1. Issuer publishes the new public key in JWKS,
   alongside the old key.
2. Wait long enough for verifiers' JWKS caches to refresh
   so they see both keys.
3. Issuer starts signing new tokens with the new private key.
4. Issuer continues to keep the old public key in JWKS
   until the longest-lived token signed with the old key has expired.
5. Issuer removes the old public key from JWKS.
```

Every step matters because every step has a corresponding failure mode if you skip or reorder it.

| Failure | Cause |
| --- | --- |
| New tokens are rejected by verifiers | New private key used before the new public key has propagated to verifiers. |
| Still-valid old tokens are suddenly rejected | Old public key removed from JWKS before the last old token expired. |
| Verifiers miss the rotation entirely | Verifier JWKS cache TTL is longer than the rotation interval. |
| Verifiers hammer the JWKS endpoint | Verifier JWKS cache TTL is too short; an issuer outage cascades. |
| Wrong key gets selected | A new key reuses a previously-used `kid`. |
| Compromise window is too wide | "Normal" rotation overlap is too long to use during incident response. |

That last one is why issuers and verifiers should treat **emergency rotation** as a separate procedure from routine rotation, with its own playbook:

| Routine rotation | Emergency rotation |
| --- | --- |
| Long, well-tested overlap. | Immediate cessation of signing with the compromised key. |
| Tokens signed under the old key continue to be honored until their natural expiry. | Tokens signed under the compromised key are actively *rejected*, not just allowed to age out. |
| Cache TTLs are respected. | Cache invalidation is forced if possible. |
| No user-visible impact. | Sessions may be forced to refresh; refresh tokens may be revoked. |
| Quarterly cadence. | Triggered by an event, with a runbook. |

A verifier's JWKS caching strategy is itself a design decision. Too long, and rotations don't propagate. Too short, and a JWKS endpoint hiccup means every verifier in the world starts failing. The standard pattern is a moderately long TTL (minutes to tens of minutes) with a fast-refresh-on-unknown-`kid` behavior: if the verifier sees a `kid` it doesn't recognize, it refetches the JWKS *once*, even if the cache hasn't expired yet, and only then decides whether the key is unknown.

The question for any JWT design:

> [!TIP]
> For any JWT design, ask: if the issuer's signing key were known to be compromised right now, how fast can every verifier in the system stop honoring tokens signed with it, and what's the runbook?

If the answer is "the cache TTL plus the max token lifetime, and there's no runbook," the system has a rotation gap.

## 20. ID, access, and refresh tokens

OAuth and OIDC define several token types that look superficially similar, they're often all JWTs, they often come from the same issuer, they often arrive in the same flow, but they have very different intended audiences and very different risk profiles. Confusing them is a recurring source of bugs.

**ID token.** A login result. The OIDC identity provider authenticated a subject; the ID token tells the *client application* who that subject is and how the authentication happened. The audience is the **client**.

**Access token.** A capability to call a resource server / API. The OAuth authorization server says "this client has been granted these scopes to call this API on behalf of this user (or itself)." The audience is the **resource server**.

**Refresh token.** A long-lived credential the client holds to obtain *new* access tokens (and sometimes new ID tokens) without re-prompting the user. The audience is the **authorization server**.

Side by side:

| Token | Audience | Lifetime | Common risk | Validation rule |
| --- | --- | --- | --- | --- |
| **ID token** | The client app (relying party) | Short | Used as if it were an API token by mistake. | Validate as a login result. Map `(iss, sub)` to a local account. Do *not* present to APIs. |
| **Access token** | The resource server (API) | Short | Bearer replay; audience confusion across APIs. | Validate `iss`, `aud`, `exp`, scopes, purpose, signature, optional sender constraint. |
| **Refresh token** | The authorization server | Long | Long-lived account access if leaked. | Treat as a high-value secret. Protect strongly. Rotate on use where possible. |

The most common misuse pattern:

> [!WARNING]
> The most common misuse pattern is using the ID token as the access token for APIs.

This works often enough to lull developers into thinking it's fine. The ID token verifies. The API library is happy. But the ID token was minted *for the client*, not for the API. Its `aud` claim names the client. If the API isn't checking `aud`, it accepts the ID token. If the API *is* checking `aud`, the ID token is rightly rejected, which then prompts developers to disable `aud` checking, which then blows up audience separation everywhere.

The discipline:

- **Treat ID tokens as login results only.** Use them to derive `(iss, sub)` and create a local session or to make a "yes, this user is authenticated" decision. They are not API credentials.
- **Treat access tokens as API credentials only.** They are scoped, audience-bound, and short-lived. They go to the resource server identified in `aud`.
- **Treat refresh tokens as long-lived account-level secrets.** Store them with the strongest available protection. Rotate them where the platform supports it. Bind them to a sender (DPoP, mTLS) where the threat model justifies it.

The better design question, for any token in any flow, is not "is this a JWT?" but:

> [!TIP]
> For any token in any flow, ask: which kind of token is this, who is the intended consumer, where is it stored, how is it validated, and how does it die?

Answer those five for each token in a flow and the validation pipeline almost writes itself.

## 21. Opaque access tokens

One thing that's easy to assume, and useful to unlearn, is that "OAuth access token" means "JWT." It does not. OAuth as a specification is agnostic about token format. An access token can be:

**Opaque.** A high-entropy random string with no internal structure. The resource server has no way to verify it locally; it has to call an **introspection endpoint** (or a local gateway with a cached introspection result) to ask the authorization server what the token means right now.

```text
client    ->  Authorization: Bearer  q3J9b...random...
RS        ->  POST /introspect  token=q3J9b...random
auth srv  ->  { active: true, sub: ..., aud: ..., scope: ..., exp: ... }
```

**Self-contained (JWT).** A signed envelope of claims. The resource server can verify locally, with no per-request call to the authorization server.

```text
client    ->  Authorization: Bearer eyJ...JWT...
RS        ->  verify signature, claims, audience, scopes, locally
```

The tradeoff is the same one named earlier, for opaque versus self-contained tokens:

| Shape | Strength | Weakness |
| --- | --- | --- |
| **Opaque** | Central revocation and policy changes take effect *immediately*. Easy to make introspection return up-to-date claims. | Resource server depends on introspection availability and latency. |
| **JWT** | Local verification; lower per-request dependency on the auth server. | Revocation and claim freshness are *harder*; you're back in the JWT revocation problem. |

JWT access tokens win when resource servers are *separated from the authorization server by scale, organization, or latency*. Think: hundreds of microservices each verifying tokens for millions of requests per second; partner APIs that don't want a hard dependency on the authorization server; edge gateways that need to make local routing decisions on identity claims.

Opaque tokens win when *central control*, revocation, policy freshness, change-of-mind responsiveness, matters more than local verification. Think: high-value APIs where a single compromised session must be killable in real time; banking flows; admin APIs.

Neither is universally better. The choice depends on which property you can tolerate giving up.

A common hybrid: use **opaque tokens externally** (between clients and a gateway) and have the gateway exchange them for **short-lived JWTs internally** (between the gateway and downstream services). The external token is centrally revocable; the internal tokens are locally verifiable; the gateway's introspection cache absorbs the per-request load. You get both properties at the cost of one extra hop.

## 22. Stateless verification and its limits

The headline appeal of JWTs, repeated in every introductory blog post, is that verification is *stateless*:

```text
verify the signature
check the claims
accept the token until exp
```

No session lookup. No database query. No call to the authorization server. The resource server is "just a verifier."

That's true. Until you start writing down the things real systems need.

A short list of things that *change* in the real world before a token expires, and that *need to influence* whether the token continues to be honored:

- **Logout.** The user clicked "sign out." Their tokens should stop working.
- **User disablement.** An admin disabled the account. Same expectation.
- **Device loss.** "Remove this device from my account" should evict its tokens.
- **Tenant membership changes.** The user left an organization; their access there should end.
- **Scope changes.** The token granted `invoices:write` but the user's role no longer permits it.
- **Consent withdrawal.** The user revoked the third-party app's permission.
- **Key compromise.** The issuer's signing key was rotated under incident pressure; tokens signed under the old key should be rejected, not allowed to age out.
- **Replay detection.** A specific `jti` was used and should not be reused.
- **Refresh-token rotation events.** A replayed refresh token signals theft and should trigger a family-wide revocation.

Pure stateless JWT verification supports *none* of those reactively. Every one of them requires the verifier to consult *some* state.

The compensating patterns that real systems combine:

| Pattern | What it gives back | What it costs |
| --- | --- | --- |
| **Short-lived access tokens** (minutes) | A natural revocation window. | Frequent token refreshes; more load on the auth server. |
| **Refresh-token rotation** | Each refresh issues a new refresh token; replay of an old one signals theft and triggers revocation of the whole token family. | Client-side complexity; race conditions on parallel refreshes. |
| **Token introspection** | Per-request freshness; central revocation. | The dependency the JWT was trying to avoid is back, partially. |
| **Revocation lists** (e.g., a bloom filter of revoked `jti`s) | Targeted rejection of specific tokens. | Distribution and freshness of the list. |
| **Session-version claims** | A claim like `session_version`; bump the user's current version to invalidate all their tokens. | Verifier needs to fetch the current version, somewhere. |
| **User-version claims** | Same idea, scoped to the user account. | Same. |
| **Gateway-side token cache with invalidation** | Local verification on the hot path; central revocation through cache invalidation. | Cache invalidation is hard. |
| **Server-side browser session + backend-held tokens** | The browser only sees a revocable session id; tokens for downstream APIs live server-side. | Two systems instead of one. |

None of this is a contradiction in the JWT model. It is what we might call the **identity law of conservation of state**:

> [!IMPORTANT]
> If the real world can change before a token expires, some state, somewhere, has to represent that change. You can move the state around. You cannot eliminate it.

The honest design question is therefore not "stateful or stateless?" but: *which state do we keep, where does it live, what is its freshness window, and how much of the JWT's local-verification benefit are we keeping?* Different answers fit different systems. Pretending the answer is "no state" is what gets people in trouble.

## 23. Implementing JWT auth, step by step

The sections above are the why. Here is the how, a concrete build for issuing and verifying JWTs, with the decisions called out where they bite. We'll use asymmetric signing (`RS256` / `ES256`), because that's the shape that lets many services verify without being able to mint.

![A JWT: signed, readable, and only trustworthy after the gates](assets/sessions-and-jwts/jwt-anatomy-and-verification.svg)

**Step 0, pick a library, never hand-roll.** Use a maintained JOSE library: `jose` (Node), `PyJWT` or `authlib` (Python), `golang-jwt/jwt` or `go-jose` (Go), `jjwt` or `nimbus-jose-jwt` (Java). Hand-written base64url-and-signature code is where algorithm-confusion bugs are born.

**Step 1, issuer: generate a signing key pair and name it with a `kid`.**

```bash
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out idp-2026-06.key
openssl rsa -in idp-2026-06.key -pubout -out idp-2026-06.pub
# kid = "2026-06-key-a" , name the key now; you will rotate it later
```

The private key stays in the issuer's KMS/HSM. The public key goes into the JWKS (step 4).

**Step 2, issuer: mint a token.** Set the standard claims deliberately; do not dump your whole user object in:

```text
header  = { "alg": "RS256", "typ": "JWT", "kid": "2026-06-key-a" }
payload = {
  "iss":   "https://idp.example.com",    # who signed it
  "sub":   "user_8f3a",                  # who it is about
  "aud":   "api://billing",              # who may accept it
  "iat":   now,
  "exp":   now + 900,                    # 15 minutes, keep it short
  "scope": "invoices:read invoices:write"
}
token = sign(header, payload, idp_private_key)   # the library does base64url + signature
```

That produces the three-dot string in the diagram. Here is the real token from minting the payload above, split into its three segments (it is one line with no spaces on the wire). The header and payload are exact and decode in the clear for anyone, which is why nothing secret goes inside; the signature is truncated for length:

```text
header  .  eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCIsImtpZCI6IjIwMjYtMDYta2V5LWEifQ
payload .  eyJpc3MiOiJodHRwczovL2lkcC5leGFtcGxlLmNvbSIsInN1YiI6InVzZXJfOGYz
           YSIsImF1ZCI6ImFwaTovL2JpbGxpbmciLCJpYXQiOjE3ODEyMDAwMDAsImV4cCI6
           MTc4MTIwMzYwMCwic2NvcGUiOiJpbnZvaWNlczpyZWFkIGludm9pY2VzOndyaXRl
           In0
sig     .  nB0jWrbpaCUntvcMpc2ZPBNlvUPpOr4619zEYuzZTIf4d1LmPZSYqYxdLlIIFsB1G…
```

Decode that payload (base64url) and you get exactly the claims from Step 2, `scope` included, confirming the point that a signed JWT hides nothing:

```text
$ echo '<payload-segment>' | base64 -d
{"iss":"https://idp.example.com","sub":"user_8f3a","aud":"api://billing",
 "iat":1781200000,"exp":1781203600,"scope":"invoices:read invoices:write"}
```

**Step 3, verifier: run the gate pipeline.** This is the diagram's right column, in code shape. The order matters and the allowlists are non-negotiable:

```text
verify(token):
  parts  = split(token, ".")                  # parse gate: reject if not 3 parts / too big
  header = decode(parts[0])

  assert header.alg in {"RS256","ES256"}      # ALG GATE: you decide, not the token
  key = jwks_cache.get(iss="https://idp.example.com", kid=header.kid)   # KEY GATE
  assert verify_sig(key, parts[0]+"."+parts[1], parts[2])               # SIG GATE

  claims = decode(parts[1])
  assert claims.iss == "https://idp.example.com"   # ISSUER GATE
  assert "api://billing" in claims.aud             # AUDIENCE GATE
  assert now < claims.exp + skew                   # TIME GATE
  assert claims.typ_is_access_token                # PURPOSE GATE
  enforce_scopes(claims.scope, requested_action)   # CLAIM GATE
  return build_context(claims)                      # sub, tenant, scope, ...
```

Two failures cause most real incidents, and both are visible here:

- **Algorithm confusion.** If you pass `header.alg` straight into the library instead of pinning an allowlist, an attacker sets `alg: HS256` and signs with your *public* key (which is public). Pin the algorithm.
- **Audience confusion.** If you skip the audience gate, a token minted for `api://billing` gets accepted by `api://payments`. Always require `aud` to name *this* API.

**Step 4, issuer: publish a JWKS endpoint.** Verifiers fetch public keys from a URL you control, never from the token:

```text
GET https://idp.example.com/.well-known/jwks.json
{
  "keys": [
    { "kid": "2026-06-key-a", "kty": "RSA", "use": "sig", "alg": "RS256", "n": "...", "e": "AQAB" }
  ]
}
```

Verifiers cache this (minutes, with a one-shot refetch on an unknown `kid`). The trust direction is the whole game: the verifier is *configured* to trust `https://idp.example.com`, fetches *that* issuer's JWKS, and lets the token's `kid` only *select* a key from within it. It never follows a `jku` / `x5u` / `x5c` hint from the token.

**Step 5, plan rotation and revocation before you ship.** Add the new key to the JWKS, wait for caches to refresh, *then* start signing with it; keep the old public key until the last token it signed has expired. And decide your revocation story up front: keep `exp` short, use refresh-token rotation, and add a `jti` or `session_version` check if you must kill specific tokens early.

A minimal but honest checklist for "we use JWTs":

| Item | Done means |
| --- | --- |
| Asymmetric signing (`RS256` / `ES256`) | Verifiers can verify, not mint. |
| Algorithm allowlist on the verifier | No algorithm confusion. |
| `iss` + `aud` + `exp` + purpose checked | No issuer / audience / expiry / type confusion. |
| JWKS served, keys selected by `kid` from config | Trust flows from configuration, not the token. |
| Short lifetimes + a revocation plan | A leaked token dies soon, or can be killed. |

That's the practical core. Everything else in this arc, opaque vs JWT, DPoP binding, and especially *where a browser keeps the token*, is a refinement of these five steps.

## 24. Token storage in the browser

When a browser becomes the holder of a token, an OAuth access token, an ID token, a refresh token, *where in the browser to put it* becomes a decision with major security consequences. Every option is a tradeoff; no option is "obviously right." The trap is choosing by convenience.

| Storage | Strength | Weakness |
| --- | --- | --- |
| `HttpOnly` `Secure` `SameSite` cookie | Not directly readable from JS; persistent across reloads; well-understood semantics. | CSRF must be designed for. |
| Memory only (in-page JS variable) | Lost on reload, so the theft window is narrowed. | XSS can still grab it while the page is loaded; bad UX (lost session on refresh). |
| `localStorage` | Survives reload; trivial API. | Trivially stolen by XSS. |
| `sessionStorage` | Lifetime narrower (per-tab). | Still trivially stolen by XSS. |
| `IndexedDB` | Async, holds more data. | Still trivially stolen by XSS. |

For most browser applications, the architecture with the smallest surface and the most disciplined boundaries is what's often called a **Backend-for-Frontend (BFF)**:

```text
1. The browser uses OIDC login through a backend the team owns.
2. The backend validates the ID token and any tokens it received.
3. The backend creates an HttpOnly Secure SameSite session cookie
   and sends it to the browser.
4. The browser holds only a local session id, no API tokens visible to JS.
5. When the browser calls APIs, it calls *the backend*, which forwards
   the call to the real API using the access token it holds server-side.
6. If refresh tokens are involved, they live on the backend, never in the browser.
```

This pattern gives you a clean separation: the browser carries only the cookie session id, with all the session properties covered earlier, and the tokens live where they're hardest to steal, server-side, behind the BFF.

Pure SPAs (no backend of their own) can use OIDC too, but they have to take a much more disciplined posture:

- **Authorization Code with PKCE** as the login flow. Never implicit flow.
- **Short-lived access tokens** so leakage windows stay small.
- **Refresh-token rotation** if refresh tokens are issued at all to a public client.
- **Strict redirect URI allowlisting** at the authorization server.
- **A strong Content Security Policy** to make XSS hard in the first place.
- **Dependency hygiene**, `npm install` is a supply-chain choice; a compromised dependency is a credential theft.
- **Realistic XSS risk management** as ongoing engineering, not a one-time pass.
- **Clear logout semantics** that actively revoke server-side state, not just clear client storage.

The rule that ties this to everything else in the JWT arc:

> [!IMPORTANT]
> Don't choose token storage by convenience. Choose by theft model, replay model, revocation model, and UX tradeoff.

`localStorage` is convenient. So is "just use the same cookie for everything." Both feel pragmatic. Both lose to a single CSP gap, a single XSS payload, or a single supply-chain compromise, and the loss is not "one user has a bad day" but "every token on every active browser, for the duration of XSS or until rotation."

JWTs are a powerful primitive, portable, locally verifiable, standardized, and they cost real discipline to use correctly: tight validation pipelines, trust direction that flows from configuration and not from tokens, careful JWKS rotation, strict token-type separation, an honest acknowledgment that "stateless" is a lie at scale, and especially careful handling of where browser-held tokens live.

The arc that follows, **federation**, answers the question OIDC really exists to answer: how can an application trust a login that some *other* identity system performed?

## 25. Quick Reference

```text
a session is
  server-side state + a meaningless high-entropy handle in a cookie
  revocation is a DELETE. that is the whole advantage

cookie flags, all of them, every time
  HttpOnly    JavaScript cannot read it, so XSS cannot exfiltrate it
  Secure      HTTPS only
  SameSite    Lax by default, Strict where you can, None only with a reason
  Path, Domain, and a short Max-Age

the two attacks
  XSS   runs as your page. HttpOnly stops theft, not use. CSP is the real defence
  CSRF  forges a request from another origin. SameSite + a token stops it

always rotate the session id on privilege change
  login, step-up auth, role change. otherwise session fixation works

expiry needs both
  idle (drop after quiet) and absolute (drop regardless)

a JWT is
  header.payload.signature, base64url, SIGNED NOT ENCRYPTED
  anyone can read the payload. put nothing secret in it

the trade
  session  stateful, instantly revocable, one lookup per request
  JWT      stateless, verifiable anywhere, revocable only by waiting for exp

validating a JWT, in order, no exceptions
  alg from YOUR config, never from the header   (alg=none and alg confusion)
  signature against the right key by kid
  iss, aud, exp, nbf, and iat if you use it
  then, and only then, the claims

key rotation
  publish both keys in the JWKS before you sign with the new one
  cache the JWKS, refresh on unknown kid, rate-limit that refresh

token types
  id token      for your application. who the user is. never sent to an API
  access token  for the API. what the bearer may do
  refresh token long-lived, rotate on use, detect reuse

in the browser
  tokens in localStorage are readable by any XSS. prefer a cookie-backed session
  that the server exchanges for tokens
```

## 26. Related Notes

- [Public-Key Cryptography](01-public-key-cryptography.md): why `HS256` lets every verifier mint tokens and `RS256` does not.
- [API Keys and Request Signing](03-api-keys-and-request-signing.md): the same credential question for machines.
- [OAuth, OIDC, and SAML](05-oauth-oidc-and-saml.md): where these tokens come from when somebody else performs the login.
- [SSO in Production](06-sso-in-production.md): what logout means once a session and an identity provider disagree.
