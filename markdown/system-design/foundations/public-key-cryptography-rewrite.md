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
