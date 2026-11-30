# OCI Go SDK Request Signing

## 1. Authenticating an API request

A Go inventory worker calls Compute `GetInstance` to read a virtual machine's details. OCI must identify the caller before it decides whether that caller may read the instance.

A **principal** is an identity that can call an API, such as an IAM user or a compute instance. **Authentication** establishes which principal made the request. **Authorization** evaluates whether that principal has permission for the operation and resource. IAM is OCI's identity and access management service; its policies grant those permissions.

Start with an IAM user named `inventory-reader` and a registered RSA key pair:

- The worker holds the private key. It uses that key to produce a signature for each request and keeps the key out of the request.
- OCI stores the matching public key under the user's identity. OCI uses it to check signatures. The public key cannot be used to produce the worker's signatures.

The SDK and OCI perform these steps:

1. The SDK selects facts from the request, including its method, target, host, and date, and writes them in a precisely specified text format called the **signing string**.
2. The SDK signs that string with the worker's private key and attaches the signature and a key identifier to the request's `Authorization` header.
3. OCI uses the identifier to find the public key, rebuilds the same signing string from the received request, and verifies the signature. A changed signed fact causes verification to fail.
4. OCI checks request freshness and evaluates IAM policy before allowing the operation.

A signature copied from one request covers that request's signed facts. Producing a valid signature for a different target or date requires the private key. A copied request may still be replayed during its accepted time window; the later freshness discussion explains why retries also need attention.

For a write operation, successful authentication lets OCI proceed to permission checks and execution. The write API's completion and read guarantees determine when readers observe its result. Request signing does not select a database's replication or consistency behavior.

The rest of the walkthrough follows the request into the Go SDK, then shows the exact bytes that both parties must agree on. Implementation details are checked against `oci-go-sdk` 65.55.0, commit `d27c531b0512d03ec24d531aeb45d8f26d97de07` in the local SDK checkout. [OCI's request-signature documentation](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm) describes the service contract.

## 2. Constructing and sending one attempt

Application code calls `client.GetInstance(ctx, request)` on a Compute client configured with a **credentials provider**, an SDK object that supplies the caller's identity and signing-key material. The client creates its signer from that provider. Application code supplies the instance identifier; the normal generated SDK path builds and signs the HTTP request for you.

| Stage | SDK operation | Result for the inventory request |
|---|---|---|
| Construct | `GetInstance` enters `common.Retry`; each attempt calls `getInstance`, then `request.HTTPRequest` | A GET request with an encoded instance ID in `/instances/{instanceId}` |
| Prepare | `BaseClient.CallWithDetails` calls `prepareRequest`, then an optional interceptor | The regional endpoint, API version path, and current UTC `Date` are set; the interceptor can finish request changes |
| Sign | `details.Signer.Sign(request)` | The signer adds `Authorization` covering the selected facts as they exist now |
| Send | `httpDo(request)` | The HTTP transport sends the prepared request to OCI |

An **interceptor** is an optional callback that can inspect or change the prepared request before signing. The method names in the table are source-code locations, not extra calls that application code must make. If the configured retry policy permits another attempt, that attempt passes through preparation and signing again. It gets a current date and a signature computed over that attempt's facts. A second attempt within the same second can have the same date and signature.

Changes to signed facts must happen before signing. An interceptor that changes the target before `Sign` causes the new target to be signed. A transport wrapper that changes the target after `Sign` sends a request that no longer matches its signature. Adding a header absent from the signer's header list leaves the signature unchanged; the service can still apply its own rules to that header.

For source inspection in the pinned SDK checkout:

| Concern | File and entry point |
|---|---|
| Generated GET and retry setup | `core/core_compute_client.go`: `GetInstance`, `getInstance` |
| Request preparation and dispatch | `common/client.go`: `prepareRequest`, `CallWithDetails` |
| Header selection and signature | `common/http_signer.go`: `Sign`, `getSigningString`, `computeSignature` |
| Config-backed key loading | `common/configuration.go` and `common/helpers.go` |

## 3. Selecting the signed request facts

The default signer always selects `date`, `(request-target)`, and `host`. The name `(request-target)` represents a line constructed for signing; the SDK does not send an HTTP header with that name. Its value contains the lowercase method followed by the encoded path and query.

For the inventory worker's GET, the signing string has these three lines:

```text
date: Mon, 30 Nov 2026 08:00:00 GMT
(request-target): get /20160918/instances/ocid1.instance.oc1.phx.example
host: iaas.us-phoenix-1.oraclecloud.com
```

Now give the worker an additional requirement: rename that instance to `api-2`. It needs permission to update the instance and sends a PUT whose JSON body is exactly these UTF-8 bytes, with no final newline:

```json
{"displayName":"api-2"}
```

The signer needs a representation of these body bytes that can become another line in the signing string. A **hash** is a deterministic, fixed-size digest of input bytes. SHA-256 produces a 32-byte digest; changing the input should produce a different digest. **Base64** represents binary bytes as printable text so the digest can be sent in a header. Base64 is reversible encoding and provides no secrecy.

For this 23-byte body, the default signer includes these additional lines:

```text
content-length: 23
content-type: application/json
x-content-sha256: F92mEqx2HTqOOHeyFr/gQALQGqxySdsijFkZeTs9Cgw=
```

`X-Content-SHA256` holds `Base64(SHA256(body bytes))`. The RSA signature covers the digest header. OCI also checks the received body against that digest, which binds the body bytes to the signed request. Adding a space after the JSON colon changes both the byte count and the digest even though the parsed JSON value stays the same. A non-ASCII character can occupy more than one UTF-8 byte, so character counts cannot replace byte counts.

In the pinned SDK, the default decision to hash a body depends on the method: POST, PUT, and PATCH select the body headers, including for an empty body. GET does not select them even if a caller supplies a body. Use the API's supported request shape; a body on a GET does not gain digest protection from this default signer. Some APIs, including Object Storage uploads, use a specialized signer; the body-reading section covers that exception.

## 4. Building the exact signing string

`getSigningString` walks the selected header names in order. It lowercases each name and writes `<name>: <value>`. It joins the lines with a single newline byte (`\n`) and adds no newline after the last line. Header values keep their case; only the method inside `(request-target)` is lowercased.

The default order is `date`, `(request-target)`, `host`, followed by the three body headers when selected. A custom signer can use another order, but the `headers` attribute in `Authorization` must describe that exact order. Section 5 shows the resulting header.

To find several matching instances, the inventory worker can use a list request. In this illustration, `c1` stands for a full compartment OCID, OCI's resource identifier:

```text
GET https://iaas.us-phoenix-1.oraclecloud.com/20160918/instances?compartmentId=c1&displayName=api%202
Date: Mon, 30 Nov 2026 08:00:00 GMT
```

Its complete signing string is:

```text
date: Mon, 30 Nov 2026 08:00:00 GMT
(request-target): get /20160918/instances?compartmentId=c1&displayName=api%202
host: iaas.us-phoenix-1.oraclecloud.com
```

The target line contains the encoded space `%20` and the query parameters in their transmitted order. Changing `%20` to a literal space, or moving `displayName` before `compartmentId`, changes signed bytes. The query may still describe the same filters to application code, but OCI reconstructs a different string and signature verification fails. Finish query construction and encoding before signing.

The SDK obtains each value as follows:

| Selected name | Source |
|---|---|
| `(request-target)` | Lowercase `request.Method`, one space, then `request.URL.RequestURI()` |
| `host` | `request.URL.Host`, falling back to `request.Host` if the URL host is empty |
| Other names | `request.Header.Get(name)` |

For an ordinary HTTP URL with an empty path, Go's `RequestURI()` supplies `/`, plus any query. It excludes the scheme, host, and URL fragment. The host has its own signing line. A custom Go request that overrides `request.Host` while retaining a different nonempty `request.URL.Host` risks signing a different host from the one sent.

## 5. Signing the string and identifying the verification key

The body digest and the signature use SHA-256 for different inputs:

| Input | Processing | Where the result goes |
|---|---|---|
| Exact body bytes, when body hashing is selected | SHA-256, then Base64 | `X-Content-SHA256` header, which becomes a line in the signing string |
| Complete signing string, including that digest line when selected | SHA-256, then an RSA signature over the digest, then Base64 | `signature` attribute of `Authorization` |

Changing a GET query changes the signing string and therefore its signature; that GET has no body digest. Changing the rename PUT's JSON bytes changes its body digest, then its signing string, then its signature. Both transmitted results use Base64 because both start as binary bytes. The body digest can be recomputed by anyone; the RSA signature requires the private key.

`computeSignature` in `common/http_signer.go` performs the second row. This Go excerpt assumes `signingString` and `privateKey` have already been obtained:

```go
hashed := sha256.Sum256([]byte(signingString))
sig, err := rsa.SignPKCS1v15(rand.Reader, privateKey, crypto.SHA256, hashed[:])
if err != nil {
    return "", err
}
signature := base64.StdEncoding.EncodeToString(sig)
```

RSA PKCS#1 v1.5 is the signature encoding scheme used by OCI's `rsa-sha256` algorithm. You need its name to select the compatible library operation; you do not need to implement its arithmetic or encoding yourself.

The signer consumes this small interface from the configured credentials provider:

```go
type KeyProvider interface {
    PrivateRSAKey() (*rsa.PrivateKey, error)
    KeyID() (string, error)
}
```

`PrivateRSAKey` supplies the private key for the RSA operation. `KeyID` supplies the identifier OCI uses to select a verification key. For user API-key authentication, the provider reads the private key from a **PEM** file, a text representation of key material, and builds the identifier from:

```text
<tenancy_ocid>/<user_ocid>/<key_fingerprint>
```

A **tenancy** is the OCI customer account containing the user and resources. The **fingerprint** identifies one uploaded public API key for that user; it is derived from the public key. These identifier fields locate a key and carry no private-key material. Copying this user API-key identifier does not enable signing.

For the rename PUT from section 3, the SDK sends the following `Authorization` value. Line breaks are shown for readability; the actual header is one line:

```text
Authorization: Signature version="1",
  headers="date (request-target) host content-length content-type x-content-sha256",
  keyId="<tenancy_ocid>/<user_ocid>/<key_fingerprint>",
  algorithm="rsa-sha256",
  signature="<base64-rsa-signature>"
```

`version` selects OCI's signature format, `algorithm` names the RSA/SHA-256 operation, and `keyId` selects the verification key. `headers` lists the exact fields and order used to reconstruct the signing string. OCI also requires the API's minimum set of signed fields; a caller cannot omit a required field merely by leaving it out of this list. For the earlier GET, the list contains only `date (request-target) host`.

## 6. Reading bodies, streaming uploads, and retrying

A Go HTTP request body is a stream: reading it advances through bytes that are otherwise no longer available to the next reader. The signer must read the rename PUT's body to compute its digest, then leave the same 23 bytes available for the HTTP transport to send.

In SDK 65.55.0, `GetBodyHash` reads the entire body into memory, replaces `request.Body` with a reader over the saved bytes, sets its byte length, and returns the digest. `Sign` sets `X-Content-SHA256` to that value. A caller-supplied digest does not avoid this read: the default hashing path recomputes and overwrites it. Generated JSON request construction already supplies `Content-Type`; the standalone signer does not invent a missing content type or date for a custom raw request.

The empty-body check remains useful when diagnosing a POST, PUT, or PATCH:

```text
Content-Length: 0
X-Content-SHA256: 47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU=
```

Hashing a 5 GB backup through this default path requires memory proportional to the full body and reads those bytes before sending starts. In the pinned SDK, generated Object Storage `PutObject` and `UploadPart` use a custom signer that disables this body-hashing path. That signer can sign the generic request facts without buffering the full upload. Use the generated upload operation and its supported checksum/streaming options rather than disabling body signing for an arbitrary API. [OCI documents the Object Storage PUT exception](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm).

With that exception, the request signature covers its selected facts and does not bind the upload body through `X-Content-SHA256`. TLS protects bytes on the network; service checksum checks, when configured, separately validate uploaded content. The digest-based body-integrity argument from section 3 applies when that digest is included and signed.

Retrying also requires the same body bytes to be available again. For generated JSON requests, the SDK constructs the body from the request's fields for each attempt. For binary requests, the retry machinery records the starting position of a seekable source, such as a file, and rewinds to it for an allowed retry. A non-seekable binary stream produces a `NonSeekableRequestRetryFailure` when another attempt is required. Restoring a body for its first send and making its source reusable across attempts solve different operations.

## 7. Registering the inventory worker's user and key

The preceding requests assume `inventory-reader` and its public key already exist. To set them up through the IAM APIs shown in the pinned SDK, use an existing caller with permission to create the required IAM resources. That caller signs the setup requests with its own credentials. Generating an RSA key pair alone creates no OCI identity or permissions.

An IAM **user group** contains user identities. A **policy** grants a group operations on a resource type within a named scope. A **compartment** groups OCI resources and provides a scope for policies; use `AppProd` for the inventory worker's target instances.

The following paths are relative to the IAM API version prefix `/20160918`:

| Step | SDK method and relative request | Identity or access state created |
|---|---|---|
| Create the user | `CreateUser`: `POST /users` | `inventory-reader` gets a user OCID. Use the tenancy OCID as `CreateUserDetails.CompartmentId`; wait for the user's lifecycle state to reach `ACTIVE` |
| Create or select its group | `CreateGroup`: `POST /groups` | `inventory-readers` provides a group to which policy can grant permissions |
| Add membership | `AddUserToGroup`: `POST /userGroupMemberships` | The new user belongs to `inventory-readers` |
| Grant read access | `CreatePolicy`: `POST /policies` | The group can read instances in `AppProd` under the policy below |

```text
Allow group inventory-readers to read instances in compartment AppProd
```

Next, the worker's operator generates an RSA key pair in a controlled environment. The private key is installed where the worker can read it; the operator sends only the public key to the setup caller. That caller uses `UploadApiKey` to sign `POST /users/{userId}/apiKeys`, with the public key's PEM text in the body. OCI associates the uploaded key and its returned fingerprint with `inventory-reader`.

The worker's configuration then contains these values:

```ini
[INVENTORY]
tenancy = <tenancy_ocid>
user = <inventory_reader_user_ocid>
fingerprint = <uploaded_public_key_fingerprint>
key_file = /secure/path/inventory-private.pem
region = us-phoenix-1
```

The application selects this profile when constructing its provider. The private key must match the uploaded public key. It stays on the worker; `UploadApiKey` never needs it. The worker now signs with its own `tenancy/user/fingerprint` identifier, rather than the setup caller's identity.

A valid signature from this user can authenticate both GET and PUT attempts. The shown policy permits reading instances and does not grant the rename operation, so the rename PUT requires a separate update permission. When a request authenticates but lacks permission, check the user OCID, group membership, policy verb/resource/scope, and the target's actual compartment before changing signing code.

IAM replicates user, group, and policy changes across regions. A successful setup write can therefore precede the point at which another region uses the new authorization state. For a recent change, check its state and allow bounded retries for propagation after verifying the configuration; an absent permission will continue to fail. [OCI's policy documentation](https://docs.oracle.com/en-us/iaas/Content/Identity/Tasks/managingpolicies.htm) describes this propagation.

## 8. Authorizing the worker as a compute instance

Move the inventory worker onto an OCI Compute instance in a compartment named `WorkerFleet`. The instance already has a platform identity. Instance-principal authentication lets the SDK obtain credentials for that identity, so the deployment can stop distributing the `inventory-reader` user's private API key. The SDK will still use a private key at runtime; the next section explains how it obtains a temporary one.

A **dynamic group** selects resource identities by a matching rule. IAM evaluates the rule as resources and their attributes change. The rule determines membership; it does not issue keys or create the resource's identity. A separate policy grants operations to the selected members.

An authorized setup caller creates a dynamic group named `inventory-workers`, using `CreateDynamicGroup` (`POST /dynamicGroups` relative to `/20160918`) with the tenancy OCID in `CompartmentId` and this Compute-instance matching rule:

```text
ALL {instance.compartment.id = '<worker_compartment_ocid>'}
```

`<worker_compartment_ocid>` identifies `WorkerFleet`, where the caller VM lives. This rule selects every instance in that compartment. To select one VM instead, use `instance.id = '<worker_instance_ocid>'`. Compute rules use the `instance.*` variables shown here; other supported resource types have resource-specific matching rules.

The setup caller then uses `CreatePolicy` to grant:

```text
Allow dynamic-group inventory-workers to read instances in compartment AppProd
```

The two scopes refer to different objects:

| Configuration | Object it examines | Effect |
|---|---|---|
| Matching rule for `WorkerFleet` | The worker VM making the call | Selects the caller into `inventory-workers` |
| Policy scope `AppProd` | The instance whose details the worker requests | Grants the selected caller permission to read that target |

The worker still has to configure the SDK for instance-principal authentication. Membership supplies no credentials by itself. Likewise, a token authenticating the instance does not independently grant this read permission; IAM evaluates the applicable policy.

A compartment-wide rule automatically includes future VMs placed in `WorkerFleet`. Use it when all those VMs should receive the permission, and control who can place instances there. A one-instance rule requires explicit updates as workers are replaced. Changes to a dynamic group's matching rule are also not an instant revocation mechanism: [OCI advises allowing about an hour for a changed rule to take effect](https://docs.oracle.com/en-us/iaas/Content/Identity/Tasks/managingdynamicgroups.htm).

## 9. Obtaining an instance token, then signing service calls

The worker constructs `auth.InstancePrincipalConfigurationProvider()` and passes it to the service client. The provider obtains credentials from the VM's platform identity instead of the user's API-key profile.

A **certificate** is a signed identity statement containing a public key. The VM's instance certificate identifies the instance; its matching private key proves possession of that certificate's key. **Intermediate certificates** connect that certificate to the issuer OCI trusts. OCI's link-local metadata service supplies these instance credentials to code running on the VM.

The SDK exchanges this platform identity proof for a session credential at OCI Auth, OCI's token-issuing service. This exchange is called **X.509 federation**, after the certificate format. It is a bootstrap operation: it obtains the token/key pair later used for ordinary service calls.

| Step | SDK action | Other component and result |
|---|---|---|
| 1. Read instance identity | Read region, instance certificate, certificate private key, and intermediate certificates from metadata | Metadata supplies platform-issued instance credentials |
| 2. Create a session key | Generate a fresh RSA session key pair in memory; keep its private key in the SDK process | The session public key is ready to send to OCI Auth |
| 3. Request a token | Send certificate/chain and session public key to OCI Auth, signing the federation request with the certificate private key | Auth can verify the instance's platform identity and the requested session public key |
| 4. Cache the result | Store Auth's returned security token together with the matching session private key | The token binds the principal identity, expiry, and session public key |
| 5. Call Compute | Sign the inventory GET with the session private key and use `keyId="ST$<security_token>"` | Compute validates the token and request signature, then evaluates IAM permission |

These are two different key pairs. The instance certificate's key authenticates the exchange with Auth. The SDK-generated session key signs the later Compute requests. The session private key is not sent to Auth or Compute. The token lets Compute obtain its associated public key and identity claims, which are statements about the principal.

While the cached token remains valid, the provider can reuse it for many freshly signed requests without contacting Auth each time. It renews token/session credentials when needed; token acquisition or refresh can fail if metadata or Auth is unavailable. Copying only `ST$<token>` gives no ability to sign new requests without the matching session private key. Capturing a complete signed request still raises the time-window replay issue discussed later.

The pinned source uses these identifiers for the two network stages:

```text
Federation request to Auth: keyId="<tenancy_ocid>/fed-x509/<certificate_fingerprint>"
Service request to Compute: keyId="ST$<security_token>"
```

For source lookup, the default metadata base is `http://169.254.169.254/opc/v2`; the paths are `/instance/region`, `/identity/cert.pem`, `/identity/key.pem`, and `/identity/intermediate.pem`. They are SDK bootstrap inputs, not public-key files the application must upload. Code or users able to obtain the VM's instance credentials can exercise its principal privileges, so the access boundary includes the VM itself. [OCI describes instance-principal setup and host access implications](https://docs.oracle.com/en-us/iaas/Content/Identity/Tasks/callingservicesfrominstances.htm).

## 10. Using credentials supplied by a managed runtime

Move the inventory job from a VM to an OCI Function, code run by OCI's managed Functions runtime. The function calls Compute as its function resource identity, rather than as the VM or `inventory-reader` user. The Compute-instance matching rule from section 8 selects VMs only.

Reuse the setup operations from section 8 to create a dynamic group named `inventory-functions`, selecting this function by its OCID:

```text
resource.id = '<inventory_function_ocid>'
```

Grant that group the same target permission:

```text
Allow dynamic-group inventory-functions to read instances in compartment AppProd
```

The rule selects the calling function; `AppProd` still identifies the target instances. [OCI's Functions access documentation](https://docs.oracle.com/en-us/iaas/Content/Functions/Tasks/functionsaccessingociresources.htm) documents this function-specific matching rule. The propagation considerations from section 8 still apply.

For the version `2.2` resource-principal path in the pinned SDK, the runtime supplies a **resource principal session token (RPST)** and its matching private key. The RPST binds the resource identity and expiry to a session public key, just as the instance security token did. The application constructs `auth.ResourcePrincipalConfigurationProvider()`; the provider reads the runtime's supplied inputs, and the ordinary service signer signs with the paired private key and `keyId="ST$<rpst>"`.

The application obtains credentials from these environment variables:

| Variable | Meaning in the 2.2 path |
|---|---|
| `OCI_RESOURCE_PRINCIPAL_VERSION` | Selects the bootstrap format, `2.2`; this is separate from signature `version="1"` |
| `OCI_RESOURCE_PRINCIPAL_RPST` | The RPST text or an absolute path to the runtime's token file |
| `OCI_RESOURCE_PRINCIPAL_PRIVATE_PEM` | Matching private-key PEM text or a path to its file |
| `OCI_RESOURCE_PRINCIPAL_PRIVATE_PEM_PASSPHRASE` | Optional passphrase, or its file path, for an encrypted key |
| `OCI_RESOURCE_PRINCIPAL_REGION` | OCI region for the provider |

For example, when the token variable contains `/runtime/identity/rpst`, the provider reads the file's contents; it does not send that path as the token. The runtime sets these inputs. Application code should consume them through the provider rather than manufacture token/key values or copy them from another function. Paths identify where secret material is stored; neither token contents nor private keys belong in logs or source code.

A file-backed provider can reread runtime-updated token/key files when credentials need refresh. The runtime must supply a new matching pair. A literal token/key pair is fixed for that provider: signing again cannot extend its expiry, and that provider cannot obtain a newly issued token from the literal value alone. Choose the runtime's supported refreshable provider path for a long-running process. In either case, OCI verifies the token and request signature, then applies that resource identity's permissions.

### Other bootstrap paths

The following variants change how the token/key pair is obtained. They do not require the application to implement a different RSA signature algorithm.

- In the pinned `1.1` path, an instance principal authenticates to a resource's owning service. That service returns a resource-identity token and a service-principal session token. The SDK sends those assertions and a fresh session public key to OCI Auth to obtain an RPST. These intermediate tokens establish which service/resource may request the session; the resulting RPST is used for subsequent service calls.
- In OKE Workload Identity, a Kubernetes **service account** identifies application code running in a pod, and a **namespace** scopes that account within the cluster. The SDK sends the service-account token and a fresh session public key to the cluster's Proxymux token endpoint. It receives an RPST and signs as the workload, rather than inheriting the worker node's instance identity. OCI currently requires enhanced clusters for this feature and authorizes the workload through cluster/namespace/service-account policy conditions, rather than dynamic groups. [OCI's workload identity documentation](https://docs.oracle.com/en-us/iaas/Content/ContEng/Tasks/contenggrantingworkloadaccesstoresources.htm) specifies this authorization model.

## 11. Choosing a credential source and handling delegation

Choose a provider whose identity and renewal mechanism match the workload's deployment:

| Deployment and provider | Ordinary service-call credentials and `keyId` | Operational consequence |
|---|---|---|
| Developer machine or a process deliberately acting as a user: config provider, such as `common.CustomProfileConfigProvider(configPath, "INVENTORY")` | Locally held user API private key; `<tenancy>/<user>/<fingerprint>` | Key registration and rotation need explicit management. The provider does not need a token-issuance network call to sign each request |
| OCI VM acting as itself: instance-principal provider | Cached token and matching session private key; `ST$<token>` | Metadata and Auth must be available for bootstrap/renewal. Cached credentials support calls while valid |
| OCI Function acting as itself: resource-principal provider | Runtime-supplied RPST and matching private key; `ST$<rpst>` | The managed runtime supplies and renews the pair. In the 2.2 file-backed path, the provider rereads runtime files rather than performing VM metadata bootstrap |

A long-running OCI workload using its own platform identity avoids distributing a user's private key and assigning that user's access to the workload. It takes on a credential-renewal dependency instead. The identity can persist for the lifetime of the resource while its tokens and session keys change.

The `<tenancy>/fed-x509/<certificate_fingerprint>` form is a reference for the certificate-backed exchange with Auth. It is not the identifier used for the later Compute call. The ordinary service calls above share the RSA signing primitive, while API-specific header/body coverage still follows the selected signer and service contract. OKE uses its workload policy conditions, as described in section 10, rather than the Compute dynamic-group setup.

An **on-behalf-of (OBO) token** conveys delegated caller context to an API that supports that delegation. In the pinned SDK, `NewClientWithOboToken` adds the token in `opc-obo-token` before signing and includes that header in the signed-header list. Changing the token after signing therefore breaks verification. The receiving service must validate the delegation and permissions. This variation changes signed-header coverage as well as credential context, so changing only `KeyProvider` is not a complete description of every authentication mode.

## 12. Freshness, retries, and write visibility

A verified request establishes possession of the private key associated with the uploaded API key or validated session token. Its integrity coverage follows the actual signed-header list. Body bytes are bound through a digest when that digest is included, signed, and checked against the received body. The Object Storage upload exception has the narrower coverage described in section 6. TLS supplies confidentiality and network integrity for the HTTPS exchange, including fields outside the signature's coverage.

The request date limits how long a captured request remains eligible for authentication. [OCI rejects requests when the client clock differs from the server by more than five minutes](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/usingapi.htm). Keep the host clock synchronized. This check compares time; it does not record that a request has already executed.

Consider a create operation that has no duplicate suppression. Assume the credentials remain valid and permission is unchanged:

| Time | Request or observation | Consequence |
|---|---|---|
| 12:00:00 | Client signs a create request dated 12:00:00 | Signature covers this request's facts |
| 12:00:02 | Server creates the resource; its response is lost | Client cannot tell whether the operation executed |
| 12:00:03 | Someone resends the captured signed request | Its date is still fresh; signing alone cannot reject it as already executed |
| 12:00:04 | SDK makes a new attempt with a current date/signature | New authentication proof still does not identify the prior execution as the same logical operation |
| 12:10:00 | Someone resends the original request dated 12:00:00 | Its old date fails the freshness check |

A fresh signature therefore does not make a timed-out create safe to repeat. **Idempotency** means repeated attempts have the same intended effect as one operation. For APIs that support it, a **retry token** identifies one logical operation across attempts; the service recognizes that identifier and suppresses duplicate execution. OCI exposes `opc-retry-token` on supported operations. Preserve the same token across retries of that operation, and use a new one for a distinct create. Follow the operation's token-validity contract; merely inventing a header on an unsupported API provides no duplicate suppression. [OCI documents its retry-token behavior](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/usingapi.htm).

After authentication, IAM still decides whether the principal may perform the operation. A recently changed policy can be awaiting regional propagation as described in section 7. After an allowed write, the API's execution/completion contract and read-consistency guarantee determine when its result becomes visible. A resource still being provisioned, a delayed IAM policy, and a stale application-data read are different states; recomputing the request signature does not make them complete or current.

## 13. Applying the complete request path

### A proxy rewrites the query

The inventory GET succeeds when sent directly. A proxy preserves the filter values but changes `compartmentId=c1&displayName=api%202` into `displayName=api%202&compartmentId=c1` after the SDK signs it. Does preserving the parsed filters preserve authentication?

<details><summary>Worked answer</summary>No. The target line contains the encoded query in transmitted order. The proxy changes signed bytes after the signature was produced, so OCI reconstructs a different signing string. Complete the request before signing and preserve the signed target through transport. Comparing the exact target bytes is more useful here than generating a new RSA key.</details>

### A function stops working when its token expires

The Function's token file still contains an expired RPST. An operator broadens its read policy. After runtime renewal is repaired, authentication succeeds, but the worker requests an instance in `AppTest` while its policy grants access in `AppProd`. Which state needs repair at each stage?

<details><summary>Worked answer</summary>The first failure requires a current runtime-issued token and matching private key. A policy grant cannot extend token expiry. After credential renewal works, the second failure concerns the permitted target scope: the intended AppTest access needs an appropriate policy, or the worker must use its intended AppProd target. Rehashing or resigning cannot change either a token's expiry or a policy's scope.</details>

### A create succeeds but its response is lost

A create API supports a retry token. The first request uses token `job-42`, then times out after the server may have executed it. A retry has a current date and recomputed signature. Should it use `job-42` or a newly generated retry token?

<details><summary>Worked answer</summary>Preserve job-42 for another attempt at that same logical operation, within the API's token-validity contract. The service uses that identifier to recognize duplicate execution. The new date/signature authenticates the attempt; a new retry token can instead describe another create. Body bytes must remain available for the retry as described in section 6.</details>

The worker here both signs and sends each request. A browser that should download just one object needs a bounded grant without receiving the worker's signing credentials. [Pre-Signed URLs](08-presigned-urls.md) compares AWS query-signed links with OCI stored pre-authenticated grants. Its AWS Signature V4 example uses HMAC, a hash computed with a shared secret; the service verifies by secret-key recomputation. This differs from the RSA public-key verification taught here. [AWS specifies the HMAC-SHA256 variant](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_sigv-signing-elements.html).
