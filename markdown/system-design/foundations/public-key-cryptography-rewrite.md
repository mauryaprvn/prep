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
