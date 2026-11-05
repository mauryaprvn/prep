# OCI Go SDK Request Signing

This note assumes the public-key cryptography model is already clear: the client proves it owns a private key, and OCI verifies that proof with the public key registered for the principal. The useful question here is narrower: what exact bytes does `oci-go-sdk` sign, and where does that happen?

SDK inspected: `~/work/fork/oci-go-sdk`.

## One Sentence Model

OCI request signing is HTTP Signature style authentication: the SDK builds a canonical string from selected request headers, hashes that string with SHA-256, signs the hash with RSA PKCS#1 v1.5, Base64-encodes the signature, and sends it in the `Authorization` header.

The unspoken truth: most bugs here are not cryptography bugs. They are canonicalization bugs. If the client and server disagree on method casing, path/query encoding, host, date, body length, or which headers were signed, the math can be perfect and the request still fails.

## Call Path

For a generated service method such as Compute `GetInstance`:

```text
core.GetInstance(...)
  -> common.Retry(..., client.getInstance, ...)
  -> request.HTTPRequest(GET, "/instances/{instanceId}", ...)
  -> common.MakeDefaultHTTPRequestWithTaggedStructAndExtraHeaders(...)
  -> client.Call(ctx, &httpRequest)
  -> BaseClient.CallWithDetails(...)
  -> prepareRequest(...)
  -> details.Signer.Sign(request)
  -> httpDo(request)
```

Key files:

| Concern | File |
|---|---|
| Default signer creation | `common/client.go` |
| Signing logic | `common/http_signer.go` |
| Config-backed key provider | `common/configuration.go` |
| PEM parsing | `common/helpers.go` |
| Generated request construction | `core/*_request_response.go`, service `*_client.go` |

## What Gets Signed

The default signer uses:

```go
defaultGenericHeaders = []string{"date", "(request-target)", "host"}
defaultBodyHeaders    = []string{"content-length", "content-type", "x-content-sha256"}
```

For `GET` and most no-body requests, the signing string is:

```text
date: <RFC1123 date>
(request-target): <lowercase method> <path-and-query>
host: <request URL host>
```

For `POST`, `PUT`, and `PATCH`, the signer also includes body headers:

```text
date: <RFC1123 date>
(request-target): post /20160918/volumeAttachments
host: iaas.us-phoenix-1.oraclecloud.com
content-length: 316
content-type: application/json
x-content-sha256: V9Z20UJTvkvpJ50flBzKE32+6m2zJjweHpDMX/U4Uy0=
```

The body itself is not directly signed as raw bytes in the `Authorization` header. Instead, the SDK computes `Base64(SHA256(body))`, stores it in `X-Content-SHA256`, and then signs that header value. That means the body is protected indirectly through the signed body hash.

## The Signing String

`ociRequestSigner.getSigningString` lowercases each configured signing header name and renders lines as:

```text
<header-name>: <value>
```

Special cases:

| Header | Value source |
|---|---|
| `(request-target)` | `strings.ToLower(request.Method) + " " + request.URL.RequestURI()` |
| `host` | `request.URL.Host`, falling back to `request.Host` |
| everything else | `request.Header.Get(header)` |

This is why path and query encoding matter. The signed target uses `RequestURI()`, so the server must verify the same encoded path and query string, not a friendly decoded version.

## The Crypto Step

In `common/http_signer.go`, `computeSignature` does three things:

```go
signingString := signer.getSigningString(request)
hashed := SHA256(signingString)
sig := rsa.SignPKCS1v15(rand.Reader, privateKey, crypto.SHA256, hashed)
signature := base64.StdEncoding.EncodeToString(sig)
```

The private key comes from the active `KeyProvider`:

```go
type KeyProvider interface {
    PrivateRSAKey() (*rsa.PrivateKey, error)
    KeyID() (string, error)
}
```

For normal API key auth, the config provider reads:

```text
tenancy OCID
user OCID
key fingerprint
private key PEM
optional private key passphrase
```

Then `KeyID()` becomes:

```text
<tenancy_ocid>/<user_ocid>/<fingerprint>
```

That `keyId` tells OCI which public key to use for verification.

## Final Authorization Header

After computing the signature, the SDK sets:

```text
Authorization: Signature version="1",
  headers="date (request-target) host content-length content-type x-content-sha256",
  keyId="<tenancy>/<user>/<fingerprint>",
  algorithm="rsa-sha256",
  signature="<base64-rsa-signature>"
```

In actual code it is a single header line. The `headers` attribute is part of the contract: it tells the verifier exactly which fields were included in the signed string, and in what order.

## Body Hash Details

For `POST`, `PUT`, and `PATCH`, the signer:

1. Reads the request body.
2. Restores the body so it can still be sent.
3. Sets `Content-Length`.
4. Sets `X-Content-SHA256`.
5. Includes `content-length`, `content-type`, and `x-content-sha256` in the signing string.

An empty body still has a real hash:

```text
Base64(SHA256("")) = 47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU=
```

That matters because an empty JSON-ish `POST` is still a body-bearing method for signing purposes.

## Variants

Normal user API key auth and refreshable principals share the same signer shape. Only the `KeyProvider` changes.

| Auth style | What changes |
|---|---|
| User API key | `KeyID = tenancy/user/fingerprint`, private key from config |
| Instance principal / resource principal | temporary session or resource principal key provider supplies key material |
| X509 federation | `KeyID = tenancy/fed-x509/certificate-fingerprint` |
| OBO token | SDK adds `opc-obo-token` and includes it in signed headers |

The signing algorithm stays the same: canonical string, SHA-256, RSA signature, `Authorization` header.

## How This Relates To Creating Principals

Signing does not create a principal by itself. Signing proves that an existing actor is calling OCI. That authenticated actor may then call IAM APIs that create users, groups, dynamic groups, policies, or keys.

The clean mental split:

| Task | What signing does |
|---|---|
| Create a user | Existing admin principal signs `POST /users` |
| Make that user usable from SDK/API | Existing admin or the user signs `POST /users/{userId}/apiKeys` with the new user's public key |
| Create a dynamic group | Existing admin principal signs `POST /dynamicGroups` |
| Let resources act as principals | Existing admin principal creates dynamic group rule plus policy |
| Let a resource call APIs at runtime | Resource gets a session token, then SDK signs requests using `keyId = ST$<token>` |

The unspoken truth: a "new principal" is not born because a keypair exists. A keypair becomes useful only after OCI IAM or OCI Auth binds it to an identity or token that policy can evaluate.

## Normal User Principal Creation

A user principal is an IAM object plus credentials.

First, an existing authorized caller creates the user:

```text
IdentityClient.CreateUser(...)
  -> POST /users
  -> signed by the caller's current signer
```

The generated request body is `CreateUserDetails`. The caller signs this request with its own key. The new user does not sign anything yet.

Then someone uploads a public API signing key for that user:

```text
IdentityClient.UploadApiKey(...)
  -> POST /users/{userId}/apiKeys
  -> body contains the user's public RSA key in PEM format
  -> signed by the caller's current signer
```

After this, the new user's local config can use:

```text
tenancy = <tenancy_ocid>
user = <new_user_ocid>
fingerprint = <uploaded_key_fingerprint>
key_file = <matching_private_key>
```

Now the normal request signer can produce:

```text
keyId="<tenancy_ocid>/<new_user_ocid>/<fingerprint>"
```

That is the point where the new user can authenticate future requests. Authorization is still separate: the user needs group membership and policies.

## Dynamic Groups And Resource Principals

A resource principal is not created by uploading a key like a user. It is created by a combination of:

```text
resource exists
+ dynamic group matching rule selects that resource
+ policy grants that dynamic group permissions
+ runtime environment can issue or expose a resource principal token
```

In the SDK, dynamic group creation is just another signed IAM write:

```text
IdentityClient.CreateDynamicGroup(...)
  -> POST /dynamicGroups
  -> CreateDynamicGroupDetails{
       CompartmentId: <tenancy_ocid>,
       Name: ...,
       MatchingRule: ...,
       Description: ...,
     }
```

The matching rule is the important part. It tells IAM which resources are members of the dynamic group. Example shape:

```text
ALL {resource.type = 'instance', resource.compartment.id = '<compartment_ocid>'}
```

Then a policy grants that dynamic group access:

```text
IdentityClient.CreatePolicy(...)
  -> POST /policies
  -> CreatePolicyDetails{
       Statements: [
         "Allow dynamic-group <name> to read object-family in compartment <compartment>"
       ],
     }
```

The dynamic group and policy are created by an existing signer. The resource itself later authenticates through a token flow.

## Instance Principal Runtime Flow

For an instance principal, the SDK does not read `~/.oci/config`. It builds an `InstancePrincipalConfigurationProvider`.

Code path:

```text
auth.InstancePrincipalConfigurationProvider()
  -> newInstancePrincipalKeyProvider(...)
  -> metadata service:
       /instance/region
       /identity/cert.pem
       /identity/key.pem
       /identity/intermediate.pem
  -> x509 federation client
```

The instance metadata service gives the instance a leaf certificate and private key. The SDK uses that certificate identity to ask OCI Auth for a security token.

Federation signing uses:

```text
keyId="<tenancy_ocid>/fed-x509/<certificate_fingerprint>"
```

Once Auth returns a security token, regular service requests use:

```text
keyId="ST$<security_token>"
private key = temporary session private key bound to that token
```

That is why `instancePrincipalKeyProvider.KeyID()` returns `ST$...`, not `tenancy/user/fingerprint`.

## Resource Principal Runtime Flow

Resource principal auth has the same final shape as instance principal auth:

```text
KeyID()         -> "ST$<resource-principal-session-token>"
PrivateRSAKey() -> private key paired with the public key embedded in that token
```

There are a few bootstrapping variants in the SDK.

For resource principal version `2.2`, the runtime environment supplies:

```text
OCI_RESOURCE_PRINCIPAL_VERSION
OCI_RESOURCE_PRINCIPAL_RPST
OCI_RESOURCE_PRINCIPAL_PRIVATE_PEM
OCI_RESOURCE_PRINCIPAL_PRIVATE_PEM_PASSPHRASE
OCI_RESOURCE_PRINCIPAL_REGION
```

`ResourcePrincipalConfigurationProvider()` reads those values, creates a federation client from the RPST, reads the private key, and then normal signing works with `ST$<token>`.

For version `1.1`, the SDK bootstraps through an instance principal:

```text
instance principal signs request to target service
  -> target service returns resourcePrincipalToken + servicePrincipalSessionToken
  -> SDK sends those plus a fresh session public key to OCI Auth
  -> Auth returns resource principal session token
  -> future requests use keyId="ST$<rpst>"
```

For OKE Workload Identity, the SDK reads a Kubernetes service account token, calls the local Proxymux endpoint to get an RPST, and then uses the same final `ST$<token>` signer shape.

The important invariant is that the session token and private key are coupled. The token says, in effect, "this public key is allowed to represent this resource principal until expiry." The SDK signs with the matching private key.

## Why This Design Exists

User API key auth is long-lived and manually registered:

```text
user OCID + uploaded public key fingerprint + local private key
```

Resource principal auth is short-lived and platform-issued:

```text
resource identity + dynamic group policy + temporary token + temporary/session private key
```

Both reuse the same request-signing machinery so every service endpoint can verify a uniform `Authorization: Signature ...` header, and they differ only in the verifier's lookup path:

| `keyId` shape | Verifier lookup |
|---|---|
| `<tenancy>/<user>/<fingerprint>` | Find uploaded API public key for that user |
| `<tenancy>/fed-x509/<cert-fingerprint>` | Verify certificate-backed federation request |
| `ST$<token>` | Validate token, extract embedded public key / claims, verify signature |

That is the design move: long-lived principals bind public keys in IAM; resource principals bind temporary public keys inside short-lived tokens.

## What This Proves And What It Does Not

It proves:

| Property | Why |
|---|---|
| Key possession | Only the private key holder can produce a signature verified by the registered public key |
| Header integrity for signed headers | Any change to signed fields breaks verification |
| Body integrity for signed body methods | Body tampering changes `X-Content-SHA256`, which is signed |
| Principal identity | `keyId` maps the request to a tenancy, user or principal, and key fingerprint |

It does not prove:

| Non-goal | Reason |
|---|---|
| Request confidentiality | TLS does that, not the signature |
| Integrity of unsigned headers | Only listed headers are covered |
| Unlimited replay prevention | The `Date` header gives freshness, but the signature itself is not a nonce system |
| Semantic authorization | Signature authentication says who called, IAM policy decides whether it is allowed |

## Mental Model To Keep

Think of OCI signing as a sealed index card attached to the request:

```text
I, holder of the private key for <keyId>, saw exactly these request facts:

date: ...
(request-target): ...
host: ...
content-length: ...
content-type: ...
x-content-sha256: ...

Here is my RSA signature over those facts.
```

OCI rebuilds the same card from the received request, finds the public key named by `keyId`, verifies the signature, checks freshness, then runs IAM authorization. If any signed fact changed in transit or was built differently by the client, verification fails before the request reaches business logic.
