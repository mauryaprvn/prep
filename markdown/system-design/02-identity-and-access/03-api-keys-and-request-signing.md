# API Keys and Request Signing

The handshake in [Certificates and TLS](02-certificates-and-tls.md) ends with the client knowing exactly which server it reached, and the server knowing nothing whatsoever about the client.

That asymmetry is deliberate and it is usually what you want, since most clients have no certificate and no identity worth checking at the transport layer. But it leaves your API in an awkward spot. A request has arrived over a perfectly authenticated, perfectly encrypted channel, and nothing in that channel says who sent it.

Everything from here on fills that gap at the application layer. This note covers the machine case: another service, a customer's backend, a CI job, a cron script. No browser, no human, no login screen. The credential is an API key, and the question that matters is not how to generate one. It is what somebody can do with it once it leaks, because it will.

## 1. Transport identity versus application identity

It is worth saying the layer handoff in one place, slowly, because more confused security designs come from conflating these two sentences than from any cryptographic error.

The transport layer, which we just finished, answers:

> Am I connected to the endpoint I intended to reach, and are bytes between us protected in transit?

The application layer, which we are about to start, answers:

> Among all the requests this server is receiving, which **principal** made *this* one, and what is that principal allowed to do?

Those are different sentences. They use different evidence, against different trust anchors, with different failure modes.

The credential the application will validate, a session cookie, an API key, an OAuth access token, a SAML assertion, is *inside* the TLS-protected payload. TLS protects that credential while it crosses the network. But TLS does not validate it. The application has to.

So do not confuse:

```text
TLS-authenticated server     (the transport layer said: "you reached api.example.com")
```

with:

```text
application-authenticated user/client     (the application said: "this request is principal P")
```

They are stacked, and they fail independently. A perfectly authenticated TLS connection can carry a forged session cookie. A correctly validated API key can arrive over a downgraded transport. Each layer needs its own discipline.

![Layer handoff atlas: TLS-authenticated server vs application-authenticated user/client](assets/api-keys-and-request-signing/tls-vs-app-auth-atlas.png)

A useful sentence to carry into everything that follows:

> [!IMPORTANT]
> A principal presents a credential. The system validates that credential against a trust anchor, translates it into an authenticated context, authorizes the requested action, records the decision, and preserves a path to rotation and revocation.

Each italicized word is a real thing with operational consequences:

- **Principal**: the actor doing something. A human user, a service, a workload, a device, an API client, an automation job, a tenant, or a delegated application acting on behalf of any of those.
- **Credential**: the thing the principal presents as evidence. A password (during the initial login), a session id, an API key, a private-key proof, a TLS client certificate, a JWT, a SAML assertion, an OAuth authorization code, a refresh token.
- **Trust anchor**: the root fact the verifier already trusts, *before this request*. A local session record. A hashed API-key record. A configured OIDC issuer. A root CA in the trust store. An IdP signing certificate. A service-mesh CA. A policy database. The trust anchor is *configuration*, not *what arrived in the request*.
- **Authenticated context**: the structured identity the verifier hands to the rest of the request, `user_id`, `tenant_id`, `client_id`, `auth_time`, `mfa_level`, `scopes`, `device_id`, `session_id`, `key_id`, plus any risk signals. This is what downstream code reasons about.
- **Authorization**: a separate decision about whether *this* authenticated context is allowed to perform *this* action on *this* resource right now.
- **Rotation and revocation**: not housekeeping. Core product requirements. Every credential type needs an answer to "how does it die safely?" and "how do we kill it instantly when we need to?"

That sentence is the skeleton the rest of this document hangs off. When we look at API keys, sessions, JWTs, SAML, OIDC. We will, in each case, name the principal, the credential, the trust anchor, the authenticated context, the authorization step, and the rotation/revocation story. The technologies change. The skeleton doesn't.

## 2. Credentials and principals

A user is not a session cookie. A service is not an API key. A client application is not an OAuth access token.

A **credential** is *evidence*. A **principal** is *who is acting*. The verifier's job is to turn the first into the second. If those words get fused, every later mistake is easier to make, "this request has a valid API key, therefore it can do anything," "the token has admin scope, therefore the user is admin in this tenant," "the cookie is present, therefore the user is logged in *as themselves*."

The clean mental picture is a pipeline:

```mermaid
flowchart LR
    Req[Incoming request] --> Cred[Credential]
    Cred --> Validate[Validation pipeline]
    Validate --> Context[Authenticated context]
    Context --> Authz[Authorization decision]
    Authz --> Handler[Business operation]
    Authz --> Audit[Audit event]
```

Each arrow is a distinct step that can fail, be logged, and be reasoned about on its own.

When a request arrives, the review questions are:

- Which **credential** was presented? (And from where in the request, header? cookie? body? client certificate?)
- Which **validation pipeline** handled it? (And what were its gates?)
- Which **trust anchor** did the pipeline rely on?
- Which **principal** did it map to?
- Which **authorization policy** was evaluated against that principal?
- Which **audit identity** was recorded for the decision?

If a review can't answer those six questions clearly for a given endpoint, the design is fragile somewhere, usually because two of the steps have collapsed into a single function whose author was thinking about only one of them.

This pipeline is the same regardless of credential type. The shape of an API-key validator looks like the shape of a session validator looks like the shape of a JWT validator. The boxes are the same; only the contents of "validation pipeline" and "trust anchor" change.

## 3. Bearer credentials vs proof-of-possession

Credentials split along one axis that matters more than almost any other: **does the verifier check that the presenter is the rightful holder, or does the verifier just check that the credential exists?**

A **bearer credential** is exactly what it sounds like:

```text
Whoever presents it, can use it.
```

Examples are everywhere: session ids, API keys, OAuth access tokens, refresh tokens, password-reset tokens. Bearer credentials are simple, ergonomic, and widely deployed. They are also dangerous when leaked, because *possession is the entire game*. A bearer credential in the wrong hands is, by definition, valid.

Worth separating two uses of the word, because they get mixed up constantly. *Bearer* here is a property, the verifier checks only that the credential exists and is currently accepted. A *Bearer token* in the OAuth sense (RFC 6750) is a narrower artifact: minted by an authorization server through a grant flow, carrying scopes, an audience and an expiry. An API key has the property but is not the artifact. It is issued from your own dashboard, often never expires, and represents the program itself rather than an app acting for a user. The two look identical on the wire, since both travel as `Authorization: Bearer ...`, which is exactly why they get conflated.

Presenting a bearer credential involves no cryptography on the caller's side at all. You copy the string into a header and send it:

```http
GET /v1/invoices HTTP/1.1
Authorization: Bearer eyJhbGciOi...
```

Those bytes are identical on every request, which is what makes replay trivial. If the token is a JWT there *is* a signature inside it, and that misleads people constantly: the signature is the **issuer's**, made once at issuance, over the claims. It proves who minted the token. It says nothing about this request, and the caller did not produce it.

A **proof-of-possession credential** requires the caller to demonstrate, at *use* time, that they control a key or secret bound to the credential. The credential itself is not enough; the holder must actively prove they are the holder.

| Mechanism | What the holder proves at use time |
| --- | --- |
| **mTLS client certificate** | Possession of the certificate's private key, during the TLS handshake on this specific connection. |
| **HMAC request signing** | Possession of a shared secret, by signing the canonical form of this specific request. |
| **Private-key signed request** | Possession of a registered private key, by signing this specific request. |
| **DPoP-bound OAuth access token** | Possession of a key bound to the token, by signing a small JWT covering this method/URL/timestamp. |
| **WebAuthn assertion** | Possession of the authenticator's private key, by signing a challenge from the relying party. |

The difference comes down to what is actually on the wire:

| | What travels | Replayable |
| --- | --- | --- |
| Bearer token, API key, session id | The secret itself, on every request | Yes, until it expires or is revoked |
| Signed request, DPoP, mTLS | A per-request proof; the key never leaves the caller | No, the proof only fits the request it was made for |

Proof-of-possession dramatically reduces the value of a stolen credential. A leaked bearer token is immediately usable. A leaked DPoP-bound token, or a leaked mTLS cert without its private key, is much less so, the attacker also needs the key, and the key was supposed to be locked down.

But proof-of-possession is not free. It adds protocol complexity. It demands correct canonicalization on the client. It pushes key management onto every caller. And it complicates legitimate intermediaries (gateways, CDNs, debugging tools) that aren't supposed to *use* the credential but do need to *pass it along*.

So the design question is not "which is more secure in the abstract?" Both have legitimate uses. The question is:

> [!TIP]
> The design question isn't which shape is more secure in the abstract. It's whether the threat model justifies possession proof on every request, given the operational cost.

A typical answer looks like:

- Internal, low-blast-radius API → bearer is fine.
- Public API with broad scope → bearer with strong rotation and rate-limiting.
- High-value financial / admin / cross-tenant action → proof-of-possession (mTLS, DPoP, signed requests).
- Service mesh inside a regulated environment → mTLS everywhere as a baseline.

The recurring pattern: bearer is the default because it is ergonomic; proof-of-possession is the upgrade when bearer replay becomes an unacceptable blast radius.

## 4. Authentication versus authorization

This last piece of the arc is a discipline more than a mechanism. **Authentication** produces facts. **Authorization** evaluates whether those facts permit an action. The temptation, always, is to let one masquerade as the other.

Authentication's output is a structured set of facts about the current request:

```text
subject     = user_123
tenant      = acme
client_id   = billing-web
auth_time   = 2026-05-18T08:00:00Z
mfa         = phishing_resistant
session_id  = sess_abc
key_id      = ak_123
```

None of those facts says what the user is *allowed* to do. They just say *who they are and how they got here*.

Authorization is a *separate* decision that takes those facts plus the action plus the resource plus the environment plus policy:

```text
Can user_123, in tenant acme, with mfa=phishing_resistant,
export invoices for tenant acme right now?

Can client billing-worker, with scope settlements:write,
call POST /settlements for tenant acme?

Can API key ak_123, bound to source network 203.0.113.0/24,
read /v1/production/customers?
```

Weak designs collapse this on purpose, in the name of convenience:

- "The token contains role `admin`, so allow everything.", Authorization smuggled into the credential.
- "The API key exists in our database, so every API is allowed.", Existence treated as permission.
- "The user is logged in, so tenant access is implied.", Login confused with membership.

Each of those works fine until the day it doesn't, and on that day the blast radius is enormous because there is no explicit policy step to point at and fix.

Strong designs keep the two stages crisp:

1. Authenticate. Produce the structured authenticated context.
2. Authorize. Evaluate explicit policy against (principal, action, resource, environment, risk).

A clean separation also pays back in audit and incident response. When something goes wrong, you want logs that say "authenticated as P, authorized to do A on R because of policy X." Squished-together designs can usually only say "the request succeeded, somehow."

This separation is the third leg of the opening frame, what the policy decides, given its own seat at the table. With principals, credentials, validation pipelines, bearer vs proof-of-possession, and the authn/authz split in hand, we are finally equipped to look at concrete credential types. The next arc starts with the simplest and most ubiquitous one: the **API key**.


## 5. What an API key is

An API key is a long random secret the server generated and handed to a non-human caller. The caller sends it back on every request to prove it is the same caller.

Mapped onto the pieces from earlier:

| Piece | For an API key |
| --- | --- |
| Principal | A program: service account, CI job, partner integration, CLI |
| Credential | A long random string the server generated and the client stores |
| Trust anchor | A database row saying this key handle belongs to that principal |
| Authenticated context | `principal_id`, `tenant_id`, `key_id`, `scopes` |
| Authorization | A separate policy check, every time |
| Rotation and revocation | Explicit, self-serve, fast |

What the caller *does* with the secret is a separate choice, and the same key record supports three. Take `ak_live_7M4P2Q9K.cLH6xPp7dFrS0xqQ3...`, where `ak_live_7M4P2Q9K` is the public handle and the tail is the secret:

```http
# 1. Bearer, the secret itself travels, on every request
Authorization: Bearer ak_live_7M4P2Q9K.cLH6xPp7dFrS0xqQ3...

# 2. HMAC signing, only the handle travels; the secret is the HMAC key
Authorization: SIGv1 key_id=ak_live_7M4P2Q9K signature=<HMAC(secret, canonical_request)>

# 3. Asymmetric signing, there is no shared secret; the server stores a public key
Authorization: SIGv1 key_id=ak_live_7M4P2Q9K signature=<sign(client_private_key, canonical_request)>
```

Stripe and OpenAI use the first. AWS SigV4 and Stripe's outbound webhook signatures use the second. OAuth's `private_key_jwt` client authentication is the third, where the customer generates the key pair and registers only the public half.

> [!IMPORTANT]
> An API key is a high-entropy shared secret. Bearer or signing is a decision about how the API *uses* it, not a property of the key. The same string can travel in a header on every call, or never leave the client.

The rest of this part assumes mode 1, because that is what most API keys do. Modes 2 and 3 get their own sections. Note what mode 2 needs from the format: the handle travels so the server knows which secret to load, while the secret stays home.

Bearer keys fit where the holder is a program in a controlled environment:

| Good fit | Why |
| --- | --- |
| Backend services | The key lives in a server-side secret store and never sees a human. |
| Partner integrations | One organization calling another's API as itself. |
| CLIs | A developer runs commands as themselves or as a service. |
| CI jobs | A pipeline calls APIs to deploy, fetch, or publish. |
| Server-side scripts | Cron jobs and tooling already running in trusted environments. |
| Service accounts | Long-running automation, not tied to one human's lifecycle. |

They break wherever that environment is not controlled:

| Bad fit | Why it breaks |
| --- | --- |
| Browser JavaScript | The key is in the page. Users and attackers can read it. |
| Mobile app binary | Embedded secrets get extracted routinely. |
| Long-lived human login | Humans need MFA, logout, idle timeout. A key carries none of it. |
| Delegated user consent | "User X lets app Y call API Z for them" needs OAuth, not a shared secret. |
| Per-user authorization | One key per integration is too coarse when each request needs a user's permissions. |

An API key proves one thing: the caller knows a shared secret. Not which device sent the request, not which process, not which human. Everything else is layered on top, source-IP allowlists, rate limits, per-key scopes, audit attribution.

## 6. API key format: handle and secret

A good API key has two parts. A public handle for lookup, and a secret body for proof.

```text
ak_live_7M4P2Q9K.cLH6xPp7dFrS0xqQ3...long_random_secret...
```

| Part | Role |
| --- | --- |
| `ak_` | Type prefix. Lets secret scanners and log redactors find these strings. |
| `live_` or `test_` | Environment marker, so a test key is never mistaken for a production one. |
| `7M4P2Q9K` | The public handle, often called `key_id`. Used for lookup, support, and display. |
| `.` | Separator, so it is obvious which part is identifier and which is secret. |
| `cLH6xPp7dFrS0xqQ3...` | The secret body. The high-entropy material the holder presents. |

The handle is what makes the key operable. The server looks the record up directly instead of hash-matching every row. A customer can paste a handle into a support ticket and the engineer can find the record without ever seeing the secret. Dashboards and audit logs have something safe to print. And `live_` beside `test_` keeps the two environments visibly apart, which heads off a whole class of "we paged production by accident."

The secret body is the credential, and the database does not store it. It stores a verifier derived from it, usually an HMAC under a server-side pepper:

```text
key_id              = ak_live_7M4P2Q9K
public_prefix       = ak_live_7M4P2Q9K
secret_verifier     = HMAC(server_pepper, secret_body)   -- or salted hash
principal_id        = service_account:invoice-sync
tenant_id           = acme
environment         = live
display_name        = "Invoice sync, prod"
status              = active
created_at          = 2026-05-01T00:00:00Z
expires_at          = 2026-08-01T00:00:00Z
last_used_at        = 2026-05-17T13:42:00Z
last_used_region    = us-east-1
last_used_ip_hash   = sha256("203.0.113.42")
created_by          = user_99
rotated_from_key_id = ak_live_3RPT8B11
policy_version      = v2
```

Why HMAC rather than bcrypt or argon2. Those are built for passwords, which humans choose and which therefore have low entropy; the slowness is what makes guessing them infeasible. An API key is server-generated with 128 bits or more of randomness, so guessing is already off the table and slowness buys nothing. What you need instead is for a stolen database to be useless on its own. Keep the pepper outside it, in a KMS or an HSM, and an attacker needs two breaches rather than one.

> [!WARNING]
> A database leak should not hand over usable API keys. If the design cannot promise that, the rest of the API-key architecture does not matter much.

## 7. Verifying an API key

Verification is not "look the key up and compare." It is a pipeline of small gates, each with its own failure mode:

```text
1.  Extract credential from an *allowed* location
    (typically Authorization: Bearer ... or X-API-Key: ...).
2.  Reject if the credential appears in a forbidden location
    (e.g., query string, if policy forbids that, and it usually should).
3.  Parse the credential into public_prefix + secret_body.
    Reject malformed structure early.
4.  Look up the key record by public_prefix or key_id.
    Reject if no such record exists.
5.  Reject if the record is disabled, expired, deleted,
    environment-mismatched, or its tenant is suspended.
6.  Compute the verifier over the presented secret_body
    using the same construction as storage
    (HMAC(server_pepper, secret_body), salted hash, etc.).
7.  Compare the computed verifier to the stored verifier
    using a constant-time comparison.
8.  Load principal and tenant from the key record.
9.  Load key-level policy (scopes, source networks, rate limits).
10. Apply rate limits and abuse controls.
11. Record safe last-used metadata (timestamp, region, ip hash , 
    not the key itself).
12. Attach the authenticated context to the request and continue.
```

Four of those gates carry more weight than they look:

| Gate | Why |
| --- | --- |
| 2, forbidden locations | If policy bans keys in URLs, reject them there. Accepting whichever location a key arrives in is how permissiveness becomes an incident. |
| 5, status checks | Disabled, expired, deleted, tenant-suspended, environment-mismatched. All five, before any cryptographic work, because they are cheap. |
| 7, constant-time compare | Subtle enough to get its own section, next. |
| 11, last-used metadata | Worth having, for spotting compromise and sizing rotation windows. Store a timestamp, a region, a hash of the source IP. Never the credential, never raw headers. |

The output is deliberately narrow:

```text
This request presented a currently accepted API key
mapping to principal P under tenant T,
with key_id K, scopes S, and metadata M.
```

That is all authentication produces. What P may then do is a separate decision.

## 8. Constant-time comparison

Step 7 said constant-time comparison. Here is why.

A naive byte comparison:

```text
function compare(presented, expected):
    for i in 0 .. len(expected):
        if presented[i] != expected[i]:
            return false
    return true
```

It returns faster when the first byte is wrong than when the first ten are right. The gap is nanoseconds, but an attacker who measures response times across many requests learns how many leading bytes matched, then extracts the secret one byte at a time. This is a **timing side channel**.

A constant-time compare touches every byte either way:

```text
function constant_time_compare(presented, expected):
    if len(presented) != len(expected):
        return false      // length is generally fine to leak
    diff = 0
    for i in 0 .. len(expected):
        diff |= presented[i] XOR expected[i]
    return diff == 0
```

Every iteration runs. The answer comes from the accumulated XOR, not from when a branch fired.

Three things worth knowing. Length is safe to leak, because well-designed keys are fixed-length and an attacker already knows the size. High-entropy random secrets resist byte-by-byte extraction better than passwords do, since guessing the next byte costs far more in a larger space, but use the constant-time function anyway because it costs nothing. And constant time in your code is not constant time on the wire: network jitter and scheduling usually swamp the signal. None of that makes the control optional.

> [!NOTE]
> Constant-time comparison does nothing if the secret was already logged, accepted over plain HTTP, stored in plaintext, or pasted into an exception message.

## 9. Authorization for API keys

The common failure is treating a key as a shadow password for the whole account: no scope, no expiry, no source restriction, still working years after the integration that minted it was switched off.

Authentication produced a fact. This is key `ak_123` for `service_account:invoice-sync` in tenant `acme`. What that key may *do* is a separate decision, and the policy has to attach to the key, not only to the user or the tenant.

| Dimension | What it limits |
| --- | --- |
| Tenant binding | This key works for tenant `acme` only, so a leak cannot be replayed against another customer. |
| Environment binding | Live against test, separated by prefix and by policy. |
| Allowed APIs and resources | `invoices:*` yes, `users:*` no. Not every key needs the union of everything. |
| Allowed scopes | Read, write, admin, mapped to policy. |
| Allowed source networks | IP allowlist, ASN, or VPC. Catches a key that has left its environment. |
| Required mTLS client cert | Pins the key to a second possession proof. |
| Rate limits per key | Bounds abuse if the key leaks. |
| Quotas per key | Bounds cost and damage. |
| Data residency | This key may reach tenant data in `eu-central-1` and nowhere else. |
| Expiry | A lifetime the key dies at on its own. |
| Break-glass restrictions | Some keys may not perform destructive or cross-tenant actions even when the principal could. |

A key-policy record:

```text
key_id:        ak_123
principal:     service_account:invoice-sync
tenant:        acme
scopes:
  - invoices:read
  - invoices:write
denied_scopes:
  - users:delete
  - data:export
source_networks:
  - 203.0.113.0/24
required_mtls_cert_subject: "CN=invoice-sync-prod.acme.example"
rate_limit:    1000 requests/minute
quota:         10_000_000 requests/month
data_region:   eu-central-1
expires_at:    2026-09-01T00:00:00Z
```

`principal` and `key_id` are not the same thing. The principal is the invoice-sync service account. The key is one set of credentials for it, and the key's policy can be narrower than the principal's. The principal may be allowed to read users in some workflow; this key is not.

> [!TIP]
> For any key design, ask: if this one key leaked tomorrow, how much can it do before detection and revocation catch up?

A design with per-key policy can answer that. "Read and write invoices for tenant `acme`, from the customer's egress range, at 1k req/min, until it expires in three months" is an answer. "It's a customer key, so whatever they can do" is not.

## 10. API key rotation

Keys rarely fail because the cryptography broke. They fail because people handle them, and people paste things into Slack and push things to Git.

| Scenario | Why it forces rotation |
| --- | --- |
| A customer pastes a key into Slack | It is in chat history now, possibly forever, and replacing it should not need a support escalation. |
| A CI job logs environment variables | The value is already in archived build logs and downstream telemetry. |
| A contractor leaves | Access has to be separable from one human's lifecycle. |
| A key lands in Git history | Deleting the commit is not enough. It survives in history, forks, mirrors, and scanners. |
| A vendor asks for headers to debug | A normal support interaction turns into credential exposure. |
| A staging key gets used in production | The environment violation has to be fixed without breaking what is live. |
| A key is six years old | Rotation too painful to do produces permanent credentials. |

Rotation that is rare and difficult does not get done. You end up with old, over-scoped keys nobody feels safe touching. The fix is to make rotation a normal product action rather than an event.

The shape that works is overlap, then retire:

```text
1. Customer creates a replacement key in the dashboard or API.
2. Customer deploys the replacement alongside the old key.
3. The system surfaces `last_used_at` for both keys so the customer
   can see when the old key has stopped being called.
4. Customer disables the old key (still in the system, but rejected).
5. Customer deletes the old key after a safety window.
```

That flow needs specific capabilities behind it:

| Capability | Why |
| --- | --- |
| Multiple active keys per integration | Without overlap, every rotation is a flag-day outage. |
| Human-readable names per key | Operators need to tell "the one in CI" from "the one in prod backups." |
| Safe prefix display (`ak_live_7M4P2Q9K…`) | Support can identify a key without seeing the secret. |
| Per-key `last_used_at` and region | Shows whether the old key is still live anywhere. |
| Creation and revocation audit events | Who did what, when. Needed to reconstruct an incident. |
| Immediate disable, separate from delete | Disable now, delete after a cool-down, recover from mistakes. |
| Expiry policy at tenant or product level | Stops immortal credentials by default. |
| Per-key rate limits and quotas | Limits damage in the gap between leak and revocation. |
| Owner and service-account metadata | Accountability outlives the human who created the key. |
| Notification before expiry | A surprise outage from an expiring key is worse than the key existing. |

> [!TIP]
> The question for any API-key design is not whether you can issue keys. It is whether a customer or an operator can stop trusting one key without breaking the integration.

## 11. Secret hygiene beyond TLS

TLS protects an API key in transit. The moment TLS terminates, at the CDN or the load balancer or the gateway, the key is plaintext on a machine. Every system that sees the request bytes from there on is a leak path.

| Surface | Why it matters |
| --- | --- |
| Proxy and load balancer access logs | Often capture full request headers by default, before any application redaction. |
| Application logs and error reports | An exception handler can serialize the whole request context, `Authorization` included. |
| Traces and APM breadcrumbs | Spans carry copies of headers, especially with auto-instrumented request objects. |
| Metrics labels | A high-cardinality label holding a key would sit in time-series storage forever. |
| Request replay tools | "Replay this production request" means "replay this credential." |
| Support consoles | Tools that show raw requests widen the access boundary to support staff. |
| Warehouse exports of logs | A temporary log leak becomes a durable, queryable dataset. |
| Crash dumps and core files | Memory snapshots can hold request bytes still in flight. |

Redaction has to cover credential *families*, not one header name, because new ways to carry a credential keep appearing.

| Family | What to redact |
| --- | --- |
| HTTP credential containers | `Authorization`, `X-API-Key`, `Cookie`, `Set-Cookie`, and anything shaped like `*-Token`, `*-Secret`, `*-Key`. |
| OAuth and OIDC secrets | `client_secret`, `refresh_token`, `access_token`, `id_token`, `code`. |
| Federation artifacts | SAML `assertion`, raw signed login response, raw JWT body. |
| Type-prefixed secrets | `ak_live_…`, `sk_live_…`, `ghp_…`, and other well-known service patterns. |

> [!WARNING]
> Do not put API keys in URLs.

URLs leak where headers do not:

| Leak path | Example |
| --- | --- |
| Browser history | The full URL, query string included, is stored locally. |
| `Referer` headers | A downstream site receiving a navigation gets the originating URL. |
| Proxy and CDN access logs | Infrastructure logs URLs by default almost everywhere. |
| Web analytics | Page URLs become events in the analytics warehouse. |
| Screenshots and screen-share | Support tickets and recordings preserve URLs verbatim. |
| Bookmarks | Users save them, and sometimes share them. |

Carry the key in a header the tooling already treats as sensitive:

```http
Authorization: Bearer ak_live_...
```

or, to disambiguate from OAuth bearer tokens:

```http
X-API-Key: ak_live_...
```

Then configure every tool that touches the request to redact those families: gateway, proxy, application logger, tracer, metrics collector, support console, data export. Each layer has its own logging defaults and its own debug escape hatches, so redacting at one point does not cover the rest.

## 12. API keys in browsers

One rule closes out API keys, because breaking it is the most common architectural mistake with this credential type.

**An API key shipped in frontend JavaScript is not a secret.** It is in the page source, in DevTools, in the network tab on every request, in any browser extension that can read page content, and in any XSS payload that runs on the page.

A key in a mobile app binary is the same story. Decompilers exist, and extraction is routine rather than exotic. A key in `localStorage` is stealable by XSS. A key in a public repository gets found by automated scanners within minutes.

None of this stops browsers and mobile apps from calling APIs. It means the API cannot treat an embedded long-lived secret as proof of a confidential client. The credential has to live somewhere else:

| Pattern | Where the secret lives |
| --- | --- |
| Server-side sessions | The browser holds an opaque session id in an `HttpOnly` cookie. The secret stays in the server's session store. |
| OIDC Authorization Code with PKCE | The browser proves it started the flow. Nothing long-lived is embedded in the page. |
| Backend-for-frontend | A small server holds the confidential credentials and exposes a narrow API to the browser. |
| Short-lived access tokens with refresh rotation | The browser only ever holds minutes-old credentials, and rotation kills leaked ones quickly. |
| Platform attestation, on mobile | The platform vouches that this is a real instance of a real app. A signal, not a replacement for authenticating the user. |
| Per-user authorization | Each request is authorized as the user, not as the app's shared secret. |

The shift is this. On a device the user controls, there is nowhere to hide a long-lived secret. So the credential a browser carries is either scoped to the user, like a session id or a per-user access token, or scoped to a single use, like a code or a short-lived token.

An API key can still ride along in a browser as a public identifier, for analytics or routing or client-version tracking. It carries no authority.

## 13. HMAC request signing

A bearer key has one structural weakness. Once the secret is sent, anything that captures the bytes can replay them: an untrusted intermediary, a log it should never have reached, a tool replaying captured production traffic.

Request signing makes the credential prove *this request* rather than just identity. The secret never leaves the client. It is used as the key for a signature over a canonical form of the request.

The client side:

```text
canonical_request =
    method            + "\n" +
    path              + "\n" +
    canonical_query   + "\n" +
    canonical_headers + "\n" +
    body_hash         + "\n" +
    timestamp         + "\n" +
    nonce

signature = HMAC(secret, canonical_request)

send request with:
    Authorization: SIGv1 key_id=ak_123 signature=<hex>
    X-Timestamp: 2026-05-18T08:00:00Z
    X-Nonce: 5f2a...
```

The server side:

```text
lookup secret by key_id
rebuild canonical_request from the request that just arrived
compute expected_signature = HMAC(secret, canonical_request)
constant-time-compare expected_signature with the presented signature
reject if timestamp is outside the allowed skew window
reject if nonce is in the recent-nonces store (if replay protection is required)
load principal from key record
authorize the action
```

`canonical_request` is the **signing input**, and it is a security boundary. Every field inside it is bound to the signature; change one and verification fails. Every field outside it stays mutable, and an attacker can change it while the signature still validates.

So the design work is deciding what goes in:

| Signed? | Otherwise |
| --- | --- |
| Method | A `GET` signature replays as a `POST`. |
| Path | A `GET /balance` signature reaches `POST /transfer`. |
| Body hash | The body is mutable while the signature still verifies. |
| The chosen header list | Pick a list, and reject requests carrying extra security-relevant headers the list does not cover. |
| Host or audience | A request to `api-eu.example.com` replays against `api-us.example.com`. |
| Timestamp, with bounded skew enforced | A captured request replays forever. |
| Nonce, tracked server-side | No "exactly once" semantics; the server must remember recent nonces and reject repeats. |
| Key id | An attacker claims a different key id with the same signature. |

Use it when payload tampering is a concrete threat, webhooks, partner integrations, financial actions. GitHub, Stripe and Slack sign their webhooks for exactly this reason. Use it when requests cross untrusted intermediaries, or when capture-and-replay is real and a timestamp plus a one-use nonce would stop it.

Avoid it when canonicalization will be a bug farm. If clients and server disagree about normalizing headers, encoding the query string, or hashing the body, you lose more requests to broken clients than you would have lost to plain bearer keys. AWS SigV4 is famously precise about canonicalization because ambiguity is expensive. Avoid it too when the threat model does not justify it; an internal control-plane API already behind mTLS gains little from a second signature.

One constraint remains. HMAC signing is symmetric, so the server holds the same secret as the client, and a database leak still surfaces signing material.

## 14. Asymmetric request signing

Swap HMAC for a digital signature and the server stops holding anything that can forge. The client signs with a private key; the server verifies with the public key the client registered earlier.

:: tab HMAC (symmetric)
```text
client:  signature = HMAC(shared_secret, canonical_request)

server:  expected_signature = HMAC(shared_secret, canonical_request)
         constant_time_compare(expected_signature, signature)
```

:: tab Asymmetric (public key)
```text
client:  signature = sign(client_private_key, canonical_request)

server:  lookup registered public key by key_id
         verify(client_public_key, canonical_request, signature)
```

| Property | HMAC signing | Asymmetric signing |
| --- | --- | --- |
| Client holds | Shared secret | Private key |
| Server holds | The same shared secret | Only the public key |
| A server database leak gives | Signing power for that key | Verification power, and no way to forge |
| Key custody | The server is a key holder too, widening the surface | The customer holds the private key; the server holds public material |
| Registration UX | "Here is your secret, save it now or never see it again" | "Generate a key pair locally, send us the public half" |

What that buys: public keys need no protection in the database, so no key-encryption gymnastics and no worry about replication. Customer private keys stay in customer custody, in an HSM or a KMS or a secure enclave, and the server never sees the material. A breach of the server reveals who the customers are, not the ability to act as them.

What it costs: customers have to generate and store private keys correctly, which in practice means shipping them libraries rather than instructions. Onboarding gains a "paste this public key" step, and rotation gains a "register the new one, then disable the old one" step. You pick a suite, ECDSA, Ed25519, RSA, and plan for moving off it later. Canonicalization, freshness and replay are unchanged; none of them get simpler.

The same shape turns up across the rest of the stack under other names:

| Where | What it is |
| --- | --- |
| mTLS client certificates | Asymmetric request signing built into the TLS handshake. |
| `private_key_jwt` client authentication | Asymmetric signing of a small JWT. |
| Signed webhook payloads | The provider signs outbound with its private key; the receiver verifies with the public one. |
| DPoP-bound OAuth tokens | A small signed JWT per call, proving possession of a key. |
| WebAuthn and passkeys | Asymmetric signatures over a server-issued challenge. |

Bearer is the default because it is ergonomic. Proof of possession is the upgrade when a leaked credential costs too much.

## 15. Quick Reference

```text
the two layers
  transport (TLS)      proves which SERVER you reached. says nothing about the caller
  application          proves which CALLER this is. every credential here exists for that

credential shapes
  bearer               possession is sufficient. steal it, use it. simple, and fragile
  proof-of-possession  the holder proves control of a key per request. theft of the
                       transcript buys nothing

api key layout
  handle + secret      ak_live_7c9f2a.<secret>
  the handle is indexed and logged; the secret never is
  store a hash of the secret, never the secret

verifying
  look up by handle, then compare the secret in constant time
  a plain == leaks the secret one byte at a time under timing analysis

rotation
  two live keys at once, overlap window, then retire the old one
  "last used at" is what tells you the old one is actually dead

never in a browser
  a key shipped to a browser or a mobile binary is a published key

request signing
  HMAC        shared secret, the verifier can also forge. fine for one pair of parties
  asymmetric  server stores a public key only, cannot mint. right across a fleet
  sign a canonical request: method, path, sorted query, host, date, body hash
  include a timestamp and reject anything outside the window, or it replays forever
```

## 16. Related Notes

- [Public-Key Cryptography](01-public-key-cryptography.md): why the verifier of an HMAC can forge and the verifier of a signature cannot.
- [Certificates and TLS](02-certificates-and-tls.md): the channel these credentials travel inside, and mutual TLS as the transport-layer alternative.
- [Sessions and JWTs](04-sessions-and-jwts.md): the same problem for a human in a browser.
- [Pre-Signed URLs](07-presigned-urls.md): a signed request handed to a third party as a capability.
- [OCI Request Signing](08-oci-go-sdk-request-signing.md): a full asymmetric signing scheme, worked through.
