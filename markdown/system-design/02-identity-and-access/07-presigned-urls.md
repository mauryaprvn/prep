# Pre-Signed URLs

A user wants to upload a 2 GB video. The design you write first routes the bytes through your own API: the client `POST`s the file to you, you authenticate them, you check they are allowed to write to that album, and you stream the bytes onward to the bucket.

That design works until it meets volume. Every byte now arrives at your service and leaves it again, so you pay for the transfer twice and you hold a server busy for the length of the upload. If the API sits behind API Gateway you cannot even accept the request, because the payload limit there is 10 MB. You have put yourself in the middle of a data path that the object store was built to serve directly, and the only thing you actually contribute is the decision about who is allowed to do what.

The way out is to keep the decision and give up the bytes. Your service signs a request that the client then sends to the store on its own, with no AWS credentials of its own and no SDK. This note is about how that signature is built, what the store does with it when the request lands, and the two things the design cannot do: bound the upload, and take one link back.

It assumes [API Keys and Request Signing](04-api-keys-and-request-signing.md), which teaches the canonical request and the HMAC over it. The new idea here is handing that signed request to someone else.

## 1. The alternatives to signing a URL

Three cheaper designs come up before this one, and each fails in a specific way.

**Make the object public.** Correct for a logo, wrong for anything with an audience. A public object has no expiry, no audience, and no way to tell who read it.

**Give the client your access key.** The key is not scoped to one object or one operation. The client can list the bucket, write anywhere the key allows, and keep doing it after they have finished with the one file you cared about.

**Give the client temporary credentials.** This one is a genuine alternative. You call `sts:AssumeRole` with a session policy that permits exactly `s3:GetObject` on one key, and hand the client the three fields it returns. The client signs its own requests. It falls short for the common case for practical reasons rather than security ones: the client now needs a SigV4-capable SDK, you have to transport three fields instead of one string, the minimum session duration is 15 minutes, and none of it fits in an `<img src>` or a `curl` command you paste into a chat window. Temporary credentials are the right answer when the client will make many different calls over a session, such as a mobile app syncing a folder. For one object and one operation, they are more machinery than the job needs.

For one object you want a single string that a browser can follow, that expires, and that carries its own proof that you authorized it.

## 2. Moving the signature into the URL

You already know how a signed API request works: the client builds a canonical form of the request, computes an HMAC over it with the shared secret, and sends the result in the `Authorization` header. The store rebuilds the same canonical form and recomputes the same HMAC.

A pre-signed URL changes two things about that. The signature travels in the query string instead of a header, because a query string is all a URL has. And the party that signs is not the party that sends. You sign a request you are never going to make, and hand it to someone who could not have signed it.

![Proxying every byte through your service, compared with handing the client a signed URL](assets/presigned-urls/01-proxy-vs-presigned.svg)

In the right-hand panel your API authenticates the user, decides whether the operation is allowed, and signs. The bytes go straight between the client and the store. Your fleet is sized for signing requests, which are small and fast, rather than for the file sizes your users choose.

If the client holds no credentials, and your API never talks to S3 during any of this, what in the request convinces S3 to serve it?

## 3. What travels in the query string

A pre-signed URL is the ordinary object URL with a set of `X-Amz-*` parameters appended. Together they state which request is being authorized and carry the proof that it was.

![The parameters in a pre-signed URL and what each one fixes](assets/presigned-urls/02-url-anatomy.svg)

Read the fields as two groups. Everything except `X-Amz-Signature` describes the request: the host and path pick the bucket and key, `X-Amz-Credential` names the access key ID and the date, region and service the signing key was scoped to, `X-Amz-Date` is the instant the signature was made, `X-Amz-Expires` is how many seconds after that instant the request stays valid, and `X-Amz-SignedHeaders` lists the headers folded into the signature. `X-Amz-Signature` is the HMAC computed over all of it.

The distinction between a signed field and an unsigned one is the security boundary, the same one the API-key note draws. A signed field cannot be changed by the holder, because changing it changes the recomputed HMAC. The method is signed, so a URL for `GET` will not serve a `DELETE`. The key is signed, so a URL for `reports/q2.pdf` will not fetch `reports/q3.pdf`. `X-Amz-Expires` is signed, so the holder cannot extend their own window.

Anything not in that list stays mutable. With `X-Amz-SignedHeaders=host`, which is the default a presign call produces, every other header is the holder's to choose. That is harmless on a download and it matters a great deal on an upload, which section 8 comes back to.

> [!NOTE]
> A URL signed with temporary credentials carries one more parameter, `X-Amz-Security-Token`. Its presence is the fastest way to diagnose the expiry bug in section 7.

## 4. Deriving the signing key, with no network call

The signature is produced entirely on the signing machine. There is no call to AWS when you pre-sign, which is why a presign is cheap enough to do per page view and works on a host with no outbound network.

![The HMAC chain that derives the signing key, and the canonical request it signs](assets/presigned-urls/04-signing-key-derivation.svg)

The chain in the figure takes the secret access key through four HMACs, adding the date, the region, the service name and the literal `aws4_request`. The result, `kSigning`, is usable only for that date, region and service. If it leaked, it would not sign anything for DynamoDB or for yesterday. Each step is an HMAC of the label under the previous key, so the chain is four cheap hashes, not four round trips.

The bytes that get signed:

```text
CanonicalRequest =
  "GET"                            + "\n" +   # the method, signed
  "/reports/q2.pdf"                + "\n" +   # the key, signed
  CanonicalQuery                   + "\n" +   # the X-Amz-* params, sorted, minus the signature
  "host:my-bucket.s3.amazonaws.com\n" + "\n" +
  "host"                           + "\n" +   # SignedHeaders
  "UNSIGNED-PAYLOAD"                          # the body is not hashed

StringToSign =
  "AWS4-HMAC-SHA256"                     + "\n" +
  "20260615T140913Z"                     + "\n" +
  "20260615/us-east-1/s3/aws4_request"   + "\n" +
  HEX(SHA256(CanonicalRequest))

Signature = HEX(HMAC-SHA256(kSigning, StringToSign))
```

The last line of the canonical request deserves attention now, because it is easy to read past. A header-signed API request hashes the body and binds that hash into the signature. A pre-signed URL cannot, because at signing time the body does not exist yet: you are signing a `PUT` whose content the client has not chosen. So S3 accepts the literal `UNSIGNED-PAYLOAD` in that position. The signature therefore proves that someone with the secret authorized a `PUT` to this key before this instant. It proves nothing about what gets written.

## 5. Verification by recomputation

The request arrives at S3 with no credentials attached beyond what is in the URL. S3 reads the access key ID out of `X-Amz-Credential`, looks up the matching secret (it holds the same secret), rebuilds the canonical request from the HTTP request in front of it, derives the same signing key for that date, region and service, and recomputes the HMAC. If the result equals `X-Amz-Signature`, the request is the one that was authorized and nothing signed has been altered.

![Signing offline on one side, verifying by recomputing the same HMAC on the other](assets/presigned-urls/03-sign-verify-flow.svg)

There is no lookup of the URL anywhere in that sequence. S3 keeps no record that you created it. The only state involved is the secret, which both sides already had.

A matching signature is authentication, not authorization. Two more gates follow, in this order:

1. **Is the request inside its window?** S3 compares its own clock against `X-Amz-Date` plus `X-Amz-Expires`.
2. **Can the signer still do this?** S3 evaluates IAM and the bucket policy for the principal whose access key signed the URL, against this exact operation on this exact key.

Gate 2 is evaluated when the request lands, not when the URL was signed, and that fact does most of the work in the rest of this note. A permission you remove after signing does take effect. A link you want back individually does not, because nothing distinguishes one URL from another at the point where the decision is made.

> [!IMPORTANT]
> Three independent gates, all of which must pass: the signature matches, the clock is inside the window, and the signer's policy still allows the operation. A `403` tells you one of them failed and does not tell you which.

<details><summary>Check yourself: a holder changes <code>X-Amz-Expires=900</code> to <code>X-Amz-Expires=604800</code> in a URL you signed. What happens, and why?</summary>
The request is rejected with `403`. `X-Amz-Expires` is part of the canonical query string, so it is one of the inputs to the HMAC. S3 rebuilds the canonical request from the parameters it received, which now contain `604800`, computes the HMAC over that, and gets a value that does not equal the `X-Amz-Signature` the holder left untouched. Extending the window would require re-signing, which requires the secret.</details>

<details><summary>Check yourself: you sign a download URL for <code>reports/q2.pdf</code> and, a minute later, delete the IAM policy statement that allowed it. Does the URL still work?</summary>
No. The signature still verifies and the clock is still inside the window, but gate 2 runs at request time against the signer's current policy, which no longer permits `s3:GetObject` on that key. This is the lever behind every revocation technique in section 10, and also the reason those techniques are blunt: the policy change hits every URL that principal signed, not the one you meant.</details>

## 6. The URL carries the signer's permissions

A pre-signed URL has no permissions of its own. It can do, for that one operation, whatever the signing principal could do. There is no smaller grant attached to the string.

The consequence is direct. Sign with an administrator key and you have minted an administrator-powered URL and put it in a browser's address bar, where it will land in history, in a `Referer` header, and in whatever logs sit between. The URL is a bearer credential: anyone who has the string has the access, until it expires.

So scope the signer, not the URL. In practice that means a role whose policy permits one action on one prefix, assumed by the service that does the signing:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": "s3:PutObject",
    "Resource": "arn:aws:s3:::uploads-prod/incoming/*"
  }]
}
```

If one service signs several kinds of URL, give it one role per kind rather than one role that is the union. A role that can both read the finished renders and write the raw uploads will eventually sign a read URL that could have written, because the signer is a single principal and the URL inherits all of it.

You can narrow further at signing time with a session policy on `sts:AssumeRole`, which intersects with the role's policy for that session. This is worth the extra call when the object key comes from user input and you want the signing principal itself bounded to that one key, so that a bug in your key construction cannot produce a URL for someone else's object.

The signer's permissions cannot shrink the signature's reach below one operation on one key. That part is fixed by what you signed, which is also what makes the next section's limit unavoidable.

## 7. Expiry, and the clock that actually ends the window

`X-Amz-Expires` accepts between 1 second and 604800 seconds, which is 7 days. That ceiling comes from SigV4 itself: the derived signing key is scoped to a date and is valid for at most seven days.

Something else usually ends the window first. If you signed with temporary credentials, the URL also dies when those credentials expire, and that happens first almost every time:

```text
effective lifetime = min(X-Amz-Expires, remaining life of the signing credentials)

signed on EC2 with an instance profile   -> credentials rotate in hours
signed in Lambda with the execution role -> credentials live for the session
signed with GetSessionToken / AssumeRole -> 15 min to 12 h, whatever you asked for
signed with a long-lived IAM user key    -> the 7-day cap is the only limit
```

A URL requested with `X-Amz-Expires=604800` from inside a Lambda function stops working in about an hour. Nothing is broken, and the error is the same `403` as a tampered signature, so the error points nowhere near the cause. Check whether the URL contains `X-Amz-Security-Token`. If it does, temporary credentials signed it, and the credential lifetime is your real ceiling. If you need a URL that genuinely lives for days, you need a long-lived key to sign it, with the handling that implies.

There is pressure in the other direction. Short windows are the main defence you have against a leaked link, because you cannot withdraw a single link once it is out (section 10). Minutes are right for a download the user is about to click. Days are a decision you should be able to justify.

You can enforce that centrally rather than trusting every caller to pass a sane `X-Amz-Expires`. The bucket policy condition key `s3:signatureAge` is the age of the signature in milliseconds at the time of the request, and a `NumericGreaterThan` on it denies requests signed longer ago than you allow:

```json
{
  "Effect": "Deny",
  "Principal": "*",
  "Action": "s3:GetObject",
  "Resource": "arn:aws:s3:::reports-prod/*",
  "Condition": {
    "NumericGreaterThan": {"s3:signatureAge": 900000}
  }
}
```

That caps every pre-signed `GET` on the bucket at 15 minutes regardless of what the signer asked for. The condition can only shorten a window, never extend one; the most restrictive of the expiry and the policy wins. AWS's own guidance is to stay above roughly two minutes, because clock skew between the signer and S3 plus ordinary network latency will start denying legitimate requests below that.

## 8. Bounding an upload the signature does not bind

Downloads are the easy direction. The signature fixes the key, so a holder gets that object or a `403`.

Uploads are where `UNSIGNED-PAYLOAD` from section 4 starts to matter. A pre-signed `PUT` with `X-Amz-SignedHeaders=host` authorizes a write to one key by anyone holding the string, with a body of any size and any content type. You signed the destination. You did not sign what arrives. Sign an avatar upload URL for a browser and someone will eventually find out they can write four gigabytes of anything to it.

Three ways to put bounds back, in increasing order of what they can express.

**Sign more headers.** Add `Content-Type` and `Content-Length` to the signed headers at presign time and the client must send exactly those values or verification fails. This binds the type and an exact byte count, which is usable when your own backend knows the size in advance, and useless for a browser picking a file. Content-addressed uploads can go further and sign `x-amz-checksum-sha256`, which binds the body itself: the client must upload exactly the bytes you already hashed.

**Use a POST policy for browser uploads.** The browser-based `POST` form is signed like a pre-signed URL, except that you sign a policy document of conditions rather than a single request. It supports `content-length-range`, which a `PUT` URL cannot express:

```json
{
  "expiration": "2026-06-15T15:09:13Z",
  "conditions": [
    {"bucket": "uploads-prod"},
    ["starts-with", "$key", "incoming/user-42/"],
    {"acl": "private"},
    ["starts-with", "$Content-Type", "image/"],
    ["content-length-range", 1024, 5242880]
  ]
}
```

S3 enforces every condition in that list before it stores anything. The upload is confined to one prefix, to image types, and to between 1 KB and 5 MB. This is the correct default for untrusted browser uploads, and it is the piece most teams skip.

**Presign each part of a multipart upload.** Past a few hundred megabytes, one `PUT` is a bad shape: a failure at 90% repeats everything. Start the multipart upload from your backend, presign one URL per `UploadPart`, let the client upload parts in parallel and retry individually, then have your backend complete the upload. Your service stays out of the data path and keeps the two decision points, which is also where you check the assembled object before anything downstream treats it as real.

Whichever you use, treat the stored object as untrusted input. The conditions bound the size and the declared type; they do not tell you the bytes are an image. Validate server-side on the upload event.

## 9. Storing the grant instead of recomputing it

Everything so far follows from one choice: the store keeps no record of the URL. Oracle's **pre-authenticated request** makes the opposite choice, and the differences all come from that.

Creating a PAR is an API call. Object Storage generates an opaque random token, stores it with the access type and the target you asked for, and returns a URL containing that token. Validation is a lookup of the token in that store. There is no signature to recompute, because the proof is the token's existence.

![Recomputing an embedded signature, compared with looking up a stored token](assets/presigned-urls/05-stateless-vs-stateful.svg)

The stored record gives you the handle the S3 design cannot have. You can list the outstanding PARs on a bucket, see when each expires, and delete one. Deleting it stops that single grant and nothing else. The costs are the ones you would expect: creation is an API call rather than local arithmetic, the record is state Oracle manages on your behalf, and the URL is returned only at creation time and cannot be retrieved or edited afterwards.

A PAR is not a free-standing capability either. Oracle checks the creator's permissions on every use, so a PAR also stops working if the creating user is deleted or loses the relevant access. The effective authority is the intersection of the stored access type and what the creator can do right now, which makes a PAR narrower than the S3 case rather than broader: the stored record can only restrict what the creator's permissions already allow.

Azure sits between the two. A SAS token is HMAC-signed and stateless like a pre-signed URL, so minting one is local and free. A service SAS can optionally name a **stored access policy** on the container, which holds the permissions and expiry server-side; the token carries only the policy's identifier. Change or delete that policy and every SAS bound to it stops working at once. That gives you a revocation handle for one stored record per policy rather than one per token, which is the right trade when links fall into a handful of classes. A user delegation SAS, signed with a key from Entra ID rather than the account key, is capped at seven days like SigV4 and is revoked by revoking the delegation key.

## 10. Choosing, and what revocation costs in each

Use the stateless signature by default. For the normal shape of this problem, a download link a user is about to click or an upload slot a browser is about to fill, S3 pre-signed URLs or a plain Azure SAS are free to mint, need no round trip, and keep no state for you to operate.

Move to a stored grant when a link outlives the click. A share link in an email, a report handed to an auditor, a long-lived integration endpoint: these are grants someone will eventually ask you to withdraw, and "we rotate the key" is not an answer when the key signs everything else too.

| | S3 pre-signed URL | OCI PAR | Azure SAS |
| --- | --- | --- | --- |
| Proof | HMAC in the query string | opaque stored token | HMAC in the query string |
| Validation | recompute and compare | look the token up | recompute and compare |
| Per-grant state | none | one record per PAR | none, or one stored access policy |
| Cost to create | local arithmetic | API call | local arithmetic |
| Revoke one grant | no | yes, delete it | only through a stored access policy |
| Authority | the signer's permissions, at request time | stored access type, intersected with the creator's current permissions | the signing key's, or the stored policy's |
| Maximum lifetime | 7 days, or the signing credentials' remaining life | set at creation | set at signing; 7 days for a user delegation SAS |

If you need per-link revocation on S3, you add the state yourself rather than getting it from the store. Keep a table of issued links and serve the redirect from your own endpoint: the client fetches `https://api.example.com/d/<opaque-id>`, your handler looks the id up, checks it has not been withdrawn, and only then signs a short-lived URL and returns a `302`. You are back to one lookup per download, which is cheap, and you stay out of the byte path, which was the point. The pre-signed URL that your endpoint mints lives for a minute, so the withdrawal window is a minute wide rather than a week.

<details><summary>Check yourself: a customer asks you to make a share link stop working immediately. The link is a 7-day pre-signed URL. What are your options, and what does each break?</summary>
Three, none of them surgical. Rotate or disable the access key that signed it, which kills every URL that key signed. Tighten the signer's IAM policy or add a bucket-policy `Deny`, which also hits every URL from that principal for the matching resources, though you can narrow the `Deny` to the one object key if only that object is affected. Or delete or move the object, which breaks the link and every other reference to it. The real fix is the indirection above, applied before the next customer asks.</details>

## Incidents

### A seven-day URL stops working after about an hour

Signal: `403` on URLs that worked when they were issued; the gap between issue and failure matches a credential lifetime rather than `X-Amz-Expires`.

<details><summary>Cause and fix</summary>The URL was signed with temporary credentials, so its real lifetime is the shorter of `X-Amz-Expires` and the remaining life of those credentials, as section 7 describes. Confirm it by looking for `X-Amz-Security-Token` in the URL. Either shorten the advertised expiry to something the credentials outlive and re-sign on demand, or sign with a long-lived key held by a narrowly scoped principal.</details>

### Rotating one key breaks every outstanding link

Signal: a routine key rotation, then `403` on every download link across the product at once.

<details><summary>Cause and fix</summary>Verification recomputes the HMAC from the secret named in `X-Amz-Credential` (section 5), so retiring that secret invalidates every URL it ever signed. There is no per-URL state to migrate. Keep windows short enough that rotation has a bounded blast radius, sign with a principal dedicated to one kind of URL, and overlap the old and new keys for at least one maximum window before disabling the old one.</details>

### An avatar upload slot receives a four-gigabyte file

Signal: unexpected storage growth or egress on an uploads bucket; objects whose size or type does not match what the form was for.

<details><summary>Cause and fix</summary>A pre-signed `PUT` signs `UNSIGNED-PAYLOAD` and, by default, only the `host` header, so the body is unbounded (sections 4 and 8). Replace the `PUT` URL with a POST policy carrying `content-length-range` and a `starts-with` condition on `Content-Type`, and validate the object server-side on the upload event.</details>

### A share link appears in a third party's access logs

Signal: downloads from addresses you do not recognize, inside the validity window, authenticated correctly.

<details><summary>Cause and fix</summary>The URL is a bearer credential (section 6). The signature covers the request and identifies nobody, so any copy of the string works until the window closes. It leaks through browser history, `Referer` headers, chat previews that fetch link metadata, and your own application logs. Shorten windows to minutes, redact query strings in logs, and put the indirection from section 10 in front of links that are meant to be shareable, so a leak is revocable.</details>

### URLs work in staging and fail in production

Signal: the same signing code, `403` only in production, failures clustered on particular hosts or particular times.

<details><summary>Cause and fix</summary>Two candidates, both in section 7. Either production has an `s3:signatureAge` condition on the bucket that is shorter than the expiry the caller asks for, in which case the most restrictive limit wins and the policy denies the request. Or the signing host's clock has drifted, which moves `X-Amz-Date` relative to S3's clock and shrinks or eliminates the window; check NTP on the signers, and keep any `signatureAge` cap above about two minutes.</details>

## What this does not solve

**Per-link revocation.** Covered above, and the sharpest limit. S3 and a plain SAS have no record to delete. You get coarse revocation by invalidating the signer, or per-link revocation by holding the state yourself.

**Confidentiality of the link.** The URL is the credential. Anyone who obtains it has the access for the rest of the window, with no second factor and no binding to a client, address or session. You can narrow this with signed conditions such as `aws:SourceIp` in the bucket policy, at the cost of breaking mobile clients that change networks.

**Any statement about the content.** The signature authorizes a request. Encryption in transit is TLS, encryption at rest is SSE, and whether the uploaded bytes are what the content type claims is your validation step.

**Per-link audit.** CloudTrail data events record the operation and the access key that signed it. They do not record which URL was used, because S3 never knew there was a URL. If you need to know which share link was used, the indirection endpoint is where that log entry comes from.

**Download limits.** There is no "valid for one use" or "valid for three downloads" in a stateless signature. Counting requires state, which means either a stored-grant model or your own endpoint.

**Fail-open or fail-closed.** Every gate fails closed: a signature that does not match, a window that has passed, a policy that no longer allows the operation all produce `403`. The thing that fails open is a window you set too long, because nothing re-checks the grant until it expires.

## Interview Use

| Question | A good answer | What a staff answer adds |
| --- | --- | --- |
| How do you let a user upload a large file without proxying it? | Sign a URL for the exact `PUT` with a short expiry and return it; the client uploads directly to the store. | Names the payload limit that kills the proxy design, chooses a POST policy over a `PUT` URL for browser uploads so size and type are bounded, and presigns per part above a few hundred megabytes. |
| What does the store do when the request arrives? | It recomputes the HMAC over the canonical request and compares it to the signature in the URL. | Separates the three gates, and notes that the permission check happens at request time against the signer's current policy, which is what makes coarse revocation possible at all. |
| Can you revoke one pre-signed URL? | No. You rotate the key or change the policy, which affects every URL that principal signed. | Explains that there is nothing stored to delete, then gives the indirection design that restores per-link revocation for the cost of one lookup, and contrasts OCI PARs and stored-policy SAS as the models that have the handle built in. |
| What permissions does the URL have? | The signing principal's, for that one operation. | Scopes the signer to one action on one prefix, uses a session policy when the key comes from user input, and explains why a role that is the union of several uses eventually signs something it should not have. |
| How long does a pre-signed URL last? | Up to seven days, set by `X-Amz-Expires`. | Gives the real ceiling as the minimum of that and the signing credentials' remaining life, identifies it from `X-Amz-Security-Token`, and caps windows centrally with `s3:signatureAge` rather than trusting callers. |

Where this shows up: file-sharing and upload flows, media pipelines where a worker needs one object, data exports handed to a customer, and any design where you are asked to keep a service out of the data path.

Mistakes that cost points: signing with the account root or an administrator key; a seven-day default expiry with no justification; a pre-signed `PUT` offered to a browser with no size bound; claiming you can revoke a single URL; and describing the URL as encrypted or as carrying its own permissions.

## Quick Reference

```text
the problem
  proxying bytes costs transfer twice, a server for the length of the upload,
  and runs into payload limits (10 MB at API Gateway)
  you want to keep the decision and give up the bytes

the mechanism
  canonical request -> StringToSign -> HMAC with a date/region/service-scoped key
  signature rides in the query string, not the Authorization header
  signing is local arithmetic: no AWS call, no state, millions per second

verification: three gates, all must pass, all fail closed
  1. recomputed HMAC == X-Amz-Signature     (authenticity, no lookup)
  2. now < X-Amz-Date + X-Amz-Expires       (the window)
  3. signer's IAM + bucket policy allow it  (evaluated NOW, not at signing)

signed vs unsigned
  signed   method, key, expiry, listed headers   immutable to the holder
  unsigned everything else, and the body         the holder's choice
  UNSIGNED-PAYLOAD is why a PUT URL cannot bound an upload

lifetime
  X-Amz-Expires: 1 s .. 604800 s (7 days)
  real lifetime = min(that, remaining life of the signing credentials)
  X-Amz-Security-Token in the URL -> temporary creds -> hours, not days
  s3:signatureAge in the bucket policy caps it centrally; keep it above ~2 min

bounding an upload
  known size, server-to-server   sign Content-Length / Content-Type / checksum
  browser, unknown size          POST policy with content-length-range
  very large                     presign each UploadPart, complete server-side

revocation
  one URL        not possible statelessly
  all from a key rotate or disable it
  by resource    bucket-policy Deny
  per link       your own redirect endpoint + a table, signing 60-second URLs
  built in       OCI PAR (delete the token), Azure stored access policy

authority
  the URL has none of its own: it is the signer's permissions for one operation
  sign with a role scoped to one action on one prefix, never with root
```

## Related Notes

- [API Keys and Request Signing](04-api-keys-and-request-signing.md): the canonical request and the HMAC over it, in the header case.
- [Public-Key Cryptography](01-public-key-cryptography.md): HMAC, and why a keyed hash proves possession of a secret.
- [Sessions and JWTs](04-sessions-and-jwts.md): the same stateless-versus-stored-state choice, for identity instead of one request.
- [OCI Go SDK Request Signing](08-oci-go-sdk-request-signing.md): the signing path on the other cloud, including how its principals get their keys.
