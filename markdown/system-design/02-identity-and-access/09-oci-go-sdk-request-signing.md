# OCI Request Signing in Go

An inventory worker renames a Compute instance to `api-2`. It sends `PUT /20160918/instances/ocid1.instance.oc1.phx.example` with the 23-byte JSON body `{"displayName":"api-2"}`. Before applying the update, OCI checks who sent the request and whether its signed fields match what arrived.

![The inventory worker sends its PUT, key ID, and signature. OCI rebuilds the signing string from the received request and verifies it with the public key matched to the key ID.](assets/oci-go-sdk-request-signing/01-sign-and-verify.svg)

The worker holds an RSA private key. OCI has the matching public key registered to an IAM user. Each side builds a **signing string** from selected request fields. If the bytes differ, OCI can't verify the signature with that public key.

Successful verification identifies an IAM **principal**. IAM policy decides whether that principal can update the instance. HTTPS encrypts the exchange and authenticates the server to the worker. [OCI request signatures](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm)

---

## 1. Building the signing string

![The PUT method becomes lowercase in the request-target line. A separate inventory GET shows how changing only the order of query parameters after signing changes the bytes OCI verifies.](assets/oci-go-sdk-request-signing/02-target-bytes.svg)

Use the lowercase field name, a colon and one ASCII space, then the field value. Join the lines with LF (`0x0a`) and end immediately after the last value. For a bodyless GET or DELETE, OCI requires three fields. They also form the start of the rename PUT's signing string.

```text
date: Mon, 30 Nov 2026 08:00:00 GMT
(request-target): put /20160918/instances/ocid1.instance.oc1.phx.example
host: iaas.us-phoenix-1.oraclecloud.com
```

Read the fields from the request that will be sent:

- `(request-target)` combines the lowercase method, one space, and the escaped path and query. Go's `req.URL.RequestURI()` supplies the escaped path and raw query. Encoding the query again can reorder keys or change `%20` to `+`. In the list example, `c1` stands for the compartment's resource ID. [OCI URL encoding rules](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm), [Go RequestURI](https://pkg.go.dev/net/url#URL.RequestURI)
- `host` comes from the effective request authority, including a transmitted port. Go uses `req.Host` when set and falls back to `req.URL.Host`. The OCI Go SDK's default signer prefers `URL.Host` when populated, so a custom `Request.Host` override can cause the signed host to differ from the one sent. [Go http.Request](https://pkg.go.dev/net/http#Request), [OCI Go SDK signer](https://github.com/oracle/oci-go-sdk/blob/master/common/http_signer.go)
- `date` is the request's HTTP timestamp in GMT. OCI uses `X-Date` when both headers are present. The Go example builds its own request and sets only `Date`. [OCI date header rules](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm)

The example uses the SDK's order. OCI reads the order declared in the `headers` parameter, so both sides must use that order. When accepting prebuilt requests, also decide how to handle repeated headers. The Cavage draft trims optional whitespace and joins repeated values in wire order with a comma and space. Reject duplicates for fields your profile treats as single-valued. [OCI header order](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm), [Cavage draft canonicalization rules](https://datatracker.ietf.org/doc/html/draft-cavage-http-signatures-08#section-2.3)

## 2. Binding the body to the PUT

![Both JSON bodies have 23 bytes. The signed digest starts with F92m for api-2. If api-3 arrives with the original signed header, its recomputed digest starts with OUVz, and OCI rejects the body.](assets/oci-go-sdk-request-signing/03-body-digest.svg)

If the JSON body changes from `api-2` to `api-3`, its length and media type stay the same. Hash the exact bytes with SHA-256 and encode the 32-byte result as Base64 for `X-Content-SHA256`. OCI verifies the signature over the advertised digest and compares it with a digest it computes from the received body. Changing the body alone fails the comparison. Changing the digest header also invalidates the signature over the headers.

The ordinary POST and PUT profile signs the length, type and digest. The Go SDK applies these fields to PATCH as well. Append the three lines below to the rename request's signing string. [OCI body coverage](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm), [Go SDK default signer](https://github.com/oracle/oci-go-sdk/blob/master/common/http_signer.go)

```text
content-length: 23
content-type: application/json
x-content-sha256: F92mEqx2HTqOOHeyFr/gQALQGqxySdsijFkZeTs9Cgw=
```

Measure and hash the serialized body before HTTP transfer framing. A serializer that appends a newline creates a different body. UTF-8 characters can occupy several bytes. If an operation supports compression, follow its digest contract and finish encoding the chosen bytes before signing. A zero-byte POST or PUT still requires `Content-Length: 0` and the empty-body digest `47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU=`. Confirm the transport actually emits the zero-length header. [OCI empty-body rules](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm)

## 3. Signing the six lines

The body hash is now one value within a six-line string. Hash the entire string with SHA-256, then pass that digest and the hash identifier to `rsa.SignPKCS1v15`. OCI calls this algorithm `rsa-sha256`. Encode the returned RSA signature bytes with standard padded Base64. The examples wrap the header for reading. Send one header value. [OCI signature format](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm), [Go RSA](https://pkg.go.dev/crypto/rsa#SignPKCS1v15)

```text
Authorization: Signature version="1",
  keyId="<tenancy_ocid>/<user_ocid>/<key_fingerprint>",
  algorithm="rsa-sha256",
  headers="date (request-target) host content-length content-type x-content-sha256",
  signature="<Base64 of the RSA signature>"
```

The tenancy and user IDs locate the account and caller. The fingerprint selects one registered public key for that user. The `headers` list supplies the order OCI needs to reconstruct the bytes. OCI version 1 uses this authorization scheme and PKCS#1 v1.5. RFC 9421 defines a different HTTP signature format, and RSA-PSS defines a different encoding for RSA signatures. [OCI signature version and key ID](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm), [RFC 9421](https://www.rfc-editor.org/rfc/rfc9421.html)

### Checking the request at the receiver

A verifier for this profile needs four checks. These are protocol responsibilities. The service can order them differently.

1. Parse the authorization parameters and validate the algorithm, version and field list against the operation's requirements. Otherwise a caller with a valid key could sign a shorter list that leaves out the target or body digest.
2. Resolve `keyId` to a trusted public key and principal. For a token-backed request, validate the token's issuer, expiry and applicable claims before trusting its key and identity.
3. Use the declared order to rebuild the signing string from the received target, authority and header values. Hash it and verify the decoded signature.
4. Check the signed date against the service clock. When the profile covers the body, hash the received bytes and compare with the signed digest. Use the authenticated principal for the IAM policy decision.

## 4. Following one PUT through Go

![Numbered sequence from NewSignedRequest to the HTTP response. The request constructor and the body hash share one payload copy. The signer attaches Authorization and returns the request. The worker then sends it using the HTTP client.](assets/oci-go-sdk-request-signing/06-put-signing-sequence.svg)

Read from top to bottom. Each vertical line belongs to the participant named above it. Solid arrows start calls or send requests. Dashed arrows carry results back. Step 2 asks Go to build the request and step 3 returns it with its length and `GetBody` function. The blue box marks where the signer computes both hashes. The green area contains the receiver's checks.

1. At step 1, the worker passes its final escaped URL, serialized payload, current time and a matched credential pair. The signer picks the PUT profile and copies the payload.
2. Steps 2 and 3 build a reader over that copy. Go sets `ContentLength` and `GetBody`. The signer hashes the same copy to set `X-Content-SHA256`. Go later uses the length field to emit the wire header. [Go request construction](https://pkg.go.dev/net/http#NewRequestWithContext)
3. Before step 4, `signingInput` derives the lines and the field names from one ordered list. The RSA call receives the hash of the lines. The returned signature is Base64-encoded into `Authorization` alongside the ordered names.
4. Step 6 hands the signed request to the worker. The worker owns the send in steps 7 and 8. An error during construction or signing returns before those steps.

## 5. Implementing the signer

The example accepts bodyless GET and DELETE and small JSON POST, PUT and PATCH requests. It takes the time, credentials and a URL from a trusted endpoint configuration. Finish changes to covered fields before calling the signer.

```go
package signing

import (
	"bytes"
	"context"
	"crypto"
	"crypto/rand"
	"crypto/rsa"
	"crypto/sha256"
	"encoding/base64"
	"fmt"
	"net/http"
	"strconv"
	"strings"
	"time"
)

type Credentials struct {
	KeyID      string
	PrivateKey *rsa.PrivateKey
}

func NewSignedRequest(
	ctx context.Context, method, rawURL string, payload []byte,
	now time.Time, creds Credentials,
) (*http.Request, error) {
	var withBodyHeaders bool
	switch method {
	case http.MethodPost, http.MethodPut, http.MethodPatch:
		withBodyHeaders = true
	case http.MethodGet, http.MethodDelete:
		if len(payload) != 0 {
			return nil, fmt.Errorf("%s profile requires an empty body", method)
		}
	default:
		return nil, fmt.Errorf("no signing profile for %q", method)
	}

	key := creds.PrivateKey
	if key == nil || key.N == nil || key.N.BitLen() < 2048 ||
		!visibleASCII(creds.KeyID) || strings.ContainsAny(creds.KeyID, "\"\\") {
		return nil, fmt.Errorf("invalid RSA credentials")
	}

	body := bytes.Clone(payload)
	req, err := http.NewRequestWithContext(ctx, method, rawURL, bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	if req.URL.Scheme != "https" || req.URL.Hostname() == "" ||
		req.URL.User != nil || strings.Contains(rawURL, "#") ||
		!visibleASCII(req.Host) || !visibleASCII(req.URL.RequestURI()) {
		return nil, fmt.Errorf("expected a configured HTTPS URL with an escaped target")
	}

	req.Header.Set("Date", now.UTC().Format(http.TimeFormat))
	if withBodyHeaders {
		req.Header.Set("Content-Type", "application/json")
		bodyDigest := sha256.Sum256(body)
		req.Header.Set("X-Content-SHA256", base64.StdEncoding.EncodeToString(bodyDigest[:]))
	}

	lines, names := signingInput(req, withBodyHeaders)
	digest := sha256.Sum256([]byte(lines))
	signature, err := rsa.SignPKCS1v15(rand.Reader, key, crypto.SHA256, digest[:])
	if err != nil {
		return nil, fmt.Errorf("sign OCI request: %w", err)
	}

	req.Header.Set("Authorization", fmt.Sprintf(
		`Signature version="1",keyId="%s",algorithm="rsa-sha256",headers="%s",signature="%s"`,
		creds.KeyID, names, base64.StdEncoding.EncodeToString(signature),
	))
	return req, nil
}

func signingInput(req *http.Request, withBodyHeaders bool) (string, string) {
	fields := [][2]string{
		{"date", req.Header.Get("Date")},
		{"(request-target)", strings.ToLower(req.Method) + " " + req.URL.RequestURI()},
		{"host", req.Host},
	}
	if withBodyHeaders {
		fields = append(fields,
			[2]string{"content-length", strconv.FormatInt(req.ContentLength, 10)},
			[2]string{"content-type", req.Header.Get("Content-Type")},
			[2]string{"x-content-sha256", req.Header.Get("X-Content-SHA256")},
		)
	}
	lines := make([]string, len(fields))
	names := make([]string, len(fields))
	for i, field := range fields {
		names[i] = field[0]
		lines[i] = field[0] + ": " + field[1]
	}
	return strings.Join(lines, "\n"), strings.Join(names, " ")
}

func visibleASCII(s string) bool {
	return s != "" && strings.IndexFunc(s, func(r rune) bool {
		return r < 0x21 || r > 0x7e
	}) == -1
}
```

To add a conditional rename, accept the version's ETag as an input, set `If-Match` during request construction, and add it to the profile's signed fields when the library should bind the precondition. OCI compares the ETag with the current resource version before applying the update. Keep credential acquisition and transport outside the function so both can change without changing the signed-byte rules. [OCI ETags and conditional operations](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/usingapi.htm)

## 6. Testing the signed bytes

Copy the code in section 5 into `signer.go` and the test below into `signer_test.go` in an empty directory. Run `go mod init example.com/signing` once, then `go test -v`. The test uses a disposable key and a literal expected signing string. If the signer and test shared a formatter, a formatting bug could pass both.

```go
package signing

import (
	"context"
	"crypto"
	"crypto/rand"
	"crypto/rsa"
	"crypto/sha256"
	"encoding/base64"
	"strings"
	"testing"
	"time"
)

func TestRenameSignature(t *testing.T) {
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	now := time.Date(2026, 11, 30, 8, 0, 0, 0, time.UTC)
	req, err := NewSignedRequest(context.Background(), "PUT",
		"https://iaas.us-phoenix-1.oraclecloud.com/20160918/instances/ocid1.instance.oc1.phx.example",
		[]byte(`{"displayName":"api-2"}`), now, Credentials{"local-test", key},
	)
	if err != nil {
		t.Fatal(err)
	}

	const prefix = `Signature version="1",keyId="local-test",algorithm="rsa-sha256",` +
		`headers="date (request-target) host content-length content-type x-content-sha256",signature="`
	auth := req.Header.Get("Authorization")
	encoded, ok := strings.CutPrefix(auth, prefix)
	if !ok || !strings.HasSuffix(encoded, `"`) {
		t.Fatal("unexpected authorization parameters")
	}
	sig, err := base64.StdEncoding.DecodeString(strings.TrimSuffix(encoded, `"`))
	if err != nil {
		t.Fatal(err)
	}

	const expected = `date: Mon, 30 Nov 2026 08:00:00 GMT
(request-target): put /20160918/instances/ocid1.instance.oc1.phx.example
host: iaas.us-phoenix-1.oraclecloud.com
content-length: 23
content-type: application/json
x-content-sha256: F92mEqx2HTqOOHeyFr/gQALQGqxySdsijFkZeTs9Cgw=`
	digest := sha256.Sum256([]byte(expected))
	if err := rsa.VerifyPKCS1v15(&key.PublicKey, crypto.SHA256, digest[:], sig); err != nil {
		t.Fatal(err)
	}
	withFinalLF := sha256.Sum256([]byte(expected + "\n"))
	if rsa.VerifyPKCS1v15(&key.PublicKey, crypto.SHA256, withFinalLF[:], sig) == nil {
		t.Fatal("signature unexpectedly verifies with a trailing LF")
	}
}
```

Add a local HTTPS receiver test to capture `Host`, `RequestURI`, `Content-Length` and the body as sent. Reconstruct and verify the signature independently. Run it with both HTTP/1.1 and HTTP/2 if the transport can use both.

| Change to test | Result to check |
|---|---|
| Escaped `%2F` in a path segment and repeated query keys | The wire target preserves the escaping and order. A reordered query fails signature verification. |
| Empty POST or PUT, then a PUT with UTF-8 JSON | The empty request has a zero length header and the empty digest. The UTF-8 request uses byte length. |
| `api-2` replaced with `api-3` after signing | The signature still verifies over the original header values. The body digest comparison fails. |
| Wrong verification key, unsupported algorithm, missing required signed field | The verifier rejects at key verification or profile validation. |
| Request started during credential rotation | Its key ID and signature use the same generation. |
| Response lost after the server commits | A retry can read the same bytes and sign again. A supported retry token identifies the original operation. |

For an independent crypto check, run `openssl dgst -sha256 -sign test-key.pem` on the exact signing-string fixture. Compare its raw output with the decoded Go signature from the same key. PKCS#1 v1.5 is deterministic for fixed inputs. For an SDK comparison, freeze the date and align the signed field order, authority and body profile. A read-only call with a registered test key can then check the live service contract.

## 7. Sending large bodies and retrying requests

### Getting a digest before the first send

![A seekable 5 GiB file is read once to compute the length and digest and a second time to send the same bytes. The two passes read about 10 GiB locally and send 5 GiB to OCI.](assets/oci-go-sdk-request-signing/07-body-replay.svg)

The rename payload fits in memory, so Go can create a reader over the copied bytes. A large body needs a different source. The authorization header depends on the digest, so the signer must finish the digest before the transport can send the headers.

| Source | Prepare the first send | Supply another attempt |
|---|---|---|
| Small byte slice | Hash an owned slice. Cap the maximum buffered size. | Create a new reader over the same slice. |
| Stable file | Count and hash from the starting offset, then rewind. Keep the file unchanged. | Reopen the file or seek to the recorded offset. |
| Non-seekable stream | Spool to a size-limited temporary file while counting and hashing. Clean it up on success or failure. | Reopen the spool. A consumed stream without a retained copy cannot supply another attempt. |

Reading from disk twice uses bounded memory but adds a full read before the upload begins. Keeping each 5 GiB body in memory would hold 5 GiB per concurrent upload. The choice affects both time to first byte and how many uploads the worker can admit at once.

Object Storage defines a separate profile for `PutObject` and `UploadPart`. Its minimum signed set covers the target, host and effective date. Oracle's signing documentation also requires signing the usual PUT body headers if the request includes them. The Go SDK's generated upload methods skip its ordinary body-hashing pass. Choose the rules per operation and test what the transport emits. When the operation permits omitting the signed digest, TLS protects the network exchange and a service-specific checksum can check the uploaded bytes. [OCI Object Storage PUT exception](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm), [Go SDK Object Storage client](https://github.com/oracle/oci-go-sdk/blob/master/objectstorage/objectstorage_client.go)

### Retrying after the response is lost

![The first create commits but its response is lost. The caller signs again at 08:00:04 and sends the same retry token. OCI recognizes the original create.](assets/oci-go-sdk-request-signing/04-retry-attempts.svg)

The next example is a create API that supports `opc-retry-token`. Both attempts carry `job-42` because they represent the same logical operation. Each application attempt takes a current date and credential pair, then signs the request it will send. Within one second the signatures can be identical if all signed inputs and the key stay the same. OCI documents a 24-hour token lifetime with possible earlier invalidation. When an operation lacks duplicate suppression, reconcile the result or use its conditional update contract before retrying an ambiguous write. [OCI retry tokens](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/usingapi.htm)

Keep the signed target, authority and body intact through transport. Stop automatic redirects on signed requests by default. For a redirect allowed by the API, validate the destination and sign a new request there. Go can replay a request under certain connection failures below the application retry loop, so those attempts can carry the original signature. [Go redirects](https://pkg.go.dev/net/http#Client), [Go transport retries](https://pkg.go.dev/net/http#Transport)

OCI rejects requests if the client and server clocks differ by more than five minutes. A captured request can still meet the time, credential and permission checks inside the window. When a protocol requires one-use requests, the receiver also needs to track signed identifiers for the entire acceptance window. [OCI clock skew](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/usingapi.htm)

## 8. Loading and rotating credentials

![Attempt A takes token 1 and key 1 before refresh and signs after publication with that same pair. Attempt B selects token 2 and key 2 after publication.](assets/oci-go-sdk-request-signing/05-credential-rotation.svg)

If attempt A reads token 1 before publication and takes its private key afterward, it signs with key 2. OCI resolves token 1 to public key 1 and rejects the signature. Publish one immutable record containing the key ID, private key and any expiry. Each attempt reads that record once.

For an IAM user, generate a supported RSA key pair, register the public key and configure its fingerprint with the matching private key. PEM is the text envelope around the key. In Go, use `pem.Decode` and the appropriate `crypto/x509` parser for PKCS#1 or PKCS#8 after handling encryption in the credential loader. Validate the key and match it to the configured identity at load time. A hardware-backed key can supply `crypto.Signer` so the private key stays in the device. [OCI key setup](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/apisigningkey.htm), [Go crypto.Signer](https://pkg.go.dev/crypto#Signer)

| Caller | Where credentials come from | Service request `keyId` |
|---|---|---|
| IAM user | Operator deploys private key and registers public key. | `<tenancy>/<user>/<fingerprint>` |
| Compute instance principal | VM presents its platform certificate to OCI Auth. The provider requests a token bound to a session public key. | `ST$<security_token>` |
| Function resource principal | Runtime supplies a resource principal session token (RPST) and matching private key. A file-backed provider can read renewed credentials. | `ST$<rpst>` |
| OKE workload identity | Provider obtains an RPST using a Kubernetes identity scoped by cluster, namespace and service account. | `ST$<rpst>` |

A VM uses its certificate key for the token exchange and its session key for subsequent service requests. OCI resolves the public key from the validated token. For VMs and functions, a dynamic-group rule selects the callers and IAM grants their permitted operations and resource scope. OKE uses workload identity policy conditions. [Instance principals](https://docs.oracle.com/en-us/iaas/Content/Identity/Tasks/callingservicesfrominstances.htm), [Functions resource principals](https://docs.oracle.com/en-us/iaas/Content/Functions/Tasks/functionsaccessingociresources.htm), [OKE workload identity](https://docs.oracle.com/en-us/iaas/Content/ContEng/Tasks/contenggrantingworkloadaccesstoresources.htm)

Register a new user public key and prove it works before publishing the matching private key and key ID. Retire the previous registration after clients and in-flight requests have drained. For renewable credentials, refresh before expiry, add jitter across replicas and share one in-flight refresh per process. On a failed refresh, keep using the last valid pair while its lifetime allows. Bound the attempts and report acquisition failure once no valid record is available.

## 9. Diagnosing failed requests

| Observation | First evidence to inspect |
|---|---|
| Direct call succeeds. The proxy path returns `401 NotAuthenticated`. | Compare effective authority, escaped target, query order and signed values as received. |
| GET succeeds. PUT fails. | Inspect wire length, content type, digest coverage and exact body bytes. Include an empty-body case. |
| Failures cluster near refresh or deployment. | Compare credential generation, token expiry and service/client clock skew. |
| The service returns `404 NotAuthorizedOrNotFound`. | Check resource existence, region, principal and policy scope. IAM changes can take time to propagate. |
| A write times out after it may have committed. | Check whether the operation supports duplicate suppression and whether the retry uses the same token and payload. |

Record OCI's error code, `opc-request-id`, operation, endpoint host, credential generation and retry decision. Compare exact bytes in a controlled fixture. Keep authorization values and raw signing strings out of production logs because they can contain tokens, identifiers or sensitive query values. [OCI API errors](https://docs.oracle.com/en-us/iaas/Content/API/References/apierrors.htm), [OCI request IDs](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/usingapi.htm), [IAM policy propagation](https://docs.oracle.com/en-us/iaas/Content/Identity/Tasks/managingpolicies.htm)

### Practice

Where would you add `If-Match` for a conditional rename, and how would you detect a transport wrapper changing it?

<details><summary>Worked answer</summary>Set the ETag before signing. Add <code>if-match</code> to both the signing string and the declared order through the same field list. Verify the original request, then change the ETag and assert that RSA verification fails.</details>

How can the worker sign a non-seekable 5 GiB body with 128 MiB of free memory? What can it reuse after a timeout?

<details><summary>Worked answer</summary>Spool to a size-limited file while counting and hashing the input. After the digest is ready, sign and send from the start of that file. Reopen the file to reproduce the bytes on a retry. The operation's retry and reconciliation contract determines whether to send again.</details>

### Related notes

- [API Keys and Request Signing](03-api-keys-and-request-signing.md) derives shared-secret and public-key authentication.
- [Pre-Signed URLs](08-presigned-urls.md) covers delegating limited access to a caller without distributing signing credentials.
