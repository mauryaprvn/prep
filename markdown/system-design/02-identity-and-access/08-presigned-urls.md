# Pre-Signed URLs

A browser user wants to upload a 2 GB video to a private Amazon S3 bucket. A **bucket** is a named container of objects; an **object key** identifies one object inside it, such as `incoming/user-42/video-7.mp4`. The application backend must check that this user may upload to that destination.

If the browser sends the file through the backend, the backend receives 2 GB and sends 2 GB onward to S3. That consumes network capacity and keeps an upload connection open for the transfer. The bill depends on where the components run and their transfer pricing. The API must also support the upload's body size and duration.

A **pre-signed URL** lets the backend authorize the transfer while the browser sends the bytes directly to S3. The backend authenticates the application user, checks the destination, and uses its own AWS signing credentials to prepare a specific request with an expiry. It returns a URL containing the request's signature. The browser sends the request to that URL without receiving the backend's secret access key. [AWS presigned request overview](https://docs.aws.amazon.com/prescriptive-guidance/latest/presigned-url-best-practices/overview.html)

AWS Signature Version 4, or **SigV4**, uses a shared-secret calculation called **HMAC**: the same secret and the same message produce the same authentication code, while knowing the code does not reveal the secret needed to sign another message. The authenticated message is derived from a **canonical request**, an agreed representation of selected HTTP request fields. S3's authentication system verifies the keyed calculation against the request it receives. OCI API signing uses a different mechanism: a private key signs and a public key verifies. Both mechanisms depend on agreement about the exact signed fields; the secret material and verification steps differ.

The URL is a **bearer credential**: anyone holding it can attempt its signed operation. S3 checks the signature, validity window, and applicable permissions. The signature can fix the method, destination, expiry, and selected headers. Upload size and content need additional constraints, and a basic S3 pre-signed URL has no individual grant record to delete. Those choices follow after the basic request flow. This is an access-control mechanism; deciding which committed object version a read returns is a separate consistency question.

## 1. The alternatives to signing a URL

For the same private video upload, compare what authority reaches the browser and what the browser must do with it.

Public write access would let anyone upload to the permitted location without proving application identity. Public read access can suit a logo, but exposes a private video. Access logs can record requests; they do not make anonymous access identify the application user.

An AWS **access key ID** identifies a credential. Its **secret access key** produces HMACs. Sharing the backend's reusable credential pair lets the browser sign further requests allowed by that credential's policies, potentially beyond this video. The ID alone does not grant that ability. Policies can restrict credentials to an operation and object, but the backend's own credential is usually shared across more work and should stay there.

**Temporary credentials** are a valid choice when a client needs to sign multiple requests. One way to issue them is AWS Security Token Service (**STS**) `AssumeRole`:

1. An AWS Identity and Access Management (**IAM**) role defines permissions and who may obtain a session using them. A permitted backend asks STS for a role session, optionally adding a **session policy** that further restricts that session, for example to `s3:PutObject` on `incoming/user-42/video-7.mp4`.
2. STS returns an access key ID, secret access key, session token, and expiration. The session policy restricts the role's permissions; it cannot expand them.
3. The backend returns those temporary credentials to the client. A capable client uses its SDK to sign each upload request and sends the session token with it. This particular API accepts a session duration of at least 15 minutes. [STS AssumeRole](https://docs.aws.amazon.com/STS/latest/APIReference/API_AssumeRole.html)

A native backup client syncing many files can benefit from that session. For one browser upload, a pre-signed request supplies an already-computed signature, so the browser does not need AWS signing code or a signing secret. Uploads can still require specified HTTP headers, as the following sections explain.

## 2. Moving the signature into the URL

The backend signs the request; the browser sends it. SigV4 authentication information can travel in HTTP headers or in URL query parameters. Putting it in the URL lets the backend return a request the browser can send without computing a signature.

![A backend relays a 2 GB upload, compared with a backend that checks access and returns upload instructions while the browser sends the 2 GB directly to S3](assets/presigned-urls/01-proxy-vs-presigned.svg)

In the right-hand flow, the browser first makes a small authenticated application request asking to upload the video. The backend checks ownership of the destination, chooses `incoming/user-42/video-7.mp4`, and signs a `PUT` to that key. The response contains the URL, the method `PUT`, and any required headers, for example `Content-Type: video/mp4`.

Given those returned `instructions` and the selected `file`, the browser sends:

```javascript
const result = await fetch(instructions.url, {
  method: instructions.method,  // PUT, as signed by the backend
  headers: instructions.headers,
  body: file
});
if (!result.ok) throw new Error(`Upload failed: ${result.status}`);
```

The body contains the file bytes. Required headers must match what was signed. Pasting this upload URL into an address bar sends a `GET`, so it does not perform the signed `PUT`. A pre-signed download URL can use `GET` and work as a normal browser link.

For a browser upload from `https://app.example.com` to S3, configure bucket **cross-origin resource sharing (CORS)** to allow that application origin, `PUT`, and the requested headers. The browser checks those rules before this cross-origin request; S3 still separately evaluates the signed request's permissions. [S3 CORS](https://docs.aws.amazon.com/AmazonS3/latest/userguide/cors.html)

Signing this request requires no API call to register the URL with S3. The signature calculation is local once the backend has valid AWS credentials; obtaining or refreshing those credentials can require network calls. The browser receives a bearer URL, while the signing secret stays on the backend. Your application fleet handles authorization requests instead of relaying each file's bytes. The next section identifies the URL fields that S3 uses to verify the delegated request.

## 3. What travels in the query string

The upload URL targets the `uploads-prod` bucket and key `incoming/user-42/video-7.mp4`. Its `X-Amz-*` query parameters identify the signing credential, describe signature inputs, and carry the signature. The HTTP method and required request headers travel with the browser's request, as section 2 showed.

![A video upload URL with the credential scope, signing time, expiry, signed header names and signature; the PUT method and Content-Type header are separate request inputs](assets/presigned-urls/02-url-anatomy.svg)

`X-Amz-Credential` includes the access key ID and a scope: date, AWS region, and service. It does not include the secret access key. `X-Amz-Date=20260615T140913Z` means 15 June 2026 at 14:09:13 UTC. With `X-Amz-Expires=900`, the requested deadline is 14:24:13 UTC, 15 minutes after signing. Other limits can end access sooner; section 7 works through them.

`X-Amz-SignedHeaders=content-type;host` lists header names. Their actual values, such as `Content-Type: video/mp4` and the S3 host, are inputs to the signature too. The browser must send those values with the signed `PUT`. This example lists decoded values for reading; URL encoding represents characters such as `/` and `;` in the actual query string.

Changing a signed input changes the signature S3 calculates. The holder cannot turn the `PUT` into a `DELETE`, choose another key, or extend `X-Amz-Expires` while keeping the signature valid. Unlisted headers are outside that protection, subject to S3's request rules. They can still change behavior: on a download, an unsigned `Range` header can request only part of the object.

Temporary credentials add `X-Amz-Security-Token`, the session token from section 1. Include it when generating the URL; it is part of the signed query. The recipient still receives no signing secret. [SigV4 query authentication](https://docs.aws.amazon.com/AmazonS3/latest/developerguide/sigv4-query-string-auth.html)

A signed key fixes an object location. Reusing a `PUT` URL can replace the object at that key. Later, a `GET` URL for the key reads its current object; if the download must select a particular stored version, include that object's `versionId` when signing and grant the required version-read permission. Changing the version parameter would then invalidate the signature. The distinction matters for an approved video or export whose bytes must remain fixed. [S3 GetObject](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html), [S3 PutObject](https://docs.aws.amazon.com/AmazonS3/latest/API/API_PutObject.html)

## 4. Computing the signature

The backend must turn the request fields from section 3 into one reproducible authentication code. SigV4 does this in three stages. An SDK performs these steps; tracing them helps diagnose mismatches without implementing a signer yourself.

### Represent the request consistently

A **SHA-256 hash** maps input bytes to a fixed 32-byte digest. Changes to the input normally change the digest; deliberately finding a matching SHA-256 digest for different data is computationally infeasible. **HEX** writes bytes as hexadecimal characters; it is an encoding, not encryption. SigV4 hashes a canonical request so all its signed fields contribute to the final signature.

For the video upload, the canonical request has the following structure. `CanonicalQuery` below stands for the complete canonical query line, not literal text to send:

```text
PUT
/incoming/user-42/video-7.mp4
CanonicalQuery
content-type:video/mp4
host:uploads-prod.s3.us-east-1.amazonaws.com

content-type;host
UNSIGNED-PAYLOAD
```

The blank line terminates the header block. `CanonicalQuery` contains all query parameters except `X-Amz-Signature`, including the security token when temporary credentials are used. SigV4 encodes names and values, then sorts the encoded pairs by name and value. For example, `/` in the credential scope becomes `%2F`. Reordering the URL's parameters produces the same sorted representation; changing `X-Amz-Expires=900` to `1800` changes its value and therefore the canonical request. Use the SDK's encoding rules rather than decoding and reconstructing an issued URL. The OCI SDK example signs the encoded request target in its URL parameter order and uses a lowercase method there. SigV4 sorts the query pairs and uses an uppercase method. Apply the canonicalization rules of the service you are calling.

`UNSIGNED-PAYLOAD` means this canonical request does not include the file's hash. It lets the backend authorize the destination without reading 2 GB first. The browser may already know its chosen file, and a signed checksum can constrain its bytes, as section 8 explains. Payload protection depends on the chosen signing inputs: S3 header-signed requests can also use an unsigned payload. [S3 payload signing options](https://docs.aws.amazon.com/AmazonS3/latest/developerguide/sigv4-auth-using-authorization-header.html)

### Derive the scoped key

![Four HMAC steps derive a date-region-service signing key; that key and the string to sign enter one final HMAC whose output becomes the URL signature](assets/presigned-urls/04-signing-key-derivation.svg)

Each `HMAC(key, message)` uses the first argument as its secret key and the second as the message. The intermediate results below remain raw bytes:

```text
kDate    = HMAC("AWS4" + secretAccessKey, "20260615")
kRegion  = HMAC(kDate,    "us-east-1")
kService = HMAC(kRegion,  "s3")
kSigning = HMAC(kService, "aws4_request")
```

The literal `aws4_request` is a protocol constant for this derivation. The labels scope the derived key to the stated date, region, and service. Possession of that scoped key can still sign other requests in the same scope, so it must remain secret too. These calculations are local with credentials already available; credential retrieval or refresh is separate.

### Authenticate the request digest

SigV4 builds a **string to sign** containing the algorithm, signing timestamp, scope, and the canonical-request digest. It authenticates that string with the derived key:

```text
StringToSign = "AWS4-HMAC-SHA256" + "\n" +
               "20260615T140913Z" + "\n" +
               "20260615/us-east-1/s3/aws4_request" + "\n" +
               HEX(SHA256(CanonicalRequest))

Signature = HEX(HMAC(kSigning, StringToSign))
```

The final hexadecimal value becomes `X-Amz-Signature`. A change to a signed request value changes the request digest, which changes the string authenticated by the final HMAC. [SigV4 signature calculation](https://docs.aws.amazon.com/AmazonS3/latest/developerguide/sigv4-query-string-auth.html)

## 5. Verification and permission checks

S3's authentication system reconstructs the canonical request and verifies the HMAC for the credential named by `X-Amz-Credential`. A match authenticates the signed request fields. It does not establish the application identity of whoever copied the URL, or by itself grant permission to store the video.

![Backend signs a video PUT and hands it to the browser; S3 verifies the received request, checks validity and permissions, and returns an upload response](assets/presigned-urls/03-sign-verify-flow.svg)

For the request to succeed, all of these conditions must hold. This is a logical checklist, not a promised internal evaluation order:

- The calculated signature matches the supplied signature for the received request.
- S3's clock is inside the accepted signing window, including any applicable signature-age restriction.
- The named credentials are still valid, including the temporary session if one was used.
- Applicable policies permit that exact operation on that resource. These include the signer's permissions and any bucket policy, which contains access rules for the bucket's resources.

There is no per-URL registration to retrieve: signing did not create a grant record in S3. Credential status and policy state still matter at request time. Removing permission can therefore stop matching requests without changing their signatures. The affected operations and resources depend on the policy change; unrelated permissions can continue to work.

Permission changes need time to reach the systems that enforce them. IAM describes this as **eventual consistency**: after a change, different enforcement locations may temporarily use different policy versions. A successful policy update is therefore insufficient evidence that every subsequent request will already be denied. Test propagation before depending on it, and choose a different access path if the product requires a stricter revocation guarantee. [IAM change propagation](https://docs.aws.amazon.com/IAM/latest/UserGuide/troubleshoot.html#troubleshoot_general_eventual-consistency)

An HTTP status alone is a weak diagnosis. Retain the error code, message, and request ID while redacting the bearer URL. `SignatureDoesNotMatch` points toward signed-input or credential mismatches; `ExpiredToken` points toward expired temporary credentials; `AccessDenied` calls for checking permissions and restrictions. Errors are not all HTTP `403`. [S3 error responses](https://docs.aws.amazon.com/AmazonS3/latest/developerguide/ErrorResponses.html)

<details><summary>Check: the holder changes X-Amz-Expires from 900 to 1800. Why does that fail?</summary>The expiry value contributes to the canonical query. S3 calculates a different request digest and signature, so the original signature no longer authenticates the modified request. Changing the URL's parameter order alone is different: SigV4 sorts the encoded parameters first.</details>

<details><summary>Check: the only Allow for downloading the video is removed after a GET URL was issued. Must the very next request fail everywhere?</summary>After the policy change propagates, that missing permission prevents the download even while the signature and requested lifetime remain valid. During propagation, enforcement may still use the earlier policy. Other operations or resources allowed by separate statements can remain accessible. Per-request authorization and immediate global revocation are different guarantees.</details>

## 6. Scoping the request and the signer

A successful use must satisfy both the signed request's constraints and the applicable permission policies. A `GET` URL for the video cannot write it, even if the signing role has both read and write permissions: changing the method breaks the signature. Likewise, a signed video key cannot be replaced with another user's key.

A leaked URL and a compromised signing backend expose different authority. The leaked URL permits reuse of that signed request within its remaining validity. A backend holding a broadly permitted signing secret can create new URLs for other requests. Restricting the backend's role reduces the damage a bug or compromise can cause; it does not replace the exact method, key, expiry, and header constraints in each URL.

For the upload service, a role permission statement might be:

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

`Version` selects the policy language format; it is not an access expiry. `Action` permits object uploads. `Resource` uses an AWS resource identifier, or **ARN**, to name objects in `uploads-prod` whose keys start with `incoming/`; `*` matches the remaining key characters. This statement alone permits no reads or deletes. Other applicable statements and explicit denies still affect the final decision. [IAM policy elements](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements.html)

That prefix spans many users. The application must authenticate user 42, verify the requested album belongs to that user, and choose the exact `incoming/user-42/video-7.mp4` key before signing. Having separate roles for raw uploads and finished-video downloads can isolate those responsibilities when the application needs it.

A session policy from section 1 can narrow a role session further, for example to a server-validated user prefix or object. Derive that restriction from trusted ownership data. Building both the session restriction and the signed key from the same unchecked input repeats the same bug in two places. Scoped credentials help limit what can be issued; they do not create a revocation record for an individual URL. The next section determines how long an issued request can remain usable.

## 7. Expiry and request timing

For S3 SigV4 query authentication, `X-Amz-Expires` accepts 1 to 604800 seconds, or seven days. This is a service-enforced acceptance limit. The HMAC calculation remains reproducible after time passes; S3 rejects requests outside their accepted time window.

With permissions otherwise unchanged, the latest start of a new request is constrained by the earliest applicable deadline:

| Deadline for a URL signed at 14:09:13 UTC | Example |
| --- | --- |
| Signing time plus requested expiry | `900` seconds gives 14:24:13 |
| Expiration of the credentials used to sign | An existing temporary session expires at 14:16:13 |
| Signing time plus a policy's maximum signature age, if configured | A 15-minute cap gives 14:24:13 |

In this example, new requests stop being accepted by 14:16:13, only seven minutes after signing. The session had seven minutes left when the backend issued the URL. The presence of `X-Amz-Security-Token` identifies temporary credentials, but it does not reveal their expiration; track that in the backend's credential metadata. Refreshing the backend's credentials lets it issue a new URL. It does not extend URLs tied to the old credentials. [S3 URL lifetime](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html)

Do not infer a fixed lifetime from an EC2 or Lambda execution environment. Inspect the credentials actually used. Long-lived IAM credentials avoid the session-expiration deadline, but the URL still has its own expiry and permission or credential revocation can end access sooner. For a share link that must last days, an application endpoint can recheck access and issue a fresh short-lived URL when clicked; section 10 develops that design.

For the later video-download path, a bucket-policy statement can enforce a maximum signature age centrally:

```json
{
  "Effect": "Deny",
  "Principal": "*",
  "Action": "s3:GetObject",
  "Resource": "arn:aws:s3:::uploads-prod/incoming/*",
  "Condition": {
    "NumericGreaterThan": {"s3:signatureAge": 900000}
  }
}
```

`Principal: "*"` makes this denial apply to every requesting identity that matches the statement. `900000` milliseconds is 900 seconds, or 15 minutes. The statement denies matching downloads with older signatures; it grants no access and does not impose the same condition on `PutObject`. A shorter requested expiry or earlier credential expiry still wins. [Signature-age guardrail](https://docs.aws.amazon.com/prescriptive-guidance/latest/presigned-url-best-practices/additional-guardrails.html)

Choose enough time for the user to begin, plus clock and retry margin appropriate to the client. There is no universal two-minute protocol minimum. Synchronize the backend clock because the signing timestamp is compared with S3's clock.

S3 checks expiry when a request starts. A download that starts just before expiry can continue after it; a disconnected client starting a new request after expiry is rejected. A five-minute URL is therefore not a five-minute limit on an active transfer. For the 2 GB video, design upload retries around fresh authorization or fresh part URLs rather than assuming a long transfer can always restart with the original URL. Multipart uploads in section 8 make that retry cost smaller.

## 8. Constraining uploads and retrying large files

The video example signs `Content-Type: video/mp4`, so the browser must send that declared type. The file bytes remain outside the canonical payload hash. A simpler `PUT` signed with only `host` would omit even that type constraint. S3's own request limits still apply, but neither shape by itself expresses the application's maximum upload size.

### Fix exact values with signed headers

Sign `Content-Type` to require its exact declared value. That does not prove the bytes contain a video. A signed `x-amz-checksum-sha256` can require a particular SHA-256 digest: S3 hashes the received bytes and rejects a mismatch. If the digest comes from a trusted source, it constrains the upload to the expected content. If an untrusted client chooses both the bytes and checksum, the checksum verifies transfer integrity; the server must still decide whether the content is acceptable. [S3 checksum validation](https://docs.aws.amazon.com/AmazonS3/latest/userguide/checking-object-integrity-upload.html)

A signed `Content-Length` can fix an exact byte count when the SDK and sending client support that request shape. A browser can read a selected file's `File.size`, but JavaScript cannot directly set the `Content-Length` header; the browser controls it. Test the actual client/SDK combination rather than treating the client's reported size as an enforced bound. A size range needs a different condition. [Browser Content-Length](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Length)

### Enforce a size range with a POST policy

For an avatar variant, require one chosen key and a size from 1 KiB to 5 MiB. A **pre-signed POST** signs a policy of conditions instead of one canonical PUT. The application-specific part of its policy can be:

```json
{
  "expiration": "2026-06-15T14:24:13Z",
  "conditions": [
    {"bucket": "uploads-prod"},
    {"key": "incoming/user-42/avatar-9"},
    ["starts-with", "$Content-Type", "image/"],
    ["content-length-range", 1024, 5242880]
  ]
}
```

The SDK adds the required SigV4 credential fields and their conditions. The backend returns a form endpoint and signed form fields, including the encoded policy and signature. The browser appends those fields and the file to a `FormData` body, then sends `POST` to that endpoint. FormData encodes the fields and file in one HTTP request. The browser generates the boundary separating those fields; do not set its `Content-Type` header manually.

S3 accepts the upload only if the policy conditions pass. The exact `key` condition fixes one destination; a `starts-with` key condition would authorize a prefix instead. `1024` to `5242880` bytes means 1 KiB to 5 MiB. The `image/` condition checks the declared form value, so a malicious file labeled `image/png` still needs content validation. This example omits ACL fields and assumes a private bucket using policies for access. [S3 POST policies](https://docs.aws.amazon.com/AmazonS3/latest/developerguide/sigv4-HTTPPOSTConstructPolicy.html)

### Retry individual parts of the video

For the 2 GB video, split the transfer into independently retryable parts. **Multipart upload** creates a temporary upload identified by an `uploadId`; the final object appears after completion. AWS recommends multipart upload for objects of 100 MB or more. The upload lifecycle is:

1. The backend checks user ownership and quota, chooses the private destination key, and calls `CreateMultipartUpload`. It records the returned `uploadId` with the owner, key, and allowed total size.
2. The client divides the file into numbered parts, for example 32 MiB parts and a smaller last part. The backend signs `UploadPart` requests bound to that key, `uploadId`, and part number. The client uploads parts directly, retries failed parts, and records each successful part's returned `ETag`, an identifier used in the completion list.
3. Before completing, the backend authenticates the caller again, verifies ownership of the recorded upload, and inspects the uploaded parts to enforce the aggregate size and expected part list. It sends the chosen part numbers and ETags to `CompleteMultipartUpload`. Client-reported sizes alone are insufficient.

Completion assembles the object at its private destination. Validate its actual size and content before publishing it to other users, for example by changing the application's status from `pending` to `ready` only after validation. Keep failed content inaccessible and remove it according to the upload policy. For browser clients, CORS must allow the part requests and expose the `ETag` response header the client needs to read.

A size check before completion can reject the final object after part bytes have already been stored. Budget temporary part storage separately from accepted-object quotas. Abort abandoned multipart uploads through cleanup jobs or a bucket lifecycle rule. Their uploaded parts consume storage until completion or abort; URL expiry does not clean them up. These API calls manage the upload's state, while the file bytes continue to bypass the application backend. [S3 multipart lifecycle](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mpuoverview.html)

## 9. Managing a revocable grant

S3's basic pre-signed URL has no individual issued-grant record to delete. A service can instead expose a managed grant with its own identifier. That changes how the application creates and revokes access.

### OCI pre-authenticated requests

An OCI **pre-authenticated request (PAR)** is an API-managed grant. For a partner downloading the completed video, its observable lifecycle is:

1. The backend calls Object Storage to create a PAR with the target object, read access, and an expiry. Other PAR access types can cover writes, prefixes, or a bucket, so choose the required scope explicitly.
2. OCI returns a management `id` and a secret `accessUri` used to construct the bearer URL. Store the management ID with the application share record; return the URL only to the intended recipient.
3. The recipient uses the URL without their own OCI signing credentials. OCI checks the PAR's scope and the creator's required permissions.
4. To withdraw that grant, the backend deletes the PAR by its management ID. Other PARs remain separate grants.

![S3 has no issued-URL grant record; OCI exposes a managed PAR ID whose deletion revokes that grant](assets/presigned-urls/05-stateless-vs-stateful.svg)

You can list PAR metadata and management IDs, but the secret URL is returned only at creation. An existing PAR cannot be edited; replace it when its scope or expiry must change. Losing the URL therefore differs from losing the management ID. The API contract provides an individual revocation handle; the diagram does not prescribe OCI's internal token format, database, or verification implementation. [OCI PAR lifecycle](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests.htm)

The creator must retain the required permissions: deleting the creator or removing that access can also stop the PAR. Use deletion of the particular PAR for per-grant control rather than relying on an IAM permission change propagating everywhere immediately. Revoking access cannot remove bytes the recipient already downloaded or guarantee cancellation of a transfer already accepted.

### Azure shared access signatures

An Azure **shared access signature (SAS)** also delegates constrained access in a URL. For Blob Storage, a **blob** is an object and a **container** groups blobs. The SAS signs the target resource, allowed operations, and time constraints, so a read SAS does not inherit every permission of a broadly privileged account key.

A **service SAS** can be signed with a storage account key. It may refer to a **stored access policy** on the container: a named policy holding permissions and timing constraints. The token still identifies its resource and the policy it references. Updating or removing the policy affects all SAS tokens associated with that policy. This provides group revocation rather than one record per URL. A container supports at most five stored access policies; policy creation or updates can take up to 30 seconds to take effect. [Azure stored access policies](https://learn.microsoft.com/en-us/rest/api/storageservices/define-stored-access-policy)

A **user delegation SAS** is signed with a temporary delegation key obtained through Microsoft Entra ID, Azure's identity service. It does not support a stored access policy. Its validity is bounded by the delegation key and a maximum seven-day interval. Revoking delegation keys can invalidate associated tokens, with caching delays to consider. Signature calculation is local after key acquisition; obtaining the key can require a service call. [Azure user delegation SAS](https://learn.microsoft.com/en-us/rest/api/storageservices/create-user-delegation-sas)

## 10. Choosing a revocation path

Choose within the storage service and client you already use. Specify which grant must stop, how quickly new requests must be rejected, and whether the caller needs one operation or a session.

| Requirement | Candidate | Remaining limit |
| --- | --- | --- |
| A browser is ready to upload or download one S3 object | Short-lived pre-signed request, with the upload constraints from section 8 | No native individual issued-URL record to revoke |
| Separate revocation for a partner grant on OCI | PAR with a recorded management ID | Creation is an API call; revocation does not recall received bytes |
| A few groups of Azure Blob links share revocation rules | Service SAS associated with stored access policies | At most five policies per container; policy propagation affects timing |
| A stable application share link needs access checks on each click | Application share record followed by a short-lived object URL | Already-issued object URLs have a residual validity window |

### Keep a share record before issuing an object URL

For a stable video share, store an unguessable share ID, the exact target and operation, an application expiry, and active/revoked state. Decide whether possession of this ID is sufficient or whether the user must also log in and match an audience rule. A bearer share ID is itself sensitive even though it is not an S3 URL.

The recipient visits `https://api.example.com/d/<share-id>`. The handler checks the share record and any audience rule, then creates a short-lived `GET` URL and returns a temporary redirect, such as HTTP `302`, to S3. The subsequent video bytes go directly from S3 to the client. Return `Cache-Control: no-store` on the authorization redirect when every click must repeat the check; a cached redirect could bypass it.

If the share store is unavailable, reject new authorization attempts. An object URL issued earlier can still work until its own deadline. The application share expiry must also cap the object URL's expiry.

### Bound the interval after revocation

A stale replica returning `active` after revocation can keep issuing fresh URLs. Even an authoritative check can race: a worker checks `active`, stalls, then signs a fresh 60-second URL much later. A 60-second URL lifetime alone therefore does not establish a 60-second bound after revocation.

One sufficient design orders the access check and URL creation with revocation. For example, both operations can use the same authoritative database row and an exclusive row lock. The issuance handler checks the active row and constructs the URL while holding that lock; the revocation update must wait for the same lock. Return the URL only after that authorization operation succeeds. Keep credential refresh outside this short critical section so a network refresh does not delay revocation.

| Time | Ordered operation |
| --- | --- |
| 14:00:04 | An active-share check creates a URL expiring at 14:01:04, then releases the row |
| 14:00:05 | Revocation marks the share revoked and commits |
| 14:00:06 | A new share check sees revoked and creates no URL |
| 14:01:04 | The earlier URL can no longer start a new S3 request |

With this ordering, every issued URL was constructed before the revocation committed, so a 60-second lifetime bounds new-request access to at most 60 seconds after that commit, plus clock margin. A delayed response still carries the original deadline. Another design could calculate the absolute expiry from the authoritative check time and discard stalled decisions; it needs the same explicit timing argument. A stale cache or replica needs a proven additional lag bound before it can participate in such a guarantee.

This controls new requests. Accepted transfers can continue, and clients or caches can retain bytes already received. A product that requires every new byte-serving request to pass a current access check needs an enforcing gateway on that path with a corresponding state-ordering guarantee. Clients must not also have a raw object URL or public route that bypasses that check. The short-URL redirect design deliberately leaves S3 serving bytes independently until the issued URL expires.

### Withdraw a raw URL already in circulation

<details><summary>Check: a customer wants an existing seven-day S3 URL withdrawn. What can change now?</summary>Retiring or disabling the old signing credential affects URLs made with it; merely creating a new key does not retire the old one. A matching policy denial can stop the operation after enforcement sees the change, affecting the resources and requests it matches. Removing the requested object or version can also break other references and has its own data consequences. Adding a share-record endpoint does not invalidate the old raw S3 URL; a recipient can still bypass the new endpoint with that URL. None of these actions recalls downloaded bytes. Design the required revocation path before issuing the next share.</details>

## 11. Diagnosing access failures

Use the response and the credential metadata to distinguish failures. Log request IDs and safe scope information; redact URL signatures, session tokens, and bearer share IDs.

| Observed symptom | Distinguishing evidence | What to check |
| --- | --- | --- |
| A URL stops working before its requested deadline | `ExpiredToken`, or failure time matching the signing session's expiry | Inspect the credential expiration recorded at issuance. Refresh credentials and issue a new URL; the old URL is unchanged. |
| Existing links fail after key rotation | Failures correlate with the credential ID whose old key was disabled | Creating a new key did not migrate old signatures. For planned rotation, account for outstanding URLs or reissue them; retiring the old credential invalidates its remaining uses. |
| `SignatureDoesNotMatch` appears only in production | Received method, host, signed header values, or encoded path differ from issuance inputs | Check proxy rewrites and the actual client request. Compare SigV4 canonical forms; parameter reordering alone is not sufficient evidence of a mismatch. |
| An upload works outside the browser but fails in the web app | A failed CORS preflight, or an unreadable response despite a completed S3 request | Inspect the browser network panel. Allow the application origin, operation, and requested headers; expose response headers such as multipart `ETag` when needed. Separately inspect any actual S3 error. |
| Avatar storage grows beyond the intended quota | Successful uploads lack the expected size policy, or unfinished multipart parts accumulate | Inspect the issued request's enforced constraints and multipart lifecycle. A client-side size check does not enforce a storage bound. Reject invalid completed objects and clean abandoned parts. |
| A valid share is used from an unexpected client | Requests authenticate correctly, with a still-valid bearer grant | Investigate link distribution, previews, and full-URL logs. Apply the existing grant's revocation path; a different IP alone does not prove a different human. |

Clock drift, permission changes, signature-age restrictions, endpoint selection, and upload constraints can also distinguish production from staging. Follow the error evidence instead of assuming every failure has the same status or one of two causes.

## 12. Defining and testing the access contract

### Protect credentials and interpret access records

HTTPS uses TLS to protect the request in transit. Encryption at rest protects stored objects separately. Neither prevents an authorized bearer from receiving the object. Treat issued URLs and application share IDs as credentials: avoid full-URL application logs, restrict sensitive log access, and redact them before sharing diagnostics.

Browser history, copied links, and link-preview services can expose or use bearer URLs. Referrer leakage depends on the browser policy and request context; the usual cross-origin default sends only the origin, while permissive policies or same-origin requests can include more. A bucket-policy condition such as `aws:SourceIp` can restrict S3 access by network address; it is a server policy condition, not an extra signed field in the URL. Address changes can then reject legitimate mobile clients. [Referrer behavior](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Referrer-Policy)

S3 access records can identify query authentication and the signing credential. They do not establish which human held a copied URL, and equivalent issued URLs need not have distinct audit identities. A broker can record who requested a share or redeemed it; those events are different from every subsequent S3 request. Define which event the audit needs, then collect evidence at that point. [S3 access logging for pre-signed requests](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html)

### Define a use before counting it

A basic pre-signed URL can be reused. A managed grant with a deletion handle also does not automatically implement a one-use counter. Marking a broker share consumed atomically prevents a second broker redemption, but the first returned S3 URL can still be reused until expiry.

A single user download can involve multiple HTTP range requests and retries. If the product requires a strict count, define whether it counts share redemptions, logical downloads, or byte-serving requests. Enforce the chosen count atomically on a path every counted operation must traverse. A gateway serving the bytes can apply that rule, with an explicit policy for retries. A share store that cannot validate state should reject new grants; a long validity window is excessive permitted access, rather than a fail-open state-store failure.

### Apply the mechanisms to a video product

Design private video uploads and partner downloads with these requirements:

- Videos are 2 GB, uploads must resume after a connection loss, and content must be validated before publication.
- Partners receive stable application links. A revoked link must stop starting new S3 requests within 60 seconds after confirmed revocation, allowing a stated clock margin.
- An audit must identify the application account that redeemed each partner link. It must not claim that this proves who used every copied object URL.

Explain the byte path, the stored state, the failure behavior, and the exact revocation timing. Then state how the design changes if every byte-serving request needs immediate authorization after revocation.

<details><summary>Worked design</summary><p>The backend checks upload ownership and quota, records the S3 uploadId, and issues signed part requests. The client uploads parts directly and retries only failed parts. The backend verifies ownership and the selected parts before completing to a private key, then validates the assembled object's actual size and content before marking it ready. Abandoned parts need cleanup.</p><p>For partners, require login at an unguessable application share link and record the account's redemption. Read the authoritative share state and order check-plus-URL-creation with revocation as in section 10. Issue a GET URL capped by the share expiry and 60 seconds from the ordered decision, return a no-store redirect, and keep its original deadline if the response is delayed. After revocation commits, no later ordered decision creates a URL; earlier ones expire within the promised interval plus clock margin. If the share store is unavailable, reject new redemptions. Accepted transfers and copies already received remain outside this revocation guarantee.</p><p>For a current access check on every new byte-serving request, route those requests through an enforcing gateway with ordered share-state checks and explicit range/retry semantics. This brings the bytes back through that service and requires capacity for the transfer volume. Broker redemption logs alone cannot audit those later requests or identify the human holding a copied raw URL.</p></details>

The next tutorial, [Number Sense for Scale](../00-estimation/02-number-sense-for-scale.md), estimates the two workloads separately: small authorization and upload-control requests, and the file bytes transferred directly to storage. Those rates and sizes then inform the storage choices in the last tutorial of this reading sequence.

## Related Notes

These links add depth; the mechanisms needed for this tutorial's examples are defined above.

- [API Keys and Request Signing](03-api-keys-and-request-signing.md): additional SigV4 request construction details.
- [Public-Key Cryptography](01-public-key-cryptography.md): cryptographic primitives and their different verification models.
- [JWTs](05-jwts.md): signed identity assertions and their revocation choices.
- [OCI Go SDK Request Signing](09-oci-go-sdk-request-signing.md): the previous tutorial's RSA and principal mechanisms.
