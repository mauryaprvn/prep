# Certificates and TLS

[Public-Key Cryptography](01-public-key-cryptography.md) ends on a question it cannot answer. Key agreement gives you a secret shared with somebody. A signature proves whoever signed it held a particular private key. Neither one tells you that the private key belongs to your bank rather than to whoever is sitting on the network between you.

You could solve this by hand. Visit your bank in person, take a copy of their public key, store it, and compare it on every future connection. That genuinely works, and it is roughly what SSH does the first time you connect to a host. It does not scale to a browser that has to trust hundreds of millions of sites it has never visited, run by people it will never meet.

A **certificate** is the answer the web settled on, and the idea fits in one sentence: *somebody you already trust signs a statement that a particular public key belongs to a particular name*. Everything in this note is what that sentence costs to make real, starting with where a certificate actually gets used.

## 1. The TLS handshake

You have both halves now: a key agreement that produces a shared secret, and a signature over it that says who produced it with you. A real connection runs them in a fixed order, along with a few things we have not mentioned yet.

![A TLS 1.3 handshake, message by message](assets/certificates-and-tls/tls-handshake.svg)

```text
1. Client opens a TCP connection to api.example.com.
2. ClientHello: the client generates an ephemeral key pair and sends the
   public value (its "key share"), plus the groups and ciphers it supports.
3. ServerHello: the server sends its own ephemeral key share. Both sides
   now hold the same shared secret and derive handshake keys from it.
   Everything after this point is encrypted.
4. Server sends its certificate chain: the leaf, plus any intermediates.
5. Server sends CertificateVerify: a signature, made with the leaf's
   private key, over a hash of the whole handshake so far. That hash
   covers both key shares from steps 2 and 3.
6. Client validates the chain, the validity windows, the hostname and the
   key usage policy, then verifies that signature against the public key
   inside the leaf.
7. Both sides derive fresh application traffic keys from the shared
   secret, mixed with the transcript hash.
8. Application data flows under an authenticated symmetric cipher,
   usually AES-GCM or ChaCha20-Poly1305.
```

Step 5 does more than it looks. The signature covers both key shares, so it proves two things at once: the server holds the private key for `api.example.com`, and the server is the party the client just derived a secret with. An attacker in the middle can get through step 3 with the client and end up with a perfectly usable secret. Step 5 is where it runs out of room, because the transcript it would have to sign contains its own key share, and it has no leaf private key to sign with.

Each of those jobs runs on a different primitive:

| Job | What does it |
| --- | --- |
| Am I talking to the right server? | Chain validation, plus a hostname match against the leaf's SAN. |
| Does this server hold the key in its certificate? | The `CertificateVerify` signature, over data both sides can reproduce. |
| How do we get a shared secret without sending one? | Ephemeral key agreement (ECDHE). |
| How do we protect the request and response bytes? | Symmetric authenticated encryption, keyed from that agreement. |

> [!NOTE]
> The certificate key never touches your application data. It signs one message and its work for the session is done. Everything from step 7 onward runs on symmetric crypto, which is far faster.

Step 6 went past quickly. Validating the chain, the validity windows, the hostname and the key usage policy is four separate checks, and we have not yet said what a chain is, where a trust store comes from, or what a SAN is. That is the rest of this part: what a certificate holds, how one gets made, and how a client decides to believe it.

## 2. Inside a certificate

A certificate is a signed statement from a party the client already trusts. It says: for this stretch of time, this public key belongs to this name, and I vouch for that.

There is no new cryptography in it. The `sign` and `verify` pair from earlier is applied to a small structured document that describes a key.

![Anatomy of a certificate: all public, signed by the issuer](assets/certificates-and-tls/anatomy-of-a-certificate.svg)

### A real certificate, field by field

Here is a leaf certificate, printed with `openssl x509 -in leaf.crt -text -noout` (hex trimmed for length):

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

Field by field:

| Field | Value here | What it's for |
| --- | --- | --- |
| `Version` | `3` | X.509 v3, the version that supports extensions. Effectively always 3 today. |
| `Serial Number` | `77:34:…:2c` | A unique-per-issuer id for this certificate. Used in revocation lists, logs, and CT. Should be unpredictable. |
| `Signature Algorithm` | `sha256WithRSAEncryption` | How the *issuer* signed the body (the issuer's key here is RSA). Tells the verifier how to check. |
| `Issuer` | `CN = Example Intermediate CA E1` | The name of the CA that signed this cert. The next certificate up the chain must carry this as its `Subject`. |
| `Validity` | `Jun 18 → Sep 16 2026` | The window the cert is good for. Outside it, reject. Short here (90 days) on purpose. |
| `Subject` | `CN = api.example.com` | Who the cert is about. Historically the identity; today the SAN is authoritative for hostnames. |
| `Subject Public Key Info` | `EC P-256, pub 04:2a:…` | **The subject's public key**, the thing being bound to the name. The matching private key is *not* here. |
| `Basic Constraints` | `CA:FALSE` (critical) | A leaf; it may *not* sign other certificates. Critical, so a verifier must enforce it. |
| `Key Usage` | `Digital Signature` (critical) | The narrow set of cryptographic operations this key is allowed to perform. |
| `Extended Key Usage` | `serverAuth, clientAuth` | The high-level purposes: here, TLS server and client authentication. |
| `Subject Alternative Name` | `api.example.com, www.example.com` | The DNS names the cert is actually valid for. **This is what hostname matching checks.** |
| `Subject Key Identifier` | `C6:A3:…` | A fingerprint of *this* cert's public key. |
| `Authority Key Identifier` | `AF:FF:…` | A pointer to the *issuer's* key, which is how a verifier quickly finds the right parent certificate. |
| `Signature Value` | `84:c6:…:c9:c8` | The issuer's signature over everything above it. The whole point. |

`Subject Public Key Info` is the row the whole certificate exists for. The fields around it describe the terms of the binding: who vouched for it, for how long, and for which uses.

### Where the secret actually lives

A fair question at this point. If you can print the entire thing, what stops you copying the file and claiming to be `api.example.com`?

> [!IMPORTANT]
> The certificate is public on purpose. The secret is the private key, and the private key is nowhere in the certificate.

```text
leaf.crt   public.  Sent on every connection. Holds the public key.
leaf.key   secret.  Never leaves the server. Holds the private key.
```

The private-key file looks nothing like the certificate. It is the thing you guard:

```text
-----BEGIN PRIVATE KEY-----
MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQggi2mvaa2feYP575b
ozalytArYVIalVgzqgs2Xy+cDEyhRANCAAQqHTJCex5z7DxM7/hun9MCsfTdotP6
...
-----END PRIVATE KEY-----
```

Copying `leaf.crt` gets you the claim and nothing else. Step 5 of the handshake still wants a signature over the transcript made with `leaf.key`, and that file never left the server.

Every field in that dump came from one of two places. Either the subject asked for it or the issuer decided it, and the split between those two is worth looking at directly.

## 3. Certificate signing requests

Before a CA signs anything, it has to be asked. The ask is a **Certificate Signing Request**: a small document the subject generates, carrying its name and its public key, signed by the subject's *own* private key.

### The request, printed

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

The first line is `-verify` reporting back: the CSR was signed by the private key matching the public key inside it. That check is the CSR's only cryptographic job. It proves the requester actually holds the private key for the key it is asking to have certified.

### What the subject brings, what the CA adds

Set the request beside the finished certificate:

:: tab What the subject asks for
```text
Subject:              CN = api.example.com
Subject Public Key:   EC P-256, 04:2a:1d:32:42:...
Requested extensions: SAN = api.example.com, www.example.com
Signature:            made by the subject's own private key,
                      proving possession of the key above
```

:: tab What the CA adds
```text
Issuer:               CN = Example Intermediate CA E1
Serial Number:        77:34:95:9d:a0:da:7e:c4:...
Validity:             Jun 18 2026  ->  Sep 16 2026
Granted extensions:   basicConstraints CA:FALSE
                      keyUsage digitalSignature
                      extendedKeyUsage serverAuth
Signature:            made by the CA's private key
```

The split is deliberate. The requester supplies a name and a public key and proves it holds the matching private one. The CA decides how long it is willing to vouch for that, under which serial number, and with which powers granted. A CSR is closer to an application form than to a certificate.

> [!NOTE]
> The private key appears in neither document. Only the public key travels.

## 4. How a certificate is signed

Signing splits a certificate in two.

- The **`tbsCertificate`**, literally "to be signed": the body. Version, serial number, issuer name, validity window, subject name, the subject's public key, and the extensions.
- The **signature**: one field appended after that body.

The issuer runs three steps:

```text
1. Serialize the tbsCertificate to its exact bytes.
2. digest = SHA-256(those bytes)
3. signature = sign(issuer_private_key, digest)
```

Anyone holding the issuer's public key runs the mirror:

```text
1. Read the tbsCertificate bytes actually present in the cert.
2. digest = SHA-256(those bytes)
3. verify(issuer_public_key, digest, signature) -> valid / invalid
```

Signing does not encrypt or hide anything. It produces one number that only the holder of the issuer's private key could have produced over those exact body bytes, and appends it. You can see it at the bottom of any real certificate:

```text
Signature Algorithm: sha256WithRSAEncryption
Signature Value:
    84:c6:f8:34:d6:9f:eb:e3:44:9b:47:c8:03:cb:db:66:...:c9:c8
```

The algorithm line tells a verifier how to check it. The value below is the number.

Look at what ended up inside the signed body: the subject's name, the subject's public key, the validity window, and the issuer's name. All four go through the same digest. Change any of them and the digest changes, so the signature no longer verifies.

> [!IMPORTANT]
> The signature is what binds a public key to a name, under an issuer's authority, for a fixed window. Same `sign` and `verify` primitive as everywhere else, applied to a small structured document.

The issuer ran those three steps. Nothing stops you from being your own issuer, and that is where most people start.

## 5. Self-signed certificates

The fastest way to get a working certificate is to skip the CA and sign your own. Two commands: generate a key, then wrap it in a self-signed certificate.

```bash
# 1. Generate a key pair (an EC P-256 private key; the public key derives from it)
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out selfsigned.key

# 2. Create a certificate signed by that same key
openssl req -x509 -key selfsigned.key -days 365 -out selfsigned.crt \
  -subj "/CN=localhost" \
  -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"
```

(`-x509` is what makes the output a certificate rather than a CSR. To generate the key inline in one shot, pass `-newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes`. If you have ever run `ssh-keygen`, note that it produces SSH keys, a different format, `openssl` is the tool for the X.509 / TLS world.)

Inspect it and one line stands out:

```text
subject = CN = localhost
issuer  = CN = localhost
```

`subject == issuer` is the definition of self-signed. The certificate's issuer is itself, signed by its own private key. A root CA certificate has exactly this shape. A root is a self-signed certificate that other parties have *chosen* to trust.

That word *chosen* is why your browser throws a warning at this certificate. The cryptography is fine and the signature verifies perfectly. What is missing is the trust binding, because no trust store anywhere lists `CN=localhost` as an anchor. The certificate vouches for itself, which is the "here is the bank's public key" problem from the opening in a different costume.

Self-signed certificates work well for `localhost` development, for internal tools where you control both ends, and as the root of your own CA. They are no use on the public web, whose job is precisely to refuse claims that vouch for themselves.

So a usable certificate needs an issuer that clients already trust. Time to build one.

## 6. Running a tiny CA: root, intermediate, leaf

![Certificate issuance and chain validation, end to end](assets/certificates-and-tls/pki-issuance-and-validation.svg)

The top half of that diagram is the issuance below. The bottom half is the validation walk in the next section.

A real chain has three links: a **root** (self-signed, trusted by clients), an **intermediate** (signed by the root, kept online to do the day-to-day issuing so the root key can stay offline), and the **leaf** (signed by the intermediate, served by the website). Let's build all three with `openssl`.

### Step 1: the root CA

Generate its key, then a self-signed root certificate marked as a CA:

```bash
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out root.key
openssl req -x509 -new -key root.key -sha256 -days 3650 \
  -subj "/C=US/O=Example Trust Services/CN=Example Root CA R1" \
  -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -out root.crt
```

`CA:TRUE` and `keyCertSign` are what make this key *allowed to sign other certificates*. Without them, a verifier rejects it as an issuer.

### Step 2: the intermediate

Generate its key, make a CSR, and have the root sign it. The `pathlen:0` says this intermediate may issue leaves but no further sub-CAs:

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

### Step 3: the leaf

Generate the server's key, make a CSR carrying the hostnames, and have the *intermediate* sign it:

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

### The chain that comes out

Now ask each certificate who it's about and who signed it:

```text
leaf.crt          subject = CN = api.example.com
                  issuer  = CN = Example Intermediate CA E1
intermediate.crt  subject = CN = Example Intermediate CA E1
                  issuer  = CN = Example Root CA R1
root.crt          subject = CN = Example Root CA R1
                  issuer  = CN = Example Root CA R1     <- self-signed
```

That is the chain, and it is a linked list. Each certificate's `issuer` is the next certificate's `subject`, until you reach a root whose subject equals its own issuer.

What the server actually serves is the leaf plus the intermediate, concatenated, leaf first, and never the root:

```bash
cat leaf.crt intermediate.crt > fullchain.crt
```

```text
[0] subject = CN = api.example.com            issuer = CN = Example Intermediate CA E1
[1] subject = CN = Example Intermediate CA E1  issuer = CN = Example Root CA R1
```

The root is missing on purpose. Either the client already has it, or it does not and nothing the server sends will fix that. So how does a client get from a two-certificate bundle to a verdict?

## 7. How a client validates the chain

To verify the leaf you need the issuer's public key. To get that you need the issuer's certificate, which needs its issuer's key, and so on upward. The question moves up a level each time. Something has to end it.

### The trust store

The trust store ends it. It is a list of root certificates the client already trusts, put there by the operating system, the browser, or an administrator, long before this connection.

> [!IMPORTANT]
> A trust store holds public keys only. If a client held a root's *private* key, anyone who read that disk could mint a valid certificate for any site on the internet.

That is why the server sends the leaf and the intermediate but not the root. Sending a root would prove nothing, because the client would just ask why it should trust that one.

So the client has two certificates from the wire and one root on disk:

```text
root.crt   (Example Root CA R1, self-signed, pre-installed)
```

### Walking the chain

Validation starts at the leaf and works up:

```text
depth 0  leaf: api.example.com
         Its issuer is "Example Intermediate CA E1". I don't trust that yet,
         so find that issuer's certificate among the ones sent. Found it.
         verify(leaf.signature, intermediate.public_key)  -> OK

depth 1  intermediate: Example Intermediate CA E1
         Its issuer is "Example Root CA R1". Is that in my trust store? Yes.
         It is also marked CA:TRUE, so it was allowed to sign the leaf.
         verify(intermediate.signature, root.public_key)  -> OK

depth 2  root: Example Root CA R1
         An anchor I already hold. Stop.
```

`openssl` does the same. Give it the root with `-CAfile` and the intermediate with `-untrusted`:

:: tab Chain complete
```text
$ openssl verify -show_chain -CAfile root.crt -untrusted intermediate.crt leaf.crt
leaf.crt: OK
Chain:
depth=0: CN = api.example.com (untrusted)
depth=1: CN = Example Intermediate CA E1 (untrusted)
depth=2: CN = Example Root CA R1
```

:: tab Intermediate missing
```text
$ openssl verify -CAfile root.crt leaf.crt
CN = api.example.com
error 20 at 0 depth lookup: unable to get local issuer certificate
error leaf.crt: verification failed
```

Depths 0 and 1 say `(untrusted)` because they came off the wire. Depth 2 does not, because it came from the trust store. That is the only place trust enters.

The second output is one of the most common TLS misconfigurations in production. The client read the leaf's issuer field and found no certificate with that subject, not in the trust store and not among the ones sent. The chain had a hole, so it never reached a root. Usually the server is serving bare `leaf.crt` instead of `fullchain.crt`.

### Everything else a client checks

Signatures are only part of it. A full pass checks:

| Check | Why |
| --- | --- |
| Chain ends at a locally trusted root | Otherwise anyone can sign with a root of their own. |
| Every signature is valid | The basic integrity check. |
| Every certificate is inside its validity window | An expired cert may cover a key nobody guards any more. |
| The leaf's SAN matches the hostname | Otherwise any valid certificate impersonates any site. Next section. |
| The leaf is allowed to do server auth | Stops a certificate issued for one purpose being used for another. |
| Intermediates carry `basicConstraints: CA:true` | Stops an ordinary leaf acting as an issuer. |
| Intermediates have key usage permitting cert signing | Same idea, one level down. |
| Critical extensions are understood | A verifier that meets one it does not understand must reject. |
| Path length and name constraints hold | Lets a CA say "this sub-CA only issues under `*.example.com`". |
| Revocation policy is applied | Platform-specific, and messy enough for its own section. |

Together these stop an ordinary website certificate from being used as a CA.

## 8. Hostname matching

A valid certificate is not enough. The browser also checks that the certificate covers the name it asked for.

You type `https://api.example.com`. DNS resolves that name to an IP address. The server there sends a certificate. The browser reads the SAN field and looks for `api.example.com` in it. No match, no connection.

That holds even when everything else is fine. A certificate for `cdn.example.net` can be correctly issued, correctly signed, and well inside its validity window. Wrong name, so the browser rejects it.

HTTPS needs four things true at once:

```text
the name you asked for       api.example.com
the leaf's SAN lists it      api.example.com
the chain reaches a root     one already in your trust store
the server holds the key     proved by CertificateVerify
```

Each one closes a different hole:

| Check | Skip it and |
| --- | --- |
| SAN matches the hostname | any valid certificate can impersonate any site |
| Chain reaches a trusted root | anyone can sign their own certificate and be believed |
| Server signs the transcript | anyone who copies a certificate can present it |
| Validity window | a leaked key stays usable forever |

Only the server proved anything here. The browser has no certificate, so it proves nothing. Some connections need both sides to.

## 9. Mutual TLS

mTLS runs the same steps in the other direction. The server sends a `CertificateRequest`, the client replies with its own certificate and its own `CertificateVerify` over the same transcript. Both ends finish the handshake having proved they hold a private key.

The key agreement does not change. The client still makes a throwaway pair per connection. mTLS gives it a second key pair beside that one:

| | Ephemeral pair | Client certificate pair |
| --- | --- | --- |
| Origin | `random()`, per connection | Provisioned in advance, CA-signed |
| Lifetime | This one connection | Hours to months |
| Job | Half the shared secret | Say which client this is |

> [!IMPORTANT]
> The two trust anchors are separate. The client checks the server against public web PKI roots. The server checks the client against its own narrow client CA, usually private or mesh-internal. Trust public roots for client auth and anyone who can get a certificate from any public CA can log in.

Does the server check the client's SAN? No. There is no client-side equivalent of hostname matching.

Hostname matching works because the client had a name in mind. You typed `api.example.com`, so there is something to compare the SAN against. A server has no name in mind. It accepted an inbound connection; it never asked for anyone in particular.

So the server checks the chain, the validity window, and the `clientAuth` usage, the same as before. It does not check the SAN against anything. It reads the identity out of the certificate and hands it up: a SAN, a subject DN, or a SPIFFE URI like `spiffe://prod/ns/payments/sa/api`.

> [!WARNING]
> Trusting a client CA is not the same as allowing a caller. Trust a mesh CA that issues to 400 workloads and all 400 can reach you, unless you say otherwise.

Saying otherwise is per-stack: `match_typed_subject_alt_names` in Envoy, `$ssl_client_s_dn` after `ssl_verify_client` in nginx, an `AuthorizationPolicy` principal in Istio, `VerifyPeerCertificate` in Go.

In TLS 1.3 the client certificate is sent after the key shares, so it travels encrypted. TLS 1.2 sent it in the clear, which leaked client identities to anyone watching the network.

mTLS suits clients that are services with stable identities:

| Where | Why it fits |
| --- | --- |
| Service to service in a mesh | Each workload gets a SPIFFE-style certificate; the mesh CA is the anchor. |
| Internal control planes | Tooling that changes infrastructure needs strong identity. |
| High-trust partner integrations | Certificates are exchanged up front, so there is no bearer token to leak. |
| Certificate-bound OAuth clients | The token only works from the key the certificate is bound to. |
| Managed workload runtimes | Cloud platforms issue and rotate short-lived workload certs for you. |

It proves who holds the other end of the connection, and nothing more. Which certificate identity maps to which application principal, and what that principal may call, is still an application decision. And the connection often ends before the application ever sees it.

## 10. TLS termination

A TLS connection protects bytes *between the two endpoints of that TLS connection*. The bytes are safe in transit. They are not safe forever, and they are not safe at every hop the request takes on its way to the application.

In a real production architecture, a request usually traverses several layers:

```text
client -> CDN -> load balancer -> API gateway -> service mesh sidecar -> app
```

At each of those boundaries, somebody is *terminating* TLS, meaning decrypting the bytes, and then either handing them to the next layer in plaintext (on a trusted internal network), re-encrypting them in a new TLS connection (private TLS or mTLS), or both. Each hop has its own protection model:

| Hop | Typical protection |
| --- | --- |
| Browser → CDN | Public TLS, with a publicly trusted certificate the browser validates. |
| CDN → origin / LB | Private TLS, often with a different cert and a different (private) CA. |
| LB / gateway → service mesh | mTLS inside the mesh, with workload identities. |
| Sidecar → app on localhost | Often plain HTTP, because the loopback interface is treated as trusted. |
| Service A → Service B | gRPC over mTLS, often. |

The credential that the *application* will eventually validate, whether that is the session cookie, the API key or the bearer token, is sitting *inside* those bytes. So the moment TLS terminates, the credential is in plaintext on whichever box did the terminating.

That box's logs, traces, metrics, debug dumps, and support tooling are now part of your credential threat model.

A useful review move is to ask, for every component on the path:

> [!TIP]
> For every component on the path, ask: where exactly is the credential visible in plaintext, and what touches it there?

- Does the CDN log full request headers, including `Authorization`?
- Does the LB capture cookies in access logs?
- Does the API gateway emit credentials into distributed traces?
- Does the sidecar's debug mode dump request bodies?

If the answer to any of those is "yes" or "depends on a config we never audit," then "we have TLS" is doing less work than people think.

TLS is **mandatory** for transport. It is **not sufficient** for credential protection. The instant the connection terminates, the discipline shifts from cryptography to operational hygiene, which is the subject of most of what follows.

That shift starts with two questions about certificates that no single connection can answer: what happens when one has to die before its expiry, and who notices when one is issued that should never have existed.

## 11. Revocation

Once you ship a binding, the world keeps moving. A certificate may need to die before its `not_after` for any of these reasons:

- A private key leaks.
- A certificate was mis-issued, for instance to someone who didn't actually control the domain.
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
| **Short-lived certificates** | Don't bother revoking. Let expiry handle it. | Requires automated renewal and the operational discipline to actually rotate. |
| **CT monitoring** | Detect bad issuances after the fact, covered in section 12. | Detection, not prevention. |

In practice, every live revocation mechanism has had to make a hard tradeoff: if the revocation source is unreachable at handshake time, do we **fail closed** (reject the certificate) or **soft-fail** (accept it and move on)? Many clients historically soft-fail, because failing closed turns a CA outage into a global internet outage. But soft-failing means an attacker who can block the revocation check can use a revoked certificate. There is no clean answer.

Modern operations have largely shifted the weight off live revocation and onto:

- **Short certificate lifetimes** (days or weeks, not years), so an unrevoked-but-stale certificate naturally dies soon.
- **Automated renewal** (ACME / Let's Encrypt-style flows), so short lifetimes don't crush operators.
- **Certificate Transparency** monitoring, so mis-issuances are detected and addressed across the ecosystem.
- **Centralized issuance policy and key inventory**, so a compromise can be scoped and contained.
- **Rapid incident response playbooks**, because in the bad case, revocation is one tool among several.

Revocation, in other words, is not a single mechanism. It's an operational control plane. The real question is not "do we support revocation?" but:

> [!TIP]
> If a key leaks at 3 a.m., what is the worst-case time before that certificate stops being honored by clients in the wild, and what does the response runbook look like?

## 12. Certificate transparency

The last piece of the PKI puzzle worth naming is **Certificate Transparency** (CT). CT requires publicly trusted CAs to publish every certificate they issue into append-only public logs. Browsers, in turn, only trust certificates that show up in those logs.

What CT *gives* you:

- A domain owner can search the logs for unexpected certificates issued for their names. ("Why does a CA we have never used have a certificate for `mail.example.com`?")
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

That distinction matters because it tells you where CT belongs in the trust binding: it's an *operational* control that makes the whole ecosystem honest, not a *per-connection* check that decides whether to accept a single certificate. With CT plus short-lived certificates plus automated issuance, the modern web has roughly resolved the question this document opened with: a public key, plus a chain, plus a hostname binding, plus an ecosystem watching for mis-issuance, plus an operational story for when something leaks, gets you to "yes, this is the bank."

## 13. Key custody

We've spent a lot of space on what cryptography proves, and one important truth has been quietly assumed the whole time: that private keys actually stay private. That assumption is not a cryptographic fact. It is an **operational** one, and it is where most real-world failures live.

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

> [!NOTE]
> This is also why **non-repudiation**, being able to say "only you could have signed this", is only half a cryptographic property. The other half is custody: who could have touched the key, and can the audit trail survive being questioned.

Good key custody is itself an architecture, not a checkbox. The shape of it typically includes:

| Practice | What it gives you |
| --- | --- |
| Clear ownership | Someone is accountable for what the key signs and who has access. |
| Hardware or managed key protection | HSMs, cloud KMS and secure enclaves. The key never leaves a controlled boundary; only signatures come out. |
| Least-privilege signing access | Not every service that *uses* signed artifacts can *produce* them. |
| Auditable signing operations | Every signature is attributable to a request, a caller, and a reason. |
| Automated rotation | Routine renewal is a normal background event, not a quarterly fire drill. |
| Emergency disablement | A single switch can take a compromised key out of service across the fleet. |
| Inventory of where the public key is trusted | When a key is retired, you know exactly which verifiers need to forget it. |

When reviewing any design that leans on a private key, ask not just "what does this key prove?" but:

> [!TIP]
> When reviewing any design that leans on a private key, ask: if this key were quietly stolen today, how would we know, and how fast could we rotate everything that trusts it?

If the answer is "we wouldn't know" or "we couldn't rotate without a quarter of work," then the cryptographic guarantees on paper are doing less work than the design assumes.

That closes the transport arc. The bytes are protected, the endpoints are authenticated, the trust binding is anchored in a chain, and the keys are (we hope) actually private. Everything we've built so far gets us as far as **"the bytes arrived at the right server, intact and confidential."** It does not yet tell that server **who made the request, and what they're allowed to do.** That is the next arc.

## 14. Quick Reference

```text
the handshake (TLS 1.3)
  ClientHello + key share  ->  ServerHello + key share  ->  shared secret, encryption on
  Certificate chain  ->  CertificateVerify (signature over the whole transcript)
  the signature covers both key shares, which is what strands a man in the middle

a certificate is
  a public key + a name + a validity window + extensions, signed by an issuer
  everything in it is public; the private key is never in it

the chain
  leaf  <-  intermediate  <-  root in the client's trust store
  roots are offline; intermediates do the signing and can be replaced
  the server must send leaf + intermediates. it must not send the root

what a client checks, all of it
  signature up the chain · validity dates · hostname against SAN (CN is ignored)
  key usage and extended key usage · basic constraints (CA:TRUE, path length)
  revocation, as far as it bothers · an anchor it already trusts

hostname matching
  SAN dNSName only; wildcards match one label, never a dot
  *.example.com matches a.example.com, not a.b.example.com and not example.com

mutual TLS
  the client sends a certificate too, so the server learns who the client is
  the only transport-layer answer to "which client is this"

termination
  wherever TLS ends, the bytes and every credential in them are readable
  that place is in your threat model whether you put it there or not

revocation
  CRL (big, stale) · OCSP (a privacy leak and an availability dependency)
  OCSP stapling (the server proves its own freshness)
  short-lived certificates make the question mostly go away

key custody
  non-repudiation is half cryptography and half custody
  HSM or KMS: signatures come out, the key never does
```

## 15. Related Notes

- [Public-Key Cryptography](01-public-key-cryptography.md): the signatures and key agreement this note binds to a name.
- [API Keys and Request Signing](03-api-keys-and-request-signing.md): what the server still doesn't know about the client after the handshake.
- [Sessions and JWTs](04-sessions-and-jwts.md): the credentials that ride inside the tunnel this note builds.
- [Pre-Signed URLs](07-presigned-urls.md): handing out a narrow capability without handing over a key.
