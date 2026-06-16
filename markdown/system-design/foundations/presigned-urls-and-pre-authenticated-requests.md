# Pre-Signed URLs And Pre-Authenticated Requests

> A pre-signed URL is an ordinary HTTP request that someone with credentials has **pre-authorized**, by attaching a cryptographic proof to the URL itself. The holder needs no credentials of their own — they just make the request.

This note is the storage-flavored sequel to [Public-Key Cryptography, API Keys, Sessions, JWTs, And SSO](public-key-cryptography-api-keys-session-auth.md). That note introduces HMAC request signing in the abstract. A pre-signed URL is the most widely deployed application of exactly that idea, so we pick the story up from there and follow one object all the way through.

We will keep returning to one question: **what does the store actually have to remember to let this request through?** The answer — for S3, *nothing* — is the whole point, and it explains every quirk that follows.

## The Journey

```text
the upload problem  ->  hand out a URL instead  ->  what's inside that URL
   ->  where the proof comes from  ->  how the store checks it
   ->  the punchline: it stored nothing  ->  the three consequences
   ->  the other design (stateful tokens)  ->  when to pick which
```

## Start With A 2 GB Upload

A user wants to upload a 2 GB video. The obvious design routes the bytes through your API: the client `POST`s to you, you check who they are, you stream the bytes onward to the bucket.

It works, and then it doesn't. Every byte now crosses your servers — inbound from the client, outbound to the store — so you pay the bandwidth twice, you add a hop of latency, and your upload throughput is capped by how many API boxes you are willing to run. You have inserted yourself into the middle of a data path that the object store was already built to handle.

So the real question becomes: can the client talk to the store **directly**, while you stay the authority on *who is allowed to do what*?

## Hand Out A URL Instead

That is what a pre-signed URL buys you. Your service stops carrying bytes and starts handing out **pre-authorized URLs**. The client takes the URL straight to the store; you are out of the data path entirely.

![Proxy every byte versus handing out a pre-signed URL](assets/presigned-urls-and-pre-authenticated-requests/01-proxy-vs-presigned.svg)

The catch is the obvious one: if the client talks to S3 directly and the client has no AWS credentials, **how does S3 know the request is allowed?** The answer is hiding in the URL.

## What's Inside The URL

A pre-signed URL is your normal object URL plus a handful of `X-Amz-*` query parameters. Together they describe the request being authorized *and* carry the proof that it was authorized.

![Anatomy of a pre-signed URL: credential scope, date, expiry, signed headers, signature](assets/presigned-urls-and-pre-authenticated-requests/02-url-anatomy.svg)

The piece that matters most is the last one, `X-Amz-Signature`. Everything else — the bucket, the key, the expiry, the signed headers — is the *input*; the signature is a fingerprint computed over all of it. Tamper with any signed field and the fingerprint stops matching. So the natural next question is: where does that fingerprint come from, and who can make one?

## Where The Proof Comes From

Only someone holding the **Secret Access Key** can produce the signature, and they produce it **entirely offline** — there is no call to AWS when you pre-sign. The SDK derives a short-lived *signing key* by chaining HMACs (which scopes the key to a date, region, and service), then signs a canonicalized form of the request with it.

![Signing-key derivation chain and the canonical request being signed](assets/presigned-urls-and-pre-authenticated-requests/04-signing-key-derivation.svg)

In exact bytes, the inputs look like this:

```text
CanonicalRequest =
  HTTPMethod   + "\n" +   # GET, PUT, ...
  CanonicalURI + "\n" +   # /reports/q2.pdf
  CanonicalQuery + "\n" + # the X-Amz-* params, sorted, minus the signature
  CanonicalHeaders + "\n" +
  SignedHeaders + "\n" +  # host
  "UNSIGNED-PAYLOAD"      # the body is not hashed for presigned URLs

StringToSign =
  "AWS4-HMAC-SHA256" + "\n" +
  "20260615T140913Z" + "\n" +
  "20260615/us-east-1/s3/aws4_request" + "\n" +
  HEX(SHA256(CanonicalRequest))

Signature = HEX(HMAC-SHA256(kSigning, StringToSign))
```

Because signing is just local math over a secret, you can mint millions of URLs per second, for free, even on a machine that is offline. That is a direct consequence of the design, not an optimization.

## The Client Just Calls It

There is almost nothing to say about the holder's side, and that is the feature. They issue a plain `GET` (download) or `PUT` (upload) to the URL — a browser `<img>` tag, an `<input type=file>` upload, a one-line `curl`. No SDK, no credentials. All the intelligence already happened at signing time.

## How The Store Checks It

When the request lands, S3 does **not** look the URL up anywhere. It reads the Access Key ID out of the credential, fetches the matching secret key (AWS holds it too), rebuilds the exact same canonical request from the incoming HTTP request, and **recomputes the same HMAC**. If its result equals the `X-Amz-Signature` in the URL, the request is authentic and untampered.

![Sign offline on the left, verify by recomputing the same HMAC on the right](assets/presigned-urls-and-pre-authenticated-requests/03-sign-verify-flow.svg)

Only after the signature matches does S3 check the rest: is `now` still inside `X-Amz-Date + X-Amz-Expires`, and does **the principal who signed it** still have IAM (and bucket-policy) permission for this exact operation? Pass all three gates and the bytes flow; fail any and you get a `403`.

## The Punchline: It Stored Nothing

Step back and notice what S3 *did not* do. It did not consult a table of issued URLs. There is no registry. The URL is self-contained, and verification is pure recomputation of a keyed hash:

```text
Session id    = opaque pointer to server-side state   (the store remembers)
JWT           = portable signed envelope of claims     (the verifier recomputes)
Pre-signed URL = portable signed envelope of ONE request (the store recomputes)
```

A pre-signed URL is to a single S3 request what a JWT is to identity claims. That statelessness is exactly why it scales so well — and, as we are about to see, it is also the source of its three sharpest limitations.

## Consequence 1: It Carries The Signer's Permissions

The URL can do whatever the **signing principal** could do for that operation — no more, no less. There is no separate, smaller permission attached to the URL. So if you sign with a long-lived admin or root key, you have just minted an admin-powerful URL and handed it to a browser.

The fix is a habit: sign with a narrowly scoped role that can do only the one thing the URL is for.

## Consequence 2: You Cannot Revoke Just One

Here is the one that surprises people. Because nothing about the URL was stored, there is nothing to delete to take it back. To kill an outstanding URL early you have to invalidate the *signer*: rotate or disable the access key, tighten the IAM policy, or add a bucket-policy `Deny`. Every one of those nukes **all** URLs that key ever signed, not just the one you regret.

If you need true per-link revocation, you either keep lifetimes short or you reach for a different design (coming up).

## Consequence 3: It Is Time-Bounded

SigV4 caps `X-Amz-Expires` at 7 days (604800 seconds). And there is a subtle trap: if you sign with **temporary STS credentials**, the URL also dies when the underlying session token expires — whichever comes first. So a "7-day" URL signed with a 1-hour STS token really lasts one hour. (This is the single most common "my pre-signed URL stopped working early" bug.)

## The Other Design: Store A Token Instead

Everything above assumes the S3 / Azure-SAS model: embed a signature, recompute it, store nothing. Oracle's **Pre-Authenticated Request** (the term the question often starts with) makes the opposite choice. Creating a PAR is an API call: the cloud generates a random opaque token, **stores it server-side** with its policy, and hands you a URL containing that token. Validation is a *lookup*, not a recomputation.

![Stateless recompute (S3) versus stateful token lookup (OCI PAR), and why revocation differs](assets/presigned-urls-and-pre-authenticated-requests/05-stateless-vs-stateful.svg)

That one change — store the token — is what gives OCI the thing S3 cannot do: you can list outstanding PARs and **delete one to revoke it instantly**. The price is server-side state to manage. Azure SAS sits in between: it is HMAC-signed and stateless like S3, but you can optionally bind it to a server-side **stored access policy** to get a revocation handle without per-token storage.

## When To Pick Which

| | S3 pre-signed URL | OCI PAR | Azure SAS |
| --- | --- | --- | --- |
| Mechanism | embedded HMAC, recomputed | opaque token, looked up | HMAC (optionally + stored policy) |
| Per-URL server state | none | yes | none (policy optional) |
| Revoke a single one | no (rotate key / policy) | yes (delete it) | no / yes with stored policy |
| Cost to mint | free, offline | API call + storage | free, offline |
| Runs under | signer's IAM permissions | the PAR's stored policy | signing key's permissions |
| Max lifetime | 7 days (or STS token life) | set at creation | set at signing |

```text
Mint cheaply at huge volume, never need single-URL revocation?   -> stateless signature (S3 / SAS).
Need per-grant revocation and a list of outstanding grants?       -> stateful token (OCI PAR / Azure stored-policy SAS).
```

## Interview Framing

Hit these beats in order and you sound like you have shipped this:

1. **Problem** — delegate access to one object without sharing credentials or proxying bytes.
2. **Mechanism** — canonicalize the request, HMAC-sign it with the signer's secret key, ride the signature in the query string.
3. **Verification** — the store recomputes the same HMAC and compares. *Stateless* — no registry of URLs.
4. **Scope** — the signature binds method + key + expiry, so it is tamper-proof; the URL runs under the **signer's** permissions.
5. **Limits** — time-bounded (max 7 days), and **not individually revocable** because there is nothing stored to delete.
6. **Contrast** — name OCI PARs / Azure stored-policy SAS as the stateful alternative that buys per-grant revocation at the cost of server-side state.

The one-liner that signals depth:

> A pre-signed URL is a stateless, HMAC-signed, self-contained authorization for a single request — cheap to mint and tamper-proof, but it cannot be revoked individually and it carries the signer's permissions.

Common follow-ups, answered honestly:

- *"Revoke one early?"* You cannot, directly. Keep lifetimes short; to force it, rotate the signing key or add a bucket-policy deny (hits all URLs from that key). For real per-link revocation, use a stateful design or proxy.
- *"Why not just proxy downloads?"* You can, and you get full control and revocation — but you pay bandwidth and latency and become the bottleneck. Pre-signed URLs offload bytes to the store.
- *"Is the object encrypted by the URL?"* No. The URL authorizes a request. Encryption (TLS in transit, SSE at rest) is a separate concern.
- *"Who can use a leaked URL?"* Anyone, until it expires — it is a bearer credential. Treat the URL itself as a secret; keep it out of logs, referrers, and browser history.

## Practice Prompts

1. Walk through, field by field, what a client could try to tamper with in a pre-signed `GET` URL and why each attempt fails. Then name the one thing that is *not* protected by default.
2. A teammate signs upload URLs with the account root key, valid for 7 days. List everything wrong with that and give the corrected design.
3. Design "share this file, revocable at any time, link expires in 24h" on S3 — which has no per-URL revocation. What do you add?
4. You hand out a 7-day pre-signed URL but it stops working after one hour. Give the most likely cause.
5. Contrast the failure and recovery story of a stateless pre-signed URL versus a stateful OCI PAR when a single shared link leaks publicly.
6. When is proxying bytes through your own service the *right* call over a pre-signed URL? Name two concrete triggers.
