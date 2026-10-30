# Public-Key Cryptography

Someone hands you a string of bytes and says: here is the bank's public key, use it.

You have learned almost nothing. Not that the key belongs to the bank. Not that the bank issued it. Not that the bank still controls the matching private key today. Only that someone wants you to use it.

Use it anyway, and you have not built a secure connection to the bank. You have built one to whoever handed you the key, and it will work perfectly, with no errors and a padlock in the address bar.

That gap never closes. It only changes shape: the key someone handed you becomes a TLS certificate, a JSON Web Key Set, a SAML metadata document, a passkey registration. The cryptography underneath each one is sound, and none of it answers the question "should I trust this key in the first place?"

So it helps to keep three things apart from the start, because systems break where they get fused:

- **What the cryptography proves.** A narrow, mechanical fact: whoever produced this signature controlled the private key matching this public key.
- **What the trust binding adds.** That this public key belongs to the bank. A certificate chain, an issuer configuration, a registered identity provider.
- **What the policy decides.** That the bank may take this action, on this resource, right now.

This note is entirely about the first one, because you cannot reason about the other two until the first is precise. [Certificates and TLS](02-certificates-and-tls.md) takes up the second.

## 1. What a key pair proves

A public-key system generates two related numbers.

The **private key** must stay protected. This is the authority: holding it is what gives you any power in the system at all. The **public key** can be published on a billboard. It is not authority. It is what other parties use to verify or interact with the authority.

Deriving the private key from the public one should be computationally infeasible. Note that this is not a mathematical guarantee like "there is no largest prime". It is an economic claim about today's hardware and today's known algorithms, and claims like that erode. Section 8 is about one way it might erode faster than expected.

One key pair supports three different operations, and conflating them is the most common conceptual error in this area.

**Public-key encryption.** The sender encrypts with the recipient's public key; only the recipient's private key can decrypt. You get confidentiality *to* the recipient.

**Digital signature.** The signer produces a signature with their private key; anyone with the public key can verify it. You get integrity, plus proof the signer controlled the private key.

**Key agreement.** Each side combines its own private value with the other side's public value, and both arrive at the same secret, which was never transmitted. Section 4 covers how.

What each one leaves open matters as much as what it proves:

- Encryption gives confidentiality to whoever holds the key. It says nothing about who sent the message.
- A signature proves the signer controlled the private key at the moment of signing. It says nothing about who the signer is in the world.
- Key agreement proves two parties derived the same secret. It says nothing about who those two parties are.

Those three gaps are exactly what a trust binding has to close. The cryptography is doing its job; its job is just smaller than people assume.

While we're here, drop a shortcut you'll hear often: "a signature is just encrypting a hash with the private key." Textbook RSA made that roughly true and it has misled people ever since. Modern schemes (ECDSA, Ed25519, RSA-PSS) are their own algorithms with their own rules, and some of them cannot encrypt at all. The model that stays correct everywhere:

> [!IMPORTANT]
> The private key produces a signature over a well-defined signing input. The public key verifies that signature over the same signing input. That phrasing holds unchanged for certificates, JWTs, SAML assertions and TLS handshakes.

Signatures are one of three ways to make a claim about some bytes, and the differences between them decide how far a compromise spreads.

## 2. Hashes, MACs, and signatures

Each of these three answers the question "who has to know what, in order to produce or verify this thing?" The answer is what I'll call the **trust shape**, and it's the thing that determines your blast radius years later.

![Who can produce and who can verify, for a hash, a MAC, and a signature](assets/public-key-cryptography/01-trust-shapes.svg)

Start with a **cryptographic hash**.

```text
message  ->  SHA-256(message)  ->  32-byte digest
```

A small change in the input changes the digest completely. It should be infeasible to find a second message with the same digest, and you cannot reconstruct the message from the digest.

But hashing requires no secret. Anyone can hash anything. So a hash on its own authenticates nothing: if I hand you a digest, I have proven only that I know how to run SHA-256. A hash detects accidental corruption. It does not detect an adversary, because an adversary who changes the message just recomputes the digest.

A **MAC**, most commonly HMAC, fixes that by mixing in a shared secret.

```text
HMAC(shared_secret, message)  ->  tag
```

Now producing a valid tag requires the secret, so a tag does authenticate the bytes. The catch is in the symmetry: verifying also requires the same secret. **Every party who can check a tag can also forge one.**

That property is fine between two parties and becomes dangerous across a fleet.

> [!WARNING]
> If forty services all hold the HMAC secret needed to verify a token, then all forty can also mint tokens. Compromise any one of them, including the least important one, and the attacker can forge the identity of any user to any service. Give each service only a central issuer's public key instead and it can verify without being able to mint, so a compromised service cannot forge identity for anyone.

A **signature** splits those two abilities apart and gives each its own key.

```text
sign(private_key, message)               ->  signature
verify(public_key, message, signature)   ->  valid or invalid
```

Only the private key holder can produce one. Anyone with the public key can check one, and checking confers no ability to forge. Verifiers and producers now sit on opposite sides of the line.

That difference is the whole reason federated identity is built on signatures rather than shared secrets, and why the JWT algorithm section of [Sessions and JWTs](04-sessions-and-jwts.md) treats `HS256` and `RS256` as an architectural choice rather than a performance one. Pick the primitive here and you've decided, for the next five years, whether a single compromised service can impersonate everyone.

If asymmetric trust is so much better, the obvious question is why anything still uses shared secrets.

## 3. Why symmetric encryption still does the real work

Speed, by orders of magnitude.

Symmetric encryption uses one shared secret both to protect and to read data.

```text
plaintext  + shared_secret  ->  ciphertext
ciphertext + shared_secret  ->  plaintext
```

Modern symmetric algorithms, AES-GCM and ChaCha20-Poly1305, are extremely fast and usually hardware-accelerated, running at gigabits per second per core. Public-key operations are slower per byte by a factor in the thousands. For the actual contents of a TLS connection, a large file, or a video stream, you want symmetric, and there is no real argument.

Symmetric crypto has one painful prerequisite though: both parties must already share the secret. And that is precisely the problem a hostile network creates. If Alice has to send Bob the secret first, and the network reads everything between them, the network now has the secret. Symmetric crypto protects bytes brilliantly *once you have already solved key distribution*, and does nothing whatsoever to help you solve key distribution.

That is the specific gap public-key cryptography was invented to close. It can do one thing symmetric crypto cannot: let two strangers establish a shared secret across a network that reads every byte they exchange, without ever transmitting that secret.

So real systems use both, in a division of labour you'll see everywhere:

```text
asymmetric crypto   ->  setup and authentication
symmetric crypto    ->  bulk data protection
```

TLS works this way. So does disk encryption, secure messaging, and signed-and-encrypted email. Public-key crypto is the bootstrap; symmetric crypto is the workhorse.

Which leaves the mechanism unexplained. How do two strangers agree on a secret without sending one?

## 4. Key agreement

Two parties can arrive at the same secret without either one transmitting it. The mechanism is **Diffie-Hellman**, and TLS uses an elliptic-curve variant called ECDHE.

![Both sides exchange public values and independently compute the same secret, which never crosses the network](assets/public-key-cryptography/02-key-agreement.svg)

```text
Each side generates a private value it keeps and a public value it sends.

  Alice has: a_private, a_public
  Bob has:   b_private, b_public

  Alice sends a_public  ->
                        <-  Bob sends b_public

  Alice computes: combine(a_private, b_public)  ->  shared_secret
  Bob computes:   combine(b_private, a_public)  ->  shared_secret

Both arrive at the same value. It was never on the wire.
```

The property that makes this work is that combining is order-independent: mixing your private value with their public value gives the same answer either way round. The property that makes it *safe* is that reversing it isn't feasible. An eavesdropper watches both public values go past and cannot turn them back into the secret without one of the private values.

Generating a pair is cheap: a random number and one elliptic-curve multiplication, measured in microseconds. No certificate authority is involved and nobody's permission is required.

In TLS 1.3 this is the first thing that happens. The client puts its public value in the ClientHello, the server puts its own in the ServerHello, and by the end of those two messages both sides hold the shared secret. Everything after that is encrypted.

And that is exactly where the problem starts.

## 5. The gap key agreement leaves open

> [!WARNING]
> Key agreement gives you a secret shared with somebody. On its own it tells you nothing about who.

Suppose an attacker sits on the network path and intercepts both hello messages. It runs one key agreement with the client while pretending to be the bank, and a second one with the bank while pretending to be the client.

![An attacker running two key agreements, holding one secret with each side](assets/public-key-cryptography/03-man-in-the-middle.svg)

Nobody sees an error. The client's encryption works correctly. The bank's encryption works correctly. The attacker holds both secrets, decrypts everything the client sends, reads it, re-encrypts it under the second secret and forwards it. This is a **man-in-the-middle attack**, and the mathematics of key agreement cannot detect it, because from the client's side the attacker's public value looks exactly like the bank's. Both are just numbers.

What stops it is the step that comes next. The server sends its certificate, then a signature made with that certificate's private key over a hash of everything said so far, including both hello messages and therefore both public values.

Now the attacker is stuck at both ends:

- It cannot present the bank's certificate and sign with it, because it does not have the bank's private key.
- It cannot present a certificate of its own, because no certificate authority will issue one for `bank.example.com` to a stranger.
- It cannot replay the bank's real signature, because that signature covers the key shares from *this* connection, the ones the client actually saw. Swapping in its own public value invalidates the signature it just forwarded.

So the handshake answers two separate questions and genuinely needs both. Key agreement answers *can we derive a shared secret*. The signature answers *with whom did we derive it*.

One detail the Alice-and-Bob picture hides, and it trips people up: both sides run the key agreement, but only the server proves an identity. The browser generated a key pair too, a millisecond ago. What it lacks is a certificate for that pair, and those are different things. It needs none, because an ephemeral pair claims to be nobody; it only has to make the arithmetic work. The certificate key is the one making a claim, so it is the one that needs an authority behind it.

That asymmetry is why the client finishes the handshake knowing exactly which server it shares a secret with, while the server finishes it knowing nothing at all about the client. Every application-layer credential in the rest of this group exists to fill that gap.

## 6. Forward secrecy

Separating the two jobs buys something else that is easy to miss, and it's the reason the ephemeral keys are thrown away.

Suppose the certificate's private key had seeded the traffic keys directly, as older RSA key-transport cipher suites did. An attacker records your session today and steals that key a year from now, perhaps from a decommissioned server or a backup. They can now decrypt the recording. One theft, and every conversation that server ever had becomes readable retroactively.

![A stolen long-lived key against recorded traffic, with and without ephemeral key agreement](assets/public-key-cryptography/04-forward-secrecy.svg)

That is not what happens with ECDHE. The shared secret came from two random values that existed for one connection and were discarded when it closed. The certificate key only *signed* the exchange; it was never an ingredient in the secret. Stealing it later gives the attacker nothing to decrypt with, because the material that produced the keys no longer exists anywhere.

This property is called **forward secrecy**, and it is what the final `E` in `ECDHE` is paying for: ephemeral. TLS 1.3 removed the non-forward-secret key exchange modes entirely, so every TLS 1.3 connection has it.

> [!NOTE]
> "TLS encrypts your data with the server's public key" is a common description and it is wrong. If it were true, forward secrecy could not exist. The certificate key authenticates the exchange; it does not encrypt your data.

Forward secrecy also explains a real operational behaviour: a passive network monitor that holds a copy of your server's private key cannot decrypt TLS 1.3 traffic. Inspection appliances either terminate the connection themselves or they see nothing.

## 7. Choosing algorithms

Most of the time you'll be picking from a short list rather than inventing anything. Here is what to pick and why.

**For hashing, use SHA-256.** SHA-1 is broken for collision resistance, demonstrated with a real colliding PDF pair in 2017, and MD5 has been broken for far longer. Neither belongs in a signature scheme. SHA-512 is fine and is sometimes faster on 64-bit hardware.

**For MACs, use HMAC-SHA256.** Keep the warning from section 2 in mind about who you hand the key to.

**For signatures, prefer Ed25519, then ECDSA P-256, then RSA.** They differ in ways that matter:

RSA-2048 gives roughly 112 bits of security and RSA-3072 gives about 128. Keys and signatures are large, signing is slow, verification is fast. It's still everywhere because it's old and universally supported.

ECDSA on P-256 gives about 128 bits of security with a 32-byte private key and a 64-byte signature, and it's fast. It has one sharp edge worth knowing: **ECDSA needs a unique, unpredictable random number for every signature, and reusing one leaks the private key outright.** This is not theoretical. Sony's PlayStation 3 signing key was recovered in 2010 because the same nonce was used repeatedly, and a 2013 Android `SecureRandom` flaw drained Bitcoin wallets the same way.

Ed25519 removes that failure mode by deriving the nonce deterministically from the message and the private key, so there is no RNG to get wrong. It's fast, keys are 32 bytes, signatures are 64 bytes. Use it where you control both ends.

**For key agreement, use X25519**, which is what modern TLS negotiates by default.

**For symmetric encryption, use an AEAD**, meaning a mode that encrypts and authenticates together: AES-GCM where hardware acceleration exists, ChaCha20-Poly1305 where it doesn't, such as on older mobile hardware. Never use an encryption mode without authentication. Unauthenticated ciphertext is malleable, and an attacker who cannot read your data can often still change it in predictable ways.

One rule underneath all of these: **do not implement any of them yourself, and do not assemble them yourself either.** Use your platform's vetted library. The failures in this area are almost never in the mathematics; they are in nonce reuse, padding oracles, timing side channels, and misassembled constructions.

## 8. What post-quantum changes, and what it doesn't

A sufficiently large quantum computer running Shor's algorithm would break RSA, ECDSA, Ed25519 and Diffie-Hellman, because all of them rest on factoring or discrete logarithms. No such machine exists today. The engineering question is what that means for decisions you make now.

The answer differs sharply between the two uses, and this is the part worth understanding.

**Key agreement is urgent, because of harvest-now-decrypt-later.** An adversary can record your encrypted traffic today and store it until a quantum computer exists. Forward secrecy does not help here: the recording is already made. Any data whose confidentiality must outlive the arrival of such a machine is exposed by a decision you made today.

**Signatures are much less urgent.** A signature only has to resist forgery while it's being relied on. A TLS handshake signature matters for the seconds of that handshake. Breaking it in 2040 forges nothing useful in 2040, because by then everyone has moved on. The exception is long-lived signatures, such as a root certificate or signed firmware with a twenty-year life.

NIST finalised the first post-quantum standards on 13 August 2024, including [FIPS 203](https://csrc.nist.gov/pubs/fips/203/final) for ML-KEM, the key encapsulation mechanism derived from CRYSTALS-Kyber.

The deployed answer today is **hybrid**: combine a classical key agreement with a post-quantum one and derive the secret from both, so the result is secure if *either* holds. TLS does this with the `X25519MLKEM768` group, which pairs X25519 with ML-KEM-768. Chrome enabled it by default in version 131, Firefox in 132, and Cloudflare serves it. The hybrid construction is the conservative choice precisely because the post-quantum algorithms are new and comparatively under-attacked, so nobody wants to bet solely on them yet.

What this means in practice: you are probably already negotiating it without having done anything, and the action item is to make sure you're not pinning an old TLS configuration that prevents it.

## 9. In an interview

Cryptography questions in a system design interview are usually checking that you know the boundaries rather than the internals. Nobody wants you to derive elliptic curve point multiplication. They want to know you won't design something that leaks.

The distinctions worth being able to state cleanly:

- **What a signature proves versus what a certificate proves.** A signature proves control of a private key. A certificate is someone's assertion that the key belongs to a named party. Candidates who blur these end up proposing systems that trust any key presented to them.
- **Why asymmetric for identity across a fleet.** Verifiers shouldn't be able to mint. If you propose HMAC-signed tokens, expect "what happens when one of your forty services is compromised?"
- **What forward secrecy is and why stealing the server key doesn't decrypt yesterday.**
- **Why you use both symmetric and asymmetric**, and which does what.
- **That a hash is not authentication.** "We'll hash it so it can't be tampered with" is a red flag; hashing without a secret or a signature stops nothing.

Things that reliably cost points: saying TLS encrypts data with the server's public key; proposing a home-rolled signing scheme; suggesting MD5 or SHA-1 anywhere; storing a private key in the same place as the data it protects.

## 10. Quick Reference

```text
what a key pair does
  private key    the authority; produces signatures, decrypts, holds a DH private value
  public key     not authority; verifies signatures, encrypts to, holds a DH public value

trust shapes
  hash           anyone produces, anyone verifies     -> no authentication at all
  MAC/HMAC       secret produces, same secret verifies -> verifier can also forge
  signature      private key produces, public verifies -> verifier cannot forge

the division of labour
  asymmetric     setup, authentication, key agreement   (slow, per connection)
  symmetric      the actual bytes                       (fast, per gigabyte)

key agreement (ECDHE)
  both sides send a public value, both derive the same secret, nothing secret on the wire
  proves a secret is shared; proves nothing about with whom
  the certificate signature over the transcript is what names the other side

forward secrecy
  ephemeral keys per connection, discarded after
  stealing the certificate key later decrypts nothing recorded earlier
  mandatory in TLS 1.3

algorithm picks
  hash       SHA-256            (never MD5 or SHA-1)
  MAC        HMAC-SHA256
  signature  Ed25519 > ECDSA P-256 > RSA-2048+
             ECDSA leaks the private key if a nonce repeats; Ed25519 cannot
  agreement  X25519
  symmetric  AES-GCM or ChaCha20-Poly1305, always authenticated
  never      your own construction

post-quantum
  key agreement  urgent: harvest now, decrypt later. hybrid X25519MLKEM768 ships today
  signatures     not urgent, except long-lived roots and firmware
```

## 11. Related Notes

- [Certificates and TLS](02-certificates-and-tls.md): binding a public key to a name, which is the gap this note leaves open.
- [API Keys and Request Signing](03-api-keys-and-request-signing.md): the HMAC and asymmetric signing choice from section 2, applied to machine callers.
- [Sessions and JWTs](04-sessions-and-jwts.md): where `HS256` versus `RS256` becomes an architectural decision.
- [Pre-Signed URLs](07-presigned-urls.md): a MAC used as a capability, with an expiry.
