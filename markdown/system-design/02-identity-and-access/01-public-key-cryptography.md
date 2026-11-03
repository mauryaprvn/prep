# Public-Key Cryptography

Someone hands you a string of bytes and says: here is the bank's public key, use it.

Two facts have to hold before that key is safe to use: it belongs to the bank, and the bank still controls the matching private key today. The bytes carry neither.

Use the key anyway and you do get a secure connection, to whoever handed you the key. It works with no errors and a padlock in the address bar.

The same gap appears every time a public key arrives from somewhere: a TLS certificate, a JSON Web Key Set, a SAML metadata document, a passkey registration. Each format carries sound cryptography, and none of them answers whether this key deserves trust in the first place.

Three separate layers sit on top of each other here:

- **The cryptographic fact.** Whoever produced this signature controlled the private key matching this public key.
- **The trust binding.** This public key belongs to the bank. A certificate chain, an issuer configuration, a registered identity provider.
- **The policy decision.** The bank may take this action, on this resource, right now.

This note covers the first layer. [Certificates and TLS](02-certificates-and-tls.md) covers the second.

## 1. What a key pair proves

Key generation produces a matched pair. For RSA it starts from two large primes; for an elliptic-curve scheme the private key is a random scalar and the public key is a point on the curve. Either way one half stays secret and the other half can be given away.

The **private key** must stay protected. Holding it is the only thing that gives a party power in the system. The **public key** can be published on a billboard. It carries no authority, and other parties use it to verify or to encrypt towards whoever holds the private key.

Deriving the private key from the public one has to be computationally infeasible. That rests on the cost of factoring or of computing discrete logarithms with the hardware and algorithms available now, not on a proof that no cheap method exists. A better algorithm or a different kind of machine lowers that cost, which is what section 8 covers.

One key pair supports three different operations, each giving a different guarantee.

**Public-key encryption.** The sender encrypts with the recipient's public key; only the recipient's private key can decrypt. You get confidentiality *to* the recipient.

**Digital signature.** The signer produces a signature with their private key; anyone with the public key can verify it. You get integrity, plus proof the signer controlled the private key.

**Key agreement.** Each side combines its own private value with the other side's public value, and both arrive at the same secret, which was never transmitted. Section 4 covers how.

Each operation also leaves a question open:

- Encryption gives confidentiality to whoever holds the private key. Any party can encrypt with a published public key, so the ciphertext carries no evidence of who produced it.
- A signature proves the signer controlled the private key when the signature was made. The key is a number, and verification connects it to no person or company.
- Key agreement proves both parties derived the same secret. The derivation runs identically whoever the other party turns out to be.

Closing those three gaps is the job of a trust binding rather than of the cryptography.

One shortcut is worth dropping here: "a signature is just encrypting a hash with the private key." Textbook RSA made that roughly true and it has misled people ever since. ECDSA, Ed25519 and RSA-PSS are their own algorithms with their own rules, and some of them cannot encrypt at all.

> [!IMPORTANT]
> The private key produces a signature over a well-defined signing input. The public key verifies that signature over the same signing input. That phrasing holds unchanged for certificates, JWTs, SAML assertions and TLS handshakes.

A hash and a MAC also attach a guarantee to a sequence of bytes, and the three differ in who has to hold a secret.

## 2. Hashes, MACs, and signatures

The three differ in what a party needs in order to produce the value and what it needs in order to check one. That difference decides which parties in a system can forge a value and which can only verify.

![Who can produce and who can verify, for a hash, a MAC, and a signature](assets/public-key-cryptography/01-trust-shapes.svg)

A **cryptographic hash** compresses a message of any length to a fixed-size digest.

```text
message  ->  SHA-256(message)  ->  32-byte digest
```

A small change in the input changes the digest completely. It should be infeasible to find a second message with the same digest, and you cannot reconstruct the message from the digest.

Hashing requires no secret, so anyone can compute the digest of any message. A digest travelling next to its message therefore authenticates nothing, because producing the pair needs only the message and SHA-256. It does catch accidental corruption, a truncated download or a flipped bit, because corruption does not update the digest. An adversary who edits the message recomputes the digest in the same step, so the check passes.

A **MAC**, most commonly HMAC, fixes that by mixing in a shared secret.

```text
HMAC(shared_secret, message)  ->  tag
```

Producing a valid tag now requires the secret, so a tag does authenticate the bytes. Verifying requires that same secret, which means every party able to check a tag can also produce one.

That property is fine between two parties and becomes dangerous across a fleet.

> [!WARNING]
> If forty services all hold the HMAC secret needed to verify a token, then all forty can also mint tokens. Compromise any one of them, including the least important one, and the attacker can forge the identity of any user to any service. Give each service only a central issuer's public key instead and it can verify without being able to mint, so a compromised service cannot forge identity for anyone.

A **signature** splits those two abilities apart and gives each its own key.

```text
sign(private_key, message)               ->  signature
verify(public_key, message, signature)   ->  valid or invalid
```

Only the private key holder can produce a signature. Anyone with the public key can check one, and the public key gives no ability to produce one.

Federated identity is built on signatures for this reason. Every service that consumes an identity token has to verify it, and almost none of them have any business issuing one. [Sessions and JWTs](04-sessions-and-jwts.md) treats the choice between `HS256` and `RS256` the same way, as a question of which parties can mint rather than one of speed.

Signatures cost far more per byte than a shared secret does, which is why shared secrets still protect almost all of the traffic that crosses a network.

## 3. Symmetric encryption and key distribution

Symmetric encryption uses one shared secret both to protect and to read data.

```text
plaintext  + shared_secret  ->  ciphertext
ciphertext + shared_secret  ->  plaintext
```

Modern symmetric algorithms, AES-GCM and ChaCha20-Poly1305, are extremely fast and usually hardware-accelerated, running at gigabits per second per core. Public-key operations are slower per byte by a factor in the thousands, so the contents of a TLS connection, a large file or a video stream are always protected symmetrically.

Symmetric encryption has one prerequisite: both parties must already share the secret. If Alice has to send Bob the secret first, and the network reads everything between them, the network holds the secret too. Symmetric encryption protects bytes once key distribution is solved, and contributes nothing to solving it.

That is the specific gap public-key cryptography was invented to close. It can do one thing symmetric crypto cannot: let two strangers establish a shared secret across a network that reads every byte they exchange, without ever transmitting that secret.

Real systems use both, split by job:

```text
asymmetric crypto   ->  setup and authentication
symmetric crypto    ->  bulk data protection
```

TLS works this way, and so do disk encryption, secure messaging and signed-and-encrypted email. The asymmetric operations run once per connection or once per file; the symmetric ones run over every byte.

The setup step is still unexplained. Two parties who have never met have to end up holding the same secret without putting it on the network.

## 4. Key agreement

Two parties can arrive at the same secret without either one transmitting it. The mechanism is **Diffie-Hellman**, and TLS uses an elliptic-curve variant called ECDHE.

![Both sides exchange public values and independently compute the same secret, which never crosses the network](assets/public-key-cryptography/02-key-agreement.svg)

```text
Each side generates a fresh pair for this connection:
a private value it keeps and a public value it sends.

  client has: a_private, a_public
  server has: b_private, b_public

  client sends a_public  ->
                         <-  server sends b_public

  client computes: combine(a_private, b_public)  ->  shared_secret
  server computes: combine(b_private, a_public)  ->  shared_secret

Both arrive at the same value. It was never on the wire.
Both private values are discarded when the connection closes.
```

Combining is order-independent: mixing your private value with their public value gives the same answer either way round, which is why both sides land on the same number. Reversing the combination is infeasible, which is why an eavesdropper who watches both public values go past cannot turn them back into the secret. It would need one of the two private values.

Generating a pair is cheap: a random number and one elliptic-curve multiplication, measured in microseconds. No certificate authority is involved and nobody's permission is required. That cost is low enough for both sides to generate a new pair for every connection and throw it away afterwards, and a pair used that way is called **ephemeral**. The final `E` in `ECDHE` marks it.

In TLS 1.3 this is the first thing that happens. The client puts its public value in the ClientHello, the server puts its own in the ServerHello, and by the end of those two messages both sides hold the shared secret. Everything after that is encrypted.

Nothing in those two messages says who the server is.

## 5. The gap key agreement leaves open

> [!WARNING]
> Key agreement ends with a secret shared with exactly one other party. Any party that completes the exchange arrives at a valid secret, so completing it is no evidence of which party did.

Suppose an attacker sits on the network path and intercepts both hello messages. It runs one key agreement with the client while pretending to be the bank, and a second one with the bank while pretending to be the client.

![An attacker running two key agreements, holding one secret with each side](assets/public-key-cryptography/03-man-in-the-middle.svg)

Nobody sees an error. The client's encryption works correctly. The bank's encryption works correctly. The attacker holds both secrets, decrypts everything the client sends, reads it, re-encrypts it under the second secret and forwards it. This is a **man-in-the-middle attack**, and the mathematics of key agreement cannot detect it, because from the client's side the attacker's public value looks exactly like the bank's. Both are just numbers.

The next step in the handshake rules this out. The server sends its certificate, then a signature made with that certificate's private key over a hash of everything said so far, including both hello messages and therefore both public values.

Now the attacker is stuck at both ends:

- It cannot present the bank's certificate and sign with it, because it does not have the bank's private key.
- It cannot present a certificate of its own, because no certificate authority will issue one for `bank.example.com` to a stranger.
- It cannot replay the bank's real signature, because that signature covers the key shares from *this* connection, the ones the client actually saw. Swapping in its own public value invalidates the signature it just forwarded.

The handshake answers two separate questions and needs both answers. Key agreement answers *can we derive a shared secret*. The signature answers *with whom did we derive it*.

The server holds two key pairs during the handshake, and only one of them is certified. The ephemeral pair from section 4 asserts no name, so there is nothing for an authority to vouch for, and the client's ephemeral pair is in the same position. The certificate pair is long-lived, is the same on every connection, and is presented as belonging to `bank.example.com`. That is an assertion about a name, and an assertion needs an issuer.

The client therefore ends the handshake knowing which server holds the other half of the secret, while the server ends it knowing nothing about the client. Section 9 of [Certificates and TLS](02-certificates-and-tls.md) covers mutual TLS, which adds a second, certified pair on the client side. Without it the client is identified after the handshake, by a credential the application checks.

## 6. Forward secrecy

Discarding the ephemeral pairs has a consequence that shows up long after the connection has closed.

Suppose the certificate's private key had seeded the traffic keys directly, as older RSA key-transport cipher suites did. An attacker records your session today and steals that key a year from now, perhaps from a decommissioned server or a backup. They can now decrypt the recording. One theft, and every conversation that server ever had becomes readable retroactively.

![A stolen long-lived key against recorded traffic, with and without ephemeral key agreement](assets/public-key-cryptography/04-forward-secrecy.svg)

That is not what happens with ECDHE. The shared secret came from two random values that existed for one connection and were discarded when it closed. The certificate key only *signed* the exchange; it was never an ingredient in the secret. Stealing it later gives the attacker nothing to decrypt with, because the material that produced the keys no longer exists anywhere.

This property is called **forward secrecy**. TLS 1.3 removed the non-forward-secret key exchange modes entirely, so every TLS 1.3 connection has it.

> [!NOTE]
> "TLS encrypts your data with the server's public key" is a common description and it is wrong. If it were true, forward secrecy could not exist. The certificate key authenticates the exchange; it does not encrypt your data.

Forward secrecy also explains an operational limit: a passive network monitor that holds a copy of your server's private key cannot decrypt TLS 1.3 traffic. Inspection appliances either terminate the connection themselves or they see nothing.

## 7. Choosing algorithms

**For hashing, use SHA-256.** SHA-1 is broken for collision resistance, demonstrated with a real colliding PDF pair in 2017, and MD5 has been broken for far longer. Neither belongs in a signature scheme. SHA-512 is fine and is sometimes faster on 64-bit hardware.

**For MACs, use HMAC-SHA256.** Keep the warning from section 2 in mind about who you hand the key to.

**For signatures, prefer Ed25519, then ECDSA P-256, then RSA.** They differ in ways that matter:

RSA-2048 gives roughly 112 bits of security and RSA-3072 gives about 128. Keys and signatures are large, signing is slow, verification is fast. It's still everywhere because it's old and universally supported.

ECDSA on P-256 gives about 128 bits of security with a 32-byte private key and a 64-byte signature, and it's fast. It has one dangerous requirement: ECDSA needs a unique, unpredictable random number for every signature, and reusing one leaks the private key outright. This has happened in production. Sony's PlayStation 3 signing key was recovered in 2010 because the same nonce was used repeatedly, and a 2013 Android `SecureRandom` flaw drained Bitcoin wallets the same way.

Ed25519 removes that failure mode by deriving the nonce deterministically from the message and the private key, so there is no RNG to get wrong. It's fast, keys are 32 bytes, signatures are 64 bytes. Use it where you control both ends.

**For key agreement, use X25519**, which is what modern TLS negotiates by default.

**For symmetric encryption, use an AEAD**, meaning a mode that encrypts and authenticates together: AES-GCM where hardware acceleration exists, ChaCha20-Poly1305 where it doesn't, such as on older mobile hardware. Never use an encryption mode without authentication. Unauthenticated ciphertext is malleable, and an attacker who cannot read your data can often still change it in predictable ways.

One rule applies to all of them: do not implement any of them yourself, and do not assemble them yourself either. Use your platform's vetted library. The failures in this area are almost never in the mathematics; they are in nonce reuse, padding oracles, timing side channels, and misassembled constructions.

## 8. Post-quantum exposure

A sufficiently large quantum computer running Shor's algorithm would break RSA, ECDSA, Ed25519 and Diffie-Hellman, because all of them rest on factoring or discrete logarithms. No such machine exists today. The engineering question is what that means for decisions you make now.

The answer differs sharply between the two uses.

**Key agreement is urgent, because of harvest-now-decrypt-later.** An adversary can record your encrypted traffic today and store it until a quantum computer exists. Forward secrecy does not help here: the recording is already made. Any data whose confidentiality must outlive the arrival of such a machine is exposed by a decision you made today.

**Signatures are much less urgent.** A signature only has to resist forgery while it's being relied on. A TLS handshake signature matters for the seconds of that handshake. Breaking it in 2040 forges nothing useful in 2040, because by then everyone has moved on. The exception is long-lived signatures, such as a root certificate or signed firmware with a twenty-year life.

NIST finalised the first post-quantum standards on 13 August 2024, including [FIPS 203](https://csrc.nist.gov/pubs/fips/203/final) for ML-KEM, the key encapsulation mechanism derived from CRYSTALS-Kyber.

The deployed answer today is **hybrid**: combine a classical key agreement with a post-quantum one and derive the secret from both, so the result is secure if *either* holds. TLS does this with the `X25519MLKEM768` group, which pairs X25519 with ML-KEM-768. Chrome enabled it by default in version 131, Firefox in 132, and Cloudflare serves it. The hybrid construction is the conservative choice precisely because the post-quantum algorithms are new and comparatively under-attacked, so nobody wants to bet solely on them yet.

A current browser talking to a current CDN already negotiates this with no work on your side. The thing to check is that you are not pinning an old TLS configuration or cipher list that stops the hybrid group from being offered.

## 9. In an interview

Cryptography questions in a system design interview check the boundaries rather than the internals. No interviewer expects you to derive elliptic-curve point multiplication. They are checking that your design does not leak.

The distinctions to state cleanly:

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

who produces, who verifies
  hash           anyone produces, anyone verifies     -> no authentication at all
  MAC/HMAC       secret produces, same secret verifies -> verifier can also forge
  signature      private key produces, public verifies -> verifier cannot forge

the division of labour
  asymmetric     setup, authentication, key agreement   (slow, per connection)
  symmetric      the actual bytes                       (fast, per gigabyte)

key agreement (ECDHE)
  both sides send a public value, both derive the same secret, nothing secret on the wire
  proves a secret is shared; the other side could be anyone
  the certificate signature over the transcript names the other side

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
- [API Keys and Request Signing](04-api-keys-and-request-signing.md): the HMAC and asymmetric signing choice from section 2, applied to machine callers.
- [Sessions and JWTs](04-sessions-and-jwts.md): where `HS256` versus `RS256` becomes an architectural decision.
- [Pre-Signed URLs](07-presigned-urls.md): a MAC used as a capability, with an expiry.
