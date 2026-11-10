# Constructions cut by hand, and what replaced them

Evidence, not a style guide. The rules are in the root `AGENTS.md`. This file
exists because a list of banned constructions tells a run what not to write and
leaves it free to invent the next habit. Every pair below is a real edit from
this repository's history, so a run can see what was wanted instead.

Sources are the prose repair commits: `97105e0` (the AI register cut from the
two transport notes), `8f6d5d4` (the humanizer pattern list over every
section), and `24f484e` (openings, tails and em dashes in the identity notes).

Read the section that matches what you are about to write. Candidates found by
`scripts/prose.py tics` are appended at the end, below the line, and move up
into a section only when the owner promotes them.

## Negation stacks, and "not X, it's Y"

A stack of negations makes the reader hold several things that are not true
before they reach the one that is. State the condition, then where it fails.

*Cut* (`01-public-key-cryptography.md`, 97105e0)
> You have learned almost nothing. Not that the key belongs to the bank. Not that the bank issued it. Not that the bank still controls the matching private key today. Only that someone wants you to use it.

*Wrote*
> Two facts have to hold before that key is safe to use: it belongs to the bank, and the bank still controls the matching private key today. The bytes carry neither.

*Cut* (`02-certificates-and-tls.md`, 8f6d5d4)
> Revocation, in other words, is not a single mechanism. It's an operational control plane. The real question is not "do we support revocation?" but:

*Wrote*
> Revocation is not one mechanism, it is an operational control plane. The question to ask a design is not "do we support revocation?" but:

## "It says nothing about"

Stating a guarantee and then negating a neighbouring claim leaves the limit as
an assertion. Re-derive it from the mechanism, so the limit follows.

*Cut* (`01-public-key-cryptography.md`, 97105e0)
> - Encryption gives confidentiality to whoever holds the key. It says nothing about who sent the message.

*Wrote*
> - Encryption gives confidentiality to whoever holds the private key. Any party can encrypt with a published public key, so the ciphertext carries no evidence of who produced it.

*Cut*
> - A signature proves the signer controlled the private key at the moment of signing. It says nothing about who the signer is in the world.

*Wrote*
> - A signature proves the signer controlled the private key when the signature was made. The key is a number, and verification connects it to no person or company.

*Cut*
> - Key agreement proves two parties derived the same secret. It says nothing about who those two parties are.

*Wrote*
> - Key agreement proves both parties derived the same secret. The derivation runs identically whoever the other party turns out to be.

## Announced analogies

The announcement adds a clause and the comparison still has to carry the work.
Make the claim directly.

*Cut* (`02-certificates-and-tls.md`, 8f6d5d4)
> In other words, think of CT as **surveillance of the CA ecosystem** rather than as a verification step a single connection performs. It answers:

*Wrote*
> CT is surveillance of the CA ecosystem, not a check a single connection performs. It answers:

## Announcements about the explanation

A sentence about how the explanation is organised, how slowly it will go, or
how much it is worth, teaches nothing. Delete it and state the thing.

*Cut* (`03-api-keys-and-request-signing.md`, 8f6d5d4)
> It is worth saying the layer handoff in one place, slowly, because more confused security designs come from conflating these two sentences than from any cryptographic error.

*Wrote*
> More confused security designs come from conflating two sentences than from any cryptographic error.

*Cut* (`04-sessions-and-jwts.md`, 8f6d5d4)
> The sections above are the why. Here is the how, a concrete build for issuing and verifying JWTs, with the decisions called out where they bite. We'll use asymmetric signing (`RS256` / `ES256`), because that's the shape that lets many services verify without being able to mint.

*Wrote*
> This build issues and verifies JWTs with asymmetric signing, `RS256` or `ES256`, so that many services can verify a token without any of them being able to mint one.

*Cut* (`03-api-keys-and-request-signing.md`, 8f6d5d4)
> Step 7 said constant-time comparison. Here is why.

*Wrote*
> Comparing the stored secret with `==` leaks it, one byte at a time.

*Cut* (`01-public-key-cryptography.md`, 8f6d5d4)
> The answer differs sharply between the two uses, and this is the part worth understanding.

*Wrote*
> The answer differs sharply between the two uses.

## Counted-list announcements

Announcing how many items are coming spends a sentence on the count. Name what
the items are.

*Cut* (`03-api-keys-and-request-signing.md`, 8f6d5d4)
> Three things worth knowing. Length is safe to leak, because well-designed keys are fixed-length and an attacker already knows the size.

*Wrote*
> Length is safe to leak, because well-designed keys are fixed-length and an attacker already knows the size.

*Cut* (`05-oauth-oidc-and-saml.md`, 8f6d5d4)
> Three identities are floating around in this flow and it's worth being precise about each one:

*Wrote*
> Three different artifacts move through this flow, and they get confused with each other constantly:

## Questions that answer themselves

A rhetorical question delays the answer by a sentence and reads as a lecture.
Give the answer.

*Cut* (`01-public-key-cryptography.md`, 97105e0)
> If asymmetric trust is so much better, the obvious question is why anything still uses shared secrets.

*Wrote*
> Signatures cost far more per byte than a shared secret does, which is why shared secrets still protect almost all of the traffic that crosses a network.

## Labels built out of "what X does"

A label that starts with "what" holds the noun back. Name the thing.

*Cut* (`01-public-key-cryptography.md`, 97105e0)
> - **What the cryptography proves.** A narrow, mechanical fact: whoever produced this signature controlled the private key matching this public key.
> - **What the trust binding adds.** That this public key belongs to the bank.
> - **What the policy decides.** That the bank may take this action, on this resource, right now.

*Wrote*
> - **The cryptographic fact.** Whoever produced this signature controlled the private key matching this public key.
> - **The trust binding.** This public key belongs to the bank.
> - **The policy decision.** The bank may take this action, on this resource, right now.

## A gesture at the mechanism instead of the mechanism

The replacement is longer here. A sentence that points at how something works,
without saying how, is the one place where expanding is right.

*Cut* (`01-public-key-cryptography.md`, 97105e0)
> A public-key system generates two related numbers.

*Wrote*
> Key generation produces a matched pair. For RSA it starts from two large primes; for an elliptic-curve scheme the private key is a random scalar and the public key is a point on the curve.

*Cut*
> Start with a **cryptographic hash**.

*Wrote*
> A **cryptographic hash** compresses a message of any length to a fixed-size digest.

*Cut* (`04-sessions-and-jwts.md`, 8f6d5d4)
> A `Set-Cookie` header has a small set of optional flags. Each one materially changes the security posture of the cookie. None of them is decoration.

*Wrote*
> Each flag on a `Set-Cookie` header closes a specific attack, and omitting one reopens it.

## The guided-tour voice

"We", "let's", and references to where the reader is in the document put the
writer in the sentence. Address the reader or state the fact.

*Cut* (`02-certificates-and-tls.md`, 24f484e)
> We have both halves now: a key agreement that produces a shared secret, and a signature over it that says who produced it with you.

*Wrote*
> You have both halves now: a key agreement that produces a shared secret, and a signature over it that says who produced it with you.

*Cut* (`03-api-keys-and-request-signing.md`, 8f6d5d4)
> That sentence is the skeleton the rest of this document hangs off. When we look at API keys, sessions, JWTs, SAML, OIDC. We will, in each case, name the principal, the credential, the trust anchor, the authenticated context, the authorization step, and the rotation/revocation story. The technologies change. The skeleton doesn't.

*Wrote*
> Every credential in this group answers the same six questions: who the principal is, what the credential is, what the trust anchor is, what authenticated context the server ends up with, where authorization happens, and how the thing dies.

*Cut* (`03-api-keys-and-request-signing.md`, 8f6d5d4)
> The transport layer, which we just finished, answers:

*Wrote*
> The transport layer answers:

## Inflated claims

A claim about how common an error is, or what every blog post says, is not
something the note can support. Cut it or replace it with the distinction.

*Cut* (`01-public-key-cryptography.md`, 97105e0)
> One key pair supports three different operations, and conflating them is the most common conceptual error in this area.

*Wrote*
> One key pair supports three different operations, each giving a different guarantee.

*Cut* (`04-sessions-and-jwts.md`, 8f6d5d4)
> The headline appeal of JWTs, repeated in every introductory blog post, is that verification is *stateless*:

*Wrote*
> The appeal of JWTs is that verification is *stateless*:

*Cut* (`01-public-key-cryptography.md`, 97105e0)
> Deriving the private key from the public one should be computationally infeasible. Note that this is not a mathematical guarantee like "there is no largest prime". It is an economic claim about today's hardware and today's known algorithms, and claims like that erode.

*Wrote*
> Deriving the private key from the public one has to be computationally infeasible. That rests on the cost of factoring or of computing discrete logarithms with the hardware and algorithms available now, not on a proof that no cheap method exists.

## Em dashes

There is no single substitution. The replacement depends on what the dash was
standing in for, and five different ones appear in `24f484e` alone.

A comma, when the dash held an apposition:
> X.509 v3 — the version that supports extensions.

became
> X.509 v3, the version that supports extensions.

A colon, when what followed was an instance:
> The high-level purposes — here, TLS server (and client) authentication.

became
> The high-level purposes: here, TLS server and client authentication.

"which is", when the dash hid a relative clause:
> A pointer to the *issuer's* key — how a verifier quickly finds the right parent certificate.

became
> A pointer to the *issuer's* key, which is how a verifier quickly finds the right parent certificate.

"meaning", when the dash introduced a definition:
> somebody is *terminating* TLS — decrypting the bytes — and then either handing them to the next layer in plaintext (on a trusted internal network), re-encrypting them in a new TLS connection (private TLS or mTLS), or both.

became
> somebody is *terminating* TLS, meaning decrypting the bytes, and then either handing them to the next layer in plaintext (on a trusted internal network), re-encrypting them in a new TLS connection (private TLS or mTLS), or both.

"whether that is", when a pair of dashes held a list inside a sentence:
> The credential that the *application* will eventually validate — the session cookie, the API key, the bearer token — is sitting *inside* those bytes.

became
> The credential that the *application* will eventually validate, whether that is the session cookie, the API key or the bearer token, is sitting *inside* those bytes.

---

## Candidates

From `scripts/prose.py tics`. A row here is a shape this loop has been adding
to the corpus, not yet a rule. The owner promotes one by writing it into
`AGENTS.md` and moving it into a section above. A run never promotes its own.

| n-gram | notes using it | at baseline | found |
| --- | --- | --- | --- |
| a staff-level answer | 5 | 3 | 2026-11-03 |
| fails in production | 3 | 1 | 2026-11-03 |
| is the property | 4 | 2 | 2026-11-03 |
| section is the | 3 | 1 | 2026-11-04 |
| from section the | 3 | 1 | 2026-11-04 |
| depends on the | 4 | 2 | 2026-11-04 |
| the number of | 4 | 2 | 2026-11-04 |
| of a larger | 3 | 1 | 2026-11-04 |
| interviewer tests whether you can | 5 | 0 | 2026-11-08 |
| every step is safe because | 4 | 0 | 2026-11-08 |
| failure modes and recovery | 7 | 0 | 2026-11-08 |
| canonical prompts design | 7 | 0 | 2026-11-08 |
| consistency model per subsystem | 6 | 1 | 2026-11-08 |
| limit if you stop here | 4 | 0 | 2026-11-08 |
| drill questions walk | 4 | 0 | 2026-11-08 |
| at a time | 11 | 8 | 2026-11-09 |
| the cost of | 11 | 8 | 2026-11-09 |
| a design that | 4 | 1 | 2026-11-09 |
| does not give | 6 | 1 | 2026-11-09 |
| rather than a | 11 | 7 | 2026-11-09 |
| mistakes that cost points | 5 | 0 | 2026-11-10 |
| what this does not solve | 5 | 0 | 2026-11-10 |
| cause and fix | 5 | 0 | 2026-11-10 |
| a good answer | 7 | 3 | 2026-11-10 |
