# Sessions and Cookies

A user signs in to `app.example.com` on Monday morning and is still signed in that evening, across five tabs on a laptop and two more on a desktop at home. HTTP gives you none of that. Each request arrives on its own with no memory of the one before it, so something has to tell the server who the caller is every single time.

The cheapest way to tell it is to send the password again on every request. That works, and it is where this note starts. It also burns roughly 1,200 CPU cores at 8,000 signed-in users, because verifying a human-chosen password has to be slow on purpose, and it leaves you no way to end a single login: the only lever is changing the password, which ends every login that person has.

So you record the login once on the server, hand the browser a random string that points at that record, and let the browser attach the string to each request by itself. Ending a login is now one write. The browser is also now carrying a credential that any script on the page can use, that other sites can make it send, and that keeps working on a machine its owner walked away from.

![What the browser carries, and what the server remembers](assets/sessions-and-cookies/01-the-finished-design.svg)

The string on the left means nothing on its own. Everything that decides anything sits on the right, which is what makes the design recoverable: one write on the server turns that string into garbage everywhere it has been copied.

This note builds the record and its cookie, then works through each consequence of handing a browser something that travels automatically: which requests it should be narrowed to, what to do about requests the user never made, what a script on your own page can do with it, when the handle has to change, the two clocks that end it, and what happens on the day the store holding it is unreachable.

## 1. The password on every request

Start with the design that remembers nothing at all. The browser keeps the password and sends it on every request, and the server verifies it every time.

![The password on every request](assets/sessions-and-cookies/02-resend-the-password.svg)

```http
GET /invoices HTTP/1.1
Host: app.example.com
Authorization: Basic dXNlcl84ZjNhOmh1bnRlcjI=
```

The base64 is encoding, not encryption; `user_8f3a:hunter2` comes straight back out. The server runs argon2 over the password, compares it against the stored digest, and serves the page. Every request is correctly authenticated, and the design is complete in one line of server code.

Something real happened at the start: a human proved who they were. That event has a subject, a time, and a strength, and it is worth naming now because every later section carries it:

```text
subject        user_8f3a
tenant         acme
auth_time      2026-10-29T07:12:00Z
auth_strength  password + phishing-resistant MFA
```

Three costs follow from repeating the proof rather than remembering it.

The password is handled on every request, so every surface named in [API Keys and Request Signing](03-api-keys-and-request-signing.md) section 6 is now a password leak path rather than a key leak path. The difference matters because a user reuses a password across sites and an API key is used in one place.

Nothing can end the login. There is no record to delete, so stopping one browser means changing the password, which stops every browser the person owns and every integration that held it.

And the verification is deliberately slow. Argon2 costs tens of milliseconds by design, because the input is a human-chosen secret:

```text
3 requests/second/user x 8,000 signed-in users = 24,000 verifications/second
at 50 ms each -> 1,200 CPU-seconds per second, about 1,200 cores
```

> [!NOTE]
> Nothing above is specific to passwords. The same three costs apply if the initial proof was a passkey, a magic link, or a federated login, because the problem is the repetition rather than the factor.

<details><summary>A reviewer suggests caching the argon2 result in memory, keyed by the password digest, to fix the 1,200 cores. What has that become?</summary>A session, built accidentally and badly. There is now server-side state keyed by something derived from the credential, with no expiry, no revocation, and a key that is a function of the password rather than a random value. The next three sections build the same thing deliberately: a random key with no relationship to the credential, a record with explicit lifetimes, and a way to delete it.</details>

<details><summary>The user changes their password on their laptop. What happens to their phone, under this design?</summary>The phone's next request fails, because it is sending the old password. That is the correct outcome and it arrives for the wrong reason: the design has no concept of ending a login, so it ends every login as a side effect of the credential changing. Section 11 keeps the behaviour, "every session that predates a password change is dead", and makes it a deliberate rule rather than an accident.</details>

Both problems come from the same thing: the credential is being re-proved instead of remembered. You need to end one login without touching the password, and to make the per-request check cheap. Remembering the login gives you both.

## 2. A random handle to a server-side record

Verify the password once, write down that it happened, and give the browser a pointer to what you wrote down. The pointer means nothing by itself, which is the property everything else here rests on.

![A random handle on the client, the meaning on the server](assets/sessions-and-cookies/03-handle-and-record.svg)

A **session** is the server-side record. The string the browser holds is a **session id**, and it is a handle and nothing else. The login form is not the session, and the cookie in section 3 is not the session.

```text
session_id_hash      sha256(9f3c2a7e41b8d05c6ea93f17...)
user_id              user_8f3a
tenant_id            acme
auth_time            2026-10-29T07:12:00Z
auth_strength        password + phishing-resistant MFA
created_at           2026-10-29T07:12:00Z
last_seen_at         2026-10-29T09:41:17Z
```

The rules for the id are short and they are all about it carrying no information:

| Rule | Why |
| --- | --- |
| generated by a CSPRNG | a counter or a timestamp is predictable from another session's id |
| opaque | it encodes no `user_id`, no role, no tenant, so there is nothing to tamper with |
| at least 64 bits of entropy, 128 bits of length in practice | [OWASP's floor](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) is 64 bits; the extra length is headroom for a generator that is not ideal |
| hashed in storage | a read of the table yields digests, not live handles |

The hash is a plain SHA-256 with no salt, because the input is already 128 random bits. Lookup still works: the server hashes what arrived and reads by the digest. This is the same argument as the API key verifier, for the same reason. A `sessions` table that stores ids in the clear hands an attacker a list of live logins; one that stores `sha256(id)` hands them digests they cannot present, and that single line of the schema is the whole difference.

> [!IMPORTANT]
> The asymmetry is the design. A stolen handle grants access until the record is invalidated, and invalidating the record makes every copy of that handle useless at once. That recoverability is what distinguishes a session id from a credential that carries its own authority, which is [JWTs](05-jwts.md).

<details><summary>A team encodes the user id in the session id as user_8f3a.9f3c2a7e..., arguing that it makes sharded lookup easier. What did they give up?</summary>Opacity, and with it two things. An attacker now learns a valid internal user id from any captured session id, which is useful for enumeration and for support-desk social engineering. And the server is tempted to read the user id from the handle rather than from the record, which turns a tamper-proof field into an attacker-supplied one. Shard on a hash of the id instead; the routing works and the handle still says nothing.</details>

<details><summary>How many session ids would an attacker have to guess, at 100,000 guesses per second, to land on one of 8,000 live 128-bit sessions?</summary>The live sessions occupy 8,000 of 2^128 values, so a guess hits with probability 8,000 / 2^128, about 2.4 x 10^-35. At 100,000 guesses per second that is roughly 10^22 years for an even chance. Enumeration is not the threat, which is why the length is the easy part and sections 4 to 10 are the hard part.</details>

None of this helps until something actually carries the handle. Every request from every tab has to attach it, and application code in a page has no reliable way to make the browser do that on its own.

## 3. A cookie carries the handle

A handle the application has to attach by hand is a handle that'll get forgotten on some code path. Set it as a cookie and the browser attaches it for you, on every request it considers close enough to the origin that issued it.

![The cookie carries the handle without the application doing anything](assets/sessions-and-cookies/04-the-cookie.svg)

```http
Set-Cookie: __Host-sid=9f3c2a7e41b8d05c6ea93f17; Path=/; HttpOnly; Secure; SameSite=Lax
```

From then on every request the browser considers close enough to the issuing origin carries `Cookie: __Host-sid=...`, across tabs, across page loads, and after the browser restarts. No application code attaches it. That automatic attachment is the entire reason cookies are used for this, and section 5 is the bill for it.

The per-request work:

```text
1. read the __Host-sid cookie; absent means unauthenticated
2. hash it and look the record up by the digest
3. reject if missing, revoked, or past either expiry
4. load user and tenant into the request context
5. check auth strength against what this request is asking to do
6. push idle expiry forward if policy says to
```

The cookie's proof is narrow, and the four things it does not prove each drive a later section:

| It does not prove | Because | Addressed in |
| --- | --- | --- |
| the person is still at the keyboard | they may have walked away from a shared machine | section 8 |
| they intended this request | another site may have caused the browser to send it | section 5 |
| their account is still in the state it was at login | an admin may have disabled them since | section 10 |
| their login MFA is strong enough for this action | login MFA was for starting the session, not for a transfer | section 8 |

> [!IMPORTANT]
> A session cookie proves one thing: this request carried a currently accepted session id. Every further claim is the application's to establish.

<details><summary>A single-page app fetches /api/invoices with fetch(). Does the cookie get attached?</summary>Only if the request is same-origin, or if it is cross-origin and the call sets `credentials: "include"` while the server sends the matching CORS headers. The default for cross-origin `fetch` is to omit credentials, which is a frequent cause of "it works in the browser address bar and not in the app". Keeping the API on the same origin as the page avoids the question entirely and removes the need for `SameSite=None`, which section 4 covers.</details>

<details><summary>Step 6 pushes idle expiry forward. At 24,000 requests per second, what does that cost, and how do you avoid it?</summary>A write per request, so 24,000 writes per second against a store sized for reads. Write only when the stored `idle_expires_at` is more than some threshold out of date, 60 seconds say: each session then writes at most once a minute, so 8,000 sessions produce about 130 writes per second instead of 24,000. The cost is that idle expiry is now accurate to within that threshold, which is fine when the window is 30 minutes.</details>

Automatic attachment is indiscriminate by default. As set above the cookie travels to every subdomain, over plain HTTP, into any script on the page, and on requests that another site caused the browser to make. Each of those is narrowed by an attribute.

## 4. Cookie attributes narrow where it goes

Each attribute on that `Set-Cookie` line removes a class of requests that would otherwise carry the handle. Read them as a list of the ways a cookie travels further than you meant it to.

![Each attribute narrows where the browser will send the handle](assets/sessions-and-cookies/05-cookie-flags.svg)

| Attribute | What it means | Where it bites |
| --- | --- | --- |
| `HttpOnly` | `document.cookie` cannot read it | removes one XSS exfiltration path; section 6 is everything it does not remove |
| `Secure` | sent over HTTPS only | a downgrade to plain HTTP cannot collect it |
| `SameSite=Lax` | withheld on most cross-site subrequests, sent on top-level navigation | removes a large class of section 5 without breaking a link from an email |
| `SameSite=Strict` | withheld on cross-site top-level navigation too | breaks login-after-link, deep links, and federation callbacks |
| `SameSite=None` | sent cross-site, and must be paired with `Secure` | required for deliberate cross-site auth, and a quiet disaster when set by accident |
| `Path=/` | attached only under this path prefix | a cookie scoped to `/admin` is reachable from less of the application |
| `Domain` unset | sticks to the exact issuing host | setting it to `example.com` sends the cookie to every subdomain, including whichever one marketing spun up |

### The `__Host-` prefix

A cookie whose name starts with `__Host-` is rejected by the browser unless it is `Secure`, has no `Domain` attribute, and has `Path=/`. The name is the enforcement, so a misconfiguration fails loudly at `Set-Cookie` time rather than becoming a quiet widening of scope that nobody notices for a year. In return the cookie is bound to exactly this host, and no other host or path could have planted it, which matters for section 7.

`__Secure-` is the weaker sibling: it requires only `Secure`, and permits `Domain` and any `Path`.

Both prefixes come from the cookie specification, which is still [an Internet-Draft](https://httpwg.org/http-extensions/draft-ietf-httpbis-rfc6265bis.html) obsoleting RFC 6265. The same document sets the limits worth knowing:

```text
cookie name + value        at most 4,096 octets, or the browser ignores the cookie
one attribute value        at most 1,024 octets, or that attribute is ignored
lifetime                   should not exceed 400 days
```

A 128-bit session id is 32 hex characters, so the 4,096-octet cap is irrelevant here. It becomes relevant the moment somebody proposes putting a token in a cookie, which [JWTs](05-jwts.md) section 10 returns to.

> [!WARNING]
> `SameSite` is a browser-side control, so it is a defence you do not operate. An old browser, an embedded webview, or a client that is not a browser at all applies none of it, which is why section 5 adds a server-side check rather than relying on `Lax`.

<details><summary>Your session cookie is set with Domain=example.com so it works on both app.example.com and www.example.com. What did that cost?</summary>Every subdomain of `example.com` now receives the session id on every request, including `blog.example.com` running a CMS somebody else patches, `status.example.com` from a vendor, and any hostname an attacker can get pointed at infrastructure you do not control. One XSS or one takeover on the least important subdomain reads the handle for the most important one. Issue a separate cookie per host, or put the two apps on one host.</details>

<details><summary>The login flow returns from an identity provider by POSTing to your callback, and the session cookie set before the redirect is missing on arrival. Which attribute is it?</summary>`SameSite=Strict`, which withholds the cookie on a cross-site top-level navigation, including the POST back from the provider. `Lax` sends it on a top-level navigation but not on a cross-site POST, so a provider that uses form POST, as SAML does, needs a separate short-lived cookie set with `SameSite=None; Secure` for the login attempt itself, while the session cookie stays `Lax`. [OAuth, OIDC, and SAML](06-oauth-oidc-and-saml.md) covers what that cookie holds.</details>

`SameSite` is the browser's half of the problem, and it has gaps. A request the user never made can still be same-site enough to carry the cookie, and a client that ignores `SameSite` altogether carries it regardless. In both cases the cookie arrives and the server cannot tell the request apart from a real one, so the server needs a check of its own.

## 5. A request the user never made

The browser attaches the cookie because of where the request is going, never because of where it came from. So a request that some other site caused looks exactly like one the user meant to make, and the server has to establish the difference itself.

![A request the user never made, carrying the user's cookie](assets/sessions-and-cookies/06-csrf.svg)

**Cross-Site Request Forgery** is the attack the figure walks through: an attacker-controlled page causes the browser to issue a request to `app.example.com`, the browser attaches `__Host-sid` because that is what cookies do, and every check in section 3 passes. The attacker never read the cookie. They triggered its use.

```html
<!-- on a page the user opened in another tab -->
<form action="https://app.example.com/transfer" method="POST" id="f">
  <input name="to" value="attacker"><input name="amount" value="1000">
</form>
<script>document.getElementById('f').submit()</script>
```

The defences are layered, and a real system runs several:

| Defence | What it does | What it misses |
| --- | --- | --- |
| `SameSite=Lax` or `Strict` | the browser withholds the cookie on most cross-site subrequests | anything that ignores `SameSite`, and same-site attacks from a subdomain |
| a CSRF token on state-changing forms | the page is given a per-session secret the request must echo; a cross-origin attacker cannot read it | nothing, once XSS can read the page, which is section 6 |
| an `Origin` or `Referer` check on writes | reject when the origin is not one you expect | requests with no `Origin`, which a server should also reject |
| no state change on `GET` | the attack above needs a self-submitting form because an image tag can only `GET` | writes that are already `POST` |
| re-authentication on high-risk actions | a transfer, a role change or an account deletion asks for proof then and there | nothing; it is the strongest of these and the most expensive in friction |
| idempotency keys on sensitive writes | a duplicate, whether a replay or a genuine retry, produces one outcome | the first request, which still happens |

The token and the `Origin` check are the two that belong on every write, because they are server-side. A **CSRF token** is a value your page was given and an attacker's page was not, echoed in a header or a hidden field and compared against the session. The same-origin policy is what makes it work: the attacker can cause a request but cannot read your page to learn the value.

> [!NOTE]
> The automatic attachment of cookies is the feature of section 3 and the vulnerability of this one. Moving the handle somewhere the application attaches by hand removes CSRF and makes section 6 worse, which is the trade the next section prices.

<details><summary>A team concludes that SameSite=Lax has made CSRF tokens unnecessary and removes them. Name two ways that is wrong.</summary>First, `Lax` still sends the cookie on a cross-site top-level navigation, so a `GET` that changes state, or a `POST` the browser treats as a navigation in some versions, still carries it. Second, `SameSite` is same-site, not same-origin: a cookie set without `Domain` is still sent on requests from `blog.example.com`, so one compromised subdomain defeats it entirely. The token is checked by your server, which is why it survives both.</details>

<details><summary>Your API is called by a mobile app that attaches the session id in an Authorization header rather than a cookie. Does it need CSRF protection?</summary>No, and the reason is worth being precise about: CSRF exists because the browser attaches the credential automatically. A header the client sets by hand is never attached by the browser on someone else's behalf, so there is no forged request to defend against. The same reasoning is why a pure-header API gives up on cookies and takes on the token-storage problem instead, which section 6 and [JWTs](05-jwts.md) section 10 cover.</details>

Every defence so far assumes the hostile request comes from somewhere else. A script running on your own page has the cookie's authority without ever reading the cookie, and it can read the CSRF token out of the DOM as easily as your own code can.

## 6. A script on your own page

`HttpOnly` keeps a script from reading the cookie. It doesn't keep a script from using it, so the thing to design for is code running on your page with the user's full authority.

![What HttpOnly stops, and what it leaves untouched](assets/sessions-and-cookies/07-xss.svg)

`HttpOnly` stops `document.cookie` from returning the handle, so the attacker cannot copy it out and use the session later from their own machine. That is real and worth having. It stops nothing else:

| A script on the page can still | Because |
| --- | --- |
| issue authenticated requests | the browser attaches the cookie to its `fetch` calls like any other |
| read the responses | same-origin, so the whole account is readable |
| change state | email, password, MFA recovery and linked devices are all just requests |
| read the CSRF token out of the DOM | it was rendered into the page for the legitimate code to use |
| start a token refresh and capture the result | it is running inside the code that would have done so |

So `HttpOnly` reduces exfiltration of the credential and does nothing about abuse of it while the page is open. With a cookie that is `HttpOnly`, `Secure` and `SameSite=Lax`, an attacker who lands XSS gets everything the user can do, for as long as the compromise lasts, and does not get a portable copy of the session to use later from somewhere else.

The controls that act on that assumption:

| Control | What it gives you |
| --- | --- |
| a strict Content Security Policy | no inline script, no `eval`, an allowlist of sources; this is what makes XSS hard to land at all |
| treating user strings as data | framework escaping everywhere, and an audit of every `innerHTML` and its equivalents |
| an allowlist sanitizer for authored HTML | when users genuinely write markup, permit known-safe tags rather than denying known-bad ones |
| step-up authentication on high-risk actions | a transfer or an MFA change requires fresh proof at the moment of the action, which a script cannot supply |
| binding sensitive actions to `auth_time` | a session from this morning does not authorize a wire transfer; require MFA within the last few minutes |

The last two are the only ones on the list that still work after the script is running, which is why they belong on anything with real consequences.

### The storage trade, priced

The alternative to a cookie is holding the handle in JavaScript and attaching it by hand:

| Where | Strength | Weakness |
| --- | --- | --- |
| `HttpOnly Secure SameSite` cookie | not readable from script; survives a reload; the browser attaches it | CSRF has to be designed for |
| an in-memory variable | not persisted, so the theft window is one page lifetime | lost on reload, and a script still uses it while the page is open |
| `localStorage` | survives a reload, trivial to use | read by any script that runs on the page |
| `sessionStorage` | per-tab lifetime, so slightly narrower | read by any script that runs on the page |
| `IndexedDB` | async, holds more | read by any script that runs on the page |

There is no browser store that a script on the page cannot reach. Moving the handle out of a cookie converts CSRF into a worse version of XSS, because the credential becomes portable: the attacker takes it and uses it later from anywhere, which is exactly what `HttpOnly` denied them.

> [!IMPORTANT]
> For a browser session the cookie plus explicit CSRF defences plus a strict CSP is the shape where a compromise of any single piece is still recoverable. Choosing storage by convenience is how both halves get lost at once.

<details><summary>XSS lands on your page and the session is HttpOnly. The attacker wants persistence beyond the page load. What do they do, and which control stops it?</summary>They use the session they already have to change something durable: add their own email as a recovery address, register a new MFA factor, create an API key, or add a linked identity. None of that needs the cookie's value. Step-up authentication on exactly those actions is the control, because it demands a factor the script cannot produce. Notifying the user on each of those changes is the second layer, since it turns a silent takeover into one the user can report.</details>

<details><summary>A CSRF token is rendered into the page and also set in a cookie, and the server compares the two. Does XSS defeat it?</summary>Yes, trivially: the script reads the token from the page and sends it. That pattern, double-submit, is a defence against CSRF and was never a defence against XSS, and the distinction matters because the two get conflated in reviews. Double-submit is also weaker than a server-stored token when a subdomain can write cookies on the parent domain, which is another reason for `__Host-` from section 4.</details>

There is one more problem that none of this touches, and it predates the login. If the browser carries the same handle after signing in that it carried before, then anyone who knew the old value is now sitting inside an authenticated session.

## 7. A fresh handle when trust changes

Any moment when a session gains authority is a moment when the old handle has to stop working. Issue a new id, move the state to it, and drop the old one.

![Rotating the id at the moment trust changes](assets/sessions-and-cookies/08-session-fixation-rotation.svg)

**Session fixation** is the attack in the left column. The attacker obtains a valid session id, which on most sites means visiting as an anonymous user, gets the victim's browser to adopt it, and waits for the victim to log in. If the application keeps the same id across the login, the attacker is holding a handle to an authenticated session.

Step 4 is the only one that differs between the columns, and it is where the fix lives: at the login itself, not at the request that follows it.

Every point where the authority attached to the session increases deserves a fresh handle:

| Boundary | What changed |
| --- | --- |
| login | anonymous to authenticated; the single most important one |
| MFA completion | authenticated to MFA-strong, so later requests can rely on a stronger proof |
| privilege elevation | entering an admin console behind a re-authentication |
| account recovery | recovery flows grant access, so the session that results should be new |
| password reset | the session that completes a reset is not the session that started it |
| tenant switch | the user is now acting under different organizational authority |
| admin role activation | a staff "act as customer" mode gets its own handle |
| device trust upgrade | what subsequent requests may rely on has changed |

State the user accumulated before the boundary is migrated, not preserved by keeping the id: copy cart items, drafts and preferences into the new record and drop the old one. The user loses nothing and the planted handle points at a discarded record.

> [!IMPORTANT]
> More-trusted state gets a fresh, unpredictable handle. If one id ever spans a privilege boundary, the exposure exists whether or not anyone has used it.

<details><summary>Your cookie is __Host- prefixed. Does that already stop fixation?</summary>It closes the easiest planting route, because a `__Host-` cookie cannot be set by another host or scoped to a path, so a weak subdomain cannot write it. It does not close them all: an XSS on your own origin can set it, and an application that accepts a session id from a URL parameter or a request header accepts it from anywhere. Rotation is the control that does not depend on how the id arrived, which is why it is the one to implement.</details>

<details><summary>After rotation, two requests from the user's other tabs arrive carrying the old id within the same second. What should happen?</summary>They are rejected, because the old record is gone, and the tabs recover by following the redirect to a page that now carries the new cookie. The cookie is set on the login response, so every tab on that origin picks it up on its next request; the race is narrow and self-correcting. Resist the temptation to keep the old id valid "for a moment", because the grace window is exactly the window the attack needs.</details>

A freshly rotated session still lives forever, which is its own problem. A browser left open on a shared machine stays authenticated indefinitely, and a session in daily use never asks the person to prove anything again.

## 8. Two clocks

One timestamp cannot both log someone out for walking away and cap how long a login lasts in total. Those are different requirements, so a session carries two expiry times: one that each request pushes forward, and one that nothing moves.

![Idle expiry moves, absolute expiry does not](assets/sessions-and-cookies/09-two-clocks.svg)

**Idle expiry** answers how long since this session was used. Each authenticated request pushes it to `now + 30 minutes`, so a session that goes quiet ends on its own. That is the shared-machine and walked-away-from-the-laptop case, which is session A in the figure.

**Absolute expiry** answers how long since this session was created. It is set once at creation and never moves, so even continuous use eventually forces a new login. That is session B.

Each alone is wrong in a specific way. Idle alone lets a session in constant use live indefinitely, so a compromise that keeps the session warm is permanent. Absolute alone ends a productive session because the person went to lunch, and ends nothing for the person who walked away five minutes before it was due to expire anyway.

The record carries more than two timestamps, because what the original proof demonstrated decays at different rates:

| Field | What it decides |
| --- | --- |
| `auth_time` | how long since any factor was proved; a step-up policy compares against it |
| `mfa_time` | how long since MFA completed |
| `password_changed_at` | on the user, not the session; any session created before it is dead |
| `account_disabled_at` | on the user; any session predating it is dead |
| `tenant_membership_version` | on the membership; sessions created under a stale membership are re-evaluated |

**Step-up authentication** is what turns those fields into a decision. A high-risk action does not ask "is there a valid session", it asks:

```text
require auth_time within the last 5 minutes
require mfa_level >= phishing_resistant
```

### Not a clock: the source address

Mobile networks renumber constantly, corporate egress changes with infrastructure, and privacy relays shift addresses on purpose. Pinning a session to an address produces a steady stream of false rejections and the support load that comes with them. Use a change as a risk input that triggers step-up, not as part of the session's identity.

> [!TIP]
> Pick the two windows from what the account can do, not from a convention. A banking session and a documentation site do not get the same numbers, and "30 minutes idle, 12 hours absolute" is a starting point to argue with rather than an answer.

<details><summary>A user keeps a tab open overnight with a background poll every 60 seconds. Which clock ends the session, and when?</summary>The absolute clock, at `created_at + 12h`, because the poll keeps pushing idle expiry forward forever. That is the case absolute expiry exists for, and it is also an argument for not letting a background poll count as activity: if the poll is a keep-alive rather than a user action, push idle expiry only on requests the user actually caused, and the idle clock starts doing its job too.</details>

<details><summary>Question 4's second half. The user changes their password at 11:00 from their laptop. What happens to the phone's session, and how?</summary>It dies, because the per-request check compares the session's `created_at` against the user's `password_changed_at`, and a session created at 07:12 predates 11:00. Nothing was written to the phone's session record; one field on the user record changed and every session is now compared against it. That is the shape section 10 generalizes into versioned revocation.</details>

Those clocks live in the record, and the record has to be read on every authenticated request. That puts whatever store holds it on the hot path of all signed-in traffic, which makes choosing it, and deciding what happens when it is gone, part of the design rather than an operational detail.

## 9. The lookup is a hot-path dependency

The read rate decides which store you pick. The more consequential question, and the one teams answer by accident, is what the application does on the day that store won't answer.

![The lookup from section 3 is a dependency on every authenticated request](assets/sessions-and-cookies/10-the-store.svg)

| Store | Strength | Weakness |
| --- | --- | --- |
| process memory | simple, no extra system | breaks any multi-instance deployment, and sessions vanish on restart |
| Redis or a similar cache | sub-millisecond reads, and TTL does the expiry for you | one more system to operate, and its failover behaviour has to be designed |
| a relational database | durable, auditable, and transactional with related data | higher latency, and the idle-expiry write from section 3 becomes write pressure |
| a cache in front of a database | the cache absorbs reads, the database is the truth | the cache TTL becomes the stale-trust window of section 10 |

The load the choice has to carry:

```text
8,000 signed-in users, 3 requests/second each
  -> 24,000 session reads per second
pushing idle expiry on each one
  -> 24,000 writes per second, unless throttled
writing only when idle_expires_at is more than 60 s stale
  -> about 130 writes per second
```

Redis handles 24,000 small reads per second on one node without difficulty, and a relational database with a connection pool per application instance often does not. [How Redis Runs Commands](../13-redis/02-command-execution.md) covers why, and [Redis Expiry and Eviction](../13-redis/04-expiry-and-eviction.md) covers the TTL-as-expiry behaviour that makes Redis the common answer here.

### When the session store is unreachable

Authentication **fails closed**: a request whose session cannot be verified is treated as unauthenticated. That is a hard answer, because it means a Redis outage is a signed-in-traffic outage. The alternative, accepting requests as authenticated when you cannot verify them, has unbounded blast radius and no recovery, and code without an `else` branch arrives there by accident.

Non-security personalization may degrade instead: generic recommendations rather than personalized ones, a deferred "recent activity" panel. The line is authority versus experience.

> [!IMPORTANT]
> Name the failure mode in the design. A system where nobody decided usually fails open under some conditions and closed under others, and nobody can predict which.

<details><summary>A team puts a 30-second local cache in each application instance in front of Redis, to survive brief outages. What have they gained, and what have they given up?</summary>They gained 30 seconds of ride-through on a Redis blip, and they created a 30-second stale-trust window: a revoked session keeps working on each instance for up to 30 seconds after the revocation. That may be fine for a documentation site and not for an admin console. The honest version states the number, alerts when the cache is serving while Redis is down, and bypasses the cache for the endpoints where the number is unacceptable.</details>

<details><summary>Sessions are in Redis with a TTL equal to idle expiry, and absolute expiry is a field in the record. Why both?</summary>Because the TTL only implements the clock that moves. Each write pushes the TTL to `now + 30 min`, which is exactly idle expiry, and the key disappears on its own when it is not touched. Absolute expiry never moves, so it cannot be a TTL that gets rewritten; it is a timestamp the lookup compares against. Setting the TTL to the absolute remainder instead would break idle expiry, and setting it to idle while ignoring the field would make the absolute clock do nothing.</details>

Expiry is still the only way a session ends in this design, and a clock is the wrong mechanism for most of the reasons you actually need. A logout, a disabled account and a lost phone all need the session gone now.

## 10. Ending a session, and triggering it

Ending one session is a delete. Ending all of a user's sessions at once needs a different mechanism, because you can't afford to hunt down every record, so instead you change the value they're all compared against.

![Ending one session, and ending all of them](assets/sessions-and-cookies/11-revocation.svg)

The triggers, and why each one cannot wait:

| Trigger | Why fast |
| --- | --- |
| the user clicks logout | they have explicitly said to stop trusting this browser |
| the password changed | every session that predates the change must die, as section 8 established |
| a compromise is detected | every session for that user, on every device, now |
| a device is lost | "sign out of my phone" has to take effect before someone unlocks it |
| an admin disables the user | their authority disappears at that moment, not at the next renewal |
| tenant membership is removed | they no longer belong to the tenant and their sessions there must end |
| a risk engine acts | an anomaly score crossed a threshold |

**Direct revocation** changes the record. Deleting the row is the most absolute and leaves nothing to explain in a log; setting `revoked_at` keeps the audit trail and the next lookup rejects. Either way the cost is one write per session, so ending every session for a user means enumerating them first.

**Versioned revocation** changes what the record is compared against. Each session stores the `session_version` it was created at, the user record holds the current one, and the per-request check is:

```text
session.session_version == user.current_session_version
```

Bumping `user.current_session_version` from 4 to 5 invalidates every session for that user in one write, whatever the session count. The price is that the per-request check now needs the user's current version, so that row has to be as hot as the session row. The same shape, at a different scope, handles "log everyone in this tenant out" and the `password_changed_at` comparison from section 8.

### The stale window is the real answer

So when does a disabled user's open tab stop working? Not immediately, unless the lookup reads the source of truth:

```text
session lookup through a 60 s cache   up to 60 s of continued access
version read through a 60 s cache     up to 60 s, independently
both uncached, direct to the store    the next request, so under a second
invalidate the cache on revocation    near zero, at the cost of a fan-out to every instance
```

That number is the design's answer to "how fast can we cut someone off", and it belongs in the design rather than in an incident review.

### The device list is how the mechanism gets triggered

A system that can revoke in microseconds and gives nobody a way to ask for it has built half a control. The user-facing list shows, per session: the device and browser, an approximate city rather than a coordinate, when it was created, when it was last active, and which one is current, with "sign out" per row and "sign out everywhere else" above them. The security team's view adds the creation and revocation audit events, the risk score at creation, the MFA level, and which flow created the session.

Without that list, a user who suspects a compromise can only change their password, which ends every device they own and may not evict the attacker at all if the application is not disciplined about section 8's `password_changed_at` check.

<details><summary>"sign out everywhere else" is implemented by bumping session_version. What breaks?</summary>The current session, which is the one the user is sitting in: it also holds version 4 and now fails the check, so the user is signed out of the device they were using to sign the others out. The fix is to bump the version and immediately reissue the current session at the new version, which is section 7's rotation doing a second job. Test that path, because it is the one that gets missed and the bug is indistinguishable from "the feature works too well".</details>

<details><summary>An audit asks how long a revoked session can still be accepted anywhere in the system. Where do you look?</summary>At every cache between the request and the source of truth: the per-instance session cache, the Redis TTL if Redis is a cache rather than the truth, a CDN or gateway that caches an authentication decision, and the cache in front of the user record holding `current_session_version`. The answer is the largest of those TTLs, not the smallest, and it is a property of the deployment rather than of the code, which is why it has to be measured rather than read off the design.</details>

## 11. Incidents

### Users are signed out at random, more often on mobile

Signal: session loss uncorrelated with deploys, concentrated in mobile user agents and corporate networks.

<details><summary>Cause and fix</summary>The session is pinned to the source address, and mobile networks, corporate egress and privacy relays all renumber. Section 9 covers why the address is a risk input rather than part of the session's identity. Remove the pin, and if the signal is worth keeping, convert it into a step-up prompt on sensitive actions instead of a rejection on every request.</details>

### A user reports being signed in as someone else

Signal: a session whose `user_id` does not match the person using it, usually after a login from a link.

<details><summary>Cause and fix</summary>Either session fixation, because the id was not rotated at login, or a shared cache returning another user's authenticated response. Section 8 covers the first: rotate at every boundary where authority increases and migrate the state rather than the handle. For the second, check that authenticated responses carry `Cache-Control: private, no-store` and that no CDN rule caches a path that varies by session.</details>

### Signing out does not sign the user out

Signal: after logout, a back-button navigation or a second tab is still authenticated.

<details><summary>Cause and fix</summary>Logout cleared the cookie and did not touch the record, so any copy of the handle still works. Section 11 covers it: revoke server-side first, then clear the cookie, and clear it with the same `Path` and `Domain` it was set with or the deletion does not match. Pages rendered before the logout can still be shown from the back-forward cache, which is a separate fix with `Cache-Control: no-store` on authenticated pages.</details>

### Signed-in traffic fails entirely while anonymous traffic is fine

Signal: 401s across every authenticated endpoint, Redis errors in the logs, the marketing pages unaffected.

<details><summary>Cause and fix</summary>The session store is unreachable and authentication is failing closed, which is the designed behaviour from section 9. The incident response is to restore the store, not to add a bypass. The design settles beforehand on the user-facing message, a status banner rather than a login loop, and on which non-security features degrade to a generic experience rather than failing with the session lookup.</details>

### A disabled employee keeps working for a minute

Signal: audit events from a user whose account was disabled a few seconds earlier.

<details><summary>Cause and fix</summary>The per-request check is reading `current_session_version` or the user's status from a cache, and the TTL is the stale window. Section 11 covers the arithmetic. Either invalidate on the revocation event, or read the source of truth for the endpoints where a minute is unacceptable and accept the cache elsewhere. Name the number either way.</details>

### Credentials appear in a support screen recording

Signal: a session id visible in a URL in a recorded support call or a screenshot in a ticket.

<details><summary>Cause and fix</summary>Something accepts the session id from a URL parameter, which is usually a legacy fallback for clients without cookies. That is also a fixation vector, because it lets an attacker hand the victim a link that sets their session. Remove the fallback entirely; a client that cannot hold a cookie needs a header, and [API Keys and Request Signing](03-api-keys-and-request-signing.md) section 6 lists the six places a credential in a URL ends up.</details>

## 12. What this does not solve

### Identity across more than one application

A session id from `app.example.com` means nothing to any other service, by design, because its meaning is a row in one database. Making it mean something elsewhere means every verifier calling that database on every request. [JWTs](05-jwts.md) is the design for the other shape, and it pays for portability with the revocation this note gets for free.

### Who authenticated the user in the first place

Sections 2 and 3 record that a login happened without ever describing how the person proved themselves. Passwords, passkeys, MFA factors and their enrolment are their own subject, and when the proof happens somewhere else entirely, [OAuth, OIDC, and SAML](06-oauth-oidc-and-saml.md) covers what comes back and how it is validated. Federation bootstraps the session in this note; it does not replace it.

### What the user may do

Everything here produces an authenticated context. Whether `user_8f3a` may export this tenant's invoices is a policy decision with its own data, and a valid session is necessary and never sufficient.

### A hostile device

A compromised laptop, a malicious extension, or a parent process reading browser storage defeats everything above. Step-up authentication and phishing-resistant factors raise the cost; nothing in a web application removes it.

### Which choices fail open

| Check | Behaviour when it cannot complete |
| --- | --- |
| session lookup | fails closed: no record, no authentication |
| idle and absolute expiry | fail closed, and a wrong server clock expires valid sessions |
| `session_version` read, through a cache | fails stale for the cache TTL, in the direction of continuing to accept |
| CSRF token check | fails closed on a write, which is the only safe direction |
| `SameSite` enforcement | not yours: a client that ignores it simply does not apply it |
| `HttpOnly` | holds, and defends only exfiltration, not use |

## 13. Interview Use

Bring this note up for any browser-facing design, whenever logout or "sign out everywhere" appears in a requirement, and whenever someone proposes a token in `localStorage`.

| Question | A good answer | What a staff answer adds |
| --- | --- | --- |
| How do sessions work? | a random id in a cookie, pointing at a server record | names the asymmetry: the handle carries nothing, the record carries everything, and that is what makes revocation one write |
| Cookie or token in `localStorage`? | cookie, because of `HttpOnly` | prices both sides: a cookie brings CSRF with it, `localStorage` hands an XSS a portable credential, and the cookie is the cheaper of the two |
| How do you stop CSRF? | `SameSite` and a CSRF token | points out that `SameSite` is same-site rather than same-origin, so a subdomain defeats it, and that the token is the server-side half |
| Does `HttpOnly` fix XSS? | no, it stops the cookie being read | separates exfiltration from abuse, then moves to CSP and step-up as the controls that still work once a script is running |
| How long should a session last? | an idle timeout and an absolute timeout | says which one moves and why each alone is wrong, then derives the numbers from what the account can do |
| How fast is "sign out everywhere"? | we revoke the sessions | gives the stale window as a number, names every cache that contributes to it, and separates direct from versioned revocation by cost |
| Where do you keep sessions? | Redis | gives the read rate, throttles the idle-expiry write, and states the fail-closed decision before being asked |

Problems that use it: any design with a human-facing web tier, and [Notification System](../10-problems/10-notification-system.md) wherever a per-device identity decides where a message goes.

Mistakes that cost points:

- treating the cookie as the session rather than as a handle to a record
- calling `HttpOnly` an XSS fix
- keeping the session id across the login
- one expiry timestamp instead of two
- saying revocation is immediate without naming the caches between the request and the truth
- building revocation with no interface that triggers it

## 14. Quick Reference

| Section | Mechanism | One line |
| --- | --- | --- |
| 1 | credential per request | correct, unrevocable, and slow in the wrong place |
| 2 | handle plus record | 128 random bits on the client, `sha256` of it as the key on the server |
| 3 | cookie delivery | the browser attaches it, which is the feature and the CSRF bill |
| 4 | attributes and `__Host-` | `HttpOnly`, `Secure`, `SameSite`, no `Domain`, `Path=/`, enforced by the name |
| 5 | CSRF defences | `SameSite` is the browser's half, a server-checked token is yours |
| 6 | XSS posture | `HttpOnly` stops exfiltration; CSP and step-up are what survive a running script |
| 7 | rotation at trust boundaries | a fresh handle at login and at every elevation; migrate the state, drop the id |
| 8 | two clocks | idle moves on use, absolute never moves, `auth_time` drives step-up |
| 9 | the store | sized for reads, throttled on writes, fails closed for authority |
| 10 | revocation | direct for one, versioned for all, and the cache TTL is the real window |

```text
Set-Cookie: __Host-sid=<128 random bits>; Path=/; HttpOnly; Secure; SameSite=Lax
record key   sha256(session_id)
clocks       idle_expires_at (pushed)   absolute_expires_at (fixed)   auth_time   mfa_time
revoke one   DELETE the row, or SET revoked_at = now()
revoke all   UPDATE users SET current_session_version = current_session_version + 1
cookie caps  4,096 octets name+value   1,024 per attribute   400-day lifetime
entropy      64 bits is the floor, 128 bits is the usual length
```

## 15. Related Notes

- [Public-Key Cryptography](01-public-key-cryptography.md): what `Secure` depends on, and why the cookie is plaintext at every hop that terminates TLS.
- [API Keys and Request Signing](03-api-keys-and-request-signing.md): the same handle-and-verifier pattern for a program, and section 6 there for where a credential leaks after termination.
- [JWTs](05-jwts.md): the credential that carries its own claims, for verifiers that cannot read this note's record.
- [OAuth, OIDC, and SAML](06-oauth-oidc-and-saml.md): where the login event in section 1 comes from when another system performs it.
- [Redis Expiry and Eviction](../13-redis/04-expiry-and-eviction.md): the store most of these sessions live in, and why its TTL implements the idle clock.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): the mechanism behind the last row of section 5's defence table.
