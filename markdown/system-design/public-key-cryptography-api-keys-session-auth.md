# Public-Key Cryptography, API Keys, Sessions, JWTs, And SSO

This note is a staff-level walkthrough of the identity and access management stack from the bottom up.

It is organized as a learning path. Each section makes one narrative move: it sets up a problem, introduces one concept, shows the production implication, then hands the reader to the next step.

Read it straight through once. Later, use the headings as review checkpoints.

The goal is not to memorize acronyms.

The goal is to be able to answer, precisely:

- What does this credential prove?
- Who issued it?
- Who can verify it?
- What is the trust anchor?
- Where can it be replayed?
- How is it scoped?
- How is it stored?
- How is it rotated?
- How is it revoked?
- What happens when the supporting system fails?

Most authentication designs become confused because they mix these layers:

| Layer | Question | Examples |
| --- | --- | --- |
| Cryptography | Which primitive protects or proves bytes? | encryption, signatures, hashes, MACs, key agreement |
| Transport security | Which endpoint am I talking to, and are bytes protected in transit? | TLS, certificates, mTLS |
| Application authentication | Which principal made this request? | session cookie, API key, access token, client certificate |
| Federation | Which external authority authenticated the user or client? | OIDC, SAML, enterprise IdP |
| Authorization | What is the principal allowed to do now? | roles, scopes, ABAC, policy engine |
| Operations | Can we observe, rotate, revoke, and recover safely? | audits, key rotation, revocation, incident response |

The staff-level habit is to keep those questions separate until the design intentionally joins them.

## The Journey Map

The note has six arcs. Each arc answers the question the previous arc leaves open.

| Arc | Reader question | What this arc teaches |
| --- | --- | --- |
| Cryptographic primitives | How can parties protect or prove bytes on a hostile network? | Hashes, MACs, signatures, key agreement, and why a public key is not identity by itself. |
| TLS and certificates | How does a browser know it is talking to the intended server? | Certificate chains, trust stores, name matching, forward secrecy, TLS termination, and mTLS. |
| Application credentials | Once transport is safe, how does an app know who made the request? | API keys, bearer credentials, proof-of-possession, key format, rotation, and secret hygiene. |
| Sessions | How does a web app remember a human login safely? | Opaque session ids, cookies, CSRF, XSS tradeoffs, expiry, revocation, and session-store behavior. |
| JWTs | If sessions work locally, why do signed tokens exist? | Portable signed claims, local verification, JWKS, token types, and the revocation tradeoff. |
| Federation | If local sessions work, why do SAML and OIDC exist? | Trusting a login performed by another IdP, then turning that result into local application state. |

That is the learning path:

```text
protect bytes -> bind keys to names -> validate credentials -> remember login -> distribute claims -> federate login
```

## The Core IAM Sentence

A strong identity design says:

> A principal presents a credential. The system validates that credential against a trust anchor, translates it into an authenticated context, authorizes the requested action, records the decision, and preserves a path to rotation and revocation.

Every word matters.

**Principal** is the actor: user, service, workload, device, API client, automation job, tenant, or delegated application.

**Credential** is the thing presented: password, session id, API key, private-key proof, certificate, JWT, SAML assertion, authorization code, refresh token.

**Trust anchor** is the root fact the verifier already trusts: a local session store, a hashed API key record, a configured OIDC issuer, a root CA in the trust store, an IdP signing certificate, a service-mesh CA, or a policy database.

**Authenticated context** is the internal request identity after validation: `user_id`, `tenant_id`, `client_id`, `auth_time`, `mfa_level`, `scopes`, `device_id`, `session_id`, `key_id`, and risk signals.

**Authorization** is a separate decision. Authentication says who or what is acting. Authorization says whether this action is allowed.

**Rotation and revocation** are not cleanup tasks. They are core product requirements for credentials.

## Start With A Hostile Network

Assume the network can read, replay, delay, reorder, drop, and modify bytes.

That is not paranoia. It is the normal security model. A request may pass through Wi-Fi, corporate proxies, CDNs, load balancers, service-mesh sidecars, gateways, TLS terminators, app servers, message queues, and downstream services.

The first design question is not:

```text
Can the client send a secret?
```

The sharper question is:

```text
Can two parties establish useful trust while every byte between them may be observed or modified?
```

Public-key cryptography, TLS, API keys, sessions, JWTs, OAuth, and SSO are different answers at different layers of that question.

## Security Properties Are Not Interchangeable

Use precise words.

| Property | Meaning | Common primitive |
| --- | --- | --- |
| Confidentiality | Unauthorized parties cannot read the data. | encryption |
| Integrity | Unauthorized changes are detectable. | MACs, signatures, AEAD |
| Authentication | A party proves control of a credential or key. | passwords, sessions, signatures, certificates |
| Authorization | A verified principal is allowed to perform an action. | policy, ACLs, roles, scopes |
| Freshness | The message is recent and not a replay. | nonce, timestamp, sequence number |
| Non-repudiation | A signature can be attributed to a key holder under some legal/process model. | digital signature plus key custody |

Many weak designs say "encrypted" when they mean "signed" or "authenticated" when they mean "authorized."

The production review move is to ask:

```text
Which property are we relying on at this exact step?
```

## Symmetric Cryptography Is Fast But Has A Setup Problem

Symmetric encryption uses the same shared secret to protect and read data.

```text
plaintext + shared_secret -> ciphertext
ciphertext + shared_secret -> plaintext
```

Modern systems use symmetric cryptography for bulk traffic because it is fast and efficient.

The problem is setup.

If two parties already share a secret, they can protect traffic. If they do not already share a secret, sending that secret across a hostile network gives it away.

That setup problem is one of the reasons public-key cryptography exists.

## Public-Key Cryptography Splits Authority Into Two Keys

A public-key system creates a key pair:

- The **public key** can be shared.
- The **private key** must remain protected.

The keys are mathematically related, but the public key should not allow an attacker to derive the private key in any practical amount of time.

Security here is not magic. It is an economic and mathematical claim:

```text
Breaking this should be computationally infeasible with current knowledge, hardware, and operational constraints.
```

The private key is the authority.

The public key is how other parties verify or interact with that authority.

## Encryption, Signatures, And Key Agreement Are Different Moves

Public-key systems are often explained poorly because several operations get collapsed into "using public/private keys."

Keep three moves separate.

| Move | Sender uses | Receiver/verifier uses | Gives |
| --- | --- | --- | --- |
| Public-key encryption | Recipient public key | Recipient private key | Confidentiality to the recipient |
| Digital signature | Signer private key | Signer public key | Integrity and proof of private-key control |
| Key agreement | Each party's private value plus peer public value | Same | Shared secret without sending the secret |

If you want only Bob to read a message, encrypt to Bob's public key.

If you want everyone to know Alice approved a message, Alice signs with her private key.

If Alice and Bob want fresh symmetric traffic keys, they run an authenticated key agreement.

Those are not interchangeable.

## Hashes, MACs, And Signatures Have Different Trust Shapes

A cryptographic hash maps bytes to a fixed-size digest.

```text
message -> SHA-256(message) -> digest
```

Useful properties:

- A small input change should radically change the digest.
- It should be infeasible to find a different message with the same digest.
- It should be infeasible to reconstruct the message from the digest.

A hash alone does not authenticate a message. Anyone can hash bytes.

A MAC, such as HMAC, authenticates bytes using a shared secret:

```text
HMAC(shared_secret, message) -> tag
```

Anyone who can verify an HMAC also has the secret needed to create one. That is symmetric trust.

A digital signature authenticates bytes using a private key:

```text
sign(private_key, message_or_digest) -> signature
verify(public_key, message_or_digest, signature) -> valid or invalid
```

Verifiers can check signatures without being able to create signatures. That is asymmetric trust.

This difference matters in federated identity. If every service has an HMAC secret, every service can mint valid tokens. If every service has only a public key, services can verify tokens but cannot mint them.

## Modern Signatures Are Not "Encrypting With The Private Key"

You will hear the shortcut:

> Signing is encrypting a hash with the private key.

That intuition comes from old RSA explanations and is a bad general model.

Modern signature schemes such as ECDSA and EdDSA do not work that way. Even with RSA, real signature schemes include padding and precise algorithm rules.

Use this phrasing instead:

```text
The private key produces a signature over a well-defined signing input.
The public key verifies that signature over the same signing input.
```

That phrasing scales to certificates, JWTs, SAML assertions, signed requests, package signing, WebAuthn, and TLS handshakes.

## Signing Input Is A Security Boundary

The signature only protects the exact bytes or canonicalized structure that were signed.

That sounds obvious until you design real protocols.

For request signing, the signing input may need:

```text
method
scheme
host
path
query
selected headers
body hash
timestamp
nonce
key id
audience
```

If the path is not signed, an attacker may replay the signature to another path.

If the body hash is not signed, an attacker may change the body.

If the host or audience is not signed, an attacker may replay the request to another service.

If there is no timestamp or nonce, a captured valid request may be replayed.

Staff-level design question:

```text
What exactly is bound into the signature, and what remains mutable?
```

## A Public Key Is Not An Identity

If I hand you a public key and say "this is the bank," you have not learned that it is the bank.

You have learned only this:

```text
Someone wants you to use this public key.
```

An attacker can substitute their own public key unless there is a trusted binding between the key and an identity.

Public-key cryptography by itself proves a narrow fact:

```text
This party controls the private key matching this public key.
```

Identity comes from the binding around the key:

- A certificate binds a DNS name to a public key.
- A service registry binds a workload identity to a public key.
- A JWKS entry binds an issuer's key id to a public key.
- A SAML metadata document binds an IdP entity id to a signing certificate.
- A WebAuthn credential registration binds a user's account to an authenticator public key.

The key is a primitive. The binding is the identity system.

## Certificates Bind Keys To Names Under An Issuer

A certificate is a signed statement.

For a website, the useful statement is:

```text
For this validity window, this public key is bound to api.example.com,
and this statement was issued by a certificate authority.
```

Conceptually, a leaf certificate contains:

```text
subject_alt_names: ["api.example.com"]
subject_public_key: K_leaf
issuer: "Intermediate CA"
not_before: 2026-01-01
not_after: 2026-04-01
key_usage: ["digitalSignature"]
extended_key_usage: ["serverAuth"]
serial_number: "..."
```

The certificate authority signs the certificate body.

The client verifies the signature using the issuer's public key.

But that only moves the question upward:

```text
Why should the client trust the issuer public key?
```

That is where certificate chains and trust stores enter.

## Certificate Chain Validation Repeats The Same Primitive

The server usually sends:

```text
leaf certificate
intermediate certificate(s)
```

The browser or operating system already has a local trust store containing root CA certificates. The root is trusted because the platform vendor, enterprise administrator, or local user chose to trust it before this connection.

The server does not make a root trustworthy by sending it.

The client builds and verifies a path:

```text
trusted root public key verifies intermediate certificate
intermediate public key verifies leaf certificate
leaf certificate names api.example.com and contains K_leaf
TLS handshake proves the server controls the private key for K_leaf
```

The chain is not one magical signature. It is signature verification repeated over structured certificate bodies.

![Certificate chain of trust](assets/public-key-cryptography-api-keys-session-auth/04-certificate-chain-of-trust.svg)

The client also checks:

- The chain ends at a locally trusted root.
- Each signature is valid.
- Each certificate is within its validity window.
- The leaf certificate's Subject Alternative Name matches the hostname.
- The leaf certificate is allowed for server authentication.
- Issuing certificates are allowed to act as CAs.
- Issuing certificates are allowed to sign certificates.
- Critical extensions are understood and enforced.
- Path length constraints and name constraints are respected when present.
- Revocation policy is applied according to the client/platform behavior.

Those checks prevent a normal website certificate from acting like a CA.

## Name Matching Is The Point Of Web PKI

For HTTPS, the client is not merely asking:

```text
Is this certificate signed by someone?
```

It is asking:

```text
Is this certificate valid for the DNS name I intended to reach?
```

That intent matters.

If the user connects to:

```text
https://api.example.com
```

then a certificate for:

```text
cdn.example.net
```

must not validate for that connection even if it is otherwise a real certificate.

The trust binding is:

```text
api.example.com -> leaf public key -> private-key proof during TLS
```

Without hostname verification, certificate validation is incomplete.

## Revocation Is Messier Than The Textbook

Certificates can be revoked before expiry if:

- A private key leaks.
- A certificate was mis-issued.
- A domain owner changes.
- A CA violates policy.
- A subordinate CA is compromised.

Mechanisms include:

- Certificate Revocation Lists.
- Online Certificate Status Protocol.
- OCSP stapling.
- Browser-maintained blocklists.
- Short-lived certificates.
- Certificate Transparency monitoring.

In practice, revocation has hard availability and privacy tradeoffs. Many clients historically soft-fail when live revocation checks are unreachable.

That is why modern operations lean heavily on:

- Short certificate lifetimes.
- Automated renewal.
- Certificate Transparency logs.
- Rapid incident response.
- Key inventory.
- Centralized issuance policy.

Revocation is not one switch. It is an operational control plane.

## Certificate Transparency Adds Auditability, Not Trust By Itself

Certificate Transparency makes publicly trusted certificates discoverable in append-only public logs.

CT helps domain owners and browsers detect mis-issued certificates.

It does not replace:

- Chain validation.
- Hostname validation.
- Private-key possession.
- Certificate validity checks.
- Local trust-store decisions.

Think of CT as surveillance of the CA ecosystem.

It helps answer:

```text
Did someone issue a certificate for my name that I did not expect?
```

It does not answer:

```text
Should I trust a random public key?
```

## TLS Does Not Encrypt Data With The Server Public Key

A common weak explanation is:

> TLS encrypts traffic with the server's public key.

That is not the modern model.

Modern TLS uses public-key cryptography mainly to authenticate endpoints and protect key agreement. After the handshake, application data uses symmetric traffic keys.

The shape is:

```text
client connects to api.example.com
server presents certificate chain
client validates name, chain, validity, and policy
server proves possession of the leaf private key
client and server run ephemeral key agreement
both derive symmetric traffic keys
application bytes flow through authenticated symmetric encryption
```

Staff sentence:

> TLS authenticates the endpoint, negotiates fresh traffic keys through an authenticated handshake, and protects application data with symmetric authenticated encryption.

That one sentence separates identity, key agreement, and data protection.

## Diffie-Hellman Is The Shared-Secret Trick

Diffie-Hellman style key agreement lets two parties derive the same shared secret without sending the shared secret over the network.

Each party has:

```text
private value
public value derived from private value
```

They exchange public values. Each combines the peer's public value with its own private value. Both arrive at the same shared secret.

An observer sees the public values but cannot feasibly compute the shared secret.

But unauthenticated Diffie-Hellman has a man-in-the-middle problem. An attacker can run one key agreement with the client and another with the server.

So production protocols authenticate the key agreement transcript.

Key agreement answers:

```text
Can we derive a shared secret?
```

Authentication answers:

```text
With whom did we derive it?
```

## Forward Secrecy Limits Future Key Theft

Forward secrecy means that stealing a long-term private key later should not automatically decrypt old traffic captures.

Modern TLS gets this from ephemeral key agreement. The connection uses fresh temporary key exchange values. The long-term certificate key authenticates the handshake, but the application traffic keys are derived from ephemeral secrets.

If a server's certificate private key leaks next month, an attacker should not be able to decrypt last month's captured TLS 1.3 traffic merely from that private key.

Forward secrecy is one reason the modern explanation "the public key encrypts the traffic" is wrong.

The certificate key authenticates. Ephemeral key agreement produces fresh session secrets. Symmetric keys protect the bulk data.

## TLS Termination Moves The Trust Boundary

TLS protects bytes until TLS terminates.

In many architectures, TLS terminates before the application:

```text
client -> CDN -> load balancer -> gateway -> service mesh -> app
```

Each hop may have a different protection model:

- Public TLS from browser to CDN.
- Private TLS from CDN to origin.
- mTLS inside the mesh.
- Plain HTTP on localhost between sidecar and app.
- gRPC over mTLS between services.

The staff review question:

```text
Where exactly is the credential visible in plaintext?
```

If an API key, session cookie, or bearer token is visible at the gateway, then gateway logs, traces, metrics, debug dumps, and support tooling become part of the credential threat model.

TLS is mandatory. It is not sufficient.

## mTLS Authenticates Both Sides Of The Transport

Standard HTTPS usually authenticates the server to the client.

Mutual TLS also authenticates the client to the server using a client certificate.

The useful claim becomes:

```text
This peer proved possession of the private key corresponding to a client certificate that chains to a trusted client CA or matches configured client metadata.
```

mTLS is common for:

- Service-to-service identity.
- Internal control planes.
- High-trust partner integrations.
- Certificate-bound OAuth clients.
- Workload identity in service meshes.

mTLS is powerful, but it is still transport-layer identity.

Application design must still decide:

- Which client certificate identities map to which principals?
- Which services are allowed to call which APIs?
- How are client certs issued and rotated?
- How is revocation handled?
- How do proxies forward authenticated identity safely?
- What prevents a confused deputy between services?

mTLS proves the peer on a connection. It does not magically design authorization.

## Public-Key Crypto Does Not Solve Key Custody

Private keys are authority-bearing secrets.

The hardest failures are operational:

- Private key in source control.
- Private key in a container image.
- Private key copied into a support ticket.
- Private key available to too many services.
- Private key generated without enough entropy.
- Private key loaded into memory where crash dumps capture it.
- Private key never rotated because rotation breaks clients.

Good key custody usually means:

- Clear ownership.
- Hardware or managed key protection where risk justifies it.
- Least-privilege signing access.
- Auditable signing operations.
- Automated rotation.
- Emergency disablement.
- Inventory of where public keys are trusted.

Cryptography tells you what happens if the private key stays private.

Engineering decides whether it actually stays private.

## Move Up From Transport To Application Authentication

TLS answers:

```text
Am I connected to the endpoint I intended, and are bytes protected in transit?
```

Application authentication asks:

```text
What credential did this request present, and what principal does it prove?
```

An API key, session cookie, JWT, or SSO assertion is usually sent inside TLS. TLS protects the credential while it crosses the network. The application still has to validate the credential.

Do not confuse:

```text
TLS-authenticated server
```

with:

```text
application-authenticated user/client
```

They are different layers.

## A Credential Is Not A Principal

A user is not a session cookie.

A service is not an API key.

A client application is not an OAuth access token.

A credential is evidence. The verifier translates it into a principal.

```mermaid
flowchart LR
    Req[Incoming request] --> Cred[Credential]
    Cred --> Validate[Validation pipeline]
    Validate --> Context[Authenticated context]
    Context --> Authz[Authorization decision]
    Authz --> Handler[Business operation]
    Authz --> Audit[Audit event]
```

This distinction keeps reviews clean.

When a request arrives, ask:

- Which credential was presented?
- Which validation pipeline handled it?
- Which trust anchor was used?
- Which principal did it map to?
- Which authorization policy was evaluated?
- Which audit identity was recorded?

## Bearer Credentials Versus Proof-Of-Possession

A bearer credential means:

```text
Whoever presents it can use it.
```

Examples:

- Session id.
- API key.
- OAuth bearer access token.
- Refresh token.
- Password reset token.

Bearer credentials are simple and widely used. They are also dangerous when leaked because possession is enough.

Proof-of-possession credentials require the caller to prove control of a cryptographic key or shared secret at use time.

Examples:

- mTLS client certificate.
- HMAC request signature.
- Private-key signed request.
- DPoP-bound OAuth access token.
- WebAuthn assertion.

Proof-of-possession reduces replay value, but increases protocol complexity and key-management burden.

The design question is not "which is more secure in the abstract?"

The question is:

```text
Does the threat model justify possession proof on every request?
```

## Authentication And Authorization Must Not Bleed Together

Authentication produces facts:

```text
subject=user_123
tenant=acme
client_id=billing-web
auth_time=2026-05-18T08:00:00Z
mfa=phishing_resistant
session_id=sess_abc
key_id=ak_123
```

Authorization evaluates whether those facts permit an action:

```text
Can user_123 export invoices for tenant acme?
Can client billing-worker call POST /settlements?
Can API key ak_123 read production data?
```

Weak systems hide authorization in authentication artifacts:

- "The token has role admin, so allow everything."
- "The API key exists, so all APIs are allowed."
- "The user logged in, so tenant access is implied."

Strong systems validate identity first, then evaluate explicit policy with tenant, resource, action, environment, and risk context.

## API Keys Are Bearer Secrets For Programs

An API key is usually a high-entropy random secret issued to a non-human client.

Bearer semantics:

```text
Whoever presents the API key is treated as the key holder.
```

API keys work well for:

- Backend services.
- Partner integrations.
- CLIs.
- CI jobs.
- Server-side scripts.
- Customer automation.
- Service accounts.

They are weak for:

- Browser JavaScript.
- Mobile apps where the key is embedded in the binary.
- Long-lived human login.
- Delegated user consent.
- Fine-grained per-user authorization without extra context.

An API key proves knowledge of a shared secret. It does not prove the caller's device, process, or human identity unless the system adds more controls.

## API Key Format Should Separate Lookup From Proof

A good API key format has a public handle and a secret body.

Example shape:

```text
ak_live_7M4P2Q9K.cLH6xPp7dFrS0xqQ3...long_random_secret...
```

The public handle helps with:

- Fast lookup.
- Human support.
- Audit logs.
- Key prefix display.
- Safe last-four identification.
- Environment separation such as `live` versus `test`.

The secret body is the credential.

The database should not store the raw secret.

Store something like:

```text
key_id
public_prefix
secret_hash_or_keyed_hash
principal_id
tenant_id
environment
display_name
status
created_at
expires_at
last_used_at
last_used_region
last_used_ip_hash
created_by
rotated_from_key_id
policy_version
```

Because API keys should be random and high entropy, they are not usually hashed like human passwords with extremely slow password hashing. A keyed hash with a server-side pepper is common. The exact choice depends on your threat model, compliance requirements, and key length.

Invariant:

```text
A database leak should not immediately reveal usable API keys.
```

## API Key Verification Is A Pipeline

Treat API key validation as small gates.

```text
extract credential from allowed location
reject credentials in query strings if policy forbids them
parse prefix and secret body
lookup key record by prefix or key id
reject if missing
reject if disabled, expired, deleted, environment-mismatched, or tenant-disabled
hash or keyed-hash presented secret
constant-time compare with stored verifier
load principal and tenant
load key policy and scopes
apply rate limits and abuse controls
record safe last-used metadata
attach authenticated context to request
```

The output is narrow:

```text
This request presented a currently accepted API key mapping to principal P under tenant T.
```

It is not:

```text
This request can do anything it asks for.
```

Authorization still follows.

## Constant-Time Compare Is A Small But Real Control

Secret comparisons should avoid leaking how many bytes matched through timing differences.

Do not do:

```text
for i in range(len(secret)):
  if presented[i] != expected[i]:
    return false
return true
```

Use a constant-time comparison function after normalizing lengths and formats.

This does not save a design that logs keys or accepts weak secrets, but it is part of a disciplined verification pipeline.

Security engineering is often a pile of small controls that prevent one bug from becoming an incident.

## API Key Authorization Needs Its Own Model

An API key should not be a shadow password for the whole account.

Key-level policy can include:

- Tenant binding.
- Environment binding.
- Allowed APIs.
- Allowed scopes.
- Allowed source networks.
- Allowed mTLS client certificate.
- Rate limits.
- Quotas.
- Data residency constraints.
- Expiry.
- Break-glass restrictions.

Example:

```text
key_id: ak_123
principal: service_account:invoice-sync
tenant: acme
scopes:
  - invoices:read
  - invoices:write
denied_scopes:
  - users:delete
source_networks:
  - 203.0.113.0/24
rate_limit:
  - 1000 requests/minute
expires_at: 2026-09-01T00:00:00Z
```

Staff review question:

```text
If this key leaks, what is the maximum blast radius before detection and revocation?
```

## Rotation Is A Product Feature

API keys fail in ordinary ways:

| Failure | Why rotation must be easy |
| --- | --- |
| A key is pasted into Slack. | The customer needs immediate replacement without a support ticket. |
| A CI job prints environment variables. | The leaked value may already be copied into logs. |
| A contractor leaves. | Ownership and access must be separable from one human. |
| A key lands in Git history. | Deleting the latest commit is not enough; history and forks may preserve it. |
| A vendor sends headers to support. | Normal troubleshooting can become credential exposure. |
| A staging key gets used in production. | Environment boundaries need to be visible and enforceable. |
| A key is ten years old. | Painful rotation creates permanent credentials. |

A mature system supports overlap:

```text
create replacement key
deploy replacement
observe last-used timestamps
disable old key
delete old key after safety window
```

Required capabilities:

| Capability | Purpose |
| --- | --- |
| Multiple active keys per integration | Allows overlap during deployment. |
| Human-readable key names | Lets operators identify what will break. |
| Safe prefix display | Enables support without exposing the secret. |
| Last-used timestamp and region | Shows whether the old key is still live. |
| Creation and revocation audit events | Preserves accountability. |
| Immediate disablement | Supports incident response. |
| Expiry policy | Prevents immortal credentials. |
| Rate limits per key | Bounds abuse after leakage. |
| Owner and service-account metadata | Makes accountability explicit. |
| Notifications before expiry | Prevents surprise outages. |

The operational question is not:

```text
Can we issue keys?
```

It is:

```text
Can customers safely stop trusting one key without breaking everything?
```

## API Keys Need Secret Hygiene Beyond TLS

TLS protects the API key in transit.

After TLS termination, the key may be visible to:

| Surface | Why it matters |
| --- | --- |
| Load balancer and reverse proxy logs | They often capture headers before application redaction. |
| Application logs and error reports | Exceptions can serialize request context. |
| Distributed traces and APM breadcrumbs | Headers may be copied into spans or events. |
| Metrics labels | High-cardinality labels can accidentally preserve secrets. |
| Request replay tools | Replaying production traffic can replay credentials. |
| Support consoles | Human debugging tools can widen access. |
| Data warehouse exports | A temporary log leak can become a durable dataset. |

Do not put API keys in URLs.

Query strings leak through:

| Leak path | Example |
| --- | --- |
| Browser history | The full URL may be stored locally. |
| Referrer headers | A downstream site may receive the original URL. |
| Proxy and CDN logs | Infrastructure often logs URLs by default. |
| Web analytics | Page URLs can be captured as events. |
| Screenshots | Support tickets and recordings preserve URLs. |

Prefer:

```http
Authorization: Bearer ak_live_...
```

or:

```http
X-API-Key: ak_live_...
```

Then configure every layer to redact the credential families, not only one header name:

| Family | Examples |
| --- | --- |
| HTTP credential containers | `Authorization`, `X-API-Key`, `Cookie`, `Set-Cookie` |
| OAuth/OIDC secrets | `client_secret`, `refresh_token`, `access_token`, `id_token`, `code` |
| Federation artifacts | SAML `assertion`, signed login response, raw JWT body |

Observability systems are part of the auth boundary.

## HMAC Request Signing Binds A Secret To A Request

Some APIs use a key id plus shared secret to sign each request.

Client:

```text
canonical_request =
  method + "\n" +
  path + "\n" +
  canonical_query + "\n" +
  canonical_headers + "\n" +
  body_hash + "\n" +
  timestamp + "\n" +
  nonce

signature = HMAC(secret, canonical_request)
```

Server:

```text
lookup secret by key_id
rebuild canonical_request
verify HMAC in constant time
reject stale timestamp
reject reused nonce if replay protection is required
authorize key principal
```

This gives integrity over the signed fields and reduces replay if freshness is enforced.

It is still symmetric. The server needs the same secret or equivalent signing material to verify.

Use HMAC request signing when:

- Payload tampering is a concern.
- Requests cross untrusted intermediaries before verification.
- Replay risk is meaningful.
- Clients can implement canonicalization correctly.

Avoid it when the complexity will create more broken clients than security value.

Canonicalization is where many request-signing schemes hurt.

## Asymmetric Request Signing Changes The Blast Radius

With asymmetric request signing:

```text
client signs request with private key
server verifies with registered public key
```

The server does not need a client shared secret that can mint requests.

Benefits:

- Public keys can be distributed widely.
- Client private keys can stay in customer custody.
- Server database leaks expose public keys, not signing secrets.
- Key-specific verification is clean.

Costs:

- Client key generation and custody.
- Public key registration.
- Key rotation UX.
- Algorithm agility.
- Signature canonicalization.
- Replay prevention.

Related patterns:

- mTLS client certificates.
- Private-key JWT client authentication.
- Signed webhook payloads.
- DPoP-bound OAuth tokens.
- WebAuthn/passkey assertions.

Proof of possession is valuable when stolen bearer tokens are an unacceptable blast radius.

## API Keys Are Bad Browser Secrets

If you ship an API key in frontend JavaScript, it is public.

If you put it in a mobile app binary, motivated attackers can extract it.

If you store it in local storage, XSS can steal it.

If you put it in a public GitHub repo, scanners will find it.

This does not mean browser or mobile apps cannot call APIs. It means the API must not rely on an embedded long-lived secret as proof of a confidential client.

Better patterns:

- Browser login with server-side sessions.
- OIDC Authorization Code with PKCE.
- Backend-for-frontend that holds confidential tokens server-side.
- Short-lived access tokens with refresh-token rotation where appropriate.
- Platform attestation for specific high-risk mobile use cases.
- Per-user authorization instead of app-wide shared keys.

An API key in a browser can identify an application for analytics or coarse quota, but it should not be treated as a secret.

## A Session Is Server-Side Memory Of A Login

Session authentication begins after a user proves identity.

That proof might be:

- Password plus MFA.
- Passkey.
- OIDC login.
- SAML login.
- Magic link.
- Device code flow.
- Account recovery ceremony.

The session is not the login form.

The session is the continuing server-side fact:

```text
browser holds session id S
S maps to user U
U authenticated at time T
U has auth strength A
S expires under idle and absolute bounds
S can be revoked
```

The session id should be:

- Random.
- Opaque.
- High entropy.
- Unpredictable.
- Not meaningful when decoded.
- Stored hashed server-side when feasible.

The browser gets a handle. The server keeps the meaning.

## Cookie-Based Sessions Are A Credential Delivery System

After login, the server sends:

```http
Set-Cookie: __Host-sid=<random_session_id>; Path=/; HttpOnly; Secure; SameSite=Lax
```

The browser stores the cookie and automatically attaches it to later same-site requests.

Server pipeline:

```text
extract sid cookie
hash sid
lookup session record
reject if missing, expired, revoked, tenant-disabled, or user-disabled
load user and tenant context
check auth strength for requested action
refresh idle expiry if allowed
attach authenticated context
```

The cookie proves only:

```text
This browser request carried a currently accepted session id.
```

It does not prove the original human is still present. High-risk actions may need step-up authentication.

## Cookie Flags Are Security Boundaries

Cookie flags are not decoration.

| Flag | Meaning | Staff note |
| --- | --- | --- |
| `HttpOnly` | JavaScript cannot read the cookie through normal browser APIs. | Reduces token theft via XSS, but XSS can still perform actions. |
| `Secure` | Browser sends cookie only over HTTPS. | Required for serious auth cookies. |
| `SameSite=Lax` | Cookie is withheld on many cross-site subrequests. | Good default for many web apps. |
| `SameSite=Strict` | Stronger same-site restriction. | Can break cross-site login and deep-link flows. |
| `SameSite=None` | Allows cross-site cookie use. | Must be paired with `Secure`; use deliberately. |
| `Path` | Limits URL path scope. | Keep narrow if possible. |
| `Domain` | Controls host/subdomain scope. | Avoid broad parent-domain cookies unless needed. |

The `__Host-` prefix is useful for high-value cookies because supporting browsers enforce stronger constraints: Secure, no Domain attribute, and Path set to `/`.

Credential scope is exposure scope.

## Cookies Trade XSS Theft Risk For CSRF Risk

Cookies are automatically sent by the browser.

That ergonomics creates CSRF risk.

If a user is logged into `bank.example`, a malicious site may try to make the user's browser send a state-changing request to `bank.example`. If cookies attach, the request may appear authenticated.

Layered defenses:

- `SameSite=Lax` or `SameSite=Strict` where possible.
- CSRF tokens for state-changing browser requests.
- `Origin` or `Referer` checks on sensitive writes.
- No state changes on `GET`.
- Re-authentication for high-risk actions.
- Idempotency keys for sensitive submissions.

Staff framing:

```text
Session cookies optimize browser ergonomics.
CSRF protection pays for that ergonomics.
```

Local storage flips the tradeoff. It avoids automatic cookie submission, but JavaScript-readable tokens are easier to steal with XSS.

There is no free browser credential store.

## XSS Changes The Session Threat Model

`HttpOnly` stops JavaScript from reading the session cookie.

It does not stop malicious JavaScript from making requests while the user is on the page.

With XSS, an attacker may:

- Perform actions as the user.
- Read data from API responses.
- Change account settings.
- Initiate token refresh calls.
- Bypass CSRF tokens by reading them from the page.

Therefore:

- Use `HttpOnly` cookies for session ids.
- Keep strong Content Security Policy where possible.
- Avoid injecting untrusted HTML.
- Sanitize rich content.
- Protect high-risk actions with step-up authentication.
- Bind sensitive operations to recent auth time or phishing-resistant MFA.

Do not claim `HttpOnly` "solves XSS." It reduces one important exfiltration path.

## Rotate Session IDs At Trust Boundaries

Session fixation happens when an attacker gets a victim to use a known session id, then waits for the victim to authenticate.

Defense:

```text
anonymous session id before login
fresh authenticated session id after login
```

Rotate again when trust meaning changes:

- Login.
- MFA completion.
- Privilege elevation.
- Account recovery.
- Password reset.
- Tenant switch.
- Admin role activation.
- Device trust upgrade.

Keep anonymous state, such as cart or preferences, by migrating it server-side.

Do not preserve the same session handle across a privilege boundary.

Invariant:

```text
More trusted state gets a fresh unpredictable handle.
```

## Sessions Need Idle And Absolute Expiry

Idle timeout answers:

```text
How long since this session was active?
```

Absolute timeout answers:

```text
How long has this session existed, even if active?
```

Use both.

Idle timeout limits abandoned browser risk.

Absolute timeout limits immortal sessions.

Additional clocks may matter:

- `auth_time`: when the user last authenticated.
- `mfa_time`: when MFA last completed.
- `password_changed_at`.
- `account_disabled_at`.
- `tenant_membership_version`.
- `risk_reviewed_at`.
- `device_trust_expires_at`.

For high-risk actions:

```text
require auth_time within last N minutes
require mfa_level >= phishing_resistant
require session risk score below threshold
```

Do not overfit to IP address. Mobile networks, corporate egress, and privacy relays can shift. Use network signals as risk inputs, not identity.

## The Session Store Is On The Hot Path

Every authenticated request may need session lookup.

That makes the session store a production dependency.

Common options:

| Store | Strength | Weakness |
| --- | --- | --- |
| Process memory | Simple and fast | Breaks multi-instance, loses sessions on restart |
| Redis or similar cache | Low latency, natural TTL, common web scale choice | Operational dependency, failover behavior matters |
| Database | Stronger durability and audit simplicity | Higher latency and write pressure |
| Hybrid cache plus database | Balances latency and durability | More invalidation complexity |

Typical session record:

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
session_version
```

Failure mode must be explicit.

For authentication, the default is fail closed:

```text
If we cannot verify the session, do not treat the request as authenticated.
```

For low-risk personalization, graceful degradation may be acceptable.

Name the choice.

## Revocation Needs A Fast Path

Session revocation is needed for:

- Logout.
- Password change.
- Account compromise.
- Device loss.
- Admin disabling a user.
- Tenant membership removal.
- Risk engine action.
- Legal or compliance lock.

Patterns:

- Delete the session record.
- Mark `revoked_at`.
- Maintain user-level `session_version`.
- Maintain tenant-membership version.
- Revoke all sessions for a device.
- Revoke all sessions except current.

Version checks are useful:

```text
session.user_version == user.current_session_version
session.tenant_membership_version == membership.current_version
```

When the account changes, increment the current version. Old sessions fail naturally on next request.

The staff question:

```text
How long after revocation can an old session still be accepted?
```

If caches exist, the answer is not zero unless invalidation is synchronous and reliable.

## Multi-Device Session UX Is Security UX

Users and administrators need to understand active sessions.

Good session management surfaces:

- Device name.
- Browser or app.
- Approximate location.
- Last active time.
- Created time.
- Current session marker.
- Ability to revoke one session.
- Ability to revoke all other sessions.

Security teams need:

- Audit events.
- Risk signals.
- Impossible travel detection where appropriate.
- Session creation source.
- MFA status.
- IP/ASN history with privacy safeguards.

This is not just UI polish.

It is how users recover from compromise.

## Why JWTs Were Created If Sessions Already Work

Server-side sessions are excellent when one application owns the login and can cheaply ask its own session store what a browser cookie means.

That model starts to strain when identity has to cross service, team, region, product, or company boundaries.

With a classic session, the credential is only a handle:

```text
sid=sess_abc -> "ask the session service"
```

That is perfect for a monolith or a web app with a shared session store. It is less convenient when ten APIs, a gateway, a mobile backend, and partner services all need to make local authorization decisions without sharing the same session database.

JWTs were created for the other shape:

```text
token = signed claims envelope
verifier checks signature and claims locally
```

The problem was not that sessions were bad. The problem was that sessions are local memory, while distributed systems often need portable, verifiable statements.

| Pressure | Session-based answer | JWT-style answer | Price paid |
| --- | --- | --- | --- |
| Many resource servers | Every service calls the session store or introspection service. | Services verify signed claims locally. | Revocation and claim freshness are harder. |
| Cross-team APIs | Teams must share session infrastructure or trust a gateway. | Teams trust issuer keys and token contract. | Token validation discipline becomes critical. |
| Federation | Local session id means nothing outside one app. | Issuer can sign claims other parties can verify. | Issuer, audience, and key trust must be configured. |
| Mobile/API clients | Cookie session may not fit every API boundary. | Access token travels in `Authorization` header. | Bearer token theft becomes a major risk. |
| Edge/gateway enforcement | Gateway needs identity facts before app lookup. | Gateway can validate token and route with claims. | Gateway must handle key rotation and validation rules. |

So the right mental model is:

```text
Session id = opaque pointer to server-side state.
JWT = portable signed envelope of claims.
```

If every request goes to one web app, a server-side session is often simpler, more revocable, and safer.

If many independent verifiers need to trust the same issuer without calling the issuer on every request, a signed token becomes attractive.

## JWTs Solve Distribution, Not Revocation

JWTs made one thing easier:

```text
local verification without a central lookup on every request
```

They made another thing harder:

```text
changing your mind before token expiry
```

With a session:

```text
delete session record -> next lookup fails
```

With a self-contained JWT:

```text
token remains valid until exp unless verifier checks extra state
```

That is why mature systems often combine both:

```text
browser -> local server-side session
backend -> short-lived access token for APIs
refresh token -> stored server-side or tightly protected
```

JWTs were not invented to replace sessions everywhere.

They were invented to standardize compact claim envelopes that can be signed, optionally encrypted, passed through HTTP-friendly channels, and verified by parties that trust the issuer.

## JWTs Are Signed Claim Envelopes

A server-side session says:

```text
Here is an opaque handle. Ask the session store what it means.
```

A JWT says:

```text
Here is an encoded envelope of claims. Verify its cryptographic protection and claims before trusting it.
```

Compact JWT form:

```text
base64url(header).base64url(payload).base64url(signature)
```

Example header:

```json
{
  "typ": "JWT",
  "alg": "RS256",
  "kid": "2026-05-key-a"
}
```

Example payload:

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

Base64url is encoding, not encryption.

Anyone holding the token can decode the header and payload.

Do not put secrets in JWT claims unless you are intentionally using encrypted JWTs and every consumer is designed for that.

Most ID tokens and access tokens people call "JWTs" are signed, not encrypted.

## JWT, JWS, And JWE Are Related But Different

JWT is a claims format.

JWS is a signed object format.

JWE is an encrypted object format.

Common identity tokens are JWT claims carried inside a JWS:

```text
signed JWT = claims visible + signature protects integrity
```

An encrypted JWT uses JWE:

```text
encrypted JWT = claims confidential to intended decryptor
```

Signing and encryption answer different questions.

Signed but not encrypted:

```text
Verifiers can see claims and detect tampering.
```

Encrypted:

```text
Only intended decryptors can read claims.
```

Do not rely on JWT opacity unless you are actually using encryption.

## JWT Signatures Reuse The Same Primitive

JWT signing input is:

```text
base64url(header) + "." + base64url(payload)
```

For asymmetric algorithms such as `RS256`, `ES256`, or `EdDSA`:

```text
issuer private key signs signing_input
verifier public key verifies signature over signing_input
```

For `HS256`:

```text
HMAC(shared_secret, signing_input)
```

`HS256` is symmetric. Any verifier with the shared secret can mint valid tokens.

That may be fine for one tightly controlled service issuing and verifying its own tokens.

For federation and multi-service verification, asymmetric signing is usually cleaner:

```text
identity provider keeps private signing key
resource servers get public verification keys
resource servers cannot mint tokens
```

## JWT Validation Is More Than Signature Validation

A valid signature proves only:

```text
Some holder of the signing key signed these exact bytes.
```

The verifier must still decide whether this token is acceptable for this use.

Validation is easier to review as gates:

| Gate | Checks |
| --- | --- |
| Parse gate | Parse safely, reject unsupported token forms, and reject tokens too large for operational limits. |
| Algorithm gate | Accept only configured algorithms; never let the token choose a surprising algorithm. |
| Key gate | Select keys only from trusted issuer metadata; verify signature before trusting claims. |
| Issuer gate | Require the expected `iss`; do not accept tokens from arbitrary issuers. |
| Audience gate | Require the expected `aud`; prevent token reuse across APIs. |
| Time gate | Enforce `exp`, enforce `nbf` if present, and apply bounded clock skew. |
| Purpose gate | Validate token type, profile, or intended purpose. |
| Claim gate | Validate `scope`, `roles`, or entitlements under local policy. |
| Login-flow gate | Validate `nonce` and `azp` where the flow requires them. |
| Replay gate | Track `jti` or equivalent when replay prevention is required. |

Two classic failures:

**Algorithm confusion**: verifier accepts an algorithm the application did not intend.

**Audience confusion**: token minted for one service is accepted by another service because `aud` is ignored.

Rule:

```text
Signature first. Claims second. Purpose always.
```

## JWT Signature Verification Is Not Identity By Itself

A JWT signature check proves a narrow but important fact:

```text
The token bytes were signed by the private key matching this public key,
and the header and payload were not changed after signing.
```

That gives integrity and proof of signing-key possession.

It does not, by itself, prove that the token should be trusted.

A public key is not identity by itself. If an attacker gives you a JWT and also gives you a public key that verifies it, you have learned only this:

```text
The attacker controls the private key matching that public key.
```

You have not learned that the token came from your identity provider.

The identity comes from a trusted binding around the key.

For JWTs, that binding usually looks like this:

```text
trusted issuer configuration
  -> issuer's trusted discovery metadata or JWKS URI
  -> public key selected by kid
  -> signature verifies token integrity
  -> claims prove token purpose
```

A verifier should reason in this order:

```text
1. I trust this issuer because it is configured, not because the token says so.
2. I get verification keys from that issuer's trusted key set.
3. The token's kid selects one key from that trusted key set.
4. That public key verifies the token signature.
5. The iss claim matches the trusted issuer.
6. The aud claim names my API or client.
7. The exp, nbf, token type, and purpose checks pass.
```

So JWT verification is not simply:

```text
Does some public key verify this token?
```

The real question is:

```text
Does a public key trusted for this issuer verify this token,
and do the claims say this token was meant for this use?
```

This is the same lesson as certificates, but at the application-token layer.

A certificate chain binds a public key to a DNS name.

JWT issuer configuration binds a public key set to a token issuer.

The signature then proves integrity under that trusted key.

Staff takeaway:

```text
Signature verification gives integrity and key possession.
Issuer configuration gives identity binding.
Claim validation gives purpose and acceptability.
```

## JWKS Is Key Discovery, Not Trust Discovery

Identity providers publish public keys as a JSON Web Key Set.

A JWT header often includes:

```json
{
  "alg": "RS256",
  "kid": "2026-05-key-a"
}
```

The verifier uses its configured issuer metadata:

```text
trusted issuer -> configured discovery metadata -> jwks_uri -> public keys -> key with matching kid
```

The trust direction matters.

Do not let an arbitrary token tell you where to fetch keys.

Dangerous if accepted without strict allowlisting:

- `jku`
- `x5u`
- Embedded certificates.
- Token-provided issuer discovery from unknown issuers.

Otherwise, an attacker can hand you a forged token and the public key that verifies it.

JWKS answers:

```text
Which public key is this trusted issuer currently publishing for verification?
```

It does not answer:

```text
Should I trust this issuer?
```

That is configuration.

## JWKS Rotation Is A Choreography

Safe signing-key rotation has overlap.

```text
1. Publish new public key in JWKS.
2. Wait for verifiers to refresh caches.
3. Start signing new tokens with new private key.
4. Keep old public key until old tokens expire.
5. Remove old public key after overlap.
```

Failure modes:

- New key not published before signing: new tokens fail.
- Old key removed too early: still-valid old tokens fail.
- JWKS cache too long: verifiers miss rotations.
- JWKS cache too short: issuer outage causes verifier pressure.
- Reused `kid`: wrong key selected.
- Emergency key compromise: normal overlap may be too slow.

Design for routine rotation and emergency rotation separately.

Emergency rotation may require:

- Immediate stop signing with compromised key.
- Revoke or deny tokens signed by compromised key.
- Force session refresh.
- Publish incident-specific metadata.
- Shorten token lifetime during recovery.

## ID Tokens, Access Tokens, And Refresh Tokens Are Different

An **ID token** is for the client application. It says the identity provider authenticated a subject and provides claims about that authentication event.

An **access token** is for a resource server/API. It authorizes access to protected resources.

A **refresh token** is a long-lived credential used to obtain new tokens.

Do not use the terms interchangeably.

| Token | Intended consumer | Usual risk | Staff rule |
| --- | --- | --- | --- |
| ID token | Client / relying party | Login confusion | Validate as login result; do not use as API token. |
| Access token | Resource server | Bearer replay and audience confusion | Validate audience, issuer, expiry, scopes, and purpose. |
| Refresh token | Authorization server | Long-lived account access | Store with strongest available protection and rotate. |

The better design question is:

```text
Which token is this, who consumes it, where is it stored, how is it validated, and how does it die?
```

## Access Tokens Are Not Always JWTs

OAuth does not require access tokens to be JWTs.

An access token can be opaque:

```text
resource server calls introspection or local gateway to validate it
```

or self-contained:

```text
resource server validates JWT signature and claims locally
```

Tradeoff:

| Shape | Strength | Weakness |
| --- | --- | --- |
| Opaque token | Central revocation and policy changes are easier. | Resource server depends on introspection/cache. |
| JWT access token | Local verification, lower per-request dependency. | Revocation and claim freshness are harder. |

JWT access tokens are useful when resource servers and authorization servers are separated by scale, organization, or latency boundaries.

Opaque tokens are useful when central control, revocation, and policy freshness matter more than local verification.

Neither is universally better.

## Stateless JWT Verification Reintroduces State Through The Side Door

JWTs are attractive because verification can be stateless:

```text
verify signature
check claims
accept until exp
```

That removes a session lookup from the hot path.

But real systems still need state for:

- Logout.
- User disablement.
- Device loss.
- Tenant membership changes.
- Scope changes.
- Consent withdrawal.
- Key compromise.
- Replay detection.
- Refresh-token rotation.

Compensating patterns:

- Short-lived access tokens.
- Refresh-token rotation.
- Token introspection.
- Revocation lists.
- Session version claims.
- User version claims.
- Gateway-side token cache with invalidation.
- Server-side browser session plus backend-held tokens.

This is not a contradiction.

It is the identity law of conservation of state:

```text
If the real world can change before token expiry, some state must represent that change.
```

## Browser Token Storage Is Usually The Trap

Browser choices are tradeoffs.

| Storage | Strength | Weakness |
| --- | --- | --- |
| HttpOnly Secure SameSite cookie | Token/session id not readable by normal JS. | CSRF must be addressed. |
| Memory only | Better against persistent theft. | Lost on refresh; XSS can still act while loaded. |
| Local storage | Easy for SPAs. | XSS can steal tokens. |
| Session storage | Slightly narrower lifetime. | XSS can steal tokens. |
| IndexedDB | Large and async. | XSS can steal tokens. |

For many web apps, the strongest architecture is:

```text
OIDC login
backend validates tokens
backend creates HttpOnly Secure SameSite session cookie
browser carries only local session id
backend stores refresh token server-side if needed
```

This is often called a backend-for-frontend pattern.

Pure SPAs can use OIDC, but they need realistic controls:

- Authorization Code with PKCE.
- No implicit flow.
- Short-lived access tokens.
- Refresh-token rotation if refresh tokens are issued.
- Strict redirect URI allowlisting.
- Strong CSP.
- Dependency hygiene.
- XSS risk management.
- Clear logout semantics.

Do not choose storage by convenience alone.

Choose by theft, replay, revocation, and UX tradeoff.

## Why SAML And OIDC Were Created If Sessions Already Work

Sessions answer a local question:

```text
Has this application already authenticated this browser?
```

SAML and OIDC answer a federation question:

```text
How can this application trust a login performed by another identity system?
```

That distinction is the heart of SSO.

A session cookie from `app.example.com` is not meaningful to `hr.example.net`, `salesforce.com`, or `github.com`. Browser cookie scoping intentionally prevents one application from reading another application's session cookie. Even if it could, that would be the wrong trust model: a random app session id should not become an enterprise-wide identity credential.

Before federation, every application had to own login:

| Local-login world | What breaks at scale |
| --- | --- |
| Each app stores or verifies passwords. | Users have too many passwords, and every app becomes a password-risk surface. |
| Each app implements MFA separately. | Security policy becomes inconsistent across the company. |
| Each app has its own user lifecycle. | Employees may keep access after leaving unless every app is updated. |
| Each app has its own login UX. | SSO, conditional access, device policy, and audit are fragmented. |
| Each app must integrate every identity source directly. | SaaS and enterprise integrations become bespoke and brittle. |

SAML and OIDC create a standard handoff:

```text
application redirects user to trusted IdP
IdP authenticates user under central policy
IdP returns signed assertion or ID token
application validates it
application creates its own local session
```

The final step matters. Federation usually bootstraps a local session. It does not remove the need for local session design.

## Why SAML Came First

SAML was built for enterprise web SSO.

The world it served looked like this:

```text
large company
central identity provider
many SaaS and internal web applications
browser redirects and form posts
XML security standards
enterprise metadata exchange
```

SAML gave enterprises a standard way to say:

```text
This user authenticated at our IdP.
Here are signed attributes about them.
This assertion is intended for this Service Provider.
It is valid only for this time window and recipient.
```

That solved a real business problem: SaaS applications no longer needed to collect employee passwords directly. They could trust signed assertions from the customer's IdP and create local sessions after validation.

SAML's rough edges come from the era and ecosystem it came from: XML signatures, metadata files, browser POST bindings, entity IDs, assertion consumer service URLs, and complex enterprise rollout behavior.

The trust idea is still modern:

```text
central IdP authenticates -> app validates signed result -> app creates local session
```

## Why OIDC Was Created After SAML And OAuth

OAuth 2.0 became the standard way for a client to get an access token for an API.

But OAuth by itself does not answer the login question cleanly:

```text
Who is the user, and how did they authenticate?
```

Applications started using OAuth for login anyway, often by calling provider-specific profile APIs after getting an access token. That worked inconsistently because OAuth access tokens were designed for resource access, not as standardized login assertions.

OpenID Connect fixed that by adding authentication semantics on top of OAuth 2.0.

| Need | OAuth 2.0 alone | OIDC addition |
| --- | --- | --- |
| Login result | Not standardized. | ID token. |
| User identity claims | Provider-specific profile API. | Standard claims and UserInfo. |
| Token verification keys | Not the core OAuth focus. | Discovery and JWKS patterns. |
| Browser login CSRF/replay protection | App-specific. | `state`, `nonce`, and code flow guidance. |
| Modern app fit | API authorization framework. | Web, mobile, SPA, and API-friendly login layer. |

OIDC is easier than SAML for many modern systems because it uses JSON, HTTP redirects, JWTs, JWKS, and OAuth 2.0 flows instead of XML assertion machinery.

The practical summary:

```text
SAML standardized enterprise web SSO.
OAuth standardized delegated API authorization.
OIDC standardized login identity on top of OAuth.
```

All three can end in the same place for a web application:

```text
validated external identity result -> local server-side session
```

## OAuth Is Delegated Authorization, OIDC Adds Authentication

OAuth 2.0 is an authorization framework.

It lets a client obtain an access token to call a resource server.

OpenID Connect sits on top of OAuth 2.0 and adds authentication semantics for login, primarily through the ID token and user identity claims.

Weak sentence:

```text
We use OAuth for login.
```

Better sentence:

```text
We use OpenID Connect Authorization Code with PKCE. The identity provider authenticates the user, returns an ID token to the relying party, and the app creates its own local session after validating the ID token.
```

OAuth access tokens are for APIs.

OIDC ID tokens are login results for clients.

SSO is the product experience built on top of those trust flows.

## OIDC Outsources Login, Not Your Session Model

Single Sign-On means the application delegates primary user authentication to an identity provider.

Core shape:

```text
application starts login
identity provider authenticates user
identity provider returns signed login result
application validates result
application creates local session
```

The application still owns:

- Local session lifetime.
- Local logout.
- Tenant mapping.
- Authorization model.
- Account linking.
- Step-up requirements.
- Audit logging.
- Risk handling.
- User deprovisioning behavior.

SSO means:

```text
We trust an external authority for authentication.
```

It does not mean:

```text
We no longer need local identity design.
```

## Authorization Code With PKCE Is The Modern Browser Shape

OpenID Connect uses OAuth flows.

For browser and native login, the modern default is Authorization Code with PKCE.

PKCE adds proof that the party redeeming an authorization code is the party that started the flow.

![OIDC code flow with PKCE](assets/public-key-cryptography-api-keys-session-auth/05-oidc-code-pkce-flow.svg)

Login start:

```text
generate state
generate nonce
generate code_verifier
code_challenge = base64url(SHA-256(code_verifier))
redirect browser to authorization endpoint with:
  response_type=code
  client_id
  redirect_uri
  scope=openid ...
  state
  nonce
  code_challenge
  code_challenge_method=S256
```

Callback:

```text
GET /callback?code=abc&state=original_state
```

Backend:

```text
validate state
redeem code at token endpoint with code_verifier
receive tokens
validate ID token
create local session cookie
```

PKCE check at the authorization server:

```text
SHA-256(code_verifier) matches stored code_challenge
```

The authorization code is not the login result.

The ID token is the signed login result.

The local session is how the application remembers the login.

## `state` And `nonce` Defend Different Things

`state` binds the redirect response to the login attempt the client started.

It helps prevent CSRF and mix-up-style confusion in the redirect flow.

`nonce` binds the ID token to the authentication request.

It helps prevent replay of an ID token into a different login attempt.

Do not use one and assume you got the other for free.

Login attempt record:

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

On callback:

```text
state matches pending login attempt
issuer/client/redirect_uri match expected flow
code redeemed with original code_verifier
ID token nonce matches pending login attempt
```

These checks defend the protocol edges, not just the token body.

## ID Token Validation Is A Login Ceremony

An ID token is a JWT with OIDC-specific meaning.

Relying party validation includes:

```text
issuer is exactly configured issuer
signature validates under issuer's trusted keys
aud contains this client_id
azp is valid when required
exp and iat are acceptable
nonce matches login attempt
auth_time satisfies max_age if requested
acr/amr satisfy app policy if required
subject is stable under issuer
token was received through the expected flow
```

Then the application maps:

```text
issuer + subject -> local user/account
```

Do not map only by email unless the system has explicitly reasoned through email verification, issuer authority, tenant ownership, and account-linking risk.

For enterprise SSO, the same email address from two issuers may not mean the same organizational authority.

Stable identity key:

```text
(issuer, subject)
```

Human-facing email is an attribute, not always a primary key.

## Access Token Validation Belongs To The Resource Server

The resource server validates access tokens for API access.

Validation includes:

- Trusted issuer.
- Signature or introspection result.
- Audience/resource indicator for this API.
- Expiry and not-before.
- Token type.
- Scopes or entitlements.
- Client constraints.
- Sender constraint such as mTLS or DPoP if required.
- Tenant boundary.
- Local authorization policy.

Do not let a frontend client decide that an access token is valid for an API.

The API is the relying party for access tokens.

The browser client is not the authority over API authorization.

## OAuth Client Types Matter

Confidential clients can keep secrets.

Public clients cannot.

Examples:

| Client | Can keep long-term secret? | Common pattern |
| --- | --- | --- |
| Server-rendered web app | Yes, if backend controlled | Authorization Code, backend session |
| Backend-for-frontend | Yes | Authorization Code, HttpOnly session |
| SPA only | No | Authorization Code with PKCE, careful token storage |
| Native mobile app | No in the OAuth sense | Authorization Code with PKCE using system browser |
| CLI | Usually no, unless device-bound | Device code or Authorization Code with PKCE |
| Backend service | Yes | Client credentials, private-key JWT, or mTLS |

Do not issue a client secret to a SPA and pretend it is secret.

Do not ask a native app to protect a shared secret as if it were a backend.

Use the client type to choose the flow.

## Avoid Deprecated OAuth Shapes In New Designs

For new systems, avoid:

- Implicit flow for browser apps.
- Resource Owner Password Credentials for normal user login.
- Long-lived bearer tokens in JavaScript-accessible storage.
- Wildcard redirect URIs.
- Open redirectors in login callbacks.
- Accepting tokens from arbitrary issuers.
- Accepting access tokens without audience checks.
- Using ID tokens as API access tokens.

Modern baseline:

- Authorization Code with PKCE for browser/native interactive flows.
- Client credentials for service-to-service where no user delegation exists.
- mTLS or private-key JWT for stronger confidential client authentication.
- DPoP or mTLS sender-constrained tokens when bearer replay is too risky.
- Refresh-token rotation when refresh tokens are issued to public clients.

Security guidance changes over time. Design against current best practice, and leave room for algorithm and flow agility.

## Scopes Are Not A Complete Authorization Model

Scopes express delegated permission in the token contract.

Example:

```text
scope: invoices:read invoices:write
```

Scopes are useful, but they are rarely enough.

Authorization also needs:

- Tenant.
- Resource owner.
- Relationship to resource.
- Environment.
- Data classification.
- User status.
- Client status.
- Step-up requirements.
- Risk signals.
- Policy version.

Example:

```text
scope allows invoices:read
but user must also belong to tenant acme
and invoice must belong to tenant acme
and account must not be suspended
and export may require recent MFA
```

Do not put the entire authorization universe into a token and forget local policy.

Tokens carry claims. Services enforce policy.

## Sender-Constrained Tokens Reduce Bearer Replay

Bearer access token:

```text
Anyone holding the token can present it.
```

Sender-constrained token:

```text
The token is bound to a key or certificate, and the caller must prove possession when using it.
```

Common mechanisms:

- mTLS certificate-bound access tokens.
- DPoP-bound access tokens.

The resource server validates both:

```text
token is valid
presenter proves possession of bound key/certificate
proof is bound to method, URL, token, and freshness inputs
```

This reduces the value of leaked tokens.

It does not eliminate all risk:

- The private key can be stolen.
- The client runtime can be compromised.
- Replay windows still need controls.
- Resource servers must actually enforce the binding.

Use sender constraints when bearer replay is a meaningful threat and client complexity is acceptable.

## SAML SSO Is The Same Trust Shape In XML

SAML is older and XML-based, but the core identity shape is familiar.

Service Provider starts or receives a login flow.

Identity Provider authenticates the user.

Identity Provider sends a signed SAML Response or Assertion, often through the browser as an auto-submitted form, to the Service Provider's Assertion Consumer Service endpoint.

Conceptual assertion:

```text
issuer: https://idp.example.com
subject: user_123
audience: https://app.example.com/saml/metadata
recipient: https://app.example.com/saml/acs
not_before / not_on_or_after: time window
in_response_to: original request id
authn_context: how user authenticated
signature: signed by IdP private key
```

Service Provider validates:

- XML signature using configured IdP certificate.
- Issuer.
- Audience.
- Destination and recipient.
- Time window.
- `InResponseTo` for SP-initiated login.
- Subject confirmation method.
- Replay protections.
- Attribute mapping.

Then it creates a local session.

SAML looks different because it is XML and browser-post heavy. The trust shape is the same:

```text
configured issuer signs assertion -> application validates assertion -> local session created
```

## SAML Has Its Own Sharp Edges

SAML failures are often implementation details:

- XML signature wrapping.
- Trusting unsigned attributes.
- Not requiring signed assertions/responses according to policy.
- Weak audience or recipient checks.
- Missing `InResponseTo` validation.
- Accepting assertions outside time bounds.
- Reusing request IDs.
- Confusing entity IDs and endpoints.
- Failing open during metadata rotation.

SAML metadata is configuration with security meaning.

Treat IdP certificates like signing trust anchors:

- Pin expected IdP entity ID.
- Store expected signing certificate(s).
- Support rollover with overlap.
- Validate destination and ACS URL.
- Keep clock skew bounded.
- Log assertion IDs and request IDs safely.

The XML shape is annoying, but the same staff invariant applies:

```text
Never trust an identity assertion until signature, issuer, audience, time, recipient, and replay context all line up.
```

## Enterprise SSO Is Also A Lifecycle Problem

Login is only one part of enterprise identity.

Enterprise customers care about:

- Just-in-time user creation.
- SCIM provisioning and deprovisioning.
- Group and role mapping.
- Domain verification.
- Tenant routing.
- IdP-initiated versus SP-initiated login.
- Multiple IdPs per organization.
- Break-glass local admin access.
- Session duration policy.
- MFA policy.
- Audit export.
- Emergency disablement.

The dangerous failure is a user leaving the company but retaining access because the SaaS app only learns identity at login time.

Mitigations:

- SCIM deprovisioning.
- Periodic group sync.
- Short local session lifetime for enterprise tenants.
- User status checks on each request or via cache with invalidation.
- Tenant-level session version.
- Admin-triggered revoke-all.

SSO authenticates. Provisioning and policy keep access current.

## Logout Is Not One Button

There are often multiple sessions:

```text
identity provider session
application local session
API refresh-token family
mobile app session
browser tab memory
service worker cache
downstream app sessions
```

Logging out of the application may clear only the local session.

Logging out of the IdP may not reliably notify every relying party.

Protocol-level single logout exists, especially in SAML, but it is operationally fragile because every participant has to receive, validate, and honor logout messages.

Design logout explicitly:

- Local logout always revokes the local session.
- Global logout attempts IdP logout when supported.
- Refresh tokens are revoked or rotated out.
- Browser cookies are cleared with matching path/domain flags.
- Back-channel logout is treated as best-effort unless proven reliable.
- Sensitive apps require server-side revocation, not just deleting client storage.

Staff question:

```text
After the user clicks logout, which credentials can still be used and for how long?
```

## Account Linking Is A High-Risk Identity Join

Account linking turns multiple identity proofs into one local account.

Examples:

- Link Google login to existing email/password account.
- Link enterprise SSO account to existing SaaS user.
- Link GitHub identity to CI/CD permissions.
- Link new IdP to old tenant domain.

Danger:

```text
Attacker controls an identity with the same email string and links into a victim account.
```

Safer patterns:

- Use `(issuer, subject)` as federated identity key.
- Require existing session re-authentication before linking.
- Require proof of control of both accounts.
- Verify email only when issuer is authoritative for that email/domain.
- Require tenant admin approval for enterprise IdP linking.
- Audit every link/unlink event.
- Notify affected users.

Identity joins are authorization events, not convenience UX.

## Tenant Routing Must Happen Before Trust Is Assumed

Multi-tenant SSO often needs tenant routing:

```text
user enters email
app discovers tenant
app redirects to tenant's configured IdP
IdP returns assertion
app maps assertion to tenant user
```

Sharp edges:

- Email domain may belong to multiple tenants.
- A tenant may have multiple IdPs.
- Users may be guests in other tenants.
- IdP-initiated login may skip the normal routing UI.
- An attacker may try to use a valid assertion from one tenant against another.

Validation must bind:

```text
issuer
subject
tenant
client_id/entity_id
redirect_uri/ACS
audience
```

Never treat a signed assertion as globally valid just because the signature is good.

The assertion is valid under a configured tenant relationship.

## End-To-End Flow - Browser Web App

Typical secure web app:

```text
1. Browser connects over HTTPS.
2. App redirects to OIDC provider using Authorization Code with PKCE.
3. IdP authenticates user.
4. Browser returns with code and state.
5. Backend validates state and redeems code with verifier.
6. Backend validates ID token.
7. Backend maps issuer+subject to local user.
8. Backend creates server-side session.
9. Browser receives HttpOnly Secure SameSite session cookie.
10. Each request resolves session and authorizes action.
11. Logout revokes local session and optionally starts IdP logout.
```

Important separations:

- TLS protects transport.
- OIDC authenticates the user through the IdP.
- ID token is a login result.
- Local session powers the web app.
- Authorization remains local policy.

## End-To-End Flow - Machine API Key

Typical partner API:

```text
1. Client calls API over HTTPS.
2. Client sends API key in Authorization header.
3. Gateway redacts credential from logs.
4. Auth service parses key prefix.
5. Auth service verifies secret hash.
6. Key record maps to service account and tenant.
7. Rate limits apply per key, tenant, and route.
8. Authorization checks scopes and tenant/resource ownership.
9. Audit logs record service account and key id.
10. Last-used metadata updates asynchronously or with sampling.
```

Important separations:

- API key authenticates a program or service account.
- API key is not a user session.
- TLS is mandatory but not enough.
- Key-level policy limits blast radius.
- Rotation and revocation must be self-service.

## End-To-End Flow - Signed Service Request

High-trust service-to-service request:

```text
1. Client holds private key or HMAC secret.
2. Client builds canonical request.
3. Client signs method, path, selected headers, body hash, timestamp, nonce, audience.
4. Server identifies key id.
5. Server rebuilds canonical request.
6. Server verifies signature.
7. Server rejects stale timestamp or reused nonce.
8. Server maps key to service principal.
9. Authorization policy evaluates service-to-service permission.
10. Audit logs include principal, key id, audience, and signature result.
```

Important separations:

- Signature proves possession for this request.
- Freshness prevents simple replay.
- Audience prevents cross-service replay.
- Canonicalization must be exact.
- Authorization still decides whether the service may call the API.

## End-To-End Flow - JWT Access Token API

API with JWT access tokens:

```text
1. Client obtains access token from authorization server.
2. Client calls resource server over HTTPS.
3. Resource server extracts bearer token.
4. Resource server discovers verifier key from configured issuer/JWKS cache.
5. Resource server verifies signature and algorithm.
6. Resource server checks iss, aud, exp, nbf, token type, scopes.
7. Resource server checks tenant/resource policy locally.
8. Resource server optionally checks revocation/version/introspection.
9. Business logic runs.
10. Audit logs include subject, client id, issuer, token id where safe.
```

Important separations:

- JWT signature validates token integrity and issuer key control.
- Audience decides whether this API should accept it.
- Scopes are claims, not full authorization.
- Revocation freshness is a separate design decision.

## Choosing The Credential Shape

| Scenario | Default credential shape | Why |
| --- | --- | --- |
| Human browser web app | Server-side session cookie after OIDC/SAML login | Revocable, ergonomic, avoids JS token storage |
| Public SPA calling API | Authorization Code with PKCE, short access tokens, careful storage | Public client cannot keep secret |
| Backend web app calling API for user | Backend-held tokens plus local session | Keeps refresh tokens away from browser |
| Partner server integration | API key or OAuth client credentials | Simple machine authentication |
| High-risk partner integration | mTLS, signed requests, or sender-constrained tokens | Reduces replay value |
| Internal service mesh | mTLS workload identity plus policy | Strong transport identity |
| Mobile app login | Authorization Code with PKCE using system browser | Native app cannot keep client secret |
| CLI | Device code or Authorization Code with PKCE | Good UX without embedding user password |
| Webhook receiver | Provider-signed payload or HMAC signature | Verifies sender and payload integrity |

This table is not law.

It is a starting point for threat modeling.

## Failure Mode Matrix

| Component fails | Bad fail-open outcome | Common fail-closed outcome | Staff design note |
| --- | --- | --- | --- |
| Session store | Accept unauthenticated requests | Users temporarily cannot authenticate | Auth usually fails closed; personalize features may degrade. |
| JWKS fetch | Accept tokens without current keys | New tokens may fail after cache expires | Cache keys with sane TTL; support emergency rotation. |
| Introspection endpoint | Accept expired/revoked tokens | APIs reject valid tokens during outage | Use bounded cache only if risk permits. |
| Rate limiter | Unlimited abuse | Legit clients blocked | Auth endpoints often fail closed or degrade to local limits. |
| Revocation stream | Old sessions/tokens stay accepted | More lookups to source of truth | Define max stale window. |
| IdP outage | Login fails | Existing local sessions continue until expiry | Separate login availability from app session availability. |
| Clock skew | Valid tokens rejected or expired tokens accepted | Login/API failures | Monitor NTP; use bounded skew. |
| Logging redaction | Credential leakage | Loss of debugging detail | Redaction must win. |

Staff-level systems write these choices down before the incident.

## Observability Must Not Become Exfiltration

Authentication systems need rich observability:

| Signal | Why operators need it |
| --- | --- |
| Login success/failure | Detect attacks, outages, and UX breakage. |
| Token validation failures | Spot issuer, audience, expiry, and key-rotation problems. |
| API key usage | Attribute machine traffic and detect stale or leaked keys. |
| Session creation/revocation | Reconstruct account access and logout behavior. |
| Rotation events | Prove credential lifecycle actions happened. |
| Suspicious source changes | Feed risk detection and incident response. |
| Rate limit decisions | Separate abuse from legitimate throttling. |
| Authorization denials | Debug policy and detect probing. |
| IdP errors | Distinguish app failures from upstream identity failures. |

But observability must not capture credentials.

Log policy:

| Usually safe to log | Unsafe to log |
| --- | --- |
| Key id or prefix | Raw API key |
| Token issuer | Session id |
| Token audience | Refresh token |
| Token `kid` | Access token |
| Session id hash prefix | ID token |
| User id | Authorization code |
| Tenant id | Client secret |
| Client id | Password |
| Decision reason | SAML assertion |
| Request id | Raw signed assertion or credential body |

Production incident pattern:

```text
The system was secure until debug logging turned credentials into data warehouse rows.
```

Design redaction as part of auth, not after it.

## The Staff Review Checklist

Use this matrix when reviewing an auth design.

| Review area | Questions to ask |
| --- | --- |
| Credential meaning | What principal does this credential authenticate? Is it user, service, device, workload, tenant, or delegated client? Is it bearer or proof-of-possession? Is it long-lived or short-lived? |
| Trust anchor | What does the verifier already trust: local database, root CA, OIDC issuer metadata, SAML IdP certificate, service-mesh CA, or customer-registered public key? |
| Validation | Is signature, MAC, or secret verification done correctly? Are issuer, audience, time, nonce, state, and token purpose checked? Are algorithms allowlisted? Are keys selected only from trusted metadata? Is replay prevented where needed? |
| Storage | Where is the credential stored on the client and server? Is the server storing raw secrets? Can JavaScript read it? Can logs, traces, metrics, or crash dumps capture it? |
| Scope and authorization | What can the credential do? Is tenant and resource ownership checked locally? Are scopes too broad? Is step-up needed for sensitive actions? Is least privilege possible? |
| Rotation and revocation | How is routine rotation done? How is emergency rotation done? How fast does revocation take effect? What caches can keep old credentials alive? Can customers or admins self-serve recovery? |
| Failure | What fails open? What fails closed? What degrades? What is the maximum stale trust window? How do operators know? |
| Audit | Which actor, credential id, and tenant are recorded? Are secrets redacted? Can an incident responder reconstruct the decision? |

## Interview Framing

If asked to explain this stack in an interview, do not start by listing technologies.

Start with trust:

```text
At the transport layer, TLS uses certificate-backed public keys to authenticate the server, authenticated key agreement to derive fresh symmetric traffic keys, and symmetric encryption to protect bytes.

At the application layer, the request presents a credential such as a session id, API key, or access token. The server validates that credential against a trust anchor, maps it to a principal, then authorizes the action.

For browser users, I usually prefer OIDC/SAML login into a server-side HttpOnly cookie session because it is revocable and keeps refresh tokens away from JavaScript.

For machine clients, API keys are simple bearer credentials, while mTLS, HMAC request signing, private-key JWT, or DPoP add proof-of-possession when bearer replay is too risky.

For JWTs, signature validation is only the first step. Issuer, audience, expiry, algorithm, key source, token type, and purpose are all part of validation.
```

That answer shows you can separate primitives, protocols, products, and operations.

## The Final Invariants

Defend these invariants in every IAM design.

Private keys stay in trusted custody and every verifier knows exactly which public keys it trusts.

TLS is mandatory for credential transport, but credential exposure after TLS termination is still part of the threat model.

API keys are high-entropy bearer secrets with public handles, hashed storage, redaction, scoped authorization, rate limits, audit trails, rotation, and immediate revocation.

Sessions are random opaque handles mapped server-side, delivered through secure cookies, rotated at trust boundaries, protected against CSRF, bounded by idle and absolute expiry, and revocable.

JWTs are validated against trusted issuer metadata, expected algorithms, signature keys, issuer, audience, expiry, token type, purpose, and replay requirements.

OIDC and SAML assertions are signed login results from configured issuers. Applications validate them, map them carefully, and create local sessions.

Authorization is a separate policy decision after authentication.

Logs, traces, metrics, support tools, and data exports must never become credential storage.

Failure modes are explicit. Authentication usually fails closed. Non-security personalization may degrade. Token and key caches have bounded stale windows.

The staff bar is not:

```text
We added auth.
```

The staff bar is:

```text
We know exactly what each credential proves, where trust starts, where trust ends, how the credential is scoped, how it can be replayed, how it can be rotated or revoked, and what happens when every dependency fails.
```

## Standards Worth Reading

These are useful source documents to revisit when designing real systems:

| Area | Source |
| --- | --- |
| TLS | [TLS 1.3: RFC 8446](https://www.rfc-editor.org/rfc/rfc8446.html) |
| Certificates | [X.509 PKI certificate validation: RFC 5280](https://www.rfc-editor.org/rfc/rfc5280.html) |
| Cookies | [HTTP cookies: RFC 6265](https://www.rfc-editor.org/rfc/rfc6265.html) and the current 6265bis draft family |
| OAuth core | [OAuth 2.0 framework: RFC 6749](https://www.rfc-editor.org/rfc/rfc6749.html) |
| Bearer tokens | [OAuth 2.0 bearer token usage: RFC 6750](https://www.rfc-editor.org/rfc/rfc6750.html) |
| OAuth security | [OAuth 2.0 Security Best Current Practice: RFC 9700](https://www.rfc-editor.org/rfc/rfc9700.html) |
| PKCE | [PKCE: RFC 7636](https://www.rfc-editor.org/rfc/rfc7636.html) |
| Native apps | [OAuth 2.0 for Native Apps: RFC 8252](https://www.rfc-editor.org/rfc/rfc8252.html) |
| mTLS tokens | [OAuth 2.0 mutual TLS and certificate-bound tokens: RFC 8705](https://www.rfc-editor.org/rfc/rfc8705.html) |
| DPoP | [DPoP sender-constrained tokens: RFC 9449](https://www.rfc-editor.org/rfc/rfc9449.html) |
| JWT | [JWT: RFC 7519](https://www.rfc-editor.org/rfc/rfc7519.html) |
| JWT security | [JWT Best Current Practices: RFC 8725](https://www.rfc-editor.org/rfc/rfc8725.html) |
| JWT access tokens | [JWT Profile for OAuth 2.0 Access Tokens: RFC 9068](https://www.rfc-editor.org/rfc/rfc9068.html) |
| OIDC | [OpenID Connect Core 1.0](https://openid.net/specs/openid-connect-core-1_0.html) |
