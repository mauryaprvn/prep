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
