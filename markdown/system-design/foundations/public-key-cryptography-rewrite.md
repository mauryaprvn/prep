# Public-Key Cryptography, API Keys, Sessions, JWTs, And SSO

A walkthrough of the identity and access management stack, built one beat at a time. Each beat does one thing — sets up a problem, introduces one concept, or anchors an idea with a concrete example — and then stops, ready for the next move.

## "Here Is The Bank's Public Key"

Imagine I walk up to you, hand you a string of bytes, and say:

> Here is the bank's public key. Use it.

What have you just learned?

The honest answer is uncomfortable: almost nothing. You have learned that *someone wants you to use this public key.* You have not learned that this key belongs to the bank, that the bank issued it, or that the bank still controls the matching private key today.

If you go ahead and use it anyway — encrypt your account number to it, trust signatures made under it, anchor your login flow on it — you have not built a secure connection to the bank. You have built a secure connection to *whoever handed you the key.*

That gap is the single most important idea in this whole topic, and it never goes away. It just changes costume. Later, the "key I handed you" becomes a TLS certificate, a JSON Web Key Set, a SAML metadata document, or a WebAuthn registration. The crypto under each of those is rock-solid. None of it answers the question:

> Should I trust this key in the first place?

So we're going to be careful from the start to keep three things separate, because real systems break exactly when they get fused:

- **What the cryptography proves.** A narrow, mechanical fact — for example, "whoever produced this signature controlled the private key matching this public key."
- **What the trust binding adds.** The thing that says "...and this public key belongs to the bank" — a certificate chain, an issuer configuration, a registered IdP, a key registration record.
- **What the policy decides.** The thing that says "...and the bank is allowed to do this action right now, in this tenant, on this resource."

Cryptography alone gives you the first. It does not give you the second or third for free. Confusing the three is how production identity systems get exploited, because each layer has its own failure modes, its own operational story, and its own way of going stale.

Hold that frame. Every layer we add — TLS, API keys, sessions, JWTs, OAuth, OIDC, SAML — is really an answer to one of those three questions at a particular point in the stack. When we get lost, the way out will always be to ask: *which of the three am I actually doing right now?*

## What A Key Pair Actually Proves

We just said the cryptography proves "a narrow, mechanical fact." Let's pin down what that fact is, because almost every later mistake starts with overclaiming this one sentence.

A public-key system generates two related numbers — a **key pair**:

- A **private key**, which must stay protected. This is the authority. Holding it is what gives you any cryptographic power in the system.
- A **public key**, which can be shared freely. This is *not* authority. It is the thing other parties use to *verify* or *interact with* the authority.

The two are mathematically linked, but it should not be computationally feasible to derive the private key from the public key. That is not a magical guarantee — it is an economic claim about today's hardware and today's math. It is enough to build on, as long as we remember it can erode.

Now: a single key pair can be used for three completely different operations, and conflating them is the most common conceptual error in this space.

| Operation | Who uses the private key? | Who uses the public key? | What it gives you |
| --- | --- | --- | --- |
| **Public-key encryption** | The recipient, to *decrypt* | The sender, to *encrypt to* the recipient | Confidentiality *to* the recipient |
| **Digital signature** | The signer, to *produce* a signature | Anyone, to *verify* the signature | Integrity, plus proof the signer controlled the private key |
| **Key agreement** | Each party, combined with the other's public value | Same, mirrored | A shared secret that was never transmitted |

These are not interchangeable moves with the same keys:

- If you want only Bob to read your message, you **encrypt to Bob's public key**.
- If you want everyone to be able to check that Alice approved a message, **Alice signs with her private key**.
- If Alice and Bob want a fresh symmetric secret to encrypt a conversation, they **run a key agreement**.

Notice what each move actually proves, narrowly:

- Encryption proves *confidentiality* to a key holder. It says nothing about who sent the message.
- A signature proves *the signer controlled the private key* at the moment of signing. It says nothing about who the signer "is" in the real world.
- Key agreement proves *two parties derived the same secret*. It says nothing about who those two parties are.

That last column — "what it says nothing about" — is exactly the gap the trust binding has to close. The crypto is doing its job. It is just doing a smaller job than people often assume.

One last thing to flag now, even though we'll come back to it: you will hear the old shortcut *"a signature is just encrypting a hash with the private key."* For RSA in its earliest forms there was a kernel of truth to it, but it is a bad general model. Modern signature schemes — ECDSA, EdDSA, RSA-PSS — are their own algorithms with their own rules. The cleaner mental model is:

> The private key produces a signature over a well-defined signing input. The public key verifies that signature over the same signing input.

That phrasing will carry us through certificates, JWTs, SAML assertions, signed webhook payloads, and TLS handshakes without ever needing to be amended.

## Hashes, MACs, And Signatures Have Different Trust Shapes

We've talked about signatures, but signatures are only one of three ways to make claims about bytes. Each has a different *trust shape* — meaning a different answer to the question "who has to know what, in order to produce or verify this thing?"

Start with the simplest: a **cryptographic hash**.

```text
message -> SHA-256(message) -> 32-byte digest
```

Useful properties: a small change in input radically changes the digest; it should be infeasible to find a second message that hashes to the same digest; and you cannot reconstruct the message from the digest.

But hashing requires no secret. *Anyone* can hash *any* bytes. So a hash, on its own, authenticates nothing. If I hand you a digest, I have not proven I wrote the message. I have only proven I know how to run SHA-256.

A **MAC** — most commonly HMAC — fixes that by adding a shared secret:

```text
HMAC(shared_secret, message) -> tag
```

Now to *produce* a valid tag, you need the secret. To *verify* a tag, you also need the secret. That gives you authentication of the bytes — but it's symmetric: every party who can verify a tag can also forge one. This is **symmetric trust**: verifiers and producers live on the same side of the line.

A **digital signature** breaks that symmetry:

```text
sign(private_key, message) -> signature
verify(public_key, message, signature) -> valid or invalid
```

Now only the holder of the private key can produce signatures, but *anyone* with the public key can verify them. Verifying does not give you the power to forge. This is **asymmetric trust**: producers and verifiers live on different sides of the line.

Putting them next to each other:

| Primitive | What you need to verify | What you need to produce | Trust shape |
| --- | --- | --- | --- |
| Hash | Nothing | Nothing | None — no authentication |
| MAC (e.g., HMAC) | The shared secret | The same shared secret | Symmetric — verifier = potential forger |
| Signature | The public key | The matching private key | Asymmetric — verifier ≠ forger |

This distinction will come back in force when we talk about federated identity. If every service in a system has the HMAC secret needed to verify a token, then every service can also *mint* tokens — which means a compromise of any one service compromises the identity of the whole fleet. If every service instead has only the *public key* of a central issuer, services can verify but not mint, and a compromised service cannot forge identity for anyone else.

The crypto primitive you pick at this layer determines the blast radius later.

## Symmetric Crypto Is Fast, But Has A Setup Problem

If asymmetric trust is so useful, why don't we use public-key crypto for everything? Performance.

Symmetric encryption uses one shared secret to both protect and read data:

```text
plaintext + shared_secret -> ciphertext
ciphertext + shared_secret -> plaintext
```

Modern symmetric algorithms (AES-GCM, ChaCha20-Poly1305) are wildly fast — often hardware-accelerated, often gigabits per second per core. Public-key operations are orders of magnitude slower per byte. For bulk traffic — the actual contents of a TLS connection, a large file, a streaming video — you want symmetric.

But symmetric crypto has one painful prerequisite: the two parties already need to share the secret. And that's exactly the problem an adversarial network creates. If Alice has to *send* the secret to Bob first, and the network can read everything between them, the network has the secret too. Symmetric crypto protects bytes brilliantly, *once* you've already solved key distribution. It does nothing to help you solve key distribution itself.

This is the gap public-key cryptography was invented to close. Asymmetric crypto can do something symmetric crypto cannot: let two strangers establish a shared secret across a hostile network without ever transmitting that secret in the clear. Once that secret exists, fast symmetric crypto takes over for the actual data.

The real-world pattern, which we'll see repeatedly:

```text
asymmetric crypto for setup and authentication
symmetric crypto for bulk data protection
```

TLS does exactly this. So does most of disk encryption, secure messaging, and signed-and-encrypted email. Public-key crypto is the bootstrap; symmetric crypto is the workhorse.

So the next question is: *how* does asymmetric crypto let two strangers agree on a secret without transmitting one?

## Key Agreement Is The Shared-Secret Trick

The mechanism is called **key agreement** — the classic example is Diffie-Hellman, and modern TLS uses an elliptic-curve variant — and the magic is that two parties can derive *the same* shared secret without ever sending that secret over the wire.

The shape, intuitively, is:

```text
Each party has a private value (kept secret) and a public value (derived from it, sent over the wire).

Alice has: a_private, a_public
Bob has:   b_private, b_public

Alice sends a_public to Bob.
Bob sends b_public to Alice.

Alice computes: combine(a_private, b_public) -> shared_secret
Bob computes:   combine(b_private, a_public) -> shared_secret

Both arrive at the same shared_secret.
```

An eavesdropper sees `a_public` and `b_public` go past on the wire, but cannot feasibly combine them into the shared secret without one of the private values. The math underneath (discrete logarithms, elliptic curves) is designed so that the *forward* direction — making the public value from the private value — is cheap, while the *backward* direction is computationally infeasible.

Now, the catch — and this catch matters a lot for understanding TLS: **unauthenticated key agreement has a man-in-the-middle problem.** If an attacker sits between Alice and Bob, the attacker can run one key agreement with Alice (pretending to be Bob) and a separate key agreement with Bob (pretending to be Alice). Both Alice and Bob end up with valid shared secrets — but the secrets are *with the attacker*, not with each other.

So in practice, key agreement is always paired with authentication of *who* you're agreeing with. The two answer different questions:

```text
Key agreement answers: Can we derive a shared secret?
Authentication answers: With whom did we derive it?
```

That second question is exactly where certificates, public-key identity binding, and the rest of the trust-binding apparatus enter. Key agreement gives you a shared symmetric secret with *somebody*. The authentication step pins down *who that somebody is*.

This is the seed of the TLS handshake. We'll come back to it when we walk through what TLS is actually doing — because the popular shorthand "TLS encrypts data with the server's public key" is wrong, and key agreement is a big part of why.

## The Signing Input Is A Security Boundary

We've now said three times that a signature protects "the exact bytes that were signed." That phrase deserves its own beat, because it's the silent assumption behind every signature-based protocol — TLS, JWTs, SAML, signed webhooks, request signing — and the most common place those protocols fail.

A signature does not protect "the request" or "the message" or "the document." It protects, exactly, the **signing input**: a precisely defined sequence of bytes that the signer ran through the signing algorithm. Anything *not* part of the signing input is mutable. An attacker can change those bytes and the signature still verifies — because the signature was never claiming anything about them in the first place.

Take request signing as a concrete example. The signing input for a signed HTTP request typically needs:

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

Now think about what happens if any of those are missing.

| If this is not in the signing input… | …an attacker can do this |
| --- | --- |
| `path` | Replay a `GET /balance` signature against `POST /transfer` |
| `body hash` | Keep your signature, swap the body to something else |
| `host` or `audience` | Forward the request to a different service that trusts the same signer |
| `method` | Replay a read signature as a write |
| `timestamp` or `nonce` | Capture a valid request and replay it later |
| selected security headers | Strip or change auth-adjacent headers without invalidating the signature |

Every "the signature still validated, but the wrong thing happened" incident is some version of this table.

The same idea reappears in higher layers under different names. A JWT's `aud` claim binds the token to its intended audience — and is only effective because `aud` is *inside* the signed payload. A SAML assertion's `Recipient` and `AudienceRestriction` elements do the same job for XML. A TLS handshake mixes a transcript hash into the final key derivation so that an attacker who tampers with handshake messages breaks the resulting keys.

The staff-level habit is to ask, of any signature in any design:

> What exactly is bound into the signing input, and what is left mutable?

If the answer to "what's mutable" includes anything that affects authorization or routing, the signature is doing less work than it appears to.

## A Vocabulary Check Before We Climb

We're about to leave pure crypto and start stacking trust binding on top of it. Before we do, it's worth pinning down six words that get used loosely in everyday speech and very precisely in security writing. Almost every confused security review you'll ever see is two people using one of these words to mean two different things.

| Property | What it means | Common primitive |
| --- | --- | --- |
| **Confidentiality** | Unauthorized parties cannot *read* the data. | Encryption (symmetric, public-key, or AEAD) |
| **Integrity** | Unauthorized *changes* to the data are detectable. | MACs, signatures, AEAD |
| **Authentication** | A party proves control of a credential or key. | Passwords, sessions, signatures, certificates |
| **Authorization** | A *verified* principal is allowed to perform a particular action. | Policy, ACLs, roles, scopes |
| **Freshness** | The message is recent and is not a replay of an older one. | Nonces, timestamps, sequence numbers |
| **Non-repudiation** | A signature can be attributed to a key holder under a specified legal or process model. | Digital signature plus key custody |

A few traps these definitions head off:

- "Encrypted" and "signed" are not synonyms. Encryption gives confidentiality. Signatures give integrity and (asymmetric) authentication. AEAD modes give both at once but you should still be precise about which property you're relying on at any given step.
- "Authenticated" and "authorized" are not synonyms either. Authentication is "I know who you are." Authorization is "given that, I am letting you do this." Many sloppy designs let one masquerade as the other.
- "Freshness" is often the missing word in replay incidents. The signature was valid. The data was unchanged. It was just *old*, and nobody checked.
- "Non-repudiation" is partly a cryptographic property and partly an *operational* one — it depends on how the private key was managed, who could have touched it, and whether the audit trail can be defended. A signature alone does not give you non-repudiation; a signature plus credible key custody might.

When you find yourself in a security review and the conversation feels muddy, the recovery move is almost always:

> Which of these properties are we relying on at this exact step, and which primitive is providing it?

That sentence cuts through a lot of fog.

## A Brief Map Of The Road Ahead

We've finished the crypto-primitives arc. Before we climb into trust binding and application identity, here's the shape of the remaining journey, so you can see where each later beat is going to land.

| Arc | The reader question it answers | What it teaches |
| --- | --- | --- |
| Crypto primitives *(just covered)* | How can parties protect or prove bytes on a hostile network? | Hashes, MACs, signatures, key agreement, signing input, and why a public key is not identity by itself. |
| TLS and certificates | How does a browser know it is actually talking to the intended server? | Certificate chains, trust stores, name matching, forward secrecy, TLS termination, mTLS. |
| Application credentials | Once transport is safe, how does the *application* know who made the request? | API keys, bearer vs proof-of-possession, request signing, secret hygiene. |
| Sessions | How does a web app remember a human login safely? | Opaque session ids, cookies, CSRF, XSS, expiry, revocation, the session store. |
| JWTs | If sessions work locally, why do signed tokens exist? | Portable signed claims, local verification, JWKS, token types, the revocation tradeoff. |
| Federation (OAuth / OIDC / SAML) | If local sessions work, why do SAML and OIDC exist? | Trusting a login performed by another IdP, then turning that result into local application state. |
| End-to-end and operations | How do all of these pieces actually fit together in production, and how do they fail? | Worked flows, credential-shape selection, failure modes, observability, the staff review checklist. |

In one line, the trajectory is:

```text
protect bytes -> bind keys to names -> validate credentials -> remember login -> distribute claims -> federate login -> operate it safely
```

Each arc answers the question the previous arc leaves dangling. The frame from Beat 1 — crypto proof, trust binding, policy decision — applies inside *every* arc. The mechanics change. The three questions don't.

With that map in hand, we can start the next arc, which picks up where the crypto-primitives arc just left us: we have signatures and key agreement, but a public key alone is not an identity. So how does a browser ever know that the public key it just received actually belongs to the bank?

## Certificates Bind Keys To Names Under An Issuer

The answer the web settled on is the **certificate**: a signed statement from a trusted party that binds a public key to a name, for a specific window of time, for a specific set of uses.

A certificate isn't magic. It's an application of the primitive we already have — a digital signature — to a small, structured document describing a key. For a website, the statement the certificate is making is roughly:

> For this validity window, this public key is bound to `api.example.com`, and this statement was issued by *me*, the certificate authority.

Conceptually, a leaf web certificate carries something like:

```text
subject_alt_names:      ["api.example.com"]
subject_public_key:     K_leaf
issuer:                 "Intermediate CA"
not_before:             2026-01-01
not_after:              2026-04-01
key_usage:              ["digitalSignature"]
extended_key_usage:     ["serverAuth"]
serial_number:          "..."
```

The CA signs the body of the certificate with its own private key. When a client receives the certificate, it can verify that signature using the CA's public key. If the signature checks out, the client has cryptographic evidence that *this CA* asserted *this binding*.

But notice what just happened: we used a public key (the CA's) to verify a signature, but we had to get *that* public key from somewhere too. The problem we set out to solve — "should I trust this public key?" — hasn't disappeared. It has just been pushed one level up.

```text
Why should the client trust the CA's public key?
```

That recursion is exactly what certificate chains and trust stores resolve.

## Certificate Chain Validation Is The Same Primitive, Repeated

When a server presents its identity, it actually sends a *chain*:

```text
leaf certificate           (for api.example.com)
intermediate certificate   (signed the leaf)
[optionally, more intermediates]
```

What the server does *not* send — and could not be trusted to send if it tried — is the **root**. The root is held in the client's local **trust store**: a list of root CA certificates that the platform vendor, the operating system, the browser, or the enterprise administrator has decided to trust ahead of time. The root is trusted because the *client* chose to trust it, before this connection ever happened. A server cannot make a root trustworthy by sending it.

The client then builds and verifies a path:

```text
trusted root public key      verifies   intermediate certificate
intermediate public key      verifies   leaf certificate
leaf certificate names       api.example.com   and contains K_leaf
TLS handshake proves         the server controls the private key for K_leaf
```

The chain is not one magical signature. It is the same `verify(public_key, message, signature)` primitive we already know, applied repeatedly down a chain of structured documents.

![Certificate chain of trust](assets/public-key-cryptography-api-keys-session-auth/04-certificate-chain-of-trust.svg)

But "the signatures verify" is only part of what a serious client checks. The full validation pass looks more like this:

| Check | Why it matters |
| --- | --- |
| Chain terminates at a locally trusted root | Without it, the chain proves nothing — anyone can mint signatures with their own root. |
| Each signature is valid | The basic integrity guarantee. |
| Each certificate is within its validity window | Expired certificates may correspond to keys that are no longer protected. |
| Leaf certificate's SAN matches the hostname | Without this, *any* valid certificate could impersonate *any* site. (Next beat.) |
| Leaf is allowed for server authentication | Stops a certificate issued for one purpose being used for another. |
| Intermediates are allowed to act as CAs (`basicConstraints: CA:true`) | Stops a regular leaf certificate from acting as an issuer. |
| Intermediates have key usage permitting certificate signing | Same idea — narrows what each cert in the chain can do. |
| Critical extensions are understood and enforced | If a certificate marks an extension as critical and the verifier doesn't understand it, the verifier must reject — fail-closed against unknown rules. |
| Path length and name constraints are respected when present | Lets a CA say "this sub-CA may only issue under `*.example.com`" or "no further sub-CAs allowed." |
| Revocation policy is applied per platform | Revocation is messy enough to deserve its own beat. |

The point of those checks, taken together, is to make sure that a normal-website certificate cannot be turned into an attacker's CA, and that issuance authority does not leak sideways across the ecosystem.

## What Signing A Certificate Actually Means

We've described certificate signing several times now in the abstract. Let's make it mechanical, because once you've watched the bytes move, every later "the signature verifies" stops being magic.

Take a leaf certificate and split it in two:

- The **`tbsCertificate`** — literally "to be signed." This is the structured body: version, serial number, issuer name, validity window, subject name, the subject's public key, and the extensions (SAN, key usage, and so on).
- The **signature** — a separate field appended *after* the body.

Signing is exactly three steps, run by the **issuer** (the CA):

```text
1. Serialize the tbsCertificate to its exact bytes.
2. digest = SHA-256(tbsCertificate bytes)
3. signature = sign(issuer_private_key, digest)
```

Verifying is the mirror, run by anyone holding the issuer's public key:

```text
1. Read the tbsCertificate bytes actually present in the cert.
2. digest = SHA-256(those bytes)
3. verify(issuer_public_key, digest, signature) -> valid / invalid
```

That's it. "Signing a certificate" is not encrypting it, not locking it, not hiding it. It is producing one number — the signature — that only the holder of the issuer's private key could have produced over *those exact body bytes*. You can see it at the bottom of any real certificate:

```text
Signature Algorithm: sha256WithRSAEncryption
Signature Value:
    84:c6:f8:34:d6:9f:eb:e3:44:9b:47:c8:03:cb:db:66:...:c9:c8
```

The algorithm line tells the verifier *how* to check; the value is the number itself. Now look at *what got signed*: the issuer's name, the subject's name, the validity window, and the subject's public key are **all inside the signed body**. That is the whole trick — the signature binds the subject's public key to the subject's name, under the issuer's authority, for a fixed window. It is the same `sign`/`verify` primitive from the hashes-and-signatures beat, applied to a small structured document. Nothing more.

## If The Certificate Is Public, Where Is The Secret?

Here is the question that trips up almost everyone the first time: if I can `cat` the certificate, paste it into a website, and read every field — where is the security? What stops me from *being* `api.example.com`?

The answer is the cleanest idea in this whole arc: **the certificate is public on purpose. The secret is the private key, and the private key is never in the certificate.**

A certificate is a *claim*: "this public key belongs to `api.example.com`, vouched for by this issuer." Claims are meant to be shown to everyone — that's how clients learn what to check. The *power* behind the claim is the matching private key, which lives in a separate file the server never sends:

```text
leaf.crt   ->  public.  Sent on every connection. Contains the public key.
leaf.key   ->  secret.  Never leaves the server. Contains the private key.
```

The private-key file looks nothing like the certificate; it's the thing you guard:

```text
-----BEGIN PRIVATE KEY-----
MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQggi2mvaa2feYP575b
ozalytArYVIalVgzqgs2Xy+cDEyhRANCAAQqHTJCex5z7DxM7/hun9MCsfTdotP6
...
-----END PRIVATE KEY-----
```

So why can't you impersonate the site by copying its public certificate? Because at connection time the server has to *prove possession of the private key* — it signs part of the TLS handshake (the `CertificateVerify` message) with `leaf.key`. You have the public certificate; you do not have `leaf.key`; you cannot produce that signature. **The public claim is copyable. The proof behind it is not.**

This is the first beat's frame, made concrete:

- The **public certificate** carries the *claim* and the *public key*. Copy it all you like.
- The **private key** is the *authority*. Hold it and you can act as the subject. Leak it and so can anyone else.
- The **session keys** (negotiated fresh per connection) are what actually encrypt your traffic — and they're never written down at all.

"I can see the certificate" and "there is still a secret" are both true, and they don't conflict. You are looking at the claim. The secret is the key that backs it, plus the ephemeral keys that protect the bytes. The next beat lays out exactly which parts of a certificate are public and which are secret.

## What's Actually Inside A Certificate

![Anatomy of a certificate: all public, signed by the issuer](assets/public-key-cryptography-rewrite/anatomy-of-a-certificate.svg)

Enough description — here is a real leaf certificate, printed with `openssl x509 -in leaf.crt -text -noout` (hex trimmed for length):

```text
Certificate:
    Data:
        Version: 3 (0x2)
        Serial Number:
            77:34:95:9d:a0:da:7e:c4:e4:39:e7:ce:b6:0d:a8:8b:6f:64:28:2c
        Signature Algorithm: sha256WithRSAEncryption
        Issuer: C = US, O = Example Trust Services, CN = Example Intermediate CA E1
        Validity
            Not Before: Jun 18 18:39:26 2026 GMT
            Not After : Sep 16 18:39:26 2026 GMT
        Subject: C = US, O = Example Corp, CN = api.example.com
        Subject Public Key Info:
            Public Key Algorithm: id-ecPublicKey
                Public-Key: (256 bit)
                pub:
                    04:2a:1d:32:42:7b:1e:73:ec:3c:4c:ef:f8:6e:9f:...
                ASN1 OID: prime256v1
                NIST CURVE: P-256
        X509v3 extensions:
            X509v3 Basic Constraints: critical
                CA:FALSE
            X509v3 Key Usage: critical
                Digital Signature
            X509v3 Extended Key Usage:
                TLS Web Server Authentication, TLS Web Client Authentication
            X509v3 Subject Alternative Name:
                DNS:api.example.com, DNS:www.example.com
            X509v3 Subject Key Identifier:
                C6:A3:44:4E:F9:2C:E2:F7:F0:B3:29:D8:75:57:C7:3B:A4:16:B2:E3
            X509v3 Authority Key Identifier:
                AF:FF:60:51:A9:34:AD:DA:A9:F5:72:2C:D8:CB:51:86:85:05:F2:03
    Signature Algorithm: sha256WithRSAEncryption
    Signature Value:
        84:c6:f8:34:d6:9f:eb:e3:44:9b:47:c8:03:cb:db:66:...:c9:c8
```

Field by field, what each line is doing:

| Field | Value here | What it's for |
| --- | --- | --- |
| `Version` | `3` | X.509 v3 — the version that supports extensions. Effectively always 3 today. |
| `Serial Number` | `77:34:…:2c` | A unique-per-issuer id for this certificate. Used in revocation lists, logs, and CT. Should be unpredictable. |
| `Signature Algorithm` | `sha256WithRSAEncryption` | How the *issuer* signed the body (the issuer's key here is RSA). Tells the verifier how to check. |
| `Issuer` | `CN = Example Intermediate CA E1` | The name of the CA that signed this cert. The next certificate up the chain must carry this as its `Subject`. |
| `Validity` | `Jun 18 → Sep 16 2026` | The window the cert is good for. Outside it, reject. Short here (90 days) on purpose. |
| `Subject` | `CN = api.example.com` | Who the cert is about. Historically the identity; today the SAN is authoritative for hostnames. |
| `Subject Public Key Info` | `EC P-256, pub 04:2a:…` | **The subject's public key** — the thing being bound to the name. The matching private key is *not* here. |
| `Basic Constraints` | `CA:FALSE` (critical) | A leaf; it may *not* sign other certificates. Critical, so a verifier must enforce it. |
| `Key Usage` | `Digital Signature` (critical) | The narrow set of cryptographic operations this key is allowed to perform. |
| `Extended Key Usage` | `serverAuth, clientAuth` | The high-level purposes — here, TLS server (and client) authentication. |
| `Subject Alternative Name` | `api.example.com, www.example.com` | The DNS names the cert is actually valid for. **This is what hostname matching checks.** |
| `Subject Key Identifier` | `C6:A3:…` | A fingerprint of *this* cert's public key. |
| `Authority Key Identifier` | `AF:FF:…` | A pointer to the *issuer's* key — how a verifier quickly finds the right parent certificate. |
| `Signature Value` | `84:c6:…:c9:c8` | The issuer's signature over everything above it. The whole point. |

The single most important row is `Subject Public Key Info`: a certificate exists to bind *that* public key to *that* subject name. Everything else — issuer, validity, usage, SAN — is metadata describing the terms of that binding. And, as the diagram shows, every field here is public; the only secret in the whole system is the private key that matches the public key in this one row.

## A CSR Is A Request To Be Signed, Not A Certificate

Before a CA will sign anything, it has to be *asked*. The ask is a **Certificate Signing Request** (CSR): a small document the subject generates, containing the subject's name and public key, signed by the subject's *own* private key to prove they hold it.

Here is the leaf's CSR, via `openssl req -in leaf.csr -text -noout -verify`:

```text
Certificate request self-signature verify OK
Certificate Request:
    Data:
        Version: 1 (0x0)
        Subject: C = US, O = Example Corp, CN = api.example.com
        Subject Public Key Info:
            Public Key Algorithm: id-ecPublicKey
                Public-Key: (256 bit)
                pub:
                    04:2a:1d:32:42:7b:1e:73:ec:3c:4c:ef:f8:6e:9f:...
                ASN1 OID: prime256v1
                NIST CURVE: P-256
        Attributes:
            Requested Extensions:
                X509v3 Subject Alternative Name:
                    DNS:api.example.com, DNS:www.example.com
    Signature Algorithm: ecdsa-with-SHA256
    Signature Value:
        30:45:02:21:00:eb:8b:15:a4:a5:21:fc:b2:...:4f:97
```

Notice the first line: `Certificate request self-signature verify OK`. The `-verify` flag checked that the CSR was signed by the private key matching the public key *inside* it. That is the CSR's one cryptographic job — prove the requester actually holds the private key for the public key they're asking the CA to certify.

Now read it next to the finished certificate. The difference is the whole point:

| In the CSR (the subject provides) | NOT in the CSR (the CA decides) |
| --- | --- |
| Subject name (`CN`, `O`, …) | Issuer name |
| The subject's public key | Serial number |
| Requested extensions (e.g., SAN) | Validity window (`notBefore` / `notAfter`) |
| A self-signature proving key possession | The final extensions the CA chooses to grant |
| | The CA's signature |

The asymmetry is deliberate. The requester says "here is who I am, here is my public key, and I can prove I hold the matching private key." The CA decides "…and here is how long I'll vouch for that, under what serial, with what powers, signed by me." A CSR is an *application*; the certificate is the approved, countersigned *result*. (And the private key? It never appears in the CSR either — only the public key does.)

## Your First Certificate Is Self-Signed

The fastest way to get a working certificate is to skip the CA entirely and sign your own. Two commands — generate a key, then wrap it in a self-signed certificate:

```bash
# 1. Generate a key pair (an EC P-256 private key; the public key derives from it)
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out selfsigned.key

# 2. Create a certificate signed by that same key
openssl req -x509 -key selfsigned.key -days 365 -out selfsigned.crt \
  -subj "/CN=localhost" \
  -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"
```

(`-x509` is what makes the output a certificate rather than a CSR. To generate the key inline in one shot, pass `-newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes`. If you have ever run `ssh-keygen`, note that it produces SSH keys, a different format — `openssl` is the tool for the X.509 / TLS world.)

Inspect it and the defining property jumps out:

```text
subject = CN = localhost
issuer  = CN = localhost
```

`subject == issuer`. That *is* the definition of self-signed: the certificate's issuer is itself, signed by its own private key. A root CA certificate has exactly this shape — a root is just a self-signed certificate that other parties have *chosen* to trust.

And that word — *chosen* — is why your browser rejects this cert with a scary warning. The crypto is fine; the signature verifies perfectly. What's missing is the trust binding: no trust store on Earth lists `CN=localhost` as an anchor. The cert is a claim that vouches for itself, and a claim that vouches for itself is exactly the "here is the bank's public key" problem from the first beat. Self-signed certs are perfect for `localhost` development, internal tools where you control both ends, or as the root of *your own* CA. They are useless for the public web, whose entire job is to *not* trust claims that vouch for themselves.

So how do you get a certificate that *isn't* self-vouching? You get someone already trusted to sign it. Let's be that someone.

## Running A Tiny CA: Root, Intermediate, Leaf

![Certificate issuance and chain validation, end to end](assets/public-key-cryptography-rewrite/pki-issuance-and-validation.svg)

A real chain has three links: a **root** (self-signed, trusted by clients), an **intermediate** (signed by the root, kept online to do the day-to-day issuing so the root key can stay offline), and the **leaf** (signed by the intermediate, served by the website). Let's build all three with `openssl`.

**Step 1 — the root CA.** Generate its key, then a self-signed root certificate marked as a CA:

```bash
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out root.key
openssl req -x509 -new -key root.key -sha256 -days 3650 \
  -subj "/C=US/O=Example Trust Services/CN=Example Root CA R1" \
  -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -out root.crt
```

`CA:TRUE` and `keyCertSign` are what make this key *allowed to sign other certificates*. Without them, a verifier rejects it as an issuer.

**Step 2 — the intermediate.** Generate its key, make a CSR, and have the root sign it. The `pathlen:0` says this intermediate may issue leaves but no further sub-CAs:

```bash
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out intermediate.key
openssl req -new -key intermediate.key \
  -subj "/C=US/O=Example Trust Services/CN=Example Intermediate CA E1" \
  -out intermediate.csr

openssl x509 -req -in intermediate.csr -CA root.crt -CAkey root.key \
  -CAcreateserial -days 1825 -sha256 \
  -extfile <(printf "basicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign") \
  -out intermediate.crt
```

**Step 3 — the leaf.** Generate the server's key, make a CSR carrying the hostnames, and have the *intermediate* sign it:

```bash
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out leaf.key
openssl req -new -key leaf.key \
  -subj "/C=US/O=Example Corp/CN=api.example.com" \
  -addext "subjectAltName=DNS:api.example.com,DNS:www.example.com" \
  -out leaf.csr

openssl x509 -req -in leaf.csr -CA intermediate.crt -CAkey intermediate.key \
  -CAcreateserial -days 90 -sha256 \
  -extfile <(printf "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\nsubjectAltName=DNS:api.example.com,DNS:www.example.com") \
  -out leaf.crt
```

Now ask each certificate who it's about and who signed it:

```text
leaf.crt          subject = CN = api.example.com
                  issuer  = CN = Example Intermediate CA E1
intermediate.crt  subject = CN = Example Intermediate CA E1
                  issuer  = CN = Example Root CA R1
root.crt          subject = CN = Example Root CA R1
                  issuer  = CN = Example Root CA R1     <- self-signed
```

That's the chain, and it is a simple linked list: **each certificate's `issuer` is the next certificate's `subject`, until you reach a root whose subject equals its own issuer.** A "certificate chain" is nothing more exotic than that ladder.

What the server actually serves is the leaf plus the intermediate, concatenated, leaf first — never the root:

```bash
cat leaf.crt intermediate.crt > fullchain.crt
```

```text
[0] subject = CN = api.example.com            issuer = CN = Example Intermediate CA E1
[1] subject = CN = Example Intermediate CA E1  issuer = CN = Example Root CA R1
```

The root is missing on purpose. The client already has the root — or it doesn't, in which case nothing the server sends can fix that. Which is exactly the next question: how does the client get from this two-cert bundle to "yes, trusted"?

## Peeling The Trust Onion: How Validation Walks The Chain

We have a leaf signed by an intermediate signed by a root, and a client that holds *only* the root. Watch the client turn that into a verdict. Its trust store has one relevant entry:

```text
root.crt   (Example Root CA R1, self-signed, pre-installed)
```

The server sends two certificates (`leaf`, `intermediate`). Validation peels them from the outside in:

```text
depth 0  leaf: api.example.com
         Its issuer is "Example Intermediate CA E1". I don't trust that yet —
         find that issuer's certificate among the ones sent. Found it (depth 1).
         verify(leaf.signature, intermediate.public_key)  -> OK

depth 1  intermediate: Example Intermediate CA E1
         Its issuer is "Example Root CA R1". Is that in my trust store? Yes.
         It is also marked CA:TRUE, so it was allowed to sign the leaf.
         verify(intermediate.signature, root.public_key)  -> OK

depth 2  root: Example Root CA R1
         This is a trust anchor I already hold. Stop. The chain terminates
         at something I trusted before this connection began.
```

`openssl` does exactly this. Give it the trust anchor (`-CAfile root.crt`) and the intermediate (`-untrusted`), and it confirms the path:

```text
$ openssl verify -CAfile root.crt -untrusted intermediate.crt leaf.crt
leaf.crt: OK

$ openssl verify -show_chain -CAfile root.crt -untrusted intermediate.crt leaf.crt
leaf.crt: OK
Chain:
depth=0: CN = api.example.com (untrusted)
depth=1: CN = Example Intermediate CA E1 (untrusted)
depth=2: CN = Example Root CA R1
```

Look closely at that printout: depths 0 and 1 are marked `(untrusted)` — they arrived on the wire and prove nothing by themselves. Depth 2 has no such mark, because it came from the trust store. **Trust enters at exactly one place: the anchor the client already had.** Every signature above it is just the `verify` primitive walking down from that anchor, one layer of the onion at a time.

Now break it. Drop the intermediate and the client can't bridge the gap from leaf to root:

```text
$ openssl verify -CAfile root.crt leaf.crt
CN = api.example.com
error 20 at 0 depth lookup: unable to get local issuer certificate
error leaf.crt: verification failed
```

`error 20: unable to get local issuer certificate` is one of the most common TLS misconfigurations in production, and now you can read it precisely: the client found the leaf, read its issuer (`Intermediate CA E1`), and had no certificate with that subject — not in the trust store, not sent by the server. The chain had a missing link, so the onion couldn't be peeled down to a trusted core. The fix is almost always "the server forgot to send the intermediate" — serve `fullchain.crt`, not bare `leaf.crt`.

This is why the earlier rule held: a server **cannot** make itself trusted by sending a root. If it did, the client would just ask "and why should I trust *that* root?" — and the only honest answer is "you don't, unless it was already in your trust store." Trust is anchored locally, ahead of time, or not at all.

## Identity, Trust Binding, Authentication, Confidentiality — Which Step Proves Which

We now have every moving part on the table, so let's answer the question head-on: when a browser connects to `https://api.example.com`, *which* concrete step establishes *which* property? These four get blurred together constantly, and keeping them apart is the whole skill.

| Property | The question it answers | What actually establishes it | What it does NOT do |
| --- | --- | --- | --- |
| **Trust binding** | "Why should I believe this public key belongs to this name?" | The chain validates to a **locally trusted root** (the onion peel). | Doesn't check the *name* yet, or that the server holds the key. |
| **Identity** | "Is this certificate valid for the name I typed?" | The leaf's **SAN matches the hostname** the client intended to reach. | Doesn't prove the server holds the matching private key. |
| **Authentication** | "Is the server actually the holder of this certificate's key?" | The server **signs the handshake transcript** with `leaf.key` (`CertificateVerify`) — proof of private-key possession. | Doesn't, by itself, say the key belongs to `api.example.com`; that's binding + identity. |
| **Confidentiality** | "Can anyone on the wire read my bytes?" | Fresh **symmetric session keys** from the ephemeral key agreement, used with AEAD. | Doesn't authenticate anyone — which is why it's paired with the three above. |

Read top to bottom, that's the entire TLS promise — and notice the certificate's role in each row. The certificate provides the *material* for trust binding (the chain) and identity (the SAN), and the *public key* against which authentication is checked. It does **not** provide confidentiality; that comes from session keys the certificate only helped authenticate. The popular "TLS encrypts with the certificate" line collapses all four rows into one and gets three of them wrong.

The staff-level habit is to be able to say, for any "secure connection," which row you're leaning on at a given moment:

> The chain gives me binding. The SAN gives me identity. The handshake signature gives me authentication. The session keys give me confidentiality. Drop any one and name what an attacker can now do.

That four-row table is the same crypto-proof / trust-binding / policy frame from the first beat, specialized to the transport layer. It is the exact shape we will meet again at the application layer, where the artifact changes from a certificate to a token but the four questions don't.

## Name Matching Is The Real Point Of Web PKI

Here is a subtle but central point. The browser is not asking the question:

```text
Is this certificate signed by someone trusted?
```

It is asking the much sharper question:

```text
Is this certificate valid for the DNS name I intended to reach?
```

That word — *intended* — does a lot of work. The user typed `https://api.example.com` into the address bar. That intent is the contract the browser has to defend. If a server, sitting at the IP address `api.example.com` resolves to, sends back a perfectly valid certificate for `cdn.example.net` — issued correctly, signed correctly, within its validity window — the browser must still refuse it. It is, after all, a certificate for `cdn.example.net`, not for `api.example.com`.

The full trust binding for HTTPS is:

```text
user intent (api.example.com)
  -> certificate names api.example.com in its SAN
  -> certificate's chain terminates at a trusted root
  -> server proves possession of the leaf's private key during TLS
```

Drop any one of those links and the binding becomes meaningless. A certificate without hostname verification proves only that *somebody* got a certificate signed for *some* name. That isn't identity for *this* connection.

This is the same lesson from Beat 1, now grown teeth. The cryptography proves a narrow fact ("server controls this private key"). The trust binding — chain plus hostname match — is what turns that narrow fact into "and that key belongs to `api.example.com`."

## Revocation Is Messier Than The Textbook

Once you ship a binding, the world keeps moving. A certificate may need to die before its `not_after` for any of these reasons:

- A private key leaks.
- A certificate was mis-issued — for instance, issued to someone who didn't actually control the domain.
- A domain changes hands.
- A CA violates policy and a downstream sub-CA's authority has to be withdrawn.
- A subordinate CA itself is compromised.

The textbook offers several mechanisms for revocation:

| Mechanism | Shape | Painful in practice because… |
| --- | --- | --- |
| **CRL** (Certificate Revocation List) | The CA publishes a periodically updated list of revoked serial numbers. | Lists get large, are fetched on a delay, and clients often cache them. |
| **OCSP** | The client asks the CA "is this serial revoked right now?" over HTTP. | It is an extra network call per connection, leaks browsing patterns to the CA, and the CA's availability becomes part of the user's experience. |
| **OCSP stapling** | The server includes a fresh OCSP response in the handshake itself, on the client's behalf. | Requires server-side configuration and discipline; not all servers staple correctly. |
| **Browser blocklists** | Browser vendors push out targeted revocation data for high-impact cases (e.g., compromised intermediates). | Only covers what the vendor curates; not a general mechanism. |
| **Short-lived certificates** | Don't bother revoking — let expiry handle it. | Requires automated renewal and the operational discipline to actually rotate. |
| **CT monitoring** | Detect bad issuances after the fact. (Next beat.) | Detection, not prevention. |

In practice, every live revocation mechanism has had to make a hard tradeoff: if the revocation source is unreachable at handshake time, do we **fail closed** (reject the certificate) or **soft-fail** (accept it and move on)? Many clients historically soft-fail, because failing closed turns a CA outage into a global internet outage. But soft-failing means an attacker who can block the revocation check can use a revoked certificate. There is no clean answer.

Modern operations have largely shifted the weight off live revocation and onto:

- **Short certificate lifetimes** (days or weeks, not years), so an unrevoked-but-stale certificate naturally dies soon.
- **Automated renewal** (ACME / Let's Encrypt-style flows), so short lifetimes don't crush operators.
- **Certificate Transparency** monitoring, so mis-issuances are detected and addressed across the ecosystem.
- **Centralized issuance policy and key inventory**, so a compromise can be scoped and contained.
- **Rapid incident response playbooks**, because in the bad case, revocation is one tool among several.

Revocation, in other words, is not a single mechanism. It's an operational control plane. The staff-level question is not "do we support revocation?" but:

> If a key leaks at 3 a.m., what is the worst-case time before that certificate stops being honored by clients in the wild, and what does our response runbook look like?

## Certificate Transparency Adds Auditability, Not Trust By Itself

The last piece of the PKI puzzle worth naming is **Certificate Transparency** (CT). CT requires publicly trusted CAs to publish every certificate they issue into append-only public logs. Browsers, in turn, only trust certificates that show up in those logs.

What CT *gives* you:

- A domain owner can search the logs for unexpected certificates issued for their names. ("Wait — why does that CA we don't use have a certificate for `mail.example.com`?")
- Browser vendors and ecosystem watchers can spot CAs misbehaving at scale.
- Mis-issuance is detected, often within hours of issuance.

What CT does *not* give you:

- It does not replace chain validation. A certificate in a log is still only valid if its chain is valid.
- It does not replace hostname verification. A certificate in a log is still only valid for the names it actually contains.
- It does not prove key possession. The TLS handshake still has to do that.
- It does not decide whether a root is trustworthy. That is a local trust-store decision.

In other words, think of CT as **surveillance of the CA ecosystem** rather than as a verification step a single connection performs. It answers:

```text
Did someone issue a certificate for my name that I did not expect?
```

It does not answer:

```text
Should I trust this random public key in front of me right now?
```

That distinction matters because it tells you where CT belongs in the trust binding: it's an *operational* control that makes the whole ecosystem honest, not a *per-connection* check that decides whether to accept a single certificate. With CT plus short-lived certificates plus automated issuance, the modern web has roughly resolved the question Beat 1 opened: a public key, *plus* a chain, *plus* a hostname binding, *plus* an ecosystem watching for mis-issuance, *plus* an operational story for when something leaks, gets you to "yes, this is the bank."

That is the trust binding for the transport layer. Next, we can finally look at what TLS itself is actually doing — because once you understand what the certificates *prove*, the popular shorthand about how TLS works falls apart in instructive ways.

## What TLS Is Actually Doing

You will hear, often:

> TLS encrypts your traffic with the server's public key.

That sentence is wrong, and the way it is wrong is the same way Beat 1 was wrong: it collapses three different operations into one. Modern TLS does not encrypt your application data with the server's public key. It does something more careful, and more interesting, that uses every primitive we've built so far.

Here is the actual shape of a modern TLS connection:

```text
1. Client opens TCP connection to api.example.com.
2. Server presents its certificate chain.
3. Client validates the chain, validity, hostname, and policy.
   (Arc 2 first half.)
4. Server proves it controls the leaf certificate's private key
   by signing handshake transcript data.
5. Client and server run an ephemeral key agreement
   (typically ECDHE over an elliptic curve).
6. Both sides derive fresh symmetric traffic keys from the
   key-agreement secret, mixed with handshake transcript hashes.
7. From this point on, application data flows through an
   authenticated symmetric cipher (typically AES-GCM or ChaCha20-Poly1305).
```

Look at which primitive does which job:

| Job | Primitive doing it |
| --- | --- |
| "Am I talking to the right server?" | Certificate chain validation + hostname match. (Trust binding.) |
| "Does this server actually possess the key in its certificate?" | A *signature* during the handshake, over data both sides can reproduce. |
| "How do we get a shared symmetric secret without sending one?" | Ephemeral key agreement (ECDHE). |
| "How do we protect the actual bytes of the request and response?" | Symmetric authenticated encryption with keys derived from the key agreement. |
| "How do we make sure the handshake itself wasn't tampered with?" | A transcript hash mixed into key derivation, plus a `Finished` message that authenticates the whole exchange. |

The server's certificate key is **not** decrypting application data. It is **authenticating the key agreement** so that you know who you derived the symmetric secret with. Once that's done, the certificate key has done its job for the session — the actual data protection runs on the much faster symmetric crypto we built in Beat 4.

The staff-level one-liner is:

> TLS authenticates the endpoint, negotiates fresh traffic keys through an authenticated handshake, and protects application data with symmetric authenticated encryption.

Three jobs. Three primitives. One handshake.

Saying it precisely matters because the next two beats — forward secrecy and TLS termination — only make sense once you've stopped believing the server's public key is doing the bulk encryption.

## Forward Secrecy Limits Future Key Theft

If the certificate's private key were directly used to derive traffic keys, then anyone who captured the encrypted traffic *today* and stole the certificate's private key *next year* could go back and decrypt that captured traffic. The long-term key would unlock the past.

**Forward secrecy** is the property that prevents this: stealing the long-term key in the future should not let an attacker decrypt traffic from the past.

Modern TLS gets forward secrecy from exactly the ephemeral key agreement we just walked through. The traffic keys are derived from a *fresh* key-agreement exchange — `ECDHE`, where the `E` stands for "ephemeral" — and the long-term certificate key is used only to *authenticate* that exchange, not to seed it.

The concrete consequence:

```text
captured TLS 1.3 traffic from last month
  + leaked certificate private key today
  = the attacker can verify they were talking to the real server,
    but still cannot decrypt the captured bytes.
```

That property is what makes modern TLS robust against long-term passive surveillance. An attacker who captures encrypted traffic today and stockpiles it has no path to plaintext later just by stealing the cert key.

Two things follow:

- **Ephemeral key agreement is not optional anymore.** TLS 1.3 removed the non-forward-secret modes that older TLS supported. The handshake choreography is now built around ECDHE.
- **The "TLS encrypts with the public key" shorthand becomes actively misleading.** If that were true, forward secrecy would be impossible. The fact that forward secrecy *is* possible is a direct consequence of the certificate key being an *authenticator*, not the data-protection key.

Forward secrecy is one of those properties that costs almost nothing once the handshake is designed correctly, and saves you enormously when a key eventually does leak. And keys do eventually leak — which brings us to where, exactly, the protected bytes stop being protected.

## TLS Termination Moves The Trust Boundary

A TLS connection protects bytes *between the two endpoints of that TLS connection*. The bytes are safe in transit. They are not safe forever, and they are not safe at every hop the request takes on its way to the application.

In a real production architecture, a request usually traverses several layers:

```text
client -> CDN -> load balancer -> API gateway -> service mesh sidecar -> app
```

At each of those boundaries, somebody is *terminating* TLS — decrypting the bytes — and then either handing them to the next layer in plaintext (on a trusted internal network), re-encrypting them in a new TLS connection (private TLS or mTLS), or both. Each hop has its own protection model:

| Hop | Typical protection |
| --- | --- |
| Browser → CDN | Public TLS, with a publicly trusted certificate the browser validates. |
| CDN → origin / LB | Private TLS, often with a different cert and a different (private) CA. |
| LB / gateway → service mesh | mTLS inside the mesh, with workload identities. |
| Sidecar → app on localhost | Often plain HTTP, because the loopback interface is treated as trusted. |
| Service A → Service B | gRPC over mTLS, often. |

The credential that the *application* will eventually validate — the session cookie, the API key, the bearer token — is sitting *inside* those bytes. So the moment TLS terminates, the credential is in plaintext on whichever box did the terminating.

That box's logs, traces, metrics, debug dumps, and support tooling are now part of your credential threat model.

The staff review move is to ask, for every component on the path:

> Where exactly is the credential visible in plaintext, and what touches it there?

- Does the CDN log full request headers, including `Authorization`?
- Does the LB capture cookies in access logs?
- Does the API gateway emit credentials into distributed traces?
- Does the sidecar's debug mode dump request bodies?

If the answer to any of those is "yes" or "depends on a config we never audit," then "we have TLS" is doing less work than people think.

TLS is **mandatory** for transport. It is **not sufficient** for credential protection. The instant the connection terminates, the discipline shifts from cryptography to operational hygiene — and operational hygiene is the topic of multiple later beats.

## mTLS Authenticates Both Sides Of The Transport

Standard HTTPS, as we've described it, authenticates the **server** to the **client**. The server proves it controls the certificate's private key; the client just shows up. For most public web traffic, that's the right asymmetry — the user doesn't have a meaningful "client identity" yet at the TLS layer.

**Mutual TLS** (mTLS) flips the second half on: the *client* also presents a certificate, and *also* proves possession of the matching private key, during the handshake. Both sides walk away with the same useful claim about each other:

```text
This peer proved possession of the private key corresponding to a client certificate
that chains to a trusted client CA, or matches an explicitly configured client identity.
```

mTLS shows up in places where the **client** is itself a service or a high-trust integration that genuinely has a stable identity worth pinning to the transport:

| Use case | Why mTLS fits |
| --- | --- |
| Service-to-service inside a mesh | Every workload has a SPIFFE-style identity certificate; the mesh CA is the trust anchor. |
| Internal control planes | Strong identity for tooling that controls infrastructure. |
| High-trust partner integrations | Pre-exchanged client certs avoid the bearer-token-leak problem entirely. |
| Certificate-bound OAuth clients | Token use is gated on possession of the same key that's bound to the cert. (We'll come back to this in the access-token beats.) |
| Workload identity for managed runtimes | Cloud platforms issue short-lived workload certs automatically. |

mTLS is powerful, but — and this is the recurring lesson — it is still *transport-layer* identity. It proves who the peer on the TCP connection is. It does **not** answer the application-layer questions:

- Which client-cert identity maps to which application principal?
- Which principals are allowed to call which APIs?
- How are client certs issued, renewed, and rotated?
- How is revocation handled when a client cert leaks?
- How does the identity propagate cleanly across hops where TLS terminates (e.g., through a sidecar)?
- What prevents a confused-deputy attack between services, where service A passes through service B's identity instead of its own?

mTLS gives you a very strong handle on "who is on the other end of this connection." Translating that handle into "and therefore they may perform this action" is, as always, a separate decision.

## Crypto Does Not Solve Key Custody

We've spent thirteen beats on what cryptography proves, and one important truth has been quietly assumed the whole time: that private keys actually stay private. That assumption is not a cryptographic fact. It is an **operational** one, and it is where most real-world failures live.

Cryptography says: *if* the private key stays private, *then* these guarantees hold. The interesting question is whether engineering keeps it private.

The hard failures are mundane:

- A private key committed to source control.
- A private key baked into a container image.
- A private key pasted into a support ticket to debug an integration.
- A private key copied to too many services so deploys are easier.
- A private key generated on a host with weak entropy at boot.
- A private key loaded into memory on a process whose crash dumps go to a vendor.
- A private key that has never been rotated because rotation broke clients last time.

None of these are cryptographic problems. All of them break cryptographic guarantees completely.

Good key custody is itself an architecture, not a checkbox. The shape of it typically includes:

| Practice | What it gives you |
| --- | --- |
| Clear ownership | Someone is accountable for what the key signs and who has access. |
| Hardware or managed key protection | HSMs, cloud KMS, secure enclaves — the key never leaves a controlled boundary, only signatures come out. |
| Least-privilege signing access | Not every service that *uses* signed artifacts can *produce* them. |
| Auditable signing operations | Every signature is attributable to a request, a caller, and a reason. |
| Automated rotation | Routine renewal is a normal background event, not a quarterly fire drill. |
| Emergency disablement | A single switch can take a compromised key out of service across the fleet. |
| Inventory of where the public key is trusted | When a key is retired, you know exactly which verifiers need to forget it. |

The staff-level habit, when reviewing any design that leans on a private key, is to ask not just "what does this key prove?" but:

> If this key were quietly stolen today, how would we know, and how fast could we rotate everything that trusts it?

If the answer is "we wouldn't know" or "we couldn't rotate without a quarter of work," then the cryptographic guarantees on paper are doing less work than the design assumes.

That closes the transport arc. The bytes are protected, the endpoints are authenticated, the trust binding is anchored in a chain, and the keys are (we hope) actually private. Everything we've built so far gets us as far as **"the bytes arrived at the right server, intact and confidential."** It does not yet tell that server **who made the request, and what they're allowed to do.** That is the next arc.

## Two Different Sentences: TLS-Auth Server vs App-Auth User

It is worth saying the layer handoff in one place, slowly, because more confused security designs come from conflating these two sentences than from any cryptographic error.

The transport layer, which we just finished, answers:

> Am I connected to the endpoint I intended to reach, and are bytes between us protected in transit?

The application layer, which we are about to start, answers:

> Among all the requests this server is receiving, which **principal** made *this* one, and what is that principal allowed to do?

Those are different sentences. They use different evidence, against different trust anchors, with different failure modes.

The credential the application will validate — a session cookie, an API key, an OAuth access token, a SAML assertion — is *inside* the TLS-protected payload. TLS protects that credential while it crosses the network. But TLS does not validate it. The application has to.

So do not confuse:

```text
TLS-authenticated server     (the transport layer said: "you reached api.example.com")
```

with:

```text
application-authenticated user/client     (the application said: "this request is principal P")
```

They are stacked, and they fail independently. A perfectly authenticated TLS connection can carry a forged session cookie. A correctly validated API key can arrive over a downgraded transport. Each layer needs its own discipline.

![Layer handoff atlas: TLS-authenticated server vs application-authenticated user/client](assets/public-key-cryptography-rewrite/tls-vs-app-auth-atlas.png)

A useful single sentence to carry into the next several beats — the **Core IAM Sentence**:

> A *principal* presents a *credential*. The system *validates* that credential against a *trust anchor*, translates it into an *authenticated context*, *authorizes* the requested action, records the *decision*, and preserves a path to *rotation and revocation*.

Each italicized word is a real thing with operational consequences:

- **Principal**: the actor doing something. A human user, a service, a workload, a device, an API client, an automation job, a tenant, or a delegated application acting on behalf of any of those.
- **Credential**: the thing the principal presents as evidence. A password (during the initial login), a session id, an API key, a private-key proof, a TLS client certificate, a JWT, a SAML assertion, an OAuth authorization code, a refresh token.
- **Trust anchor**: the root fact the verifier already trusts, *before this request*. A local session record. A hashed API-key record. A configured OIDC issuer. A root CA in the trust store. An IdP signing certificate. A service-mesh CA. A policy database. The trust anchor is *configuration*, not *what arrived in the request*.
- **Authenticated context**: the structured identity the verifier hands to the rest of the request — `user_id`, `tenant_id`, `client_id`, `auth_time`, `mfa_level`, `scopes`, `device_id`, `session_id`, `key_id`, plus any risk signals. This is what downstream code reasons about.
- **Authorization**: a separate decision about whether *this* authenticated context is allowed to perform *this* action on *this* resource right now.
- **Rotation and revocation**: not housekeeping. Core product requirements. Every credential type needs an answer to "how does it die safely?" and "how do we kill it instantly when we need to?"

That sentence will be the skeleton every subsequent beat hangs off. When we look at API keys, sessions, JWTs, SAML, OIDC — we will, in each case, name the principal, the credential, the trust anchor, the authenticated context, the authorization step, and the rotation/revocation story. The technologies change. The skeleton doesn't.

## A Credential Is Not A Principal

A user is not a session cookie. A service is not an API key. A client application is not an OAuth access token.

A **credential** is *evidence*. A **principal** is *who is acting*. The verifier's job is to turn the first into the second. If those words get fused, every later mistake is easier to make — "this request has a valid API key, therefore it can do anything," "the token has admin scope, therefore the user is admin in this tenant," "the cookie is present, therefore the user is logged in *as themselves*."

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

When a request arrives, the staff-level review questions are:

- Which **credential** was presented? (And from where in the request — header? cookie? body? client certificate?)
- Which **validation pipeline** handled it? (And what were its gates?)
- Which **trust anchor** did the pipeline rely on?
- Which **principal** did it map to?
- Which **authorization policy** was evaluated against that principal?
- Which **audit identity** was recorded for the decision?

If a review can't answer those six questions clearly for a given endpoint, the design is fragile somewhere — usually because two of the steps have collapsed into a single function whose author was thinking about only one of them.

This pipeline is the same regardless of credential type. The shape of an API-key validator looks like the shape of a session validator looks like the shape of a JWT validator. The boxes are the same; only the contents of "validation pipeline" and "trust anchor" change.

## Bearer Credentials vs Proof-Of-Possession

Credentials split along one axis that matters more than almost any other: **does the verifier check that the presenter is the rightful holder, or does the verifier just check that the credential exists?**

A **bearer credential** is exactly what it sounds like:

```text
Whoever presents it, can use it.
```

Examples are everywhere: session ids, API keys, OAuth bearer access tokens, refresh tokens, password-reset tokens. Bearer credentials are simple, ergonomic, and widely deployed. They are also dangerous when leaked, because *possession is the entire game*. A bearer token in the wrong hands is, by definition, valid.

A **proof-of-possession credential** requires the caller to demonstrate, at *use* time, that they control a key or secret bound to the credential. The credential itself is not enough; the holder must actively prove they are the holder.

| Mechanism | What the holder proves at use time |
| --- | --- |
| **mTLS client certificate** | Possession of the certificate's private key, during the TLS handshake on this specific connection. |
| **HMAC request signing** | Possession of a shared secret, by signing the canonical form of this specific request. |
| **Private-key signed request** | Possession of a registered private key, by signing this specific request. |
| **DPoP-bound OAuth access token** | Possession of a key bound to the token, by signing a small JWT covering this method/URL/timestamp. |
| **WebAuthn assertion** | Possession of the authenticator's private key, by signing a challenge from the relying party. |

Proof-of-possession dramatically reduces the value of a stolen credential. A leaked bearer token is immediately usable. A leaked DPoP-bound token, or a leaked mTLS cert without its private key, is much less so — the attacker also needs the key, and the key was supposed to be locked down.

But proof-of-possession is not free. It adds protocol complexity. It demands correct canonicalization on the client. It pushes key management onto every caller. And it complicates legitimate intermediaries (gateways, CDNs, debugging tools) that aren't supposed to *use* the credential but do need to *pass it along*.

So the design question is not "which is more secure in the abstract?" Both have legitimate uses. The question is:

> Does the threat model justify possession proof on every request, given the operational cost we are taking on?

A typical answer looks like:

- Internal, low-blast-radius API → bearer is fine.
- Public API with broad scope → bearer with strong rotation and rate-limiting.
- High-value financial / admin / cross-tenant action → proof-of-possession (mTLS, DPoP, signed requests).
- Service mesh inside a regulated environment → mTLS everywhere as a baseline.

The recurring pattern: bearer is the default because it is ergonomic; proof-of-possession is the upgrade when bearer replay becomes an unacceptable blast radius.

## Authentication And Authorization Must Not Bleed Together

The last beat in this arc is a discipline more than a mechanism. **Authentication** produces facts. **Authorization** evaluates whether those facts permit an action. The temptation, always, is to let one masquerade as the other.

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

- "The token contains role `admin`, so allow everything." — Authorization smuggled into the credential.
- "The API key exists in our database, so every API is allowed." — Existence treated as permission.
- "The user is logged in, so tenant access is implied." — Login confused with membership.

Each of those works fine until the day it doesn't, and on that day the blast radius is enormous because there is no explicit policy step to point at and fix.

Strong designs keep the two stages crisp:

1. Authenticate. Produce the structured authenticated context.
2. Authorize. Evaluate explicit policy against (principal, action, resource, environment, risk).

A clean separation also pays back in audit and incident response. When something goes wrong, you want logs that say "authenticated as P, authorized to do A on R because of policy X." Squished-together designs can usually only say "the request succeeded, somehow."

This separation is the third leg of the frame from Beat 1 — *what the policy decides* — given its own seat at the table. With principals, credentials, validation pipelines, bearer vs proof-of-possession, and the authn/authz split in hand, we are finally equipped to look at concrete credential types. The next arc starts with the simplest and most ubiquitous one: the **API key**.

## API Keys Are Bearer Secrets For Programs

An **API key** is, at heart, the simplest possible credential for a non-human caller: a high-entropy random secret that the server issued to some integration, which the integration sends back on every request as proof it's the same integration.

Run it through the Core IAM Sentence:

- **Principal**: a non-human actor — a backend service, a CI job, a partner integration, a customer's automation, a CLI, a service account.
- **Credential**: a long random string the server generated and the client stores.
- **Trust anchor**: a record in the server's database that says "this key handle belongs to that principal."
- **Authenticated context**: `principal_id`, `tenant_id`, `key_id`, `scopes`, `key_metadata`.
- **Authorization**: a separate policy check, every time.
- **Rotation/revocation**: explicit, self-serve, and fast.

API keys are squarely in the *bearer* camp: whoever holds the secret can use it. There is no key-binding step at use time, no proof-of-possession ceremony — possession is the proof.

That bearer model is what makes API keys so widely used and so dangerous in equal measure. They fit beautifully where the principal is a *program* with a stable, controlled environment:

| Good fit | Why |
| --- | --- |
| Backend services | The key lives in a server-side secret store and never sees a human. |
| Partner integrations | One organization integrates with another's API on behalf of itself. |
| CLIs | A developer runs commands authenticated as themselves or a service. |
| CI jobs | A build pipeline calls APIs to deploy, fetch, or publish. |
| Server-side scripts | Cron jobs and operational tooling that already run in trusted environments. |
| Customer automation | A customer's own backend scripts integrate with your platform. |
| Service accounts | Long-running automation, not tied to one human's lifecycle. |

And they're a poor fit precisely wherever the holding environment isn't trusted:

| Bad fit | Why it breaks |
| --- | --- |
| Browser JavaScript | The key is in the page; users (and attackers) can read it. |
| Mobile app binary | Motivated attackers extract embedded secrets routinely. |
| Long-lived human login | Humans need session semantics — MFA, logout, idle timeout — that API keys don't carry. |
| Delegated user consent | "User X authorizes app Y to call API Z on their behalf" needs OAuth, not a shared secret. |
| Per-user fine-grained authorization | One key per integration is too coarse when each request needs a *user's* permissions. |

An API key proves **knowledge of a shared secret**. That is *all* it proves. It does not prove which device the request came from, which process is running on that device, or which human pressed which button. Anything beyond "we have valid key material" is something the system has to layer on top — source-IP allowlists, rate limits, mTLS pinning, signed requests, per-key scopes, audit attribution. The next beats are about how to do that layering well.

## API Key Format: Separate The Handle From The Secret

A surprising amount of operational pain — or relief — depends on what an API key actually *looks like*. A well-designed API key has two parts: a **public handle** for lookup and identification, and a **secret body** for proof.

A representative shape:

```text
ak_live_7M4P2Q9K.cLH6xPp7dFrS0xqQ3...long_random_secret...
```

There is a lot of useful structure packed into that string:

| Part | Role |
| --- | --- |
| `ak_` | A *type prefix* that says "this is an API key." Lets secret scanners and log redactors find these strings reliably. |
| `live_` (or `test_`) | An *environment marker* that prevents test keys from being mistaken for production keys, and vice versa. |
| `7M4P2Q9K` | A short, *public handle* (often called a `key_id` or `kid`). Used for database lookup, support workflows, and display in dashboards. |
| `.` | A visual separator that makes it obvious which part is identifier and which part is secret. |
| `cLH6xPp7dFrS0xqQ3...` | The actual *secret body* — the high-entropy random material that the holder has to present. |

What the handle buys you:

- **Fast lookup.** The server can pull the key record by handle without scanning the whole table or trying to hash-match every key.
- **Human-safe support.** A customer can paste their key handle into a support ticket. The support engineer can find the record without ever needing the secret.
- **Audit logs and dashboards.** You can show `ak_live_7M4P2Q9K` in a log line or UI without leaking anything usable.
- **Last-four / first-eight display.** Customers can recognize "their" key without exposing the secret.
- **Environment separation.** `live_` vs `test_` keys are visually distinct, which prevents a whole class of "we paged production by accident" mistakes.

The secret body is the credential. The database **does not store the raw secret.** It stores a verifier derived from it — typically a keyed hash (HMAC with a server-side pepper) or a hash with a per-key salt. A representative key record:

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

Two notes on the hashing choice. API keys are *server-generated* high-entropy secrets — typically 128+ bits of randomness. That is very different from a user-chosen password, which has low entropy and demands an intentionally slow password hash (bcrypt, argon2) to make brute-forcing infeasible. A 128-bit random secret cannot be brute-forced at all, so the goal of the hashing step shifts: you don't need slowness, you need to make sure that a *database dump* doesn't immediately yield usable credentials. A keyed hash with a server-side pepper (kept *outside* the database — in a KMS, in a config, in an HSM) is the common shape. An attacker who steals the database now also needs to steal the pepper before any key becomes usable.

The invariant to defend is short and absolute:

> A database leak should not immediately reveal usable API keys.

If your design can't promise that, the rest of the API-key architecture doesn't matter much. With format and storage settled, the next question is what the server actually does when a key arrives on a live request.

## API Key Verification Is A Pipeline, Not A Lookup

It's tempting to think of API-key verification as "look the key up in the database and compare." That framing is dangerous because it collapses several distinct steps, each of which has its own failure mode. The more useful framing is a **pipeline** of small gates, every one of which the request has to pass.

A complete verification pipeline:

```text
1.  Extract credential from an *allowed* location
    (typically Authorization: Bearer ... or X-API-Key: ...).
2.  Reject if the credential appears in a forbidden location
    (e.g., query string, if policy forbids that — and it usually should).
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
11. Record safe last-used metadata (timestamp, region, ip hash —
    not the key itself).
12. Attach the authenticated context to the request and continue.
```

Each gate is doing real work. A few are worth calling out:

- **Step 2 (forbidden locations).** If the policy forbids API keys in URLs (and it should — see the secret-hygiene beat coming up), the gate should *actively reject* them when they appear there. Accepting "any of these locations" is the kind of permissiveness that turns into incidents.
- **Step 5 (status checks).** Disabled, expired, deleted, tenant-suspended, environment-mismatched. *All five* should be checked before any cryptographic work. They're cheap, and they prevent useless compute on bad credentials.
- **Step 7 (constant-time compare).** The subject of the next beat. Worth a beat of its own because subtle and easy to get wrong.
- **Step 11 (safe last-used metadata).** "Last used" data is operationally valuable — for detecting compromise, for rotation overlap windows, for showing customers where their keys are being used. But it must be stored safely: a hash of the source IP, a region tag, a timestamp — never the credential, never headers that might contain it.

What the pipeline produces is narrow on purpose. Its only output is:

```text
This request presented a currently accepted API key
mapping to principal P under tenant T,
with key_id K, scopes S, and metadata M.
```

It does **not** produce:

```text
This request can do anything it wants.
```

The next step is authorization, which is a separate decision entirely. Authentication produces the context. Authorization decides what that context is allowed to do. The pipeline above is just the first half.

## Constant-Time Comparison Is A Small But Real Control

Step 7 above said "constant-time comparison." That phrase deserves a beat of its own, because it's small, easy to misunderstand, and the wrong implementation can quietly degrade an otherwise solid pipeline.

A naive comparison of two byte strings looks like this:

```text
function compare(presented, expected):
    for i in 0 .. len(expected):
        if presented[i] != expected[i]:
            return false
    return true
```

It's correct. It does what it says. And it has a subtle property: it returns *faster* when the first byte is wrong than when the first ten bytes are right. The exact timing difference is tiny — nanoseconds — but over many requests, an attacker who can measure response time can learn how many leading bytes of their guess matched. With enough samples, they can extract a secret one byte at a time.

This attack is called a **timing side channel**, and it's the reason cryptographic libraries provide constant-time comparison functions. A constant-time compare always touches *every byte* of both inputs, regardless of where the first mismatch occurs:

```text
function constant_time_compare(presented, expected):
    if len(presented) != len(expected):
        return false      // length is generally fine to leak
    diff = 0
    for i in 0 .. len(expected):
        diff |= presented[i] XOR expected[i]
    return diff == 0
```

Every iteration runs. The result depends on the accumulated XOR of all bytes, not on when an early-exit branch fires. Same time, whether 0 bytes match or all bytes match.

A few honest caveats:

- **Constant-time compare is not a cure for bad practice.** It doesn't matter how carefully you compare a secret if you've already logged it, accepted it over plain HTTP, stored it in plaintext, or pasted it into an exception message. The compare is one small control in a much larger discipline.
- **Length comparison is usually safe to leak.** If your secrets are fixed-length (as well-designed API keys typically are), revealing length tells the attacker something they already know.
- **High-entropy random secrets are less vulnerable to byte-by-byte timing extraction than low-entropy passwords**, because guessing the next byte costs more in a higher-entropy space. But "less vulnerable" is not "not vulnerable." Use the constant-time function anyway. It costs nothing.
- **Constant-time at *application* level does not necessarily mean constant-time end-to-end.** Network jitter, kernel scheduling, and load can dominate the signal in practice. But that's defense in depth, not an excuse to skip the application-level control.

The broader lesson, and it's a recurring one in security engineering: **most real-world security wins come from a pile of small, disciplined controls**, no one of which would have stopped the attack on its own. Constant-time compare is one of those small controls. So is rate-limiting auth endpoints. So is redacting credentials in logs. So is short-lived rotation. None alone is sufficient. Together, they make the difference between an interesting research bug and a production incident.

With the verification pipeline locked down, the next question is what the *key* — successfully verified — is actually allowed to do. That is the authorization side, and it deserves its own beat.

## API Key Authorization Needs Its Own Model

A common, painful failure mode: an API key is treated as a *shadow password for the whole account*. It can do anything the customer can do. It has no scope. It has no expiry. It has no source restriction. It outlives the integration that minted it by years.

The Beat 22 discipline applies here in full force. Authentication just produced a fact ("this is key `ak_123` for principal `service_account:invoice-sync` in tenant `acme`"). Authorization is a *separate* decision, and the system needs an explicit policy model attached to each key — not just to each user or tenant.

Useful dimensions for key-level policy:

| Dimension | What it limits |
| --- | --- |
| **Tenant binding** | This key only works for tenant `acme`. Prevents a leaked key from being replayed against another customer's data. |
| **Environment binding** | Live vs test, separated by both prefix and policy. |
| **Allowed APIs / resources** | `invoices:*` yes, `users:*` no. Don't give every key the union of everything. |
| **Allowed scopes** | Read vs write vs admin, expressed as scopes that map to policy. |
| **Allowed source networks** | IP allowlist, ASN, or VPC. Catches keys leaving the environment they belong to. |
| **Required mTLS client cert** | Optionally pin a key to an additional possession proof. |
| **Rate limits per key** | Bounds abuse if a key leaks. |
| **Quotas per key** | Bounds cost and damage. |
| **Data residency constraints** | This key may only access tenant data in region `eu-central-1`. |
| **Expiry** | A non-negotiable lifetime, beyond which the key dies on its own. |
| **Break-glass restrictions** | Some keys may explicitly *not* be allowed to do destructive or cross-tenant actions, even if the underlying principal could. |

Concretely, a key-policy record might look like:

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

Notice that `principal` and `key_id` are *not* the same thing. The principal is "the invoice-sync service account in tenant acme." The key is one particular set of credentials *for* that principal — and the policy on the key can be *narrower* than the policy on the principal. The principal might be allowed to read users in some workflow; *this key* explicitly is not. That gap is the whole point.

The staff review question for any key design:

> If this single key leaked tomorrow, what is the maximum blast radius before our detection and revocation paths can react?

Good answers look like: "It can do `invoices:read` and `invoices:write` for tenant `acme`, only from the customer's known egress range, up to 1k req/min, until expiry in three months." Bad answers look like: "Well, it's a customer key, so… probably whatever they can do?"

That gap between "good answer" and "bad answer" is mostly explicit per-key policy. Without it, your authorization model for machine traffic is just "exists or doesn't" — which is barely an authorization model at all.

## Rotation Is A Product Feature

API keys fail in ordinary, predictable ways. Not because the cryptography breaks, but because *humans handle the key*, and humans paste things into Slack, push things to Git, and email things to support.

Some scenarios that happen routinely:

| Scenario | Why it forces rotation |
| --- | --- |
| A customer pastes a key into Slack | The key is now in chat history, possibly forever. Must be replaced without a support escalation. |
| A CI job logs environment variables | The leaked value may already be in archived build logs and downstream telemetry. |
| A contractor leaves | Access has to be separable from one human's lifecycle. |
| A key lands in Git history | Deleting the latest commit is not enough — the secret remains in history, forks, mirrors, and scanners. |
| A vendor asks for headers to debug | A normal support interaction becomes credential exposure. |
| A staging key gets used in production | The customer needs to fix the environment violation immediately, without breaking what's live. |
| A key is six years old | If rotation is too painful to do, you end up with permanent credentials. |

If rotation is rare and difficult, customers will avoid it — and you will end up with a population of immortal, over-scoped, badly-tracked keys that no one feels safe touching. The path to that bad outcome is *making rotation a special event*. The path away from it is making rotation a *normal product action*.

The shape that works in production is an **overlap-then-retire** flow:

```text
1. Customer creates a replacement key in the dashboard or API.
2. Customer deploys the replacement alongside the old key.
3. The system surfaces `last_used_at` for both keys so the customer
   can see when the old key has stopped being called.
4. Customer disables the old key (still in the system, but rejected).
5. Customer deletes the old key after a safety window.
```

For that flow to exist, the system has to support certain capabilities deliberately:

| Capability | Why |
| --- | --- |
| Multiple active keys per integration | Without overlap, every rotation is a flag-day outage. |
| Human-readable names per key | Operators need to know which key is "the one in CI" vs "the one in prod backups." |
| Safe prefix display (`ak_live_7M4P2Q9K…`) | Support can identify keys without ever seeing the secret. |
| Per-key `last_used_at` + region | Tells the operator whether the old key is still live anywhere. |
| Creation and revocation audit events | Who did what, when. Required for incident reconstruction. |
| Immediate disable (separate from delete) | Disable now; delete after a cool-down. Recovers from accidental disables. |
| Expiry policy at the tenant or product level | Prevents immortal credentials by default. |
| Per-key rate limits and quotas | Limits damage during the gap between leak and revocation. |
| Owner and service-account metadata | Accountability outlives the human who created the key. |
| Notifications before expiry | A surprise outage from an expiring key is a worse failure mode than the key existing. |

The operational question to ask of any API-key design isn't *can we issue keys?* — every system can do that. It's:

> Can a customer (or an operator) safely stop trusting one key without breaking everything that depends on the integration?

If the answer is no, the system is structurally one bad pasted message away from a forced outage.

## API Keys Need Secret Hygiene Beyond TLS

TLS protects an API key in transit. But the moment TLS terminates — at the CDN, at the load balancer, at the API gateway — the key is in plaintext on a machine. From that point on, *every system that sees the bytes of the request is a potential credential leak path*.

This is the Beat 16 lesson, restated for credentials specifically. The threat shifts from "someone on the wire" to "the entire observability and operations stack."

Concretely, after TLS termination an API key may pass through, or be observable by:

| Surface | Why it matters |
| --- | --- |
| Load balancer / reverse proxy access logs | Often capture full request headers by default before any application redaction. |
| Application logs and error reports | An exception handler can serialize the entire request context, including `Authorization`. |
| Distributed traces and APM breadcrumbs | Spans can carry copies of headers, especially when "request" objects are auto-instrumented. |
| Metrics labels | A high-cardinality label that included the key would persist in time-series storage forever. |
| Request replay tools | "Replay this production request" can mean "replay this credential." |
| Support consoles | Human debugging tools that show raw requests widen the access boundary to support staff. |
| Data-warehouse exports of logs | A temporary log leak becomes a durable, queryable dataset. |
| Crash dumps and core files | Memory snapshots can contain request bytes still in flight. |

So redaction is not a feature; it's a *boundary*. The system has to redact *credential families*, not just one specific header name, because attackers — and well-meaning developers — invent new ways to carry them all the time.

A non-exhaustive redaction list:

| Family | What to redact |
| --- | --- |
| HTTP credential containers | `Authorization`, `X-API-Key`, `Cookie`, `Set-Cookie`, and anything `*-Token`, `*-Secret`, `*-Key` shaped. |
| OAuth/OIDC secrets | `client_secret`, `refresh_token`, `access_token`, `id_token`, `code`. |
| Federation artifacts | SAML `assertion`, raw signed login response, raw JWT body. |
| Type-prefixed secrets | `ak_live_…`, `sk_live_…`, `ghp_…`, anything matching well-known service patterns. |

And a hard rule that earns its own line:

> **Do not put API keys in URLs.**

URLs leak in ways headers don't:

| Leak path | Example |
| --- | --- |
| Browser history | The full URL — including query string — gets stored locally. |
| `Referer` headers | A downstream site receiving a navigation gets the originating URL. |
| Proxy and CDN access logs | Infrastructure overwhelmingly logs URLs by default. |
| Web analytics | Page URLs become events in the analytics warehouse. |
| Screenshots and screen-share | Support tickets and recordings preserve URLs verbatim. |
| Bookmarks | Users save them, sometimes share them. |

The right way to carry an API key is in a header that the operator's tooling already treats as sensitive:

```http
Authorization: Bearer ak_live_...
```

or, for systems that genuinely want to disambiguate from OAuth bearer tokens:

```http
X-API-Key: ak_live_...
```

Then *every* observability tool — gateway, proxy, app logger, tracer, metrics collector, support console, data export — needs to be configured to recognize and redact those families. Doing it once at the application is not enough. Doing it only in the load balancer is not enough. Defense in depth applies because each layer has its own logging story and its own debug-mode escape hatches.

Observability is part of the auth boundary. If it isn't designed that way, an incident eventually teaches everyone that it should have been.

## API Keys Are Bad Browser Secrets

We close the API-key arc with a single, blunt rule, because it's the most common architectural mistake people make with this credential type.

**If you ship an API key in frontend JavaScript, it is not a secret.**

- It's in the page source.
- It's in every browser's DevTools.
- It's in the network tab on every request.
- It's in browser extensions that can read page content.
- It's in any XSS payload that runs on the page.

If you put an API key in a mobile app binary, the same conclusion holds. Decompilers exist. Attackers with motivation extract embedded secrets routinely; this is a daily occurrence in the bug-bounty world, not an edge case.

If you store an API key in `localStorage`, XSS can steal it. If you put it in a public GitHub repo, automated scanners will find it within minutes and there are entire bots whose job is to mint cryptocurrency on your AWS account before you wake up.

None of this means browsers and mobile apps can't call APIs. It means **the API can't rely on an embedded long-lived secret as proof of a confidential client.** The credential model for browsers and mobile apps has to live somewhere else.

The patterns that actually work:

| Pattern | Where the secret lives |
| --- | --- |
| Browser login with **server-side sessions** | The browser holds an opaque session id in an `HttpOnly` cookie; the secret lives in the server's session store. (Arc 6.) |
| **OIDC Authorization Code with PKCE** | The browser proves it started the flow; no long-lived secret embedded in the page. (Arc 8.) |
| **Backend-for-frontend (BFF)** | A small server holds the confidential credentials and exposes a tightly scoped API to the browser. |
| **Short-lived access tokens** plus refresh-token rotation | The browser only ever sees minutes-old credentials; rotation invalidates leaked ones quickly. |
| **Platform attestation** (mobile) | The mobile platform vouches that this is a real instance of a real app, used as a signal — not a substitute for per-user authentication. |
| **Per-user authorization** | Each request is authorized as the *user*, not as the app's shared secret. |

The single mental shift this requires: in a browser or mobile context, the application identity is *not the same kind of thing* as a backend service identity. There is no place to hide a long-lived secret on a device the user (or an attacker) controls. So the credential a browser carries must either be **scoped to the user** (a session id, a per-user access token) or **scoped to a single use** (a code, a one-time token, a freshly-issued short-lived bearer).

An API key in a browser can still be useful as a *public* identifier — for coarse analytics, for routing, for client-version tracking. It just isn't a secret, and the system must never reach a point where having it grants any meaningful authority.

That closes Arc 4. The API-key story holds together because every piece reinforces the others: handle-and-secret format enables safe support; verifier-not-secret storage limits database-leak damage; per-key policy bounds blast radius; rotation makes leaks recoverable; secret hygiene keeps the credential out of observability; and the browser exclusion keeps the model from being used where it can't work. Pull any one of those and the others get noticeably weaker.

Next arc — **request signing** — picks up the thread for the cases where a bearer secret on every request isn't a good enough answer.

## HMAC Request Signing Binds A Secret To A Request

A bearer API key has one structural weakness: once the secret is sent, *anything that captures the bytes can replay them*. If a request crosses an untrusted intermediary, gets logged somewhere it shouldn't, or is replayed by a tool that captured production traffic, the credential travels with it. The key didn't change; the *use* did. That's the bearer model in a sentence.

Request signing closes that loophole by making the credential prove *this specific request*, not just identity. The shared secret never leaves the client — it's used to compute a per-request signature over a canonical representation of the request.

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

This is the **signing input is a security boundary** beat (Beat 6) cashed in. Every field that's part of `canonical_request` is *bound* to the signature — change any of them and the signature fails. Every field that's *not* in `canonical_request` is mutable; an attacker can change it and the signature still validates.

That fact drives a long checklist of design questions:

| Question | Why it matters |
| --- | --- |
| Is the **method** signed? | Without it, a `GET` signature can be replayed as a `POST`. |
| Is the **path** signed? | Without it, a `GET /balance` signature can hit `POST /transfer`. |
| Is the **body hash** signed? | Without it, the body is mutable while the signature still verifies. |
| Are the **right headers** signed? | Pick a list — and reject requests that present extra security-relevant headers not covered by the list. |
| Is the **host** or **audience** signed? | Without it, a request to `api-eu.example.com` can be replayed against `api-us.example.com`. |
| Is the **timestamp** signed and *enforced* with bounded skew? | Without it, a captured request can be replayed forever. |
| Is the **nonce** signed and tracked? | For "exactly once" semantics, the server must remember recent nonces and reject repeats. |
| Is the **key id** signed? | Prevents an attacker from claiming a different key id with the same signature. |

Use HMAC request signing when:

- **Payload tampering is a concrete threat.** Webhooks (which is exactly why GitHub, Stripe, Slack and similar sign their webhook payloads), partner integrations, financial actions.
- **Requests cross untrusted intermediaries.** A request that traverses customer networks, third-party gateways, or anywhere bytes might be captured benefits from per-request integrity.
- **Replay risk is meaningful.** Capture-and-replay attacks become much harder when every signature is bound to a timestamp and a one-use nonce.

Avoid it when:

- **Canonicalization will be a pit of bugs.** If clients are likely to disagree with the server about how to normalize headers, encode the query string, or compute the body hash, more requests will fail to broken clients than would have been compromised by accepting plain bearer keys. AWS's SigV4 is famously precise about canonicalization because the cost of ambiguity is so high.
- **The threat model doesn't justify the complexity.** A purely internal control-plane API behind mTLS may not benefit from a second signature on top.

The big remaining caveat: HMAC request signing is *symmetric*. The server has to hold the same secret as the client (or an equivalent verifier derivable from it), which means a database leak still surfaces signing material. That's the same constraint we saw with MACs in Beat 3, and it's what the next beat replaces.

## Asymmetric Request Signing Changes The Blast Radius

If we swap the HMAC primitive for a digital signature, the trust shape changes — and so does what a database leak costs.

The client signs with a **private key**. The server verifies with the corresponding **public key** that the client previously registered.

```text
client: signature = sign(client_private_key, canonical_request)

server: lookup registered public key by key_id
        verify(client_public_key, canonical_request, signature)
```

Nothing about the canonicalization story changes — every lesson from the previous beat still applies. What changes is *who holds what*.

| Property | HMAC signing | Asymmetric signing |
| --- | --- | --- |
| Client holds | Shared secret. | Private key. |
| Server holds | Same shared secret (or HMAC verifier). | Only the public key. |
| Server DB leak gives an attacker… | Signing power for that key. | Verification power only — no ability to forge requests. |
| Key custody | Server is also a key holder, expanding the surface. | Customer holds the private key; server holds only public material. |
| Key registration UX | "Here is your secret, save it now or never see it again." | "Generate a key pair locally; send us only the public key." |

The asymmetric model is a *bigger* engineering investment for both sides, but it has properties the symmetric model can't match:

- **Public keys can be published widely.** No special protection in the database, no key-encryption-key gymnastics, no fear of replication.
- **Customer private keys can stay in customer custody.** They can sit in the customer's HSM, KMS, hardware wallet, or secure enclave; the server never sees the material.
- **A breach of the server reveals identities, not authority.** Attackers learn *who* the customers are; they don't gain the ability to *act* as them.

The cost side is real:

- **Client key generation and custody.** Customers have to be able to create, store, and use private keys correctly — usually meaning libraries, not handwritten code.
- **Public key registration UX.** Onboarding now has a "paste this public key" step. Rotation has a "register the new key, then disable the old one" step.
- **Algorithm agility.** ECDSA, Ed25519, RSA — pick the curve and the suite, and plan for moving off them when something breaks.
- **Canonicalization, freshness, replay — still your problem.** Asymmetric signing doesn't simplify the signing input or the timestamp/nonce story.

This shape recurs throughout the rest of the stack, often called by different names:

- **mTLS client certificates** are asymmetric request signing baked into the TLS handshake.
- **Private-key JWT client authentication** (OAuth's `client_assertion`) is asymmetric signing of a small JWT.
- **Signed webhook payloads** going *out* from a provider use the provider's private key, with the receiver verifying using the provider's public key.
- **DPoP-bound OAuth tokens** prove possession of a key on every API call by signing a small JWT covering the request.
- **WebAuthn / passkey assertions** are asymmetric signatures over a server-issued challenge.

The recurring decision is the same: **bearer is the default because it's ergonomic; proof-of-possession — usually via asymmetric signing — is the upgrade when the cost of a leaked credential becomes too high.**

That closes the request-signing arc. We've now covered every flavor of credential a *machine* typically carries: bearer API keys, HMAC-signed requests, asymmetrically-signed requests, and (back in Arc 2) mTLS. Each one trades blast radius against complexity. The next arc shifts entirely — from machines to humans. How does a web application remember that a human is logged in?

## A Session Is Server-Side Memory Of A Login

When a human logs in, *something happened* that the server now wants to remember across many subsequent requests. The user typed a password, completed MFA, used a passkey, came back through OIDC, clicked a magic link, or recovered an account through some explicit ceremony. Whatever the initial proof was, the system doesn't want to repeat it on every page load. It needs to *remember* the login.

That memory is called a **session**, and its most important property is also its most misunderstood: a session lives *on the server*. What the browser holds is just a *handle* — an opaque token that tells the server which session record to look up.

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

The browser holds nothing more than the random handle pointing to that record. That asymmetry — *meaning lives on the server, the handle lives on the client* — is what makes sessions safe to design and operate. The handle is high-entropy and meaningless on its own; it gives an attacker no leverage to forge a session. Compromise of the handle is bad (it grants access for as long as the session is valid) but it is *recoverable* — the server can invalidate the record and every copy of the handle becomes useless instantly.

That recoverability is what distinguishes server-side sessions from self-contained tokens (which we'll get to in Arc 7) and from any credential that carries authority *in its bytes*.

For the session id itself, the design rules are short and absolute:

- **Random.** Generated from a cryptographic RNG, not a counter or timestamp.
- **Opaque.** It does not encode `user_id`, role, tenant, or anything else. It's a meaningless string.
- **High entropy.** Enough bits (128+) that brute-force enumeration of valid session ids is infeasible.
- **Unpredictable.** No structure an attacker can guess from any other observable.
- **Hashed in storage when feasible.** The database stores `sha256(session_id)`, not the id itself, so a database read can't directly hand back live session handles to an attacker.

Now: how does that handle actually travel between the browser and the server on every request? That's a delivery problem, and the browser solves it with **cookies** — which is a credential delivery system worth a beat of its own.

## Cookie-Based Sessions Are A Credential Delivery System

After login, the server sets a cookie:

```http
Set-Cookie: __Host-sid=<random_session_id>; Path=/; HttpOnly; Secure; SameSite=Lax
```

The browser then attaches that cookie to subsequent requests automatically — at least to requests the browser considers "same-site" enough to send it, which is exactly the SameSite logic the cookie's flags control.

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

> This browser request carried a currently accepted session id.

Read that carefully. It does *not* prove:

- That the original human is still present at the keyboard. They may have walked away.
- That the request reflects the user's intent. A malicious site may have caused the browser to make the request (CSRF — coming up shortly).
- That the user's account is still in the state it was at login. They might have been disabled in the time between page loads.
- That the user's MFA satisfies *this* action. Login MFA was for "starting the session"; some actions need fresher proof.

Each of those gaps is a real failure mode, and each one drives a specific design move:

- **Idle and absolute expiry** address the abandoned-browser case. (Coming up.)
- **CSRF protections** address the malicious-site case. (Coming up.)
- **User-version checks** address the disabled-account case. (Coming up.)
- **Step-up authentication** addresses the stale-MFA case. (Coming up.)

The cookie machinery is the *transport*. It says nothing about *trust*. That trust gets layered on top — and most of the next several beats are about that layering. The first layer is the cookie's own flags, which are small but consequential security boundaries in their own right.

## Cookie Flags Are Security Boundaries, Not Decoration

A `Set-Cookie` header has a small set of optional flags. Each one materially changes the security posture of the cookie. None of them is decoration.

| Flag | What it means | Where it bites |
| --- | --- | --- |
| `HttpOnly` | JavaScript cannot read the cookie through normal browser APIs (no `document.cookie` access). | Reduces token theft via XSS — but does *not* stop XSS from making authenticated requests, since the browser still attaches the cookie automatically. |
| `Secure` | The browser only sends the cookie over HTTPS. | A network downgrade attack can't grab the cookie over plain HTTP. Required for any serious auth cookie. |
| `SameSite=Lax` | The browser withholds the cookie on most cross-site subrequests, but sends it on top-level navigations. | Good default for most web apps; cuts most CSRF without breaking normal user flows. |
| `SameSite=Strict` | Stronger same-site restriction — withheld on top-level navigations too. | Better for highly sensitive cookies but can break login-after-link, deep links, and federation callbacks. |
| `SameSite=None` | The cookie is sent on cross-site requests. | Must be paired with `Secure`. Necessary for explicit cross-site auth use cases, dangerous when chosen by accident. |
| `Path` | Limits which URL paths the cookie is attached to. | Narrower is generally better — a cookie scoped to `/admin` is less exposed than one scoped to `/`. |
| `Domain` | Controls which hosts/subdomains the cookie is sent to. | Broad parent-domain cookies leak across every subdomain; usually leave `Domain` unset so the cookie sticks to the issuing host. |

A small but useful piece of cookie machinery worth knowing: the `__Host-` prefix on a cookie name. Browsers that support it enforce three extra constraints on cookies whose names start with `__Host-`: the cookie *must* be `Secure`, *must not* have a `Domain` attribute, and *must* have `Path=/`. In return, you get a strong guarantee that the cookie is bound to exactly *this* host and could not have been planted by some other path or subdomain. For high-value session cookies, prefer `__Host-`-prefixed names.

The underlying principle:

> Credential scope is exposure scope.

A cookie scoped to `*.example.com` is reachable from every subdomain — including any low-trust subdomain that someone spins up for marketing or experiments. A cookie scoped narrowly to one host, one path, with `HttpOnly`, `Secure`, and `SameSite=Lax`, has a much smaller blast radius if any single piece of the system gets compromised.

Cookies, with all the right flags set, give the browser a workable credential delivery mechanism. But the act of *automatically* sending cookies on the user's behalf — which is exactly what makes them ergonomic — creates a new threat the bearer model didn't have. That threat is **CSRF**, and it's the next beat.

## Cookies Trade XSS Theft Risk For CSRF Risk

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
   and — if nothing else stops it — processes the transfer.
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
| Idempotency keys on sensitive submissions | A duplicate request — replay or genuine retry — produces the same outcome, not double the outcome. |

The trade is worth naming explicitly:

> Session cookies optimize browser ergonomics. CSRF protection is the bill we pay for that ergonomics.

Some teams react to this by saying "fine — let's store the session token in `localStorage` or memory instead, and attach it manually with `Authorization: Bearer ...`. Then CSRF goes away." Which is true: a manually attached header isn't sent by the browser automatically, so CSRF stops being a concern.

But the tradeoff just flipped. A JavaScript-readable token is now at the mercy of any script that runs in the page — meaning XSS escalates from "the attacker can act as the user *while* the page is loaded" to "the attacker can steal the token and act as the user *whenever they want*, from anywhere." The credential is now portable in a way the cookie wasn't.

There is no free browser credential store. Each option has a different threat model:

| Storage | Strength | Weakness |
| --- | --- | --- |
| `HttpOnly` `Secure` `SameSite` cookie | Not directly readable from JS; survives reload. | CSRF must be designed for. |
| In-memory only (JS variable) | Not persisted; reduced theft window. | Lost on reload; XSS still acts while page is loaded. |
| `localStorage` | Survives reload; easy to use. | Trivially stolen by XSS. |
| `sessionStorage` | Per-tab lifetime is narrower. | Still stolen by XSS. |
| IndexedDB | Async, holds more data. | Still stolen by XSS. |

For most web applications, the strongest available shape is the `HttpOnly Secure SameSite` cookie, paired with explicit CSRF defenses, plus a Content Security Policy strict enough to make XSS hard in the first place. That combination optimizes for "compromise of any single piece is recoverable," which is the disposition you want for a credential that gates the user's whole account.

## XSS Changes The Session Threat Model

`HttpOnly` is sometimes oversold as "the XSS fix." It is not. It is a *specific, useful, narrow* defense against *one* class of XSS damage.

Specifically: `HttpOnly` prevents JavaScript on the page from *reading* the session cookie. It does **not** prevent malicious JavaScript on the page from:

- Making authenticated requests, because the browser still attaches the cookie automatically.
- Reading the responses to those requests (full account data, balances, settings, profile info).
- Changing account state — emails, passwords, MFA recovery, linked devices.
- Initiating token refresh flows and capturing the new tokens via the page DOM.
- Reading CSRF tokens from the page and replaying them on its own requests.
- Exfiltrating data via DOM-readable surfaces that aren't the cookie itself.

So when XSS lands on your page, an `HttpOnly` cookie reduces *exfiltration of the credential* — which is real and worth protecting against. It does not reduce *abuse of the credential while the page is open*. The attacker gets to act as the user for the lifetime of the compromise.

That changes which controls actually matter against XSS:

- **Use `HttpOnly` cookies for session ids.** Cheap. Useful. Stops one common exfiltration path.
- **Maintain a strict Content Security Policy.** A CSP that restricts script sources, disallows inline scripts, and forbids `eval` makes XSS dramatically harder to land in the first place.
- **Avoid injecting untrusted HTML.** Treat any user-supplied string as data, not as markup. Use frameworks' built-in escaping. Audit any place that calls `innerHTML` or its equivalents.
- **Sanitize rich content carefully.** If users genuinely need to author HTML (comments, articles, custom emails), run it through a vetted sanitizer with an allowlist of safe tags and attributes — not a denylist.
- **Protect high-risk actions with step-up authentication.** Transfers, password changes, MFA changes, account deletion, new device additions should require a fresh proof of identity *at the time of the action* — even if the session is valid.
- **Bind sensitive operations to recent auth time or phishing-resistant MFA.** A 30-day-old session shouldn't be sufficient to authorize a wire transfer; require recent MFA in the last few minutes.

The mental shift is: **XSS makes the *page* hostile, regardless of who is logged in.** Your defense in depth has to assume that at some point, a script with the user's authority will run, and limit what it can do without further proof.

`HttpOnly` is one item on that list. Calling it "the XSS fix" sells the rest of the list short, and lets the wrong things into production.

## Rotate Session IDs At Trust Boundaries

There is a class of attack called **session fixation** that works like this:

```text
1. The attacker obtains a valid session id from the application
   (just by visiting the site as an anonymous user, in many cases).
2. The attacker tricks the victim into adopting that session id
   — via a URL parameter, a planted cookie, a subdomain weakness,
   or whatever foothold they have.
3. The victim then logs in.
4. If the application keeps the *same* session id across the login
   boundary, the attacker — who already knows the session id —
   now has access to the victim's authenticated session.
```

The fix is simple, surgical, and absolute: **whenever the meaning of "trust" attached to a session changes, rotate the session id.** The old id becomes invalid. A fresh, unpredictable id replaces it. The attacker's pre-known id no longer points to anything useful.

Login is the clearest case, but it's not the only one. Any moment where the session's authority level *increases* deserves a rotation:

| Trust boundary | Why rotate |
| --- | --- |
| Login | Anonymous → authenticated. The single most important rotation point. |
| MFA completion | Authenticated → MFA-strong. Subsequent requests can rely on a stronger proof. |
| Privilege elevation | User → admin (e.g., entering an admin console with a re-auth). |
| Account recovery | Account-recovery flows often grant access — the post-recovery session should be fresh. |
| Password reset | The session that completes a reset should not be the session that initiated it. |
| Tenant switch | The user is now acting under different organizational authority. |
| Admin role activation | A staff "act as customer" or "elevate to incident responder" mode should get a fresh handle. |
| Device trust upgrade | Adding device trust changes what subsequent sessions can rely on. |

What about state the user accumulated *before* login — cart items, preferences, draft work, partial form data? Don't preserve the *id*; *migrate the state*. Move the anonymous session's contents into the freshly-issued authenticated session, then discard the old id. The user loses nothing. The attacker's foothold dies.

The invariant to defend:

> More-trusted state always gets a fresh, unpredictable handle.

If a single session id ever spans a privilege boundary, the system has the exposure even if no one ever exploits it.

## Sessions Need Idle And Absolute Expiry

Sessions don't last forever. Every session needs *two* clocks ticking on it.

**Idle timeout** answers:

```text
How long since this session was actively used?
```

If the user walks away from their laptop for an hour, the session should die quietly. Idle timeouts limit damage from abandoned-browser scenarios — shared computers, unlocked screens, "I left it logged in at the coffee shop." Each authenticated request resets the clock.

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
| `password_changed_at` | When the user's password last changed — sessions issued before that change should die. |
| `account_disabled_at` | The user has been disabled; any session that predates this is dead. |
| `tenant_membership_version` | If the user's tenant membership changed, sessions from before the change should be re-evaluated. |
| `risk_reviewed_at` | When the session last passed a risk check. |
| `device_trust_expires_at` | When the device's trusted-status lapses. |

For high-risk actions, the policy isn't just "valid session" — it's:

```text
require auth_time within the last N minutes
require mfa_level >= phishing_resistant
require session risk score below threshold
```

That's the step-up authentication referenced in Beat 22 and Beat 37, made concrete: certain actions don't accept "you logged in last week." They require fresher proof, then and there.

One thing **not** to do: tie session identity to source IP. Mobile networks change IPs constantly. Corporate egress IPs change with infrastructure churn. Privacy relays (Apple's iCloud Private Relay, VPNs, Tor) deliberately shift IPs to protect user privacy. Pinning sessions to IP addresses produces a steady drumbeat of false rejections and customer support load. Use network signals as *risk inputs* — "this session jumped from a residential ISP in Toronto to a datacenter in Lithuania in 30 seconds" is worth a step-up — but not as session-identifying facts.

## The Session Store Is On The Hot Path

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

That's a hard answer — it means a Redis outage takes down login-required traffic. But the alternative — accepting requests as authenticated when you can't actually verify them — is much worse. The blast radius is unlimited.

For *non-security* personalization, **graceful degradation** may be acceptable: show generic recommendations instead of personalized ones, defer "recent activity" display, etc. The principle is to fail closed for *authority* and to degrade for *experience*.

Whichever choice gets made, **name it explicitly in the design**. The worst pattern is "we never thought about it" — which usually means "we accidentally fail open under some conditions and accidentally fail closed under others, and nobody can predict which."

## Revocation Needs A Fast Path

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

**Direct revocation** — modify the session record itself:

- Delete the record. (Hardest, simplest, most absolute.)
- Set `revoked_at`. (Keeps audit data; the next lookup rejects.)

**Indirect revocation** — change something the session is compared *against*:

- Maintain a per-user `session_version`. Every session stores the version it was created at. Bump the user's current version; every existing session now fails its version check on the next lookup.
- Same idea for tenant membership: `tenant_membership_version` lets you revoke every session that depended on a now-stale membership state.
- "Revoke all sessions for device X." Indexed by device id at the session-record level.
- "Revoke all sessions except current." A useful UX action; revokes everything except the one the user is currently using.

Version-based revocation is particularly powerful because it scales: bumping a single user-level counter invalidates *all* of that user's sessions in O(1), without enumerating them. The trade-off is that the check `session.user_version == user.current_session_version` has to happen on every authenticated request, which means the user record (or a cached version of it) needs to be hot.

The staff-level question:

> How long after revocation can an old session still be accepted by some part of the system?

If the session-store reads go through a cache, the answer is not zero. The cache TTL is the worst-case stale-trust window. Whether that's acceptable depends on what's being protected — for low-risk personalization, seconds of staleness are fine; for high-trust admin actions, the window needs to be near-zero, which usually means cache invalidation on revocation events or direct reads to the source of truth.

Either way: name the worst-case stale window in the design. Don't discover it during an incident.

## Multi-Device Session UX Is Security UX

The last beat in the session arc is one many teams treat as polish, but it is actually a critical security control: showing users (and administrators) what sessions exist, where, and giving them the power to end them.

When a user thinks "I might have left myself logged in somewhere," the recovery path runs through this UI. If the path doesn't exist, the user has no way to recover from a compromise short of changing their password — which is heavyweight, breaks every other device, and may not even fully evict the attacker if the system isn't disciplined about post-password-change session invalidation.

A good multi-device session view typically surfaces, per session:

- Device name (Chrome on macOS, Safari on iPhone, the official mobile app).
- Browser or app identifier and version.
- Approximate location (city / region — never a precise GPS coordinate).
- Last active time.
- Created time.
- Whether this is the *current* session, clearly marked.
- A "sign out" action for this single session.
- A "sign out everywhere else" action that revokes all except current.

For the security team, the same data — plus more — should be available:

- Audit events for session creation and revocation.
- Risk signals attached to each session (was it scored anomalous?).
- Impossible-travel detection where the product supports it.
- The source of the session (which IdP, which flow, which client).
- MFA status at session creation.
- IP / ASN history, with appropriate privacy safeguards.

This isn't UI polish for its own sake. It is the *operational interface* for recovering from a credential incident — the user's own self-service "kill switch" plus the security team's instrument panel. A system that can revoke a session in microseconds but gives no one the UI to *trigger* the revocation is missing the human half of incident response.

That closes Arc 6. Sessions are the workhorse credential for human web users: a server-side record with a short, opaque, recoverable handle, delivered through a cookie with the right flags, defended against CSRF and XSS by layered controls, rotated at trust boundaries, bounded by idle and absolute expiry, looked up from a hot-path store with explicit failure modes, killable on demand through versioned revocation, and visible to users and admins through an honest multi-device UI.

The recurring shape is the same one Beat 1 set up: the cookie is a *narrow* cryptographic-grade handle; the session record is the *trust binding*; and the per-action policy is the *authorization decision*. Sessions are simply that pattern applied to "a human signed in to a web app."

The next arc — **JWTs** — asks the obvious follow-up question: *if server-side sessions work this well, why do signed tokens like JWTs exist at all?*

## Why JWTs Exist If Sessions Already Work

Server-side sessions, as Arc 6 just laid out, are *excellent* when:

- One application owns the login.
- That application can cheaply ask its own session store what a browser cookie means.
- The session is meaningful to exactly that one application.

That model is perfect for a monolith, or for a web app that owns its session backend. It starts to strain the moment identity needs to cross a boundary — service, team, region, product, company, partner — that the session store doesn't naturally extend across.

With a classic session, the credential is *only* a handle:

```text
sid=sess_abc  ->  "ask the session service what this means"
```

If ten APIs, an API gateway, a mobile backend, and three partner services all need to make local authorization decisions, every one of them has to be able to call (and trust) that same session service on every request. That's an enormous coupling — operational, organizational, and architectural. And it scales badly: the session service becomes a critical-path dependency for *every* hop in *every* fleet.

JWTs were created for the other shape:

```text
token = signed envelope of claims
verifier checks the signature and the claims locally,
without calling back to the issuer
```

That isn't because sessions are bad. It's because sessions are a *local-memory* design, and distributed systems sometimes need *portable, verifiable statements* — facts that can be carried with the request and validated by anyone the issuer has shared a public key with.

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

## JWTs Solve Distribution, Not Revocation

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

That's a useful primitive. It just isn't a universal credential — and the revocation tradeoff is the line that decides which problem it actually fits.

## A JWT Is A Signed Claim Envelope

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

The signature is computed over the exact bytes of `base64url(header) + "." + base64url(payload)` — the Beat 6 signing-input rule, faithfully applied. Change a single byte of the header or payload, and the signature fails to verify.

Two things about this format are easy to get wrong:

**Base64url is encoding, not encryption.** Anyone holding a JWT can decode the header and payload trivially — paste it into a debugger, paste it into [jwt.io](https://jwt.io/), or just `base64url -d` from the command line. The signature protects *integrity*, not *secrecy*. If a claim is sensitive, it should not be in a signed-only JWT in plaintext. Use an encrypted JWT (JWE — next beat) or don't put the data there at all.

**The token tells the verifier nothing the verifier should trust *blindly*.** The `iss` claim says where the token claims to be from. The `alg` header says how it was signed. The `kid` header says which key was used. Every one of those is a *hint*, not a *fact*. The verifier must independently decide that the `iss` is a configured-trusted issuer, that the `alg` is an algorithm the verifier allows, and that the `kid` selects a key from a *trusted* key set — not from anywhere the token cares to point. (This is the next-but-one beat, but it's worth flagging now.)

Useful standard claims to know:

| Claim | Purpose |
| --- | --- |
| `iss` | Issuer — who signed the token. |
| `sub` | Subject — who the token is about. |
| `aud` | Audience — who is allowed to accept it. |
| `exp` | Expiration time (UNIX seconds). |
| `nbf` | Not-before time. Some flows set this. |
| `iat` | Issued-at time. |
| `jti` | A unique token id, useful for replay detection. |
| `scope` | OAuth scopes granted. |
| `azp` | Authorized party (for some OIDC profiles). |
| `nonce` | Anti-replay value bound to a login attempt. |

Anything beyond those is application-specific. Issuers and verifiers agree on the schema by contract.

## JWT, JWS, And JWE Are Related But Different

People say "JWT" loosely to mean three things that the standards keep separate. Pulling them apart pays off when you read RFCs, library docs, or other people's code.

| Thing | What it is |
| --- | --- |
| **JWT** | A *claims format*. A JSON object holding standard and custom claims. Just a data shape. |
| **JWS** | A *signed object format*. The thing that wraps some payload in a signature. |
| **JWE** | An *encrypted object format*. The thing that wraps some payload in encryption. |

The everyday "JWT" you see — three Base64 chunks separated by dots, signed but readable — is a JWT *carried inside* a JWS. The claims are the JWT; the signed envelope is the JWS. Almost all OAuth access tokens, OIDC ID tokens, and identity assertions in the wild are this combination.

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

The two can be combined — sign-then-encrypt, encrypt-then-sign — but in practice almost nobody does, because the operational overhead is high and the common need is signing. When privacy of the claims actually matters, the cleaner pattern is usually to put the sensitive data *out* of the token (in the server's own database) and use a token id to look it up.

The trap to avoid:

> Do not rely on JWT opacity for confidentiality unless you are actually using encryption.

Anyone who can capture a signed JWT can read its claims. If a claim is in there, treat it as visible to whoever holds the token. That isn't a flaw of JWTs — it's a clear-eyed reading of what signing-vs-encryption mean.

## JWT Signatures Reuse The Same Primitive — But The Algorithm Changes The Trust Shape

Verifying a JWT signature is exactly the primitive we already know from Beat 3, applied to a specific signing input.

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

Both *work*. The wire format and the validation pipeline look almost identical. But — and this is the lesson from Beat 3 cashed in — they have *different trust shapes*, and that difference reshapes who can mint tokens.

| Algorithm | Trust shape | Implication |
| --- | --- | --- |
| `HS256` (symmetric) | Verifier and producer hold the same secret. | Every verifier can also forge tokens. |
| `RS256` / `ES256` / `EdDSA` (asymmetric) | Verifier holds the public key; only the issuer holds the private key. | Verifiers can verify but not forge. |

For a single tightly-controlled service that mints and verifies its own tokens, `HS256` may be fine — the verifier is also legitimately the producer, so the shape isn't a problem.

For federation, multi-service verification, or anywhere the verifier population is large and the issuer population should be tiny, asymmetric signing is dramatically cleaner:

```text
identity provider  ->  keeps the private signing key
resource servers   ->  receive only the public verification keys
                  ->  can verify tokens
                  ->  cannot mint tokens
```

A compromise of one resource server doesn't allow that server to issue identity tokens for the whole organization. That's the same lesson from Beat 3, now operationalized for OAuth and OIDC.

There's a notorious failure mode worth naming here as a foreshadowing: **algorithm confusion**. If a verifier is configured to accept *whatever algorithm the token says it used*, an attacker can sign a token with `HS256` using the issuer's *public key* as the HMAC secret (since the public key is public), set `alg: HS256` in the header, and trick a misconfigured verifier into accepting it. Real libraries used to be vulnerable to exactly this; the fix is "the verifier — not the token — decides which algorithm is allowed." That's the first item in the validation gate beat coming up.

## JWT Validation Is More Than Signature Validation

A valid signature on a JWT proves *only* that:

> Some holder of the matching signing key produced this exact byte sequence.

That is necessary, but very far from sufficient. The verifier still has to decide whether *this* token is acceptable for *this* purpose, right now, in this context. That decision is best designed as a *sequence of gates*, each one rejecting the token if it fails.

| Gate | What it checks | Common failure if skipped |
| --- | --- | --- |
| **Parse gate** | Parse the token safely. Reject malformed structure. Reject anything outside operational size limits. | Resource exhaustion, weird inputs reaching crypto code. |
| **Algorithm gate** | Accept only the algorithms this verifier explicitly configures. Never let the *token* choose. | Algorithm confusion: attacker sets `alg: HS256` and signs with the issuer's public key. |
| **Key gate** | Select the verification key only from a *trusted* key set tied to the configured issuer. Verify the signature *before* trusting any claim, including `iss`. | Attacker-controlled `jku` / `x5u` / embedded keys pointing at an attacker's JWKS. |
| **Issuer gate** | Require `iss` to be exactly the expected issuer. | Tokens minted by an unrelated issuer accepted as if they were yours. |
| **Audience gate** | Require `aud` to name *this* API / client. | Token minted for service A accepted by service B — "audience confusion." |
| **Time gate** | Enforce `exp`. Enforce `nbf` if present. Allow only bounded clock skew (typically a few minutes). | Expired tokens still working, or future-dated tokens accepted. |
| **Purpose gate** | Validate token *type* (ID token vs access token vs refresh token), profile, intended purpose. | ID token used as an access token — a classic OAuth misuse. |
| **Claim gate** | Validate `scope`, `roles`, or entitlements under your local policy. | Authorization smuggled into the token; verifier accepts whatever claims arrive. |
| **Login-flow gate** | Validate `nonce` and `azp` where the flow requires them. | Login replay; ID token from one login attempt accepted in another. |
| **Replay gate** | For replay-sensitive uses, track `jti` and reject reuse. | Captured token replayed indefinitely within its lifetime. |

The two failures that show up most often in incident reports:

**Algorithm confusion.** Verifier accepts an algorithm the application did not intend. Almost always because the verifier was passing `alg` from the token into the library instead of pinning it.

**Audience confusion.** Token minted for one service is accepted by another service that shares the same issuer. Almost always because `aud` was never checked, or was checked against a too-broad set.

The compressed rule:

> Signature first. Claims second. Purpose always.

A signature without a claim check is integrity for the wrong content. A claim check without a signature is trust without verification. A purpose check ties the validated, verified token to a *specific intended use*. All three matter. That last one — *purpose* — is where the next beat reanchors the entire arc back to the Beat 1 frame.

## A JWT Signature Is Not Identity By Itself

Time to come back to the very first beat of this document. *"Here is the bank's public key"* — remember? Hand someone a public key, and they've learned almost nothing. They certainly haven't learned that the key belongs to the bank.

The same thing is true of JWTs, and almost every catastrophic JWT misuse is some flavor of forgetting it.

A JWT signature check proves a narrow, mechanical fact:

> The token bytes were signed by the private key matching this public key, and the header and payload were not altered after signing.

That gives you integrity. It gives you proof that *someone holding the private key for this public key* produced the token. It does **not**, by itself, give you any reason to *trust* the token.

The reason this is dangerous in practice is that JWTs come with a small built-in mechanism for telling you *which public key signed them*. The header carries a `kid` ("key id") and sometimes more aggressive hints like `jku` (a URL to a JWKS) or `x5u` (a URL to certificates) or even an embedded certificate. If a verifier blindly follows those hints — fetches a key from wherever the token says, then uses it to verify the signature — the attacker wins immediately:

```text
1. Attacker generates a new key pair.
2. Attacker mints a token signed with their new private key.
3. Attacker sets `jku` in the token header to a JWKS the attacker controls.
4. Verifier fetches the attacker's JWKS.
5. Verifier verifies the signature with the attacker's public key.
6. Signature is valid. Token is "authentic."
```

The token's signature is mathematically perfect. The verifier has *learned only* that the attacker controls the matching private key — which we already knew. The token has not become trustworthy.

This is the bank-key trap, in JWT clothing.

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

Staff-level one-liner:

> Signature verification gives integrity and proof of key possession. Issuer configuration gives identity binding. Claim validation gives purpose. All three are required, none of them substitutes for any other.

That separation maps cleanly back onto the Beat 1 frame:

- **Crypto proof** → the signature verifies.
- **Trust binding** → the key came from a trusted source for a configured issuer.
- **Policy decision** → the claims say this token is meant for this use, and the verifier's policy accepts it.

Get any one of those wrong and the verification is theater.

## JWKS Is Key Discovery, Not Trust Discovery

The standard way for an issuer to publish its public verification keys is a **JSON Web Key Set** — a JSON document containing one or more keys, each with a `kid`. A typical OIDC issuer serves it at a well-known URL:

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

But — and this is the previous beat's lesson, sharpened — the verifier's trust path has to be:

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
| `x5u` | A URL to fetch an X.509 cert from. | Same problem — attacker-controlled trust material. |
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

That second question is configuration. It belongs in deployment, in the IaC, in the secret store, in the platform settings — not in the token.

## JWKS Rotation Is A Choreography

Issuers rotate signing keys for the same reasons everyone rotates everything: keys age, sometimes leak, and routine rotation is the only way to make emergency rotation tolerable. Because JWTs are verified by parties the issuer does not directly control, rotation can't be instant — there's a *dance* between issuer and verifiers that has to be done in the right order.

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

The staff question for any JWT design:

> If the issuer's signing key were known to be compromised right now, how fast can every verifier in the system stop honoring tokens signed with it — and what's the runbook?

If the answer is "the cache TTL plus the max token lifetime, and there's no runbook," the system has a rotation gap.

## ID Tokens, Access Tokens, And Refresh Tokens Are Different

OAuth and OIDC define several token types that look superficially similar — they're often all JWTs, they often come from the same issuer, they often arrive in the same flow — but they have very different intended audiences and very different risk profiles. Confusing them is a recurring source of bugs.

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

> Using the ID token as the access token for APIs.

This works often enough to lull developers into thinking it's fine. The ID token verifies. The API library is happy. But the ID token was minted *for the client*, not for the API. Its `aud` claim names the client. If the API isn't checking `aud`, it accepts the ID token. If the API *is* checking `aud`, the ID token is rightly rejected — which then prompts developers to disable `aud` checking, which then blows up audience separation everywhere.

The discipline:

- **Treat ID tokens as login results only.** Use them to derive `(iss, sub)` and create a local session or to make a "yes, this user is authenticated" decision. They are not API credentials.
- **Treat access tokens as API credentials only.** They are scoped, audience-bound, and short-lived. They go to the resource server identified in `aud`.
- **Treat refresh tokens as long-lived account-level secrets.** Store them with the strongest available protection. Rotate them where the platform supports it. Bind them to a sender (DPoP, mTLS) where the threat model justifies it.

The better design question — for any token in any flow — is not "is this a JWT?" but:

> Which kind of token is this, who is the intended consumer, where is it stored, how is it validated, and how does it die?

Answer those five for each token in a flow and the validation pipeline almost writes itself.

## Access Tokens Are Not Always JWTs

One thing that's easy to assume — and useful to unlearn — is that "OAuth access token" means "JWT." It does not. OAuth as a specification is agnostic about token format. An access token can be:

**Opaque.** A high-entropy random string with no internal structure. The resource server has no way to verify it locally; it has to call an **introspection endpoint** (or a local gateway with a cached introspection result) to ask the authorization server what the token means right now.

```text
client    ->  Authorization: Bearer  q3J9b...random...
RS        ->  POST /introspect  token=q3J9b...random
auth srv  ->  { active: true, sub: ..., aud: ..., scope: ..., exp: ... }
```

**Self-contained (JWT).** A signed envelope of claims. The resource server can verify locally, with no per-request call to the authorization server.

```text
client    ->  Authorization: Bearer eyJ...JWT...
RS        ->  verify signature, claims, audience, scopes — locally
```

The tradeoff is the same one Beat 44 named, in a different costume:

| Shape | Strength | Weakness |
| --- | --- | --- |
| **Opaque** | Central revocation and policy changes take effect *immediately*. Easy to make introspection return up-to-date claims. | Resource server depends on introspection availability and latency. |
| **JWT** | Local verification; lower per-request dependency on the auth server. | Revocation and claim freshness are *harder*; you're back in the JWT revocation problem. |

JWT access tokens win when resource servers are *separated from the authorization server by scale, organization, or latency*. Think: hundreds of microservices each verifying tokens for millions of requests per second; partner APIs that don't want a hard dependency on the authorization server; edge gateways that need to make local routing decisions on identity claims.

Opaque tokens win when *central control* — revocation, policy freshness, change-of-mind responsiveness — matters more than local verification. Think: high-value APIs where a single compromised session must be killable in real time; banking flows; admin APIs.

Neither is universally better. The choice depends on which property you can tolerate giving up.

A common hybrid: use **opaque tokens externally** (between clients and a gateway) and have the gateway exchange them for **short-lived JWTs internally** (between the gateway and downstream services). The external token is centrally revocable; the internal tokens are locally verifiable; the gateway's introspection cache absorbs the per-request load. You get both properties at the cost of one extra hop.

## Stateless JWT Verification Reintroduces State Through The Side Door

The headline appeal of JWTs — repeated in every introductory blog post — is that verification is *stateless*:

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

> If the real world can change before a token expires, *some* state, somewhere, has to represent that change. You can move the state around. You cannot eliminate it.

The honest design question is therefore not "stateful or stateless?" but: *which state do we keep, where does it live, what is its freshness window, and how much of the JWT's local-verification benefit are we keeping?* Different answers fit different systems. Pretending the answer is "no state" is what gets people in trouble.

## Implementing JWT Auth, Step By Step

The beats above are the *why*. Here is the *how* — a concrete build for issuing and verifying JWTs, with the decisions called out where they bite. We'll use asymmetric signing (`RS256` / `ES256`), because that's the shape that lets many services verify without being able to mint.

![A JWT: signed, readable, and only trustworthy after the gates](assets/public-key-cryptography-rewrite/jwt-anatomy-and-verification.svg)

**Step 0 — pick a library, never hand-roll.** Use a maintained JOSE library: `jose` (Node), `PyJWT` or `authlib` (Python), `golang-jwt/jwt` or `go-jose` (Go), `jjwt` or `nimbus-jose-jwt` (Java). Hand-written base64url-and-signature code is where algorithm-confusion bugs are born.

**Step 1 — issuer: generate a signing key pair and name it with a `kid`.**

```bash
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out idp-2026-06.key
openssl rsa -in idp-2026-06.key -pubout -out idp-2026-06.pub
# kid = "2026-06-key-a"  — name the key now; you will rotate it later
```

The private key stays in the issuer's KMS/HSM. The public key goes into the JWKS (step 4).

**Step 2 — issuer: mint a token.** Set the standard claims deliberately; do not dump your whole user object in:

```text
header  = { "alg": "RS256", "typ": "JWT", "kid": "2026-06-key-a" }
payload = {
  "iss":   "https://idp.example.com",    # who signed it
  "sub":   "user_8f3a",                  # who it is about
  "aud":   "api://billing",              # who may accept it
  "iat":   now,
  "exp":   now + 900,                    # 15 minutes — keep it short
  "scope": "invoices:read invoices:write"
}
token = sign(header, payload, idp_private_key)   # the library does base64url + signature
```

That produces the three-dot string in the diagram. Here is the real token from minting the payload above, split into its three segments (it is one line with no spaces on the wire). The header and payload are exact and decode in the clear for anyone — which is why nothing secret goes inside; the signature is truncated for length:

```text
header  .  eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCIsImtpZCI6IjIwMjYtMDYta2V5LWEifQ
payload .  eyJpc3MiOiJodHRwczovL2lkcC5leGFtcGxlLmNvbSIsInN1YiI6InVzZXJfOGYz
           YSIsImF1ZCI6ImFwaTovL2JpbGxpbmciLCJpYXQiOjE3ODEyMDAwMDAsImV4cCI6
           MTc4MTIwMzYwMCwic2NvcGUiOiJpbnZvaWNlczpyZWFkIGludm9pY2VzOndyaXRl
           In0
sig     .  nB0jWrbpaCUntvcMpc2ZPBNlvUPpOr4619zEYuzZTIf4d1LmPZSYqYxdLlIIFsB1G…
```

Decode that payload (base64url) and you get exactly the claims from Step 2, `scope` included — confirming the point that a signed JWT hides nothing:

```text
$ echo '<payload-segment>' | base64 -d
{"iss":"https://idp.example.com","sub":"user_8f3a","aud":"api://billing",
 "iat":1781200000,"exp":1781203600,"scope":"invoices:read invoices:write"}
```

**Step 3 — verifier: run the gate pipeline.** This is the diagram's right column, in code shape. The order matters and the allowlists are non-negotiable:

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

**Step 4 — issuer: publish a JWKS endpoint.** Verifiers fetch public keys from a URL you control, never from the token:

```text
GET https://idp.example.com/.well-known/jwks.json
{
  "keys": [
    { "kid": "2026-06-key-a", "kty": "RSA", "use": "sig", "alg": "RS256", "n": "...", "e": "AQAB" }
  ]
}
```

Verifiers cache this (minutes, with a one-shot refetch on an unknown `kid`). The trust direction is the whole game: the verifier is *configured* to trust `https://idp.example.com`, fetches *that* issuer's JWKS, and lets the token's `kid` only *select* a key from within it. It never follows a `jku` / `x5u` / `x5c` hint from the token.

**Step 5 — plan rotation and revocation before you ship.** Add the new key to the JWKS, wait for caches to refresh, *then* start signing with it; keep the old public key until the last token it signed has expired. And decide your revocation story up front: keep `exp` short, use refresh-token rotation, and add a `jti` or `session_version` check if you must kill specific tokens early.

A minimal but honest checklist for "we use JWTs":

| Item | Done means |
| --- | --- |
| Asymmetric signing (`RS256` / `ES256`) | Verifiers can verify, not mint. |
| Algorithm allowlist on the verifier | No algorithm confusion. |
| `iss` + `aud` + `exp` + purpose checked | No issuer / audience / expiry / type confusion. |
| JWKS served, keys selected by `kid` from config | Trust flows from configuration, not the token. |
| Short lifetimes + a revocation plan | A leaked token dies soon, or can be killed. |

That's the practical core. Everything else in this arc — opaque vs JWT, DPoP binding, and especially *where a browser keeps the token* — is a refinement of these five steps.

## Browser Token Storage Is Usually The Trap

When a browser becomes the holder of a token — an OAuth access token, an ID token, a refresh token — *where in the browser to put it* becomes a decision with major security consequences. Every option is a tradeoff; no option is "obviously right." The trap is choosing by convenience.

| Storage | Strength | Weakness |
| --- | --- | --- |
| `HttpOnly` `Secure` `SameSite` cookie | Not directly readable from JS; persistent across reloads; well-understood semantics. | CSRF must be designed for. (Beat 36.) |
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
4. The browser holds only a local session id — no API tokens visible to JS.
5. When the browser calls APIs, it calls *the backend*, which forwards
   the call to the real API using the access token it holds server-side.
6. If refresh tokens are involved, they live on the backend, never in the browser.
```

This pattern gives you a clean separation: the *browser* carries only the cookie session id (which has the Beat 33–42 properties), and the *tokens* live where they're hardest to steal — server-side, behind the BFF.

Pure SPAs (no backend of their own) can use OIDC too, but they have to take a much more disciplined posture:

- **Authorization Code with PKCE** as the login flow. Never implicit flow.
- **Short-lived access tokens** so leakage windows stay small.
- **Refresh-token rotation** if refresh tokens are issued at all to a public client.
- **Strict redirect URI allowlisting** at the authorization server.
- **A strong Content Security Policy** to make XSS hard in the first place.
- **Dependency hygiene** — `npm install` is a supply-chain choice; a compromised dependency is a credential theft.
- **Realistic XSS risk management** as ongoing engineering, not a one-time pass.
- **Clear logout semantics** that actively revoke server-side state, not just clear client storage.

The rule that ties this beat to everything else in the JWT arc:

> Don't choose token storage by convenience. Choose by theft model, replay model, revocation model, and UX tradeoff.

`localStorage` is convenient. So is "just use the same cookie for everything." Both feel pragmatic. Both lose to a single CSP gap, a single XSS payload, or a single supply-chain compromise — and the loss is not "one user has a bad day" but "every token on every active browser, for the duration of XSS or until rotation."

That closes Arc 7. JWTs are a powerful primitive — portable, locally verifiable, standardized — and they cost real discipline to use correctly: tight validation pipelines, trust direction that flows from configuration not from tokens, careful JWKS rotation, strict token-type separation, honest acknowledgment that "stateless" is a lie at scale, and *especially* careful handling of where browser-held tokens live.

The arc that follows — **federation** — answers the question OIDC really exists to answer: how can an application trust a login that some *other* identity system performed?

## Why SAML And OIDC Exist If Sessions Already Work

Sessions, as Arc 6 made clear, are excellent at answering a *local* question:

> Has *this application* already authenticated *this browser*?

Federation answers a fundamentally different question:

> How can this application trust a login that some *other* identity system performed?

That distinction is the entire heart of single sign-on. A session cookie from `app.example.com` is *meaningless* to `hr.example.net`, to `salesforce.com`, to `github.com`. And not just because cookies are scoped — though they are, deliberately, by the browser. Even if `app.example.com` could somehow share its session id with `salesforce.com`, that would be exactly the wrong trust model: a random session id from a random app shouldn't suddenly become an enterprise-wide identity credential.

Before federation, every application had to own its own login. That world had specific, painful failure modes:

| Local-login world | What broke at scale |
| --- | --- |
| Each app stores or verifies passwords. | Users acquired dozens of passwords; every app became a password-handling risk surface. |
| Each app implements MFA separately. | Security policy fragmented; some apps had MFA, some didn't, and the user experience was incoherent. |
| Each app has its own user lifecycle. | Employees kept access after leaving the company unless someone went through every app and disabled them. |
| Each app has its own login UX. | SSO, conditional access, device posture, and audit became fragmented per app. |
| Each app must integrate every identity source directly. | SaaS and enterprise integrations turned into bespoke, brittle, expensive engineering for both sides. |

SAML and OIDC standardized a way around all of this. The pattern is the same in both protocols, with different formats:

```text
1. The application starts a login.
2. It redirects the user to a trusted identity provider (IdP).
3. The IdP authenticates the user under its own central policy.
4. The IdP returns a signed assertion or ID token.
5. The application validates the assertion / token.
6. The application creates its own local session.
```

Notice step 6. It matters more than people think. Federation does *not* remove the need for local session design. It bootstraps it. The application still owns logout, idle timeout, tenant mapping, authorization, audit, step-up requirements, and everything else from Arc 6. SSO just changes *how login happens* — from "the app verified the password" to "the app validated a signed login result from a trusted external authority."

The trust shape mirrors the Beat 1 frame exactly:

- **Crypto proof** — the IdP's signature on the assertion / ID token verifies.
- **Trust binding** — the verifier was *pre-configured* to trust this IdP for this tenant.
- **Policy decision** — the application maps the assertion to a local user, evaluates local policy, and creates a local session.

Each federation protocol (SAML, OAuth+OIDC) is a *standardized* version of that handoff. The next two beats explain why there are two of them, and why they evolved in the order they did — because the history isn't ornamental, it explains specific design choices both protocols still carry.

## Why SAML Came First

SAML was built for **enterprise web SSO**, and the world it was designed for had a specific shape:

- A large company with a central identity provider.
- Many SaaS and internal web applications, each one a Service Provider in SAML's vocabulary.
- Browsers redirected between the two, sometimes via form POSTs because browser capabilities were what they were.
- XML as the lingua franca for security standards of that era.
- Enterprise metadata exchange — files that companies emailed each other to describe their endpoints.

SAML's job was to give enterprises a standard way to say:

> This user authenticated at our IdP. Here are signed attributes about them. This assertion is intended for *this* Service Provider, valid only for *this* time window and recipient.

That solved a very real business problem. Before SAML, SaaS vendors collected employee passwords directly — which was wrong on every axis (password reuse, lifecycle, audit, MFA, deprovisioning). With SAML, SaaS apps could trust signed assertions from the customer's IdP and create local sessions after validation. No more collecting employee passwords.

SAML's rough edges are mostly artifacts of the era and ecosystem it came out of:

- **XML signatures** are notoriously easy to misimplement (signature wrapping attacks are their own genre of bug).
- **Metadata files** describe endpoints, entity IDs, and signing certificates, and have to be exchanged out-of-band.
- **Browser POST bindings** auto-submit hidden forms, because browser redirects weren't always sufficient for the data sizes involved.
- **Entity IDs vs ACS URLs** — multiple identifiers floating around, easy to confuse.
- **Enterprise rollout** involves real human coordination between IdP admins and SP admins, and it can be fragile.

But the *trust idea* is still modern and clean:

```text
central IdP authenticates  ->  app validates the signed result  ->  app creates a local session
```

Strip away the XML and the metadata exchange, and that sentence describes OIDC just as well as it describes SAML. The plumbing differs. The trust shape is the same.

## Why OIDC Was Created After SAML And OAuth

OAuth 2.0 emerged separately from SAML, for a different problem: giving a *client* (an application) the ability to obtain an **access token** for an API on behalf of a user, without ever seeing the user's password. The phrase "OAuth for login" is something OAuth was never quite designed to do.

But applications wanted to use OAuth for login anyway, because the user experience was nicer than SAML and the protocol was JSON-shaped. So they hacked it: get an access token, then call the provider's profile API to learn who the user was. This *worked*, but inconsistently — every provider had a different profile API, every implementation had subtly different security assumptions, and the access token's purpose was being stretched in ways that produced real vulnerabilities.

OpenID Connect was the standardization of "login on top of OAuth." It added the missing piece — authentication semantics — to OAuth's authorization framework, using OAuth's flows but introducing concepts OAuth itself didn't have.

| Need | OAuth 2.0 alone | OIDC addition |
| --- | --- | --- |
| Login result | Not standardized — call a profile API and hope. | **ID token** — a JWT with standardized claims about the authentication event. |
| User identity claims | Provider-specific profile APIs (e.g., `/user.json`). | Standard claims set, plus a standardized **UserInfo** endpoint. |
| Token verification keys | Not a core OAuth concern. | **Discovery metadata** and **JWKS** patterns. |
| Browser-flow CSRF / replay protection | App-specific, often missing. | Standardized `state` and `nonce` parameters with specific defenses. |
| Web/mobile/SPA fit | API authorization framework. | Login layer that works across web, mobile, SPA, and API clients. |

OIDC also benefited from being newer: it uses JSON, HTTP redirects, JWTs, and JWKS — all things the modern web is already fluent in. SAML's XML machinery is heavier and harder to get right.

The compact summary:

```text
SAML  standardized enterprise web SSO.
OAuth standardized delegated API authorization.
OIDC  standardized login identity on top of OAuth.
```

All three can end in the same place for a web application — the part that Arc 6 already covered:

```text
validated external identity result  ->  local server-side session
```

What changes between them is the wire format, the maturity in different ecosystems, and where each is at its best. SAML still dominates enterprise SSO into SaaS. OIDC dominates new consumer and developer-facing login. Both will be in production for a long time.

## OAuth Is Delegated Authorization. OIDC Adds Authentication.

This is the distinction that gets fudged the most in casual conversation, and the one most worth being precise about.

**OAuth 2.0** is, in its core specification, an **authorization framework**. It defines how a client application can obtain an access token to call a resource server on someone's behalf. It says nothing, in itself, about *who the user is* or *whether and how they authenticated*. Its primary output is an access token.

**OpenID Connect** sits on top of OAuth 2.0 and adds **authentication** semantics for login — primarily the **ID token** (a JWT describing the authentication event) and standardized identity claims. Its primary output, for the client, is an ID token.

That distinction matters. A weak sentence you'll hear often:

```text
"We use OAuth for login."
```

What this typically means in practice is:

```text
"We use OIDC, which is layered on OAuth 2.0, with the Authorization Code flow and PKCE.
The identity provider authenticates the user, returns an ID token to the relying party,
and the app creates its own local session after validating that ID token."
```

That second sentence is six times longer for a reason. It correctly separates:

- **OAuth access tokens** — for APIs.
- **OIDC ID tokens** — for clients, as login results.
- **The local session** — the application's own continuing fact, built *after* federation completes.

If you collapse those three things in conversation, eventually you collapse them in design — and then you get bugs like "we use the access token as a session" or "we treat the ID token as an API credential" or "we never create a local session at all and just keep redirecting to the IdP." Each of those is a real production failure mode and each one comes from imprecise framing.

The one-paragraph version:

> SSO is a product experience. OIDC and SAML are the protocols that make it possible. OAuth is the authorization framework OIDC is built on. ID tokens are login results. Access tokens are API credentials. The local session is what the application uses to remember the user after federation.

Five concepts, each playing its own role. None of them substitutable for any other.

## OIDC Outsources Login, Not Your Session Model

When an application enables SSO, the part that changes is *primary authentication* — the act of proving identity. The application stops collecting passwords and instead delegates that proof to a trusted IdP. The IdP returns a signed login result. The application validates it.

What does **not** change is everything the application owns *after* that point:

| The IdP now owns | The application still owns |
| --- | --- |
| Primary authentication (password, MFA, passkey, etc.) | Local session lifetime (idle, absolute, step-up). |
| MFA enforcement policy | Local logout — both browser-side and server-side. |
| User lifecycle in the identity directory | Tenant mapping and tenant membership. |
| Per-user risk signals at the IdP | Authorization model and policy. |
| Single Sign-On across multiple applications | Account linking when federation arrives for an existing user. |
| IdP-level audit | Per-application audit, including which assertions led to which actions. |
| Conditional access (device, network, posture) | User deprovisioning behavior when an external lifecycle event happens. |

When an organization says "we have SSO," they often mean only the *primary authentication* layer changed. The local session model, the authorization model, the audit model, the deprovisioning model — those are still local engineering problems. SSO does not make them go away. It just means the *trigger* for creating a session is a validated assertion from an IdP instead of a validated password.

The hardest follow-on problem is **deprovisioning**. An employee leaves the company. The IdP correctly deactivates them. But the SaaS application only learns about identity *at login time* — and the user is already logged in, with a 30-day local session. Unless the application has a story for either (a) syncing user status from the IdP (e.g., SCIM), (b) re-checking IdP authority on each request, or (c) keeping local sessions short, the user retains access until the local session naturally expires.

A useful operating principle for federated enterprise apps:

> SSO authenticates. Provisioning and policy keep access current.

We'll come back to the operational side in the lifecycle beat near the end of this arc. Right now, the more immediate question is: *what does federated login actually look like over the wire*?

## Authorization Code With PKCE Is The Modern Browser Shape

For browser and native-app login through OAuth/OIDC, the modern default — for both consumer and enterprise apps — is the **Authorization Code flow with PKCE** (Proof Key for Code Exchange). PKCE adds proof that the party redeeming an authorization code is the same party that started the flow. That property turns out to matter enormously for any client that cannot safely keep a secret — which is every browser and every native app.

![OIDC code flow with PKCE](assets/public-key-cryptography-api-keys-session-auth/05-oidc-code-pkce-flow.svg)

The flow at a high level:

```text
[ Login start, in the client ]
generate state                  — random per-attempt anti-CSRF value
generate nonce                  — random per-attempt anti-replay value
generate code_verifier          — random high-entropy secret kept by the client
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

[ User authenticates at the IdP. ]

[ Callback to the client. ]
GET /callback?code=abc&state=original_state

[ Backend exchanges the code for tokens. ]
validate state matches the pending login attempt
POST /token at the authorization server with:
    grant_type=authorization_code
    code
    redirect_uri
    client_id
    code_verifier            — the original secret, now revealed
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
- **The local session** is how the application remembers the user across subsequent requests. It is not an OAuth artifact; it's the Arc 6 session the application owns.

If the local session step is skipped — if the application keeps redirecting to the IdP on every page load, or worse, stuffs the ID token into client-readable storage and pretends *that* is the session — the design is missing an entire layer. The federation gave the application what it needs to *start* a session; the application still has to actually *have* one.

## `state` And `nonce` Defend Different Things

Both `state` and `nonce` are random per-login-attempt values, but they protect different parts of the flow against different attacks, and using one and assuming the other is "for free" is a common mistake.

**`state`** binds the *redirect response* to the login *attempt* the client started. It's the OAuth-level CSRF defense for the login flow itself.

```text
Without state:
  Attacker sends a victim a link that looks like a callback URL from
  some IdP, containing an authorization code the attacker obtained
  (perhaps from their own account). Victim's browser hits the callback.
  Application redeems the code, gets tokens for the *attacker's* account,
  and the victim is now logged in to the application — *as the attacker*.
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
  replays it into a different login attempt — possibly against a
  different relying party that trusts the same IdP — to impersonate
  the original user.

With nonce:
  Application generates a fresh nonce at the start of every login
  attempt, sends it to the IdP in the authorization request, and the
  IdP echoes it into the ID token's nonce claim. The application
  rejects any ID token whose nonce does not match a *pending* login
  attempt's nonce.
```

The two work at different layers — `state` at the OAuth redirect/code layer, `nonce` at the OIDC ID-token layer — and you need both. A useful login-attempt record:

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

The beats to come — ID-token validation, access-token validation, client types, deprecated shapes, scopes, sender-constrained tokens — extend this protocol-edge discipline into the rest of the flow. The recurring theme: at every edge where data crosses a trust boundary, *something* has to be bound to the originating attempt, the intended recipient, or the specific request. Crypto alone is never enough; the binding is what makes the crypto mean anything.

## ID Token Validation Is A Login Ceremony

An ID token is a JWT with OIDC-specific semantics. It's the *signed login result* — the IdP saying "I authenticated this subject, here, using this method, at this time." The relying party (your application) is the audience.

Validating an ID token is more than running a JWT validator. It's a small *ceremony* that combines the JWT gates from Arc 7 with several OIDC-specific checks tied to the login flow.

The full check list a serious relying party runs on an inbound ID token:

| Check | Purpose |
| --- | --- |
| `iss` is exactly the configured issuer for this IdP | The Beat 49 lesson: trust direction flows from configuration, not from the token. |
| Signature validates under one of the issuer's *trusted* JWKS keys | Beat 50: keys come from a trusted source, not from a token hint. |
| `aud` contains *this client's* `client_id` | The token was minted for this client, not another. |
| `azp` is the expected authorized party where multiple `aud` values exist | OIDC's tie-breaker for multi-audience tokens. |
| `exp` and `iat` are within acceptable bounds (with bounded skew) | The token hasn't expired and wasn't issued absurdly in the past or future. |
| `nonce` matches the pending login attempt's nonce | Beat 62: prevents ID-token replay across attempts. |
| `auth_time` satisfies `max_age` if the client requested one | If the client said "I want a recent authentication," the IdP must have honored that. |
| `acr` / `amr` satisfy the application's authentication-context policy if required | Some applications require specific authentication strengths (e.g., MFA) for some users or flows. |
| The token was received through the *expected flow* | An ID token returned via the wrong channel is suspicious — was it expected from the code redemption, or from the front channel? |

Once those gates pass, the application maps the verified identity to a local account:

```text
(iss, sub)  ->  local user / account
```

That mapping is more subtle than it looks. The combination `(issuer, subject)` is the **stable federated identity key**. The subject identifier `sub` is stable *within* one issuer — the same human always gets the same `sub` from the same IdP. Across issuers, the same human will get *different* `sub` values. So `(iss, sub)` together is the right unique key for a federated identity.

What is **not** a safe primary key is the user's email address. Two reasons:

- **Same email, different issuers.** The same email string can appear in multiple IdPs. Just because `alice@example.com` shows up from `google.com` and from `okta.com` does not mean those are necessarily the same Alice with the same organizational authority. The trust meaning is different.
- **Email ownership changes.** Domains change hands; employees leave and rejoin; corporate mail rules change. An email is an *attribute*, often a useful one — but it is not the foundation of identity.

The safe pattern is:

```text
Primary key:        (iss, sub)
Display attribute:  email, name, picture
Verification:       trust the email only if the issuer is authoritative
                    for that email's domain, AND the email is marked verified
Linking:            see the account-linking beat coming up
```

The ID-token ceremony is the federated equivalent of "validating a password" in the local-login world. Once it succeeds, the application proceeds to the part it always owned: create a session, attach the authenticated context, decide what the user can do.

## Access Token Validation Belongs To The Resource Server

If the ID token's audience is the *client* (the application), the access token's audience is the **resource server** — the API the client is going to call on the user's behalf (or on its own behalf, for client-credentials flows).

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
| Evaluate local authorization policy | Scopes are a *part* of authorization, not the *whole* of it — Beat 67 coming up. |

The rule worth saying out loud:

> Do not let a frontend client decide that an access token is valid for an API. The API is the relying party for access tokens.

Frontend clients can decide *when to send a token* and *how to refresh it*, but they cannot decide whether the API should honor it. The browser is not the authority on API authorization, ever, under any circumstance.

The same discipline applies between services. Service B does not get to skip validation just because Service A "already validated it." Every service that accepts a token is its own audience, runs its own pipeline, makes its own policy decision, and produces its own audit log entry.

## OAuth Client Types Matter — A Lot

OAuth divides clients into two categories: **confidential** clients can keep secrets; **public** clients cannot. That binary distinction drives which flows are safe to use, what kind of credentials the client can present, and what the deployment shape has to look like.

| Client type | Can keep a long-term secret? | Examples | Typical authentication pattern |
| --- | --- | --- | --- |
| **Server-rendered web app** | Yes (the backend holds the secret) | Traditional MVC apps, Rails/Django/Spring web apps | Authorization Code, with a backend client secret or private-key JWT; sessions for the user. |
| **Backend-for-Frontend** | Yes (BFF holds the secret server-side) | A small server that fronts a SPA | Authorization Code, HttpOnly session, tokens held server-side. |
| **SPA only (no backend)** | **No** | A pure JS app served from a CDN, no app-owned backend | Authorization Code with PKCE; careful token storage (Beat 55); no client secret. |
| **Native mobile app** | **No, in the OAuth sense** | iOS / Android apps with bundled code | Authorization Code with PKCE using the *system browser* (not an embedded webview). |
| **CLI tool** | Usually no | `gh`, `aws`, dev tooling | Device Code flow, or Authorization Code with PKCE through a local loopback. |
| **Backend service** (no user) | Yes | Microservices, cron jobs, integration backends | Client Credentials grant, with private-key JWT or mTLS for stronger client authentication. |

Two anti-patterns this table is explicitly aiming to prevent:

- **Treating a SPA's "client secret" as a secret.** It is in the browser. It is not a secret. A "client secret" in a SPA gives the same authority as no secret at all — but with a misleading name attached. Don't issue one.
- **Asking a native app to protect a shared secret as if it were a backend.** Decompilers exist. Attackers extract secrets routinely. Mobile apps are public clients; treat them as such.

The choice of flow follows from the choice of client type:

- Confidential clients can use the full Authorization Code flow with a client secret, can do Client Credentials for service-to-service, and can be issued strong client authentication (mTLS, private-key JWT).
- Public clients should use Authorization Code with PKCE, must not be issued client secrets, and must rely on flow-level proof (PKCE) and short token lifetimes.

When a system mixes these up — "we issued our SPA a client secret because OAuth said clients have client secrets" — it creates a category error that no amount of crypto can paper over. Choose the client type honestly, then choose the flow that fits.

## Avoid Deprecated OAuth Shapes In New Designs

OAuth and OIDC are old enough that a number of patterns that were once acceptable are now known to be unsafe or replaced by better alternatives. New designs should not adopt them.

The patterns to actively avoid:

| Avoid | Why | Use instead |
| --- | --- | --- |
| **Implicit flow** for browser apps | Tokens delivered in URL fragments; vulnerable to leakage through history, referrers, browser extensions. | Authorization Code with PKCE. |
| **Resource Owner Password Credentials** ("password grant") | The app collects the user's password directly — exactly what federation exists to *prevent*. | OIDC/Authorization Code flows. |
| **Long-lived bearer tokens** in JavaScript-accessible storage | A single XSS bug or supply-chain compromise leaks them broadly. | Short-lived access tokens with refresh-token rotation; HttpOnly sessions where possible. |
| **Wildcard redirect URIs** at the authorization server | Lets an attacker register a similar-looking path and capture authorization codes. | Exact, allowlisted redirect URIs only. |
| **Open redirectors** in login callbacks | Attackers chain open redirects with phishing or with OAuth flows to redirect users to attacker-controlled pages. | No open redirectors; allowlist post-login destinations. |
| **Accepting tokens from arbitrary issuers** | Lets an attacker present a perfectly-valid token from an issuer you don't trust and have it accepted. | Pin the trusted issuer set in configuration. |
| **Accepting access tokens without audience checks** | The audience confusion bug from Beat 48. | Require `aud` to name this API. |
| **Using ID tokens as API access tokens** | The misuse pattern from Beat 52. | Use the access token. |

The modern baseline for new systems:

- **Authorization Code with PKCE** for browser and native interactive flows.
- **Client Credentials** for service-to-service where no user delegation is involved.
- **mTLS or private-key JWT** for stronger confidential-client authentication.
- **DPoP or mTLS-bound tokens** when bearer replay is too risky.
- **Refresh-token rotation** when refresh tokens are issued to public clients.

This list is current as of writing, but it *will* change. Security guidance evolves; algorithm choices age; new attacks teach new lessons. Design for *algorithm agility* — make it possible to add and retire flows, algorithms, and key types without rewriting the application. The systems that age best are the ones that planned, from the start, to be moved off whatever today's choices are.

## Scopes Are Not A Complete Authorization Model

OAuth scopes are *useful* — they let the token carry a coarse statement of *delegated permission*. An access token might say:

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

Each of those clauses is a *local policy* check that the resource server has to perform. The scope is *necessary* — without `invoices:read`, the token doesn't grant the operation at all — but not *sufficient*.

The rule:

> Tokens carry claims. Services enforce policy.

The temptation to push more and more authorization data into the token's claims ("just put the full role map in the JWT!") is real and common — and it always breaks against two walls:

- **Freshness.** Claims in the token are *frozen at issuance*. The real authorization state can change before the token expires.
- **Size and exposure.** Every claim added to the JWT increases its size, increases what's exposed if the token is captured, and increases the surface area of the issuer-to-resource-server contract.

The mature pattern is to put *identity facts and coarse capabilities* in the token (subject, issuer, scopes, audience, client) and to keep *fine-grained authorization decisions* in the resource server's local policy engine, reading from its own up-to-date data.

## Sender-Constrained Tokens Reduce Bearer Replay

A bearer access token, as we've said several times now, is exactly what it says: *whoever holds it can use it*. That model is fine when the threat of token theft is low and bearer replay is acceptable. It is not fine for high-value APIs where a leaked token would mean substantial damage.

The fix is to make the token *bound to something the legitimate caller has*, and to require the caller to *prove* that binding at use time:

> The token is bound to a key (or certificate), and the caller must prove possession of that key (or certificate) when using the token.

There are two production patterns for this, both of which we've foreshadowed in earlier beats:

**mTLS-bound (certificate-bound) access tokens.** The token is bound to the client certificate that authenticated the TLS connection it was issued on. The resource server checks both that the token is valid *and* that the TLS connection presenting the token uses a certificate matching the binding.

**DPoP-bound access tokens.** The token is bound to a key the client controls. With every API call, the client signs a small JWT (a *DPoP proof*) covering the HTTP method, URL, timestamp, and a hash of the token, using the bound key. The resource server validates the DPoP proof in addition to the token.

Either way, the resource server now checks *two* things instead of one:

```text
1. The access token itself is valid (signature, claims, audience, scopes, expiry).
2. The presenter proves possession of the key/certificate that the token is bound to.
```

This dramatically reduces the value of a leaked token. A leaked DPoP-bound token is useless without the corresponding private key — and the key was supposed to stay on the original client. A leaked mTLS-bound token is useless without the corresponding client cert and private key. The exfiltration target widens from "one token" to "token *and* key material," and key material is usually held in places that are much harder to exfiltrate from than logs or memory dumps.

The honest caveats:

- **The private key can still be stolen.** Hardware-backed keys (TPMs, secure enclaves) raise the bar, but determined attackers with code execution on the client can still abuse keys *in place*.
- **The client runtime can be compromised.** A compromised browser or device can simply *use* the bound key to make calls the user didn't ask for.
- **Replay windows still need controls.** DPoP proofs include a timestamp; the server must enforce a bounded skew window and may need to track recent proofs to prevent replay within that window.
- **Resource servers must actually enforce the binding.** A bound token that the resource server treats as a plain bearer because nobody implemented the binding check is no safer than a bearer.

Use sender-constrained tokens when:

- The data is high-value (financial, identity, admin).
- The bearer replay window (hours of access token lifetime) is unacceptable.
- The client population can realistically implement the binding (which is true for backends and modern browsers, less true for very long-tail legacy integrations).

The recurring trade is the same one as Beat 21: **bearer is the default because it's ergonomic; sender-constrained is the upgrade when bearer replay becomes an unacceptable blast radius.** Federation just adds new ways to apply the same principle.

## Implementing OAuth And OIDC Login, Step By Step

The flow diagram earlier showed the choreography. Here is the build, split by the two cases people actually implement: a **user logging in** (OIDC) and a **service calling an API with no user** (OAuth client credentials).

**Case A — OIDC login (Authorization Code + PKCE).** You are the *relying party* (RP). Register the app with the IdP first to get a `client_id`, a `client_secret` (only if you're a confidential client with a backend), and to allowlist your exact `redirect_uri`.

Step 1 — start the login. Generate and stash three per-attempt values, then redirect the browser to the IdP:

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

Step 2 — handle the callback. The IdP sends `?code=...&state=...`:

```text
assert state matches the stored login attempt          # else reject (CSRF)
POST https://idp.example.com/token
   grant_type=authorization_code
   code=...&redirect_uri=...&client_id=...
   code_verifier=...                                    # PKCE: proves we started this flow
   (client_secret=...  only if confidential client)
-> { id_token, access_token, refresh_token? }
```

Step 3 — validate the ID token (the login ceremony). This is the JWT gate pipeline plus OIDC specifics:

```text
verify id_token signature via the IdP's JWKS (kid from the configured issuer)
assert iss   == "https://idp.example.com"
assert aud   contains our client_id
assert exp / iat within bounded skew
assert nonce == the stored login attempt's nonce        # else reject (replay)
(check auth_time / acr / amr if you required them)
```

Step 4 — turn the verified identity into *your* session. Map `(iss, sub)` to a local user (never by email), then issue a normal server-side session cookie:

```text
user = lookup_or_link(iss="https://idp.example.com", sub=id_token.sub)
sid  = create_session(user)
Set-Cookie: __Host-sid=<sid>; HttpOnly; Secure; SameSite=Lax
```

That last step is the one people skip, and it's the one that matters: federation *bootstraps* a session; it doesn't replace it. After step 4 you're back in ordinary session-land — logout, idle/absolute expiry, step-up, and authorization are all yours again.

**Case B — OAuth client credentials (machine-to-machine, no user).** No browser, no redirect, no ID token. A backend service authenticates *as itself* to get an access token:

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

The resource server then runs the access-token validation pipeline from the JWT arc (issuer, audience, expiry, scope, then local policy). Note who validates what: the *client* never validates its own access token — only the *resource server* does, because the API is the audience.

**The decisions that actually matter when you implement this:**

| Decision | The right default |
| --- | --- |
| Flow for browser / native login | Authorization Code **with PKCE**. Never implicit, never password grant. |
| Where browser tokens live | Backend-for-frontend: a server-side session cookie; tokens stay server-side. |
| `redirect_uri` matching | Exact allowlist at the IdP. No wildcards. |
| `state` and `nonce` | Both, always, validated against the pending attempt. They defend different layers. |
| Client auth (Case B) | `private_key_jwt` or mTLS over a shared `client_secret` when the data is high-value. |
| Which token does what | ID token = login result for the RP. Access token = API credential for the resource server. Don't cross them. |

Use a certified OIDC RP library — `openid-client` (Node), `authlib` (Python), `coreos/go-oidc` (Go) — rather than assembling these HTTP calls by hand; it handles discovery, JWKS, and the validation gates correctly. The value of knowing the steps above is that when the library throws "nonce mismatch" or "audience invalid," you know exactly which gate fired and why.

## SAML SSO Is The Same Trust Shape In XML

We've spent most of this arc inside OIDC's plumbing, because it's where most new design happens. SAML is still everywhere in enterprise SSO, though, and it deserves its own short pass — not on its syntax (which is well-documented elsewhere) but on the trust shape, because the shape turns out to be *identical* to OIDC's, just dressed in XML.

In SAML's vocabulary:

- The **Service Provider** (SP) is the application — the relying party.
- The **Identity Provider** (IdP) is the trusted authentication authority.
- The **Assertion** is the signed login result (analogous to the ID token).
- The **AssertionConsumerService (ACS)** is the SP's callback endpoint.

The flow:

```text
1. SP starts or receives a login request.
2. IdP authenticates the user under its own policy.
3. IdP returns a signed SAML Response (containing one or more Assertions)
   to the SP's ACS endpoint — typically as an HTTP POST with an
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
| Validate the **XML signature** with the configured IdP certificate | Beat 49 lesson in XML form: the signing certificate comes from configuration, not from the assertion. |
| Verify **issuer** | Matches the configured trusted IdP entity ID. |
| Verify **audience restriction** | This assertion was intended for this SP. |
| Verify **destination** and **recipient** | The assertion was meant for this SP's ACS URL. |
| Verify the **time window** | Within `NotBefore` and `NotOnOrAfter`, allowing bounded clock skew. |
| Verify **`InResponseTo`** for SP-initiated login | Matches a pending SAML request the SP issued. |
| Validate **subject confirmation method** | Confirms how the bearer of this assertion is supposed to prove it (bearer is the common form). |
| Apply **replay protections** | Track recently-seen assertion IDs to reject reuse. |
| Validate **attribute mapping** | Convert the IdP's attributes to local user properties under explicit rules. |

Then the SP creates a local session, and the rest of the application's identity model proceeds exactly as in Arc 6.

The trust shape, stripped of XML:

```text
configured-trusted issuer signs the assertion
  ->  application validates the assertion against that configured trust
  ->  application creates a local session
```

That is exactly the OIDC shape. Different format, same architecture. Different sharp edges, though — and SAML's sharp edges are different enough from JWT's to deserve their own beat.

## SAML Has Its Own Sharp Edges

Most SAML production incidents have not been failures of the trust shape; they've been failures of *implementation*, often around XML parsing, signature placement, or attribute trust. Worth naming them, because they reappear with disturbing regularity.

| Failure | What it looks like |
| --- | --- |
| **XML signature wrapping** | The attacker rewrites the assertion so that one node is signed but a *different* node is the one the SP actually reads — typically by duplicating elements and exploiting parser quirks. Defeated by libraries that compute the canonicalized signed bytes and verify they correspond exactly to the parsed nodes the application acts on. |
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

The XML shape can feel annoying compared to JSON, but the staff invariant is the same as for any signed credential:

> Never trust an identity assertion until the signature, issuer, audience, time window, recipient, and replay context all line up.

Six lines on a checklist. Skipping any one of them is how SAML failures happen.

## Implementing SAML SSO, Step By Step

SAML feels heavier than OIDC, but if you've internalized the trust shape, the implementation is the same five moves in XML clothing. You are building the **Service Provider** (SP); the customer brings the **Identity Provider** (IdP).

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

**Step 1 — exchange metadata (the trust binding).** Before any login, you and the IdP swap metadata XML. From the IdP you must pin two things: its **entityID** (its issuer name) and its **signing certificate** (the public key you'll verify assertions with). You publish your own metadata: your entityID, your **ACS URL** (AssertionConsumerService — where the IdP POSTs the response), and whether you sign requests. This metadata exchange *is* the configured trust; treat the IdP signing certificate with the same discipline as a pinned JWKS.

**Step 2 — send an AuthnRequest (SP-initiated).** When an unauthenticated user hits a protected page, redirect them to the IdP's SSO URL with a (usually signed) `AuthnRequest`. Generate and store its `ID` — you'll match it later — and carry a `RelayState` for "where to send the user after login."

**Step 3 — receive the response at your ACS.** The IdP authenticates the user under its own policy and auto-POSTs a signed `SAMLResponse` (the assertion is too big for a redirect) to your ACS URL.

**Step 4 — validate, in this exact order.** This is the SAML analogue of the ID-token ceremony, and skipping any line is a known CVE class:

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

The single most dangerous SAML bug is **trusting unsigned data**: reading attributes from the `<Response>` wrapper or from extension elements that fall *outside* what the signature covers. Anything you act on must be inside the signed scope — let a vetted library compute the canonicalized signed bytes and tell you exactly which nodes are covered.

**Step 5 — create your local session.** Exactly as with OIDC: map the verified subject to a local account (use the IdP's stable `NameID`, not raw email), then issue your own session cookie. From here the application's identity model is the ordinary session model again.

**Don't hand-roll any of this.** XML signature verification is a minefield — canonicalization, signature wrapping, entity-expansion attacks. Use a maintained SP library (`python3-saml`, `ruby-saml`, `passport-saml` for Node, `crewjam/saml` for Go) and keep it patched, because SAML CVEs land in exactly these libraries. Your job is to *configure* it correctly — pin the certificate, set the audience, require signed assertions, enforce `InResponseTo` — and to wire steps 1 and 5, which the library can't do for you.

The takeaway that ties OIDC and SAML together: **both are "a configured-trusted issuer signs a login result; you validate it and start a local session."** OIDC validates a JWT against a JWKS; SAML validates an XML assertion against a pinned certificate. Same architecture, different serialization — which is exactly why this document keeps insisting the trust shape, not the protocol, is the thing worth memorizing.

## Enterprise SSO Is Also A Lifecycle Problem

Login is the *visible* part of enterprise identity. But for an enterprise customer, login is roughly a third of what they actually need — the rest is **lifecycle**: how do users *appear* in your application in the first place, how do their permissions stay current, and how do they *disappear* cleanly when they leave the customer's organization?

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
| **Break-glass local admin access** | If the IdP is down or misconfigured, the customer needs a local admin path that doesn't depend on federation — without that path becoming an everyday-use shortcut that undermines SSO. |
| **Session duration policy** | Customers want to set their own session lifetimes per tenant. |
| **MFA policy** | Some tenants require MFA; some require *specific* MFA factors; the app has to enforce what the IdP declared. |
| **Audit export** | Enterprises need to pull authentication and authorization events into their own SIEM. |
| **Emergency disablement** | An admin must be able to terminate all sessions for a user or for the entire tenant immediately. |

The dangerous failure mode, and it is *the* recurring enterprise-SSO failure mode, is this:

> A user leaves the company. The customer's IdP correctly removes them. But the SaaS application only learns identity at *login* time. The user is already logged in. Their local session is still valid for 30 days. They retain access until that session naturally expires.

Mitigations for the deprovisioning gap, in roughly increasing order of investment:

| Mitigation | Effect |
| --- | --- |
| **Short local session lifetimes for enterprise tenants** | Forces re-federation often enough that IdP changes propagate. |
| **Periodic IdP group sync** | The app pulls (or receives) updated group memberships on a schedule. |
| **SCIM deprovisioning** | The IdP actively pushes `delete user` events; the app revokes sessions on receipt. |
| **User status checks on each request** | The app verifies the user is still active (from cache with invalidation, or from source-of-truth for highest-trust APIs). |
| **Tenant-level session version** | An admin "log everyone out" action bumps a version and invalidates all sessions in O(1). |
| **Admin-triggered revoke-all** | A UI button that immediately ends all sessions for a tenant. |

The framing line:

> SSO authenticates. Provisioning and policy keep access current.

A SaaS application that supports SSO but doesn't support SCIM and doesn't bound local session lifetime is *technically* federated but operationally lagging — every enterprise security review will surface the deprovisioning gap, and every well-run customer will require an answer.

## Logout Is Not One Button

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
| **High-sensitivity apps** | Require server-side revocation. "Deleting client-side storage" is not logout for them — it's logout *theater*. |

The staff question to ask of any "logout works" claim:

> After the user clicks logout, which credentials can still be used, and for how long?

Honest answers include:

- "The local session is dead immediately."
- "The refresh token is revoked within 1 second."
- "Access tokens issued under that refresh token continue to work until their expiry — at most 15 minutes — because we don't have access-token revocation."
- "Other apps in the SSO group will log the user out within ~30 seconds via back-channel logout, but the IdP delivery is best-effort."

That's an *honest* logout story. "We cleared the cookie" is not.

## Account Linking Is A High-Risk Identity Join

Account linking is the act of declaring that two identity proofs — from different sources — refer to the same person, and therefore should map to a single local account.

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
5. The attacker can now log in as the victim — without ever needing
   the victim's actual credentials or sessions.
```

The pivot is always "matching email is treated as proof of being the same person." Email matching is *not* a safe identity join. It is, at best, a *hint* — and only when the issuer is authoritative for the email's domain and has its own verification story.

The safer patterns:

| Practice | Why |
| --- | --- |
| Use `(issuer, subject)` as the federated identity key | Two `(issuer, subject)` tuples are never collapsed without an explicit, authorized link operation. |
| Require an existing authenticated session before linking | The user must already be logged in (via the established identity) before they can attach a new one. |
| Require proof of control of *both* accounts at link time | E.g., complete an OAuth flow with the new IdP *while* logged in with the old; both identities are confirmed in the same ceremony. |
| Verify email only when the issuer is authoritative | If the IdP is `idp.example.com` and the email is `user@example.com`, the IdP is plausibly authoritative for that domain — and even then, the email must be marked `email_verified`. |
| Require tenant-admin approval for enterprise-IdP linking | A B2B SSO link changes who can sign in as employees of a tenant; the tenant's admin, not an end user, should be the one to authorize it. |
| Audit every link and unlink event | These are security-sensitive operations; treat them as such in logs and notifications. |
| Notify affected users | Send the user an email when their account gains or loses a linked identity. This catches takeovers early. |

The framing line:

> Identity joins are authorization events, not convenience UX.

A "click here to also log in with Google" button is a convenience. The actual *join* underneath it is a permission grant that, if done sloppily, can hand attackers full account access. Design it as a permission grant, not as a UI flourish.

## Tenant Routing Must Happen Before Trust Is Assumed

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
issuer           — which IdP signed it
subject          — which user it's about
tenant           — which tenant this assertion is asserting under
client_id /
  entity_id      — the SP/RP it was meant for
redirect_uri /
  ACS            — the endpoint it was sent to
audience         — the audience claim in the assertion
```

The discipline:

> Never treat a signed assertion as globally valid just because the signature is good. The assertion is valid under a configured tenant relationship — and *only* that relationship.

In practice, this means the lookup is: given `(iss, intended audience, intended ACS)`, which tenant's configuration matches? If no tenant configuration matches, the assertion is rejected — even though the signature would have verified.

This is the federation analogue of the Beat 11 rule that "name matching is the point of web PKI." A web certificate is only valid for the *names it covers*; a federation assertion is only valid for the *tenant relationships it is configured under*. Without that scoping, the cryptographic validity of the assertion is doing strictly less work than it appears to.

That closes Arc 8. Federation is, at heart, the same trust shape as everything else in this document: a narrow cryptographic proof (the signature on an assertion or ID token), wrapped in a trust binding (configured issuer-to-tenant relationships, audience and recipient checks), tied to a policy decision (the application creates and authorizes a local session). The protocols differ — SAML in XML for legacy enterprise, OIDC in JSON for modern web — but the architecture is one architecture.

What remains is Arc 9: putting all of these pieces together in concrete end-to-end flows, choosing the right credential shape for a given problem, planning explicit failure modes, treating observability as part of the security boundary, and naming the final invariants that should hold across every IAM design.

## End-To-End — Browser Web App With Federated Login

The first of four concrete flows. Each one is a synthesis of beats we've already covered — the value is in seeing them compose end-to-end with explicit layer separation.

A typical secure web app, fully wired up:

```text
 1. Browser opens an HTTPS connection to app.example.com.
    (Arc 2: TLS handshake, certificate validation, ephemeral key agreement,
     authenticated symmetric encryption.)
 2. The app redirects the browser to its OIDC provider, using Authorization
    Code with PKCE — sending state, nonce, code_challenge, etc.
    (Beat 61.)
 3. The IdP authenticates the user under its own policy (password, MFA,
    passkey, etc.).
 4. The browser comes back to the app's callback with ?code=...&state=...
 5. The backend validates state (matches a pending login attempt),
    then redeems the code at the IdP's token endpoint with the
    code_verifier. (PKCE check happens at the IdP.)
 6. The backend validates the ID token: signature against the IdP's
    trusted JWKS, iss/aud/exp/nbf/nonce/azp/auth_time/acr.
    (Beats 49, 50, 63.)
 7. The backend maps (iss, sub) to a local user record.
    (Beat 63.)
 8. The backend creates a server-side session and sets a cookie:
    Set-Cookie: __Host-sid=...; HttpOnly; Secure; SameSite=Lax
    (Beats 34, 35.)
 9. Every subsequent request looks up the session by hashed sid,
    checks idle/absolute expiry, applies CSRF defenses, and
    constructs the authenticated context. (Beats 34, 36, 39.)
10. Logout revokes the local session and optionally initiates
    IdP-side logout. (Beat 72.)
```

What each layer is doing — and what it is *not* doing:

| Layer | Doing | NOT doing |
| --- | --- | --- |
| TLS | Protecting transport; authenticating the server. | Authenticating the user. |
| OIDC | Authenticating the user through the IdP. | Creating the local session. |
| ID token | Carrying the signed login result. | Acting as an API credential. |
| Local session | Powering the web app across requests. | Federating; the federation handoff is done. |
| Authorization | Enforcing policy on each request. | Trusting "the user is logged in" as license for any action. |

The whole point of laying these out separately is that each layer can fail independently, has its own controls, and gets its own audit story.

## End-To-End — Machine API Key

A typical partner API integration:

```text
 1. The partner's backend opens an HTTPS connection to api.example.com.
    (Arc 2: TLS, with the same handshake and protection as above.)
 2. The partner's backend sends the API key in the Authorization header:
    Authorization: Bearer ak_live_7M4P2Q9K.cLH6xPp7dFrS0xqQ3...
    (Beat 24: handle + secret format.)
 3. The gateway captures the request, with logging configured to redact
    Authorization and other credential families.
    (Beat 29: observability is part of the auth boundary.)
 4. The auth service runs the verification pipeline:
    extract -> parse prefix -> lookup by prefix -> status checks ->
    keyed-hash secret -> constant-time compare -> load principal/tenant.
    (Beats 25, 26.)
 5. The auth service applies key-level policy:
    scopes, source-network allowlist, mTLS binding (if any),
    tenant binding, environment binding.
    (Beat 27.)
 6. Per-key rate limits and per-route limits apply.
    (Beats 27, 28.)
 7. Authorization checks the requested action against scopes plus local
    policy (resource ownership, tenant boundary, data residency, etc.).
    (Beat 67.)
 8. The audit log records principal_id, tenant_id, key_id (never the
    raw key), action, decision, and reason.
    (Beats 29, 67.)
 9. The system updates last_used metadata (timestamp, region, ip_hash)
    asynchronously or with sampling.
    (Beats 24, 28.)
10. Rotation and revocation are self-serve for the customer through
    the dashboard, with overlap support, immediate disable, and
    notifications before expiry.
    (Beat 28.)
```

Layer separation worth restating:

| Layer | Doing | NOT doing |
| --- | --- | --- |
| TLS | Carrying the key safely in transit. | Authenticating the key (the bytes still need the app to validate them). |
| API key validation | Authenticating a *program* — a service account or partner integration. | Authenticating a *user* or a session. |
| Per-key policy | Bounding blast radius if the key leaks. | Replacing tenant-level or user-level authorization. |
| Rotation tooling | Letting customers safely stop trusting one key without breaking everything. | Stopping leaks from happening — that needs hygiene at every layer. |

This is the simplest credential model in the document. It is also the one most commonly misused (browsers, mobile, broad-scope keys). Most of Arc 4's discipline exists to keep "simple" from becoming "sloppy."

## End-To-End — Signed Service Request

A high-trust service-to-service request, where bearer replay is not acceptable:

```text
 1. The client service connects over HTTPS (often mTLS) to the API.
    (Arc 2; Beat 17.)
 2. The client holds a private key (asymmetric) or HMAC secret (symmetric).
    The key is *not* sent with the request; the request is *signed*
    with it. (Beats 31, 32.)
 3. The client builds a canonical_request that includes:
    method, scheme, host, path, canonical query, selected headers,
    body hash, timestamp, nonce, key_id, audience.
    (Beats 6, 31.)
 4. The client computes the signature and sends:
    Authorization: SIGv1 key_id=... signature=...
    X-Timestamp: ...
    X-Nonce: ...
    (Beat 31.)
 5. The server identifies the key by key_id and looks up the
    corresponding HMAC secret (symmetric) or registered public key
    (asymmetric).
 6. The server rebuilds canonical_request from the actual incoming
    request and verifies the signature. (Beats 31, 32.)
 7. The server enforces a bounded timestamp skew window.
    Rejects stale or future-dated requests.
 8. The server tracks recent nonces (when exactly-once semantics matter)
    and rejects replays within the freshness window.
 9. The server maps the key to a service principal and runs
    authorization policy on (principal, action, resource, audience).
    (Beats 22, 67.)
10. Audit logs include principal, key_id, audience, signature result,
    and policy decision — never the request body in full if it
    contains sensitive material, and never the signing material.
    (Beats 29, 81 — coming.)
```

Layer separation:

| Layer | Doing | NOT doing |
| --- | --- | --- |
| TLS / mTLS | Confidentiality + transport integrity + (with mTLS) connection identity. | Per-request integrity or replay protection by itself. |
| Signed canonical_request | Per-request integrity tied to exact bytes. | Identity of the requester (that comes from the key registration). |
| Timestamp + nonce | Freshness; replay prevention. | Authorization. |
| Audience binding | Preventing cross-service replay. | The actual policy decision. |
| Authorization step | Deciding whether the service may take the action. | Anything else; everything else is plumbing. |

This is the most disciplined of the four shapes. It is also the most likely to fail to broken clients if canonicalization is sloppy — which is why AWS SigV4, GitHub webhook signatures, Stripe webhook signatures, and similar production designs treat canonicalization as a *spec*, not a folklore.

## End-To-End — JWT Access Token API

An API that accepts OAuth-issued JWT access tokens:

```text
 1. The client obtains an access token from the authorization server.
    (Arc 8; Beats 52, 53.)
 2. The client opens an HTTPS connection to the resource server.
 3. The client sends:
    Authorization: Bearer eyJhbGciOi...JWT...
 4. The resource server extracts the token.
 5. The resource server selects the verification key from a
    *configured* trusted issuer's JWKS cache.
    (Beats 49, 50.)
 6. The resource server verifies the signature using only the
    algorithm(s) it has explicitly configured to accept.
    (Beat 48: algorithm gate.)
 7. The resource server checks the claims:
    iss matches a configured trusted issuer,
    aud names this API,
    exp/nbf are within bounded skew,
    token type / profile is the expected access-token shape,
    scope grants the requested operation.
    (Beat 48.)
 8. The resource server applies local authorization policy:
    tenant boundary, resource ownership, user/client status,
    risk signals, step-up requirements.
    (Beat 67.)
 9. The resource server optionally consults revocation state:
    short token lifetime + refresh-token rotation,
    introspection cache,
    user_version / session_version claim check,
    revocation list lookup.
    (Beat 54.)
10. Business logic runs; audit logs record subject, client_id,
    issuer, token id (jti) where safe to include, and the
    policy decision.
    (Beat 81 — coming.)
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

This is the most common shape for modern API stacks — and the easiest to get superficially right and substantively wrong. The "algorithm gate, key gate, issuer gate, audience gate, time gate, purpose gate, scope gate, then local policy" rhythm is what protects against the long tail of JWT-specific bugs documented in Arc 7.

## Choosing The Credential Shape

With four end-to-end flows in hand, the natural question is: *given a new system, which shape do I reach for?* The honest answer is "it depends" — but the dependencies follow a stable pattern.

A starting-point table, not a law:

| Scenario | Default credential shape | Why |
| --- | --- | --- |
| Human browser web app | Server-side session cookie, after OIDC or SAML login | Revocable, ergonomic, keeps refresh tokens out of JavaScript reach. (Arcs 6 + 8.) |
| Public SPA calling APIs | Authorization Code with PKCE; short access tokens; careful storage | A public client cannot keep a secret; minimize what's in the browser. (Beats 55, 65.) |
| Backend web app calling APIs on behalf of a user | Backend-held access/refresh tokens, plus a local session for the user | Keeps refresh tokens off the browser entirely. (BFF pattern, Beat 55.) |
| Server-to-server partner integration | API key, or OAuth client credentials | Simple machine authentication; choose by ecosystem fit. (Arc 4, Beat 65.) |
| Very-high-trust partner integration | mTLS, signed requests, or sender-constrained tokens | Reduces the value of any single leaked credential. (Beats 31, 32, 68.) |
| Internal service mesh | mTLS workload identity, plus a per-call authorization policy | Strong transport identity, evaluated under explicit policy. (Beat 17.) |
| Mobile app login | Authorization Code with PKCE through the *system browser* | Native apps are public clients; use the OS-trusted browser. (Beat 65.) |
| CLI | Device Code flow, or Authorization Code with PKCE through a loopback redirect | Good UX; avoids embedding user passwords; avoids fake client secrets. (Beat 65.) |
| Webhook receiver | Provider-signed payloads (HMAC or asymmetric) | Verifies sender and payload integrity at the receiver. (Beats 31, 32.) |
| High-volume read-only public data | API key with rate limiting; consider unauthenticated where appropriate | Match the credential to the actual sensitivity of the data. |
| Cross-organization federation | OIDC / SAML between IdPs and SPs | The whole reason federation protocols exist. (Arc 8.) |

This table is a *starting point* for threat modeling, not a verdict. The right shape depends on:

- **The value of what's being protected.** Higher value justifies more friction.
- **The threat model.** Public internet vs internal mesh vs trusted partner all imply different controls.
- **The realistic key-management capability of the caller.** Don't ask CLIs to do mTLS unless your customers can run it.
- **The revocation requirements.** If "we need to kill access in 5 seconds" is a real requirement, JWT access tokens with no introspection are the wrong choice.
- **Operational maturity.** A credential shape your team cannot rotate, monitor, and revoke is *less* secure than a simpler one your team can operate well.

The recurring pattern is that **simplicity has security value**. A boring, well-operated session-cookie design with explicit lifetimes and clean revocation will outperform an exotic JWT architecture nobody on the team fully understands. Match the shape to the system and the team — not to the most impressive-sounding option.

## Failure Mode Matrix

Every component in the identity stack eventually fails. The interesting question isn't *if* — it's *what happens when it does*, and whether that behavior is *explicit* in the design or accidental.

Two failure modes worth naming carefully:

- **Fail closed** — when a check can't be performed, *reject* the request. The user can't get in, but the attacker can't either. Authority defaults off.
- **Fail open** — when a check can't be performed, *allow* the request anyway. The user can still get in, but so can anyone. Authority defaults on.

For authentication and authorization, the strong default is **fail closed**. Accepting unauthenticated traffic during an outage is much worse than rejecting legitimate traffic, because the rejection is recoverable when the outage ends; an unauthorized action may not be.

For *non-security* personalization (recommendations, "recent activity," analytics enrichment), graceful **degradation** may be acceptable — fail to a generic experience rather than rejecting the request.

The matrix:

| Component fails | Bad fail-open outcome | Common fail-closed outcome | Staff design note |
| --- | --- | --- | --- |
| **Session store** (Redis, DB) | Accept unauthenticated requests because we couldn't verify the session. | Users temporarily can't authenticate; UI shows "sign in again" or an outage banner. | Auth fails closed. Personalization features may degrade gracefully. |
| **JWKS fetch** | Accept tokens without current keys; verify against stale keys forever; or stop verifying signatures. | New tokens may fail to verify briefly after cache expires; rotations may not propagate. | Cache keys with a sane TTL; refresh on unknown `kid`; support emergency rotation. |
| **Token introspection endpoint** | Accept expired or revoked tokens because we couldn't ask. | APIs reject valid tokens during the introspection outage. | Use a bounded cache only if the residual stale-trust window is acceptable for that API. |
| **Rate limiter** | Unlimited abuse and brute-force during the outage. | Legitimate clients blocked. | Auth-related endpoints typically fail closed or degrade to local limits. |
| **Revocation stream / change feed** | Revoked sessions/tokens remain accepted indefinitely. | More lookups to the source of truth; higher latency. | Define max stale window; alert when behind. |
| **IdP outage** | Login fails everywhere; new session creation impossible. | Existing local sessions continue until their natural expiry. | Decouple login availability from app session availability — short outages shouldn't sign everyone out. |
| **Clock skew (NTP failure)** | Expired tokens accepted, or future-dated tokens accepted. | Valid tokens rejected; login and API calls intermittently fail. | Monitor NTP. Allow bounded skew (minutes, not hours). |
| **Logging redaction config drift** | Credentials leak into log streams, traces, data warehouse. | Loss of debugging detail. | Redaction must *win* over debuggability when they conflict. |
| **Key management system** (HSM/KMS) | Use whatever keys are still cached, possibly past their rotation point. | Sign/verify operations fail. | Treat the KMS as a tier-1 dependency with its own SLOs. |
| **DNS / certificate validation** | Accept connections to unintended endpoints. | Connections fail until DNS or certs recover. | Pin trust stores and validate hostnames strictly. |

The staff-level habit:

> Write the failure mode down in the design. *Before* the incident. Then make sure the system actually behaves the way the document says it will.

The worst pattern is "we never decided." Systems that never decided usually fail open by accident, because the easiest code to write is the code without an `else` branch.

## Observability Must Not Become Exfiltration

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

And the inverse — what observability must *not* capture:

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

> The system was secure until debug logging turned credentials into data warehouse rows.

Avoiding it is design discipline, not luck.

## The Staff Review Checklist

Pulling everything together: a single matrix to apply when you're reviewing an authentication design — yours, a colleague's, a vendor's, a system you've inherited. Each row is a question that, if it has a satisfying answer, gives you one solid piece of confidence in the design; if it doesn't, points at something to dig into.

| Review area | Questions to ask |
| --- | --- |
| **Credential meaning** | What principal does this credential authenticate? Is it user, service, device, workload, tenant, or delegated client? Is it bearer or proof-of-possession? Is it long-lived or short-lived? Which arc of this document does it live in? |
| **Trust anchor** | What does the verifier *already* trust before this request — a local database row, a root CA in the OS trust store, an OIDC issuer configuration, a SAML IdP certificate, a service-mesh CA, a customer-registered public key? Does the token get to redirect the verifier to a new anchor? (It shouldn't.) |
| **Validation** | Is signature, MAC, or secret verification performed correctly? Are issuer, audience, time, nonce, state, and purpose all checked? Are algorithms allowlisted by the verifier (not chosen by the token)? Are keys selected only from trusted metadata? Is replay prevented where it matters? |
| **Storage** | Where is the credential stored, both client-side and server-side? Does the server hold raw secrets, or only verifiers? Can JavaScript read it? Can logs, traces, metrics, support consoles, or crash dumps capture it? |
| **Scope and authorization** | What is the credential authorized to do, separately from being *authenticated*? Is tenant and resource ownership checked locally? Are scopes too broad? Is step-up authentication needed for any sensitive action? Is least privilege actually possible to express, or does the system force everything to be "admin"? |
| **Rotation and revocation** | How is routine rotation done? How is emergency rotation different? How fast does revocation take effect end-to-end (including caches)? Which caches can keep a revoked credential alive? Can customers or admins self-serve recovery without filing tickets? |
| **Failure** | What happens when each dependency fails — session store, JWKS fetch, IdP, introspection endpoint, KMS? Which paths fail closed, which fail open, which degrade gracefully? What is the maximum stale-trust window in each case? How do operators know when stale trust is being served? |
| **Audit** | Which actor, credential id (not the credential itself!), tenant, action, resource, decision, and reason are recorded? Are secrets redacted everywhere they could appear? Can an incident responder reconstruct the full decision path for any given request, after the fact? |

If a design can give clean answers to those eight rows, it's probably solid. If two or three of them are vague, it's probably load-bearing on luck.

## Interview Framing

If you find yourself explaining this stack in an interview — or to a new teammate, or to a security reviewer — don't start by listing technologies. Start with *trust*. Names of protocols are easy to look up. Reasoning about trust is what the stack is really *for*.

A staff-level explanation, compact:

```text
At the transport layer, TLS uses certificate-backed public keys to authenticate
the server, authenticated key agreement to derive fresh symmetric traffic keys,
and symmetric authenticated encryption to protect the bytes themselves.

At the application layer, each request presents some credential — a session id,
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
have to be checked, in that order — because a perfectly verified signature
under the wrong key proves the attacker controls a key, not that the token
is trustworthy.
```

That answer demonstrates the thing interviewers actually want to see: that you can keep **primitives, protocols, products, and operations** separate, and that you know which question each layer is answering.

A few moves that consistently elevate this kind of answer:

- **Name what each layer is *not* doing.** "TLS protects transport; it does not authenticate the user." "JWT signature proves integrity and key possession; it does not prove identity." Engineers who say this out loud are unmistakably the ones who have thought through the stack.
- **Be explicit about tradeoffs.** "JWTs make distribution easier and revocation harder." "Sessions are revocable but don't scale across organizational boundaries." Anybody can list features. Naming the *cost* of each design choice is a staff signal.
- **Bring it back to operations.** "And rotation has to be a normal product action, not a special event, or you end up with immortal credentials." "Observability has to redact credential families, not specific header names, or your data warehouse becomes credential storage." Real systems live or die at the seam between cryptography and operations.

The shortest framing line you can carry around:

> Cryptography proves something narrow. The binding turns that narrow proof into identity. Policy decides what that identity is allowed to do. All three are required; none of them substitutes for any other.

That sentence is the whole document, compressed.

## The Final Invariants

These are the lines worth defending in every IAM design, regardless of which credential shape it uses. If a design violates any of these, it has a known weakness — and that weakness will become a real incident eventually.

> **Private keys stay in trusted custody, and every verifier knows exactly which public keys it trusts.** No verifier ever takes a key from a place the token chose. Trust direction flows from configuration, not from the credential. (Beats 18, 49, 50.)

> **TLS is mandatory for credential transport, but credential exposure *after* TLS termination is part of the threat model.** Logs, traces, metrics, support tooling, and data exports must never become credential storage. (Beats 16, 29, 81.)

> **API keys are high-entropy bearer secrets with public handles, hashed storage, redaction, scoped authorization, rate limits, audit trails, rotation, and immediate revocation.** "We issue API keys" is not a design; "we issue API keys with all of these properties" is. (Arc 4.)

> **Sessions are random opaque handles mapped to server-side records, delivered through cookies with the right flags, rotated at trust boundaries, protected against CSRF, bounded by idle and absolute expiry, and revocable.** A "session" missing any of those properties is borrowing the word and skipping the work. (Arc 6.)

> **JWTs are validated against trusted issuer metadata, expected algorithms, signature keys, issuer, audience, expiry, token type, purpose, and replay requirements.** Signature validation alone is theater. (Arc 7.)

> **OIDC and SAML assertions are signed login results from configured issuers.** Applications validate them, map them carefully (`(iss, sub)`, not by email), and create local sessions. Federation does not remove the need for local identity design. (Arc 8.)

> **Authorization is a separate policy decision after authentication.** Tokens carry claims; services enforce policy. Authentication's output is *facts*; authorization's output is a *decision* about whether those facts permit *this action*. (Beats 22, 67.)

> **Logs, traces, metrics, support tools, and data exports must never become credential storage.** Redact credential families, not individual header names. Treat the data warehouse as the final boundary, not a debug pane. (Beat 81.)

> **Failure modes are explicit.** Authentication usually fails closed. Non-security personalization may degrade. Token and key caches have *bounded* stale-trust windows that are *named* in the design. The system behaves the way the document says it will, because the team made sure it does. (Beat 80.)

> **Rotation is routine; emergency rotation is rehearsed.** A credential the team cannot rotate calmly is a credential the team cannot rotate at 3 a.m. (Beats 28, 51.)

The staff bar is not:

```text
We added auth.
```

The staff bar is:

```text
We know exactly what each credential proves, where trust starts, where trust
ends, how the credential is scoped, how it can be replayed, how it can be
rotated or revoked, and what happens when every dependency fails — and the
on-call engineer can answer all of those questions out loud, today, without
opening a wiki.
```

Defend those lines and most of the catastrophic identity failures you will ever read about become impossible in your system. The remaining ones are interesting, narrow, and worth your attention; the obvious ones are no longer your problem.

## Standards Worth Reading

The actual source documents pay for themselves many times over. When you're designing a real system — choosing flows, picking algorithms, debating defaults — these are the standards to revisit. They are denser than this guide, and they are correct in places where any second-hand summary (including this one) might drift.

| Area | Source |
| --- | --- |
| TLS | [TLS 1.3 — RFC 8446](https://www.rfc-editor.org/rfc/rfc8446.html) |
| Certificates and PKI | [X.509 PKI certificate validation — RFC 5280](https://www.rfc-editor.org/rfc/rfc5280.html) |
| Cookies | [HTTP cookies — RFC 6265](https://www.rfc-editor.org/rfc/rfc6265.html), plus the active 6265bis drafts |
| OAuth core | [OAuth 2.0 framework — RFC 6749](https://www.rfc-editor.org/rfc/rfc6749.html) |
| Bearer tokens | [OAuth 2.0 bearer token usage — RFC 6750](https://www.rfc-editor.org/rfc/rfc6750.html) |
| OAuth security | [OAuth 2.0 Security Best Current Practice — RFC 9700](https://www.rfc-editor.org/rfc/rfc9700.html) |
| PKCE | [PKCE — RFC 7636](https://www.rfc-editor.org/rfc/rfc7636.html) |
| Native apps | [OAuth 2.0 for Native Apps — RFC 8252](https://www.rfc-editor.org/rfc/rfc8252.html) |
| mTLS / certificate-bound tokens | [OAuth 2.0 mutual TLS and certificate-bound tokens — RFC 8705](https://www.rfc-editor.org/rfc/rfc8705.html) |
| DPoP | [DPoP — RFC 9449](https://www.rfc-editor.org/rfc/rfc9449.html) |
| JWT | [JWT — RFC 7519](https://www.rfc-editor.org/rfc/rfc7519.html) |
| JWT security | [JWT Best Current Practices — RFC 8725](https://www.rfc-editor.org/rfc/rfc8725.html) |
| JWT access tokens | [JWT Profile for OAuth 2.0 Access Tokens — RFC 9068](https://www.rfc-editor.org/rfc/rfc9068.html) |

The reading habit that pays back over time:

- Read the **specification** for the protocols you actually deploy.
- Then read the **security considerations** section of each, because it documents the failure modes the working group already knew about.
- Then read the **Best Current Practice** documents (`OAuth 2.0 Security BCP`, `JWT Best Current Practices`) — those are where the *current* recommended posture lives, distilled from years of incidents.
- Then revisit any of the above when you make a design change. Standards quietly evolve, and the right defaults today are not always the right defaults of five years ago.

That closes the document. Ninety-six beats from "here is the bank's public key" to "what every verifier should already trust before any request arrives." The mechanics across the eight arcs differ enormously. The trust shape — **crypto proof, trust binding, policy decision** — is one shape, applied in every arc, at every layer, to every credential. Hold that frame, and the rest is plumbing you can learn one beat at a time.
