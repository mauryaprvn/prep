# JWTs

A request arrives at your gateway carrying `Authorization: Bearer eyJhbG...`, and behind that gateway sit twelve services. Each one needs to know who the caller is before it does anything: which user, which tenant, which scopes. None of them may call the identity provider on the request path, because that puts one team's service in the hot path of every request in the estate.

The design you already have for the browser is the obvious starting point. The credential is a meaningless id, and whoever needs to know what it means asks the service that stores it. That is where this note starts. It also means every hop performs a lookup, so at 4,000 requests a second across seven hops you are asking one tier-1 service 28,000 questions a second and adding two milliseconds to each hop.

So you put the claims inside the credential and sign them. Every verifier now checks the token itself and asks nobody, which is the property the rest of this note is about. It also costs you the thing the lookup was doing for free: when an admin disables an account at 08:03, nothing stops that account immediately any more. It keeps working until `exp`, and `exp` is fifteen minutes away.

![A token every verifier checks without asking anyone](assets/jwts/01-the-finished-design.svg)

Everything on the right of that figure travels with the request, which is why none of the verifiers needs a network call. The last line is the price: `exp - iat` is fifteen minutes.

This note builds the token in order, from the three segments and the signature through the checks a verifier runs, where its key comes from, and how that key rotates. The second half is about the fifteen minutes: what can change inside them, and what each way of shortening the window costs you.

## 1. Asking one service what the credential means

Take the design [Sessions and Cookies](05-sessions-and-cookies.md) ends at and stretch it across a fleet. The browser still holds a session id, and now twelve services rather than one need to know what that id means, so each of them asks.

![Every verifier asks one service what the request's credential means](assets/jwts/02-ask-the-session-service.svg)

A session id is a handle, so resolving it is the only thing a verifier can do with it. For a single application that's a feature, and [Sessions and Cookies](05-sessions-and-cookies.md) section 3 treats it as one: the meaning lives in a single row, so a single write changes it everywhere at once. Across twelve services the same property starts to look different.

```text
4,000 requests/second at the edge
7 hops per request, each resolving the caller
  -> 28,000 lookups/second on one service
+2 ms per hop at p50, so +14 ms on every request
```

Those numbers are one decision seen from four sides. The session service is now sized for the whole estate rather than for the web tier, because it serves seven times the edge rate. Its availability becomes the estate's availability, since it sits on the critical path of every hop. Its p50 is added to each request seven times over. And the team that owns it owns an interface twelve other teams call, which is an organizational dependency as much as a technical one.

Before you go looking for a way out of those numbers, be clear about what they're paying for:

> [!IMPORTANT]
> A logout at 08:03 is honoured by every service on the very next request. So is a disabled account, a role change, a tenant removal and a lost device. The lookup is not overhead attached to the design; it is the mechanism that makes revocation immediate.

<details><summary>A team proposes caching the session lookup for 30 seconds at each hop to kill the 28,000 lookups per second. What have they built?</summary>A token with a 30-second lifetime, without the signature. The cache entry is a self-contained statement about the caller that the hop trusts without asking, which is what a JWT is; the difference is that this one is unauthenticated, is scoped to one process, and has a staleness window nobody wrote down. Sections 2 to 5 build the same trade deliberately, with the lifetime written into the payload and a signature that lets any verifier check it.</details>

Sometimes the lookup is not available at any price. A partner's service, an edge gateway in another region, or a team that refuses a hard dependency on another team's tier-1 service needs the caller's identity to arrive with the request rather than be fetched after it. For those verifiers the meaning has to travel in the credential itself.

## 2. A signed envelope the verifier reads for itself

To remove the call, move what the call would have returned into the credential, and sign it so the verifier can tell the claims have not been edited on the way.

![Three base64url segments, and the bytes the signature covers](assets/jwts/03-signed-envelope.svg)

A **JWT** is three base64url segments joined by dots. The first two are JSON, and the third is a signature over the first two.

```text
base64url(header) . base64url(payload) . base64url(signature)
```

The header describes how to check the token:

```json
{ "alg": "RS256", "typ": "at+jwt", "kid": "2026-06-key-a" }
```

The payload carries the claims. These are the ones that recur, and the whole note uses this token:

```json
{
  "iss": "https://idp.example.com",
  "sub": "user_8f3a",
  "aud": "https://api.example.com",
  "client_id": "billing-web",
  "iat": 1793260800,
  "exp": 1793261700,
  "jti": "3f0c9a21",
  "scope": "invoices:read invoices:write"
}
```

`iss` is who signed it, `sub` is who it is about, `aud` is who may accept it, `client_id` is which application asked for it, `iat` and `exp` are issue and expiry in UNIX seconds (08:00:00Z and 08:15:00Z on 2026-10-29), `jti` is a unique id for replay detection, and `scope` is what was granted. Claims beyond these are a contract between the issuer and its verifiers.

The signature covers the first two segments exactly as they appear on the wire:

```text
signing_input = base64url(header) + "." + base64url(payload)
signature     = sign(private key, signing_input)
```

Signing the encoded segments rather than the decoded JSON is what makes verification reproducible. Two JSON serializers disagree about key order and whitespace, so a verifier that re-encoded the claims before checking would compute different bytes from the ones the issuer signed. The segments arrive as bytes and are verified as bytes, and the signature sits outside the signing input, which is why it is the third segment rather than a field in the header.

> [!WARNING]
> base64url is encoding, not encryption. Anyone holding the token decodes the middle segment with one shell command and reads every claim in it. The signature protects integrity, not confidentiality.

Readability costs you nothing in integrity, because editing either segment breaks the signature. What it rules out is putting anything in the payload the holder should not read, and the holder includes whoever stole the token.

<details><summary>A team adds an internal risk score, 0 to 100, as a claim so that downstream services can act on it without a lookup. What did they just publish?</summary>The risk score, to the user and to anyone who steals the token. A user who sees their score change after an action learns what the system measures, which is enough to tune behaviour against it. Keep the claim set to what the verifier must act on and what the subject may see; anything else goes behind a `sub` or a `jti` that the service resolves out of band, which applies section 1's lookup to a single field instead of the whole credential.</details>

> [!WARNING]
> If a claim is itself a secret, a signature does not help you. A payload carrying a medical code or a salary band is readable by its own bearer, and by whoever steals it.

## 3. JWT, JWS, and JWE

Three names get used almost interchangeably in conversation and mean three different things in a library's documentation, which assumes you already know which is which.

![Three names for three different things](assets/jwts/04-jws-jwe.svg)

**JWT** is a claims format: a JSON object of registered and custom claims, and nothing more. **JWS** is a signed envelope: it wraps a payload in a signature that anyone holding the public key can verify. **JWE** is an encrypted envelope: it wraps a payload so only an intended recipient can read it.

The token in section 2, three segments and a signature, is a JWT carried inside a JWS. Nearly every OAuth access token and OIDC ID token in production is that combination. A JWT inside a JWE is legitimate and rarer: same claims format, different protection.

The two protections differ in how many parties can read the payload. A signature deliberately makes that set large: every service in the opening figure holds the public key, and every one of them reads every claim. Encryption narrows the set to whoever holds a decryption key, and the narrowing is the operational cost, because key distribution, rotation and recovery now have to work for decryptors as well as for verifiers.

When claims are genuinely sensitive, the cheaper answer is usually to keep them out of the token. Put an opaque `jti` or `sub` in the payload and have the one service that needs the sensitive field look it up. That reintroduces section 1's lookup for a single field instead of for the whole credential, which is a far smaller dependency than encrypting the envelope for twelve readers.

Both protections answer how the envelope is guarded. Neither answers who else can produce one that your verifier accepts, and that depends entirely on which algorithm you chose.

## 4. Who can mint, as well as who can check

The algorithm in that header looks like a performance setting. It decides which parties in your estate end up able to create tokens, which makes it the most consequential line in the design.

![Who can mint, as well as who can check](assets/jwts/05-symmetric-vs-asymmetric.svg)

`HS256` signs with an HMAC over a shared secret:

```text
signature = HMAC-SHA256(shared_secret, signing_input)
```

Verifying needs the same secret as signing, so every service that checks tokens also holds the material to create them. Compromise the least-defended of your twelve and the attacker can mint a token for any identity, for any audience, that the other eleven will accept.

`RS256`, `ES256` and `EdDSA` split the two capabilities:

```text
signature = sign(issuer private key, signing_input)
verify(issuer public key, signing_input, signature)
```

The issuer holds the private key, and every verifier holds only the public key, so a compromised verifier can check tokens and cannot create one. This is the MAC-versus-signature distinction from [Public-Key Cryptography](01-public-key-cryptography.md) section 2, and the size of the fleet is what turns it from a preference into an architectural decision. The number of parties who can forge an identity is the number of parties holding signing material, and asymmetric signing holds that number at one.

`HS256` remains reasonable where the issuer and the verifier are the same deployment, because the party that could forge a token is already the party that legitimately issues them. The moment a second team verifies, the shared secret is a second copy of the issuer.

There is a specific attack hiding in the fact that the token names its own algorithm, and it's worth following step by step, because it turns the act of publishing a public key into a forgery:

```text
1. The attacker fetches the issuer's public key from its published JWKS.
2. They mint a token whose claims they choose, HMAC-signed with that
   public key's bytes as the shared secret.
3. They set alg to HS256 in the header.
4. A verifier that reads alg from the header looks up the issuer's key,
   finds the public key, and uses it as an HMAC secret.
5. The HMAC matches. The token is accepted.
```

This is **algorithm confusion**. Neither RSA nor HMAC is broken here. The verifier simply let the party presenting the token decide how the token should be checked. The fix is to take that decision back:

```python
assert header["alg"] in {"RS256", "ES256"}
```

That line is gate 2 in the next section, and it has to run before any key is chosen, because choosing a key already assumes an algorithm.

<details><summary>A library offers verify(token, key) and infers the algorithm from the key type, so an RSA public key can only be used for RS256. Does that close algorithm confusion?</summary>For that call, yes, and it is why modern JOSE libraries do it. It does not close the variant where `alg` is `none`, which asks the verifier to skip verification entirely, and it does not help a verifier that holds both an RSA key and an HMAC secret for different issuers and picks between them using the header. Pin the allowlist in your own code as well; the assertion costs one line and does not depend on which library the service migrates to next year.</details>

A correct signature is not the same as an acceptable token. A properly signed token from an issuer you never configured, addressed to another service, or minted an hour ago all carry valid signatures over claims you have to reject, so verification needs more checks than one and they need an order.

## 5. The gates a token passes

The checks have to run in an order where each one works on input the previous one has already constrained. Reorder them and you get a verifier that trusts a field in order to decide whether to trust it.

![The gates a token passes, in order](assets/jwts/06-validation-gates.svg)

| # | Gate | What it checks | What it stops |
| --- | --- | --- | --- |
| 1 | parse | three segments, each inside a size limit | malformed input reaching the crypto code |
| 2 | algorithm | `header.alg` is in this verifier's allowlist | algorithm confusion, from section 4 |
| 3 | key | the key comes from the issuer's set, selected by `kid` | an attacker-controlled key set, section 6 |
| 4 | signature | verify over `header_b64 + "." + payload_b64` | any change to either segment |
| 5 | issuer | `iss` is exactly `https://idp.example.com` | a token minted by an issuer you never configured |
| 6 | audience | `aud` names `https://api.example.com` | a token for one service accepted by another |
| 7 | time | `now < exp`, and `nbf` if present, bounded skew | an expired or future-dated token |
| 8 | purpose | `typ` is `at+jwt`, not an ID token | an ID token presented as an API credential |
| 9 | claim | `scope` covers the operation being requested | whatever claims arrived being treated as policy |
| 10 | replay | `jti` has not been seen, where it matters | a captured token used repeatedly inside its lifetime |

Gates 1 to 4 concern the bytes and gates 5 to 10 concern their meaning, and the boundary between them is strict. No claim counts as true before gate 4 passes, and that includes `iss`. A verifier that reads `iss` to decide which key to fetch has let an unverified field pick the key that will verify it, and section 6 is where that loop gets closed.

> [!IMPORTANT]
> Signature first, claims second, purpose always. A signature with no claim check is integrity over the wrong content. A claim check with no signature is trust with no verification. Both passing with no purpose check is how an ID token becomes an API credential.

Gates 5 and 6 are the two that incident reports name most often. The issuer gate fails when a verifier accepts any token its library can verify, which happens in a fleet where several issuers' keys are loaded into one trust store. The audience gate fails when `aud` is not checked at all, and then fails a second way: a team that starts checking it discovers the ID token they were sending to their API is now rejected, and the quickest route back to green is to stop checking `aud`. Section 8 covers the token-type separation that turns this from a configuration irritation into a correctness problem.

Gate 10 is conditional, and it's the only one with a per-request storage cost. Tracking `jti` means writing a seen-token record with a TTL of the token's remaining lifetime, then reading it on every request, which rebuilds section 1's dependency for the sake of one check. Spend that on operations where a replay inside fifteen minutes would be unacceptable, such as a payment submission or a privilege change, and skip it on reads.

<details><summary>Your verifier allows five minutes of clock skew on exp. An attacker captures a token. What did the allowance give them?</summary>Five extra minutes of validity, on every token, including the one they stole. Skew tolerance is a real requirement because verifier clocks drift, but it adds directly to the exposure window, so a 15-minute token with five minutes of skew is really a 20-minute credential. Tighten the allowance to the drift your fleet actually has, run NTP on the verifiers, and apply the tolerance to `nbf` and `iat` rather than widening `exp` where the library lets you separate them.</details>

Gate 3 is the one this section cannot justify on its own. Every later gate checks claims under a key, and so far nothing establishes where that key legitimately comes from.

## 6. Where the verification key comes from

Trust has to start somewhere the attacker cannot write, which means your deployment configuration. The token's only legitimate role is to select a key within what that configuration already allows.

![Where the verification key comes from](assets/jwts/07-jwks-trust-direction.svg)

An issuer publishes its public keys as a **JSON Web Key Set**, a document of keys each carrying a `kid`:

```json
{
  "keys": [
    { "kid": "2026-06-key-a", "kty": "RSA", "alg": "RS256", "use": "sig", "n": "...", "e": "AQAB" },
    { "kid": "2026-05-key-z", "kty": "RSA", "alg": "RS256", "use": "sig", "n": "...", "e": "AQAB" }
  ]
}
```

The correct path runs from configuration to key:

```text
configured issuer URL
  -> that issuer's discovery metadata
  -> the jwks_uri named there, fetched over HTTPS
  -> the key whose kid matches the token's header
  -> verify, then require iss to equal the configured issuer
```

The token gets exactly one step in that chain: it names which key, from a set the verifier had already decided to trust. Reverse the direction and the chain closes on itself. An attacker generates their own key pair, mints a token, and points `jku` in the header at a key set they host. A verifier that follows the hint fetches the attacker's keys and checks the signature against them. The signature is mathematically valid, and all the verifier has confirmed is that the attacker holds the private key matching a public key the attacker supplied.

These header fields are dangerous for the same reason, which is that each one lets the token supply trust material:

| Field | What it suggests | What following it means |
| --- | --- | --- |
| `jku` | a URL to fetch the key set from | the token picks the key set |
| `x5u` | a URL to fetch a certificate from | the same, in a different file format |
| `x5c` | a certificate chain embedded in the token | the same, inline, with no fetch to appear in a log |
| `kid`, matched across issuers | a key id | the token may verify under some other issuer's key |
| `iss`, followed to discover keys | an issuer URL | the verifier walks into the attacker's configuration |

The safe posture is an allowlist of issuers, each with its key source pinned in deployment configuration, and `kid` used only to select within the set that source returns. Reject `jku`, `x5u` and `x5c` rather than validating them; a URL allowlist is a second configuration surface for no gain, since the key set is already configured.

Caching is where this meets operations. Verifiers cache the key set, because fetching it per request would rebuild section 1's dependency with the issuer in the tier-1 position. A TTL of minutes to tens of minutes is usual, with one exception that section 7 depends on: when a `kid` is not in the cached set, refetch once before rejecting, and rate-limit that refetch so an attacker cannot drive it with a stream of invented `kid` values.

<details><summary>A verifier is configured with three issuers and loads all their keys into one trust store, keyed by kid. A token arrives with iss set to issuer A and a kid belonging to issuer B. What happens, and what should?</summary>It verifies, because the key lookup ignored which issuer the key came from, and then gate 5 compares `iss` against a list of three accepted issuers and passes. Issuer B has effectively minted a token for issuer A's subjects. Key sets must be scoped per issuer: resolve the issuer first from configuration keyed by `aud` or by the route, then select a `kid` only from that issuer's set, and treat a `kid` collision across issuers as a non-event because the two sets are never searched together.</details>

Caching introduces its own problem, because keys do not last forever. The set in that figure changes while tokens signed under the old key are still in flight, and getting the order of that change wrong takes down every verifier at once.

## 7. Rotating the signing key

Rotation has two waits in it, and both exist because the issuer does not control when a verifier refreshes its cache or when the last token under the old key expires.

![Publish, wait, switch, wait, remove](assets/jwts/08-key-rotation.svg)

```text
step 1  publish key b in the JWKS beside key a
step 2  wait for every verifier's cache TTL to turn over
step 3  start signing new tokens with key b
step 4  wait for the longest-lived token signed with key a
step 5  remove key a from the JWKS
```

Both waits exist because the issuer does not control the verifiers. Step 2 covers the cache TTL from section 6: start signing with key b before the fleet has seen it and every verifier is looking up an unknown `kid`. Refetch-on-unknown-`kid` softens that from an outage into a latency spike, which makes it a safety net and not a replacement for the wait. Step 4 covers the tokens already in circulation, since each one lives up to `exp` after the moment it was minted.

| Skipped step | What happens |
| --- | --- |
| step 2 | verifiers reject every new token until their caches turn over |
| step 4 | still-valid tokens signed with key a start failing mid-lifetime |
| reusing a `kid` | the wrong key is selected for a token that then fails, or verifies under the wrong key |

Emergency rotation is a different procedure, and running the routine one during a compromise gives the attacker a comfortable timeline. Routine rotation ages the old key out, so tokens signed with it keep working until they expire naturally. After a compromise that is precisely the wrong behaviour, because the attacker holds the key and can mint tokens with any claims and any `exp` they like. So you drop the compromised key from the JWKS immediately instead of ageing it out, force cache refreshes where your deployment allows it, revoke refresh tokens so clients cannot quietly re-arm, and make users sign in again. That costs you a visible interruption. It's the right trade, and it needs to be written down before the day you need it.

> [!TIP]
> Ask of any JWT design: if the signing key were known to be compromised right now, how long until every verifier stops honouring tokens signed with it, and who runs the procedure? "Cache TTL plus maximum token lifetime, and there is no runbook" is a gap with a number attached to it.

<details><summary>Your access tokens live 15 minutes and your verifiers cache the JWKS for 10 minutes. How long is step 2, and how long is step 4?</summary>Step 2 is at least 10 minutes, the cache TTL, plus a margin for a verifier that was fetching as the key was published. Step 4 is at least 15 minutes after the last token is signed with key a, which is the moment step 3 completes rather than the moment it starts. The two are independent: lengthening token lifetime lengthens step 4 only, and lengthening the cache TTL lengthens step 2 only. A fleet that cannot tolerate a 10-minute step 2 should shorten the TTL rather than skip the wait.</details>

A token can verify under exactly the right key and still be the wrong token. The signature proves your issuer produced those bytes, and your issuer produces three different kinds of token with the same key.

## 8. Three tokens, three audiences

A single OIDC login hands your client three tokens. They look alike, they are signed by the same issuer with the same key, and using one where another belongs is the most common mistake in this area.

![Three tokens, three audiences, three lifetimes](assets/jwts/09-three-token-types.svg)

An **ID token** is a login result. The identity provider authenticated a subject, and the token tells the client application who signed in, when, and how. Its audience is the client, `billing-web`.

An **access token** is a capability. It says this client holds these scopes against this API on behalf of this subject. Its audience is the resource server, `https://api.example.com`. The token in section 2 is one.

A **refresh token** is the right to obtain new access tokens without the user present. Its audience is the issuer, and its lifetime runs to days or months, which is why it never reaches a browser if a backend can hold it.

| Token | Audience | Lifetime | Its risk |
| --- | --- | --- | --- |
| `id_token` | the client | minutes | used as an API credential, the most common misuse |
| `access_token` | the resource server | minutes | replayed by whoever steals it; accepted by the wrong API when `aud` is unchecked |
| `refresh_token` | the issuer | days to months | long-lived account access if it leaks |

Sending an ID token to an API works often enough to look correct. The signature verifies, `iss` is right, `exp` is in the future, and an API that skips gate 6 serves the request. Two claims should have stopped it: `aud`, which names `billing-web` and not the API, and `typ`, which says `id_token` rather than `at+jwt`. Gates 6 and 8 in section 5 exist for exactly this case.

Fixing it needs both ends. The issuer sets `typ` and `aud` per token type, and the API rejects anything whose `aud` is not its own identifier, whoever signed it. When only one end does its job you get the trap from section 5: the API starts checking `aud`, the clients that were sending ID tokens break, and the quickest route back to a green dashboard is to stop checking.

<details><summary>A mobile app holds a refresh token because there is no backend to hold it for it. What has to be true for that to be acceptable?</summary>It is a public client, so it holds no client secret and the refresh token is the whole credential. Refresh-token rotation has to be on, so each use issues a new one and a replay of a retired token signals theft and kills the family. The authorization server has to allowlist redirect URIs exactly, the login flow has to be Authorization Code with PKCE, and the token has to be in platform-backed storage, the keychain or keystore, rather than in a file. Section 10 asks the same question for a browser, where the answer is usually to keep the refresh token on a server instead.</details>

Everything so far decides whether a token is valid. Validity is a claim made at `iat` about a world that keeps moving, so the remaining question is what happens when the right token, for the right audience, inside its lifetime, should stop being honoured.

## 9. What changes before `exp`

Fifteen minutes is long enough for a good deal to happen. Write down what it is, and the design question becomes where the state that tracks it has to live.

![What changes before exp, and what each answer costs](assets/jwts/10-state-comes-back.svg)

```text
the user clicked sign out
an admin disabled the account
a device was removed from the account
the user left the tenant
their role no longer grants invoices:write
consent for this client was withdrawn
the signing key was rotated under incident pressure
```

Local verification alone does nothing about any of them. The signature still verifies, the claims still check, `exp` has not arrived, so the token is accepted. Every one of those lines needs the verifier to consult state that is not in the token, which leaves you choosing which state, and where it lives.

| Where the state goes | What it gives back | What it costs |
| --- | --- | --- |
| short lifetimes | a bounded window, with no lookup | more refreshes, so more load on the issuer |
| refresh-token rotation | a replayed refresh signals theft and kills the family | client complexity, and races on parallel refreshes |
| introspection per request | immediate revocation and fresh claims | the dependency section 1 was avoiding, at full cost |
| a revoked-`jti` list at the verifier | targeted rejection of specific tokens | distributing the list, and its freshness |
| a `session_version` claim | one write invalidates every token for a user | the verifier must read the current version somewhere |
| a gateway cache with invalidation | local verification plus central revocation | cache invalidation across every gateway instance |
| a server-side browser session | the browser holds a revocable id; tokens stay behind it | two systems instead of one |

> [!IMPORTANT]
> If the world can change before `exp`, some state has to represent that change. You can move the state. You cannot remove it.

So the admin who disables an account at 08:03 gets an answer of up to fifteen minutes, plus whatever clock skew the verifiers allow, if short lifetimes are all you have. Every row that shortens it puts state somewhere and charges you for it, and a complete answer gives both the number and the row it came from: ninety seconds, because the gateway caches `session_version` for ninety seconds and reads the live value on privilege-changing routes.

One arrangement of those rows works particularly well. The gateway introspects or reads version state and mints a short internal token, and the twelve services verify that internal token locally and call nobody. The external credential stays centrally revocable, the internal ones stay locally verifiable, and you pay for introspection once per request at the edge instead of seven times.

<details><summary>A team adds a revoked-jti list and asks whether they can now issue 24-hour access tokens, since revocation is immediate.</summary>Revocation of tokens they know about is immediate, and the list is now load-bearing for the full 24 hours rather than for 15 minutes. It has to be durable, because losing it un-revokes every entry; it has to be available on every verifier, because a verifier that cannot read it either fails closed and takes an outage or fails open and ignores revocation; and it grows with the token lifetime. The list is a good complement to a short lifetime and a poor substitute for one, because the lifetime is the bound that holds when the list is unreachable.</details>

Every row in that table assumes the token sits somewhere a script cannot reach it. In a browser that assumption usually does not hold, which makes where the token lives a design decision of its own.

## 10. Where a browser-held token lives

In a browser the only question that separates the storage options is which of them an injected script can read. On that question most of them are identical, so the better move is often to hold no token in the browser at all.

![Where a browser-held token lives, and the shape that avoids the question](assets/jwts/11-browser-storage.svg)

| Store | What it gives | What it costs |
| --- | --- | --- |
| `HttpOnly` cookie | not readable by script, survives reload | CSRF must be designed for |
| an in-memory variable | lost on reload, so a narrow window | a script still uses it while the page is open |
| `localStorage` | survives reload, trivial API | read by any script on the page |
| `sessionStorage` | per-tab lifetime | read by any script on the page |
| IndexedDB | async, holds more | read by any script on the page |

The cookie row carries a cost a session id never runs into. [Sessions and Cookies](05-sessions-and-cookies.md) section 5 mentions the 4,096-octet limit on a cookie's name and value and dismisses it as irrelevant for a 32-character handle, which it is. A token is not a handle. The one in section 2 runs to 680 octets under `RS256`, because a 2048-bit RSA signature is 256 bytes and base64url alone expands that to 342 characters; the same claims under `ES256` come to 424, since a P-256 signature is 64 bytes. Add group memberships, a tenant list or a permission set and the payload reaches a few kilobytes and stops fitting. If you find yourself splitting it across cookies to get under the cap, the claim set belongs behind a lookup rather than in the credential.

The bottom three differ in lifetime and ergonomics, and on the question that decides the matter they are identical: an injected script reads all of them. [Sessions and Cookies](05-sessions-and-cookies.md) section 7 works through what that costs for a session id, and a token is worse in one specific way. A stolen session id becomes useless the moment someone deletes the record. A stolen access token keeps working until `exp` no matter what anyone deletes, which is section 9 showing up again as a consequence of theft.

The in-memory variable is the option that gets oversold. It survives a reload badly, which is the whole point, but while the page is open a script on that page reads the variable as easily as it reads `localStorage`. It narrows the window without changing who can reach the token inside it.

The shape that removes the question is a backend you own:

```text
1. the browser logs in through a backend you own
2. the backend validates the id_token and keeps the rest
3. it sets an HttpOnly Secure SameSite session cookie
4. the browser holds a session id and nothing else
5. browser calls go to the backend, which forwards them
6. refresh tokens never leave the server
```

Now the browser is back to the revocable handle from [Sessions and Cookies](05-sessions-and-cookies.md), the access and refresh tokens sit where no script can reach them, and the twelve services behind the gateway still verify locally. You pay for a backend on the path of every call: a service to run and a hop to fund.

A single-page app with no backend of its own can hold tokens, with the discipline that makes the exposure survivable: Authorization Code with PKCE as the login flow rather than implicit, access-token lifetimes short enough that a leak window stays small, refresh-token rotation if refresh tokens are issued to it at all, exact redirect-URI allowlisting at the authorization server, a Content Security Policy strict enough to make XSS hard to land, and logout that revokes server-side state rather than clearing client storage.

<details><summary>A team moves tokens from localStorage to an HttpOnly cookie and reports that XSS is handled. What is still true?</summary>A script on the page cannot read the token, so it cannot exfiltrate it to another host and use it later. It can still make requests from the page, and the browser attaches the cookie to each one, so every action the token permits is still available to the script for as long as the page is open. The move converts a portable stolen credential into on-page abuse, which is a real reduction and not a fix. CSP, dependency hygiene and step-up authentication on sensitive actions are what remain.</details>

## 11. Incidents

### Every verifier starts rejecting every token at the same moment

Signal: 401s across the fleet, starting simultaneously, with no deploy and no issuer outage.

<details><summary>Cause and fix</summary>The issuer began signing with a key the verifiers' cached JWKS does not contain, which is step 3 run before step 2 finished. Section 8 covers the order. The fast mitigation is to sign with the previous key again if the issuer still can; the durable fix is the wait, plus refetch-on-unknown-`kid` with a rate limit so the next one degrades to a latency spike instead of an outage.</details>

### One partner's tokens fail while everyone else's work

Signal: a single `client_id` seeing 401s, same issuer, same algorithm, same endpoints.

<details><summary>Cause and fix</summary>Usually clock skew on the partner's side pushing `iat` or `nbf` into your future, or an `aud` they have configured as a URL that differs from yours by a trailing slash or a scheme. Both are gates 6 and 7 from section 5. Log which gate rejected, with the claim value, on every rejection; without that the investigation is a guess, and with it this is a one-minute diagnosis.</details>

### A disabled user keeps working for a quarter of an hour

Signal: audit events from an account disabled minutes earlier, stopping on their own.

<details><summary>Cause and fix</summary>Not a bug. This is the behaviour the design chose, and the answer from section 9: the token stays valid until `exp` because no verifier consults any state. The fix is a decision rather than a patch, and section 9's table is the menu. Pick the row, implement it, and write the resulting number into the runbook so the next person does not reopen the question during an incident.</details>

### A token minted for the reporting API is accepted by billing

Signal: a request whose `aud` names another service, served successfully.

<details><summary>Cause and fix</summary>Gate 6 is either missing or checking against a set broad enough to include both. Section 5 covers the gate and section 8 covers why it gets disabled: a team that disabled the audience check to make ID tokens work has disabled it for every token. Reinstate the check, fix the clients that were sending the wrong token type, and set `typ` at the issuer so gate 8 catches the next one.</details>

### A forged token verifies cleanly

Signal: a valid signature over claims no issuer would mint, often with a `jku` or `x5c` in the header.

<details><summary>Cause and fix</summary>The verifier took trust material from the token, which is section 6. Check whether the library follows `jku`, `x5u` or `x5c` by default, pin the issuer-to-key-source mapping in configuration, and reject those headers rather than validating them. If the header instead carried `alg: HS256` against an RSA issuer, this is section 4's algorithm confusion, and the fix is the allowlist assertion.</details>

### Claims in a token appear in a third party's analytics

Signal: `sub`, `tenant` or `scope` values in a vendor dashboard nobody exported them to.

<details><summary>Cause and fix</summary>The token reached a browser context that a third-party script reads, or it is being sent in a URL and arriving in `Referer`. Section 2 explains why it is readable, and section 10 is where it should have been living. Move to a backend-held token, and treat the claim set as published to the bearer, which means auditing what is in the payload as well as where the payload goes.</details>

## 12. What this does not solve

### Who authenticated the user, and how

Every claim in section 2 is an assertion by the issuer about an event this note never watches. Whether `user_8f3a` proved themselves with a password, a passkey or a phishable code is in `amr` and `auth_time` if the issuer sets them, and [OAuth, OIDC, and SAML](05-oauth-oidc-and-saml.md) is where the login event itself is designed.

### What the subject may do

`scope` carries what was granted at issue time, which is a statement about a delegation rather than about current policy. Whether `user_8f3a` may export this tenant's invoices right now is a policy decision with its own data, and gate 9 checks the token against that decision rather than replacing it.

### Theft

A bearer token works for whoever holds it, and nothing in sections 2 to 8 tells the legitimate holder apart from a thief. Sender-constrained tokens add a proof of possession that this note's token does not carry, and [OAuth, OIDC, and SAML](05-oauth-oidc-and-saml.md) builds the two mechanisms. Short lifetimes bound the damage instead, which is a smaller and cheaper answer.

### A hostile device

A compromised laptop or a malicious browser extension reads whatever the browser holds, cookie or not. Section 10 narrows what there is to steal without removing it.

### Which choices fail open

| Check | Behaviour when it cannot complete |
| --- | --- |
| signature verification | fails closed: no key, no acceptance |
| JWKS fetch, from cache | fails stale for the TTL, in the direction of continuing to accept |
| JWKS fetch, cold | fails closed: a verifier with no key set rejects everything |
| `exp` and `nbf` | fail closed, and a wrong verifier clock rejects valid tokens |
| `aud` and `typ` | fail closed if implemented, and are silently absent if not |
| a `session_version` read, through a cache | fails stale for the TTL, which is the revocation window |
| a `jti` replay store | the decision is yours: closed costs availability, open costs replay protection |

## 13. Interview Use

Bring this note up whenever a design has more than one verifier, whenever someone says "stateless", and whenever a requirement contains both federation and revocation.

| Question | A good answer | What a staff answer adds |
| --- | --- | --- |
| Sessions or JWTs? | JWTs when many services verify, sessions when one does | prices it: the lookup in section 1 is the revocation, so the real question is which verifier cannot make that call, and what the fleet pays to avoid it |
| How do you revoke a JWT? | short lifetimes, or a revocation list | states the constraint, that the state moves rather than disappears, then picks a row from section 9 and gives the resulting window as a number |
| How do you validate a token? | check the signature, `iss`, `aud` and `exp` | orders the gates, puts the algorithm allowlist before key selection, and refuses to read any claim before the signature passes |
| `HS256` or `RS256`? | `RS256` | frames it as who can mint rather than who can check, then names algorithm confusion as what the question becomes when the verifier trusts the header |
| Where does the verification key come from? | the issuer's JWKS | says trust starts in configuration and the token only selects a `kid`, then names `jku`, `x5u` and `x5c` as the fields that reverse it |
| How do you rotate the signing key? | publish the new key, then switch | gives both waits and what each one covers, and separates emergency rotation as its own procedure with a different trade |
| Can I put the token in `localStorage`? | no, use an `HttpOnly` cookie | separates exfiltration from on-page abuse, then proposes the backend-held shape and names the hop it costs |

Problems that use it: any multi-service design with an edge gateway, and [Notification System](../10-problems/10-notification-system.md) where a per-device identity decides delivery.

Mistakes that cost points:

- calling JWT verification stateless without naming what the system gives up
- reading `iss` or any other claim before the signature verifies
- letting the token's header choose the algorithm or the key set
- treating an ID token as an API credential
- quoting a revocation time without naming the cache that produces it
- rotating a signing key with one wait instead of two

## 14. Quick Reference

| Section | Mechanism | One line |
| --- | --- | --- |
| 1 | ask the session service | correct and immediately revocable, and tier-1 for the whole estate |
| 2 | the signed envelope | three base64url segments, signed over the first two, readable by anyone |
| 3 | JWT, JWS, JWE | a claims format, a signed envelope, an encrypted one |
| 4 | algorithm choice | `HS256` lets every verifier mint; asymmetric signing makes the issuer the only one |
| 5 | the ten gates | bytes first, meaning second, purpose always |
| 6 | key discovery | configuration picks the key set, the token picks the `kid` within it |
| 7 | rotation | publish, wait for caches, switch, wait for tokens, remove |
| 8 | token types | ID for the client, access for the API, refresh for the issuer |
| 9 | state comes back | pick the row, pay its cost, and state the window as a number |
| 10 | browser storage | a script reads all of it; hold the token on a backend instead |

```text
token        base64url(header) . base64url(payload) . base64url(signature)
signed over  header_b64 + "." + payload_b64
header       alg (allowlisted by YOU)   typ at+jwt   kid 2026-06-key-a
claims       iss  sub  aud  client_id  iat  exp  jti  scope
gates        parse, alg, key, signature | iss, aud, time, typ, scope, jti
key source   configured issuer -> discovery -> jwks_uri -> kid
never follow jku, x5u, x5c
rotation     publish b, wait cache TTL, sign with b, wait max lifetime, drop a
lifetimes    access minutes   id minutes   refresh days to months
revocation   exp, unless state is added: version claim, jti list, introspection
browser      HttpOnly cookie to a backend that holds the tokens
```

## 15. Related Notes

- [Public-Key Cryptography](01-public-key-cryptography.md): why `HS256` and `RS256` are an architectural choice rather than a performance one.
- [API Keys and Request Signing](04-api-keys-and-request-signing.md): the same credential question for a program, and the signing input as a security boundary.
- [Sessions and Cookies](05-sessions-and-cookies.md): the handle-and-record design this note trades away, and the store it keeps for browsers.
- [OAuth, OIDC, and SAML](05-oauth-oidc-and-saml.md): where these three tokens come from when another system performs the login.
