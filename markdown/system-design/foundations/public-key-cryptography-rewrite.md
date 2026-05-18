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
