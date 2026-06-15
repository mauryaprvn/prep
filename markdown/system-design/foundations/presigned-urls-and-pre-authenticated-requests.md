# Pre-Signed URLs And Pre-Authenticated Requests (Delegated Object-Storage Access)

This note explains how time-limited, credential-free access to a single object works in object storage, from the bytes up.

It belongs next to [Public-Key Cryptography, API Keys, Sessions, JWTs, And SSO](public-key-cryptography-api-keys-session-auth.md). That note introduces HMAC request signing in general. A pre-signed URL is the most widely deployed application of that exact idea, so read this as the storage-flavored sequel.

The goal is to be able to answer precisely:

- What does the URL actually prove?
- Who computed the proof, and when?
- What does the storage service have to store to verify it?
- Whose permissions does it run under?
- How is it bounded in time?
- Why is it hard to revoke a single one?
- When would you pick a stateful design instead?

## Why This Matters

You constantly need to hand a browser, a mobile app, or a partner service the ability to read or write **one object** without giving them your storage credentials and without proxying the bytes through your own servers.

Examples:

- A user uploads a profile photo straight to the bucket from the browser.
- A report service writes a generated PDF and emails a link that works for 15 minutes.
- A video pipeline grants a transcoder read access to one source file.
- A partner pulls a nightly export without an IAM principal in your account.

The naive alternative — stream every byte through your API so you can enforce auth — burns bandwidth, adds latency, and makes your service a throughput bottleneck in front of a system (the object store) that is already great at serving bytes. Delegated-access URLs let the client talk to the store directly while you stay the policy authority.

## The Terminology Trap

The same idea ships under three names, and the names hide a real mechanism difference.

| Cloud | Name | Mechanism |
| --- | --- | --- |
| AWS S3 | **Pre-signed URL** | Stateless HMAC signature embedded in the URL |
| Azure Blob | **SAS token** (Shared Access Signature) | Stateless HMAC signature (optionally + server-side policy) |
| Oracle OCI | **Pre-Authenticated Request (PAR)** | Stateful opaque token stored server-side |

So "pre-authenticated request" is Oracle's term and "pre-signed URL" is AWS's term for roughly the same product feature — but under the hood there are **two different designs**:

1. **Signature-based / stateless** (S3, Azure SAS): the authorization is *computed* and embedded in the URL; the server *recomputes and compares*. Nothing per-URL is stored.
2. **Token-based / stateful** (OCI PAR): the server *mints and stores* a secret token; the server *looks it up* to validate.

Most interview questions and most production usage are about the S3 signature model, so we go deep there first.

## Core Idea

> A pre-signed URL is an ordinary HTTP request that has been pre-authorized by someone who holds credentials, by attaching a cryptographic proof to the URL itself.

The holder of the URL needs no credentials. They just make the request. The store verifies the proof.

The single most important property of the S3 design:

```text
S3 stores nothing about the URL. There is no registry of issued URLs.
Verification is pure recomputation of an HMAC.
```

That is what makes it cheap, infinitely scalable to mint, and — annoyingly — hard to revoke one at a time.

## Mental Model

```text
Session id  = opaque pointer to server-side state   (store remembers)
JWT         = portable signed envelope of claims     (verifier recomputes)
Presigned URL = portable signed envelope of ONE request  (store recomputes)
```

A pre-signed URL is to a single S3 request what a JWT is to identity claims: a self-contained, signature-protected statement that any holder can present and the verifier can validate locally without a lookup. The signature covers the *exact request* (method, bucket, key, expiry), so none of it can be altered after signing.

## Details: AWS SigV4 Pre-Signed URLs

### 1. Generating the URL happens entirely offline

The signer has an **Access Key ID** and a **Secret Access Key**. The SDK builds a URL whose query string fully describes the request being authorized:

```text
https://my-bucket.s3.us-east-1.amazonaws.com/reports/q2.pdf
  ?X-Amz-Algorithm=AWS4-HMAC-SHA256
  &X-Amz-Credential=AKIAEXAMPLE%2F20260615%2Fus-east-1%2Fs3%2Faws4_request
  &X-Amz-Date=20260615T140913Z
  &X-Amz-Expires=900
  &X-Amz-SignedHeaders=host
  &X-Amz-Signature=8f2c...e1
```

| Query param | Meaning |
| --- | --- |
| `X-Amz-Algorithm` | Signature scheme, `AWS4-HMAC-SHA256`. |
| `X-Amz-Credential` | `AccessKeyId / date / region / service / aws4_request` — the credential scope. |
| `X-Amz-Date` | When it was signed. |
| `X-Amz-Expires` | Seconds the URL is valid (max 604800 = 7 days). |
| `X-Amz-SignedHeaders` | Which headers are bound into the signature (usually just `host`). |
| `X-Amz-Signature` | The HMAC the server will recompute. |
| `X-Amz-Security-Token` | Present when signing with temporary STS credentials. |

The signature is a chained HMAC-SHA256. First derive a **signing key** that is scoped to date, region, and service (so a leaked derived key is narrowly useful):

```text
kSecret  = "AWS4" + SecretAccessKey
kDate    = HMAC-SHA256(kSecret, "20260615")     # YYYYMMDD
kRegion  = HMAC-SHA256(kDate,   "us-east-1")
kService = HMAC-SHA256(kRegion, "s3")
kSigning = HMAC-SHA256(kService,"aws4_request")
```

Then build a **canonical request** (a normalized form of the HTTP request) and a **string to sign**, and sign it:

```text
CanonicalRequest =
  HTTPMethod        + "\n" +   # GET, PUT, ...
  CanonicalURI      + "\n" +   # /reports/q2.pdf
  CanonicalQuery    + "\n" +   # the X-Amz-* params, sorted, minus the signature
  CanonicalHeaders  + "\n" +   # host:...
  SignedHeaders     + "\n" +   # host
  "UNSIGNED-PAYLOAD"           # body is not hashed for presigned URLs

StringToSign =
  "AWS4-HMAC-SHA256"                + "\n" +
  "20260615T140913Z"                + "\n" +
  "20260615/us-east-1/s3/aws4_request" + "\n" +
  HEX(SHA256(CanonicalRequest))

Signature = HEX(HMAC-SHA256(kSigning, StringToSign))
```

The crucial fact: **no network call to AWS happens during signing**. The secret key never leaves the signer. You can mint millions of these per second, for free, offline. (This is also why an SDK can pre-sign even when the machine is offline.)

### 2. Using the URL

The holder issues a plain HTTP `GET` (download) or `PUT` (upload) to the URL. No AWS credentials, no SDK required — `curl`, a browser `<img>` tag, or an `<input type=file>` upload all work.

### 3. S3 verifies by recomputing

When the request lands, S3:

1. Reads `X-Amz-Credential` to get the **Access Key ID**, and looks up its **Secret Access Key** (AWS holds it).
2. Rebuilds the *exact same* canonical request from the incoming HTTP request.
3. **Recomputes the HMAC** with the same derivation chain.
4. Compares it to `X-Amz-Signature`. Match means authentic and untampered.
5. Checks freshness: is `now` within `X-Amz-Date + X-Amz-Expires`?
6. Checks authorization: does **the principal that signed it** still have IAM permission (and does the bucket policy allow) this operation on this key?

If every gate passes, S3 performs the operation. Otherwise `403`.

```mermaid
sequenceDiagram
    autonumber
    participant Signer as App / Signer (holds secret key)
    participant Holder as Client (no AWS creds)
    participant S3 as S3

    Note over Signer: Build canonical request,<br/>derive signing key,<br/>compute HMAC (offline, no API call)
    Signer-->>Holder: Pre-signed URL (signature in query string)
    Holder->>S3: GET/PUT object URL incl. X-Amz-Signature
    Note over S3: Look up Access Key ID -> secret,<br/>rebuild canonical request,<br/>recompute HMAC, compare
    Note over S3: Check X-Amz-Date + Expires,<br/>then signer's IAM + bucket policy
    S3-->>Holder: 200 + object bytes (or 403)
```

### What the signature does and does not protect

Because the signature is computed over the canonical request, **everything in the signed portion is tamper-proof**:

- Change the object key, method, region, or expiry and the recomputed signature will not match.
- The expiry is *inside* the signed string, so a holder cannot extend the window.

What is *not* protected is anything not in `SignedHeaders`. For browser uploads you often sign extra constraints (`Content-Type`, `x-amz-acl`, content-length range via a POST policy) precisely so the client cannot change them. The staff question is the same one from request signing in general:

```text
What exactly is bound into the signature, and what remains mutable?
```

## Consequences That Fall Out Of Statelessness

- **Inherits the signer's permissions.** The URL can do whatever the signing principal could do for that operation — no more, no less. Sign with a narrowly scoped role, never long-lived admin/root keys. A pre-signed URL signed by an admin is an admin-powerful URL.
- **You cannot revoke one URL.** There is no record of it to delete. To kill an outstanding URL early you must invalidate the *signer*: disable/rotate the access key, change the IAM policy, or add a bucket-policy `Deny`. All of those nuke **every** URL that key signed, not just the one you regret.
- **Bounded lifetime.** SigV4 caps `X-Amz-Expires` at 7 days. With temporary STS credentials the URL also dies when the underlying session token expires — whichever comes first. So a "7-day" URL signed with a 1-hour STS token really lasts 1 hour.
- **Clock matters.** Verification compares timestamps, so large clock skew between signer and S3 can cause valid-looking URLs to be rejected or accepted slightly off-window.

## The Other Design: Stateful Tokens (OCI PARs)

OCI does the opposite of S3. Creating a PAR is an **API call**: OCI generates a random opaque secret, **stores it server-side** with its policy (target object or bucket, read/write, expiry), and returns a URL containing that secret — shown to you exactly once.

Validation is a **lookup**, not a recomputation. The payoff is the thing S3 cannot do:

```text
You can list PARs and delete one to revoke it instantly.
```

The cost is server-side state you have to manage and store. Azure SAS sits in the middle: it is HMAC-signed and stateless like S3, but you can optionally bind a SAS to a server-side **stored access policy**, which gives you a revocation handle without per-token storage.

## Tradeoffs

| | S3 pre-signed URL | OCI PAR | Azure SAS |
| --- | --- | --- | --- |
| Mechanism | Embedded HMAC, recomputed | Opaque token, looked up | HMAC (optionally + stored policy) |
| Server state per URL | None | Yes | None (policy optional) |
| Revoke a single one | No (rotate key / policy) | Yes (delete it) | No / Yes with stored policy |
| Cost to mint | Free, offline | API call + storage | Free, offline |
| Runs under | Signer's IAM permissions | The PAR's stored policy | Signing key's permissions |
| Max lifetime | 7 days (or STS token life) | Set at creation | Set at signing (key lifetime) |

The decision rule:

```text
Need to mint cheaply at huge volume, never need single-URL revocation?  -> stateless signature (S3 / SAS).
Need per-grant revocation and an auditable list of outstanding grants?   -> stateful token (OCI PAR / Azure stored-policy SAS).
```

## Interview Framing

If asked "how do pre-signed URLs work," hit these beats in order:

1. **Problem:** delegate access to one object without sharing credentials or proxying bytes.
2. **Mechanism:** the request is canonicalized and HMAC-signed with the signer's secret key; the signature rides in the query string.
3. **Verification:** S3 recomputes the same HMAC and compares — **stateless**, no stored registry of URLs.
4. **Scope:** the signature binds method + key + expiry, so it is tamper-proof; the URL runs under the **signer's** IAM permissions.
5. **Limits:** time-bounded (max 7 days), and **not individually revocable** because there is nothing stored to delete.
6. **Contrast:** name OCI PARs / Azure stored-policy SAS as the stateful alternative that buys per-grant revocation at the cost of server-side state.

The crisp one-liner that signals depth:

> A pre-signed URL is a stateless, HMAC-signed, self-contained authorization for a single request — so it scales to mint and is tamper-proof, but it cannot be revoked individually and it carries the signer's permissions.

Common follow-ups and the honest answers:

- *"How do you revoke one early?"* You cannot, directly. Keep lifetimes short; to force-revoke, rotate the signing key or add a bucket-policy deny (affects all URLs from that key). If you truly need per-URL revocation, use a stateful design or proxy through your service.
- *"Why not just proxy downloads through your API?"* You can, and you get full control and revocation — but you pay bandwidth, latency, and become a throughput bottleneck. Pre-signed URLs offload bytes to the store.
- *"Is the object encrypted by the URL?"* No. The URL authorizes a request. Encryption (TLS in transit, SSE at rest) is orthogonal.
- *"Who can use a leaked URL?"* Anyone — it is a bearer credential until it expires. Treat the URL itself as a secret; never put it where logs, referrers, or browser history capture it.

## Practice Prompts

1. Walk through, field by field, what a client could tamper with in a pre-signed `GET` URL and why each attempt fails. Then name the one thing that is *not* protected by default.
2. A teammate signs upload URLs with the account root access key, valid for 7 days. List every thing wrong with that and give the corrected design.
3. Design "share this file, revocable at any time, link expires in 24h" on S3, which has no per-URL revocation. What do you add?
4. You hand out a 7-day pre-signed URL but it stops working after 1 hour. Give the most likely cause.
5. Contrast the failure/recovery story of a stateless pre-signed URL versus a stateful OCI PAR when a single shared link leaks publicly.
6. When is proxying bytes through your own service the *right* call over a pre-signed URL? Name two concrete triggers.
