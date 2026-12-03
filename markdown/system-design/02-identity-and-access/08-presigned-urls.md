# Presigned URLs

| Example | Where the file starts | Access provided by the PAR |
| --- | --- | --- |
| Upload a video from a laptop | A local file | Write access to one object in a private bucket. |
| Download a private invoice | A PDF already in Object Storage | Read access to that PDF until the grant expires. |
| Upload a backup from a server | A backup archive on the server | Write access without giving the backup process an OCI API key. |

Oracle Cloud Infrastructure (OCI) calls this mechanism a **pre-authenticated request (PAR)**. An authorized backend creates the PAR through OCI and gives the client its access URL. The client presents that URL when reading or writing the permitted object. [OCI PAR overview](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests.htm)

## 1. Uploading a local file to a private bucket

Acme operates an OCI tenancy with Object Storage namespace `acmeprod` and private bucket `uploads-prod`. The namespace belongs to the tenancy. IAM policies control which OCI identities may access its resources. [OCI namespaces](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/understandingnamespaces.htm)

User 42 signs in to Acme's application and wants to upload the 20 MiB file `video-7.mp4` from a laptop. The app's database has metadata `id = 7`, `owner_id = 42`, and `status = uploading`. The file bytes are on the laptop; the destination object has not been created yet. The commands use `curl` on this laptop.

![The laptop requests an upload URL from the backend, then sends the local file directly to OCI. OCI authorizes the PUT before allowing the object write.](assets/presigned-urls/oci-upload-sequence.svg)

At step 1, the client requests upload instructions. The backend checks the app login token, the video record's `owner_id`, and the upload state. It selects the object name `incoming/user-42/video-7.mp4`. An object name identifies a file within a bucket; `/` characters are part of that name.

At steps 2 and 3, the backend uses its OCI identity to make a signed API call and create a write-only PAR for that object with a 15-minute expiry. That identity is the PAR creator. OCI returns an access URI and a management ID. At step 4, the backend returns the full upload URL and instructions to the laptop.

At step 5, `curl` sends the video directly to Object Storage. OCI checks the PAR and its creator's current permissions, then permits the write. Step 6 acknowledges successful storage. The backend handles access decisions and URL issuance; the file transfer runs from the laptop to OCI.

## 2. Signing the PAR creation request

![The creation body produces digest D and byte length L. Date, method and path, host, length, content type, and D form the signing string used to compute the signature.](assets/presigned-urls/oci-create-signature.svg)

The signed request in step 2 is `CreatePreauthenticatedRequest`. Its body is JSON describing the grant: `name`, `objectName`, `accessType`, and `timeExpires`. The video bytes are sent later using the returned PAR URL.

The SDK computes `D = Base64(SHA-256(body bytes))` and `L = byte length(body bytes)`. It substitutes those values into the six-line **signing string** in the figure. `(request-target)` contains the lowercase method and escaped path, plus the query string when present. The other lines contain the request's host, date, content length, content type, and body digest. [OCI signing fields](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm)

For this example, the backend holds an IAM user's RSA private key, and OCI has the matching public key registered to that user. RSA-SHA256 hashes the complete signing string and signs the result with the private key. The SDK Base64-encodes the signature bytes for the request's `Authorization` header. The body digest and the signature are separate values. [API signing keys](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/apisigningkey.htm), [SDK signer](https://github.com/oracle/oci-python-sdk/blob/master/src/oci/signer.py)

The following header is schematic and wrapped for reading. The SDK sends one header value. The fingerprint selects the public key; `headers` specifies the signing-string order.

```text
Authorization: Signature version="1",
  keyId="<tenancy_ocid>/<user_ocid>/<public_key_fingerprint>",
  algorithm="rsa-sha256",
  headers="date (request-target) host content-length content-type x-content-sha256",
  signature="<Base64 RSA signature>"
```

OCI reconstructs the signing string, verifies the signature, checks the body digest and date, and evaluates IAM policy. Creating this write grant requires `PAR_MANAGE`, `OBJECT_CREATE`, and `OBJECT_OVERWRITE`. [Signing rules](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/signingrequests.htm), [PAR permissions](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests.htm)

> [!NOTE]
> OCI-hosted backends can use instance or resource principal signers. [OCI Request Signing in Go](09-oci-go-sdk-request-signing.md) explains those identities and signing-string construction.

### Including an additional input

A supported body field is already covered by the digest. Changing the authorized `objectName`, for example, changes the JSON, its digest, and the signature. The backend must validate user input and check permission before signing it.

For an API you control, custom application fields can be placed in its signed body. Additional signed headers require sender and receiver agreement on the covered fields and their encoding. OCI's standard Python signer has a fixed header list, and PAR creation accepts its documented schema. Application-only values such as `owner_id` remain app metadata; signing or storing them does not add conditions to the PAR. [SDK header list](https://github.com/oracle/oci-python-sdk/blob/master/src/oci/signer.py), [PAR schema](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/object_storage/models/oci.object_storage.models.CreatePreauthenticatedRequestDetails.html)

## 3. Creating the PAR and reading OCI's response

### Backend request to OCI

This example uses the Phoenix Object Storage endpoint. Timestamps below are illustrative UTC values. The SDK supplies the signature, digest, and serialized body length.

```http
POST /n/acmeprod/b/uploads-prod/p HTTP/1.1
Host: objectstorage.us-phoenix-1.oraclecloud.com
Content-Type: application/json
Date: Tue, 01 Dec 2026 14:00:00 GMT
Authorization: Signature <parameters from section 2>
Content-Length: <serialized body length>
x-content-sha256: <Base64 SHA-256 of the body>

{
  "name": "video-7-upload",
  "objectName": "incoming/user-42/video-7.mp4",
  "accessType": "ObjectWrite",
  "timeExpires": "2026-12-01T14:15:00Z"
}
```

`ObjectWrite` grants writes to the named object. `ObjectRead` grants reads, and `ObjectReadWrite` grants both. Broader bucket and prefix grants use the appropriate `AnyObject*` access type. [Creation fields](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/object_storage/models/oci.object_storage.models.CreatePreauthenticatedRequestDetails.html)

### OCI response to the backend

```http
HTTP/1.1 200 OK
Content-Type: application/json
opc-request-id: <OCI request ID>

{
  "id": "<PAR_ID>",
  "name": "video-7-upload",
  "accessUri": "/p/<PAR_SECRET>/n/acmeprod/b/uploads-prod/o/incoming/user-42/video-7.mp4",
  "objectName": "incoming/user-42/video-7.mp4",
  "accessType": "ObjectWrite",
  "timeCreated": "2026-12-01T14:00:00Z",
  "timeExpires": "2026-12-01T14:15:00Z"
}
```

> [!NOTE]
> `<PAR_SECRET>` is the opaque secret OCI returns after `/p/`. Presenting it in the URL lets the laptop use this grant without an OCI API key. Anyone holding the URL can perform its permitted operation while the grant remains valid. The backend's RSA private key stays on the backend. [PAR access](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests.htm)

The backend prepends the regional HTTPS endpoint to `accessUri` to form the full URL. It saves `id` for authenticated PAR management; `opc-request-id` identifies the creation call for troubleshooting. [Response fields](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/object_storage/models/oci.object_storage.models.PreauthenticatedRequest.html)

The secret URI is returned only at creation. Retain it securely if it must be reused. [URL availability](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests_topic-To_create_a_preauthenticated_request_for_all_objects_in_a_bucket.htm)

## 4. Uploading with curl

![The app returns JSON instructions. The curl client uses their URL, method, and headers for a separate PUT whose body contains the file bytes.](assets/presigned-urls/oci-response-to-upload.svg)

The app response's `Content-Type: application/json` describes its response body. The `headers` object inside that JSON describes headers for the later upload request. The app chooses this response format.

### Requesting the upload URL

Run the commands in Bash on the laptop with `curl`, `jq`, and the local file available. `APP_TOKEN` is an application login token. The sample `/api/...` routes belong to Acme's application.

```bash
set -euo pipefail
APP=https://app.example.com

issued=$(curl -fsS -X POST \
  -H "Authorization: Bearer $APP_TOKEN" \
  "$APP/api/videos/7/upload-url")
```

The app responds with headers and a JSON body:

```http
HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: no-store

{
  "url": "https://objectstorage.us-phoenix-1.oraclecloud.com/p/<PAR_SECRET>/n/acmeprod/b/uploads-prod/o/incoming/user-42/video-7.mp4",
  "method": "PUT",
  "headers": {"Content-Type": "video/mp4"},
  "expiresAt": "2026-12-01T14:15:00Z"
}
```

`issued` captures the JSON body. `Cache-Control: no-store` asks HTTP caches to avoid retaining this response containing the secret URL.

### Sending the local file

```bash
PUT_URL=$(jq -er '.url' <<<"$issued")
content_type=$(jq -er '.headers["Content-Type"]' <<<"$issued")
curl -fsS --include --upload-file video-7.mp4 \
  -H "Content-Type: $content_type" "$PUT_URL"
```

`--upload-file` sends `PUT` with the local file as its raw body. The URL supplies the destination host and path. The client sends the app token only to the app endpoint; the storage request presents the PAR URL. [PAR PUT examples](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests_topic-Working_with_PreAuthenticated_Requests.htm)

### OCI authorization during this PUT

![OCI checks the PAR and the creator's current IAM permissions before allowing the object operation.](assets/presigned-urls/oci-par-validation.svg)

OCI authorizes the incoming request before allowing the object write. The diagram groups these logical checks:

1. The PAR still exists, has not expired, permits `PUT`, and covers the requested object.
2. The creator still holds the permissions required for that access.

Here the creator is the backend's OCI IAM user. A PAR created at 14:00 with expiry 14:15 can stop working sooner: if the creator loses required write permission at 14:05, uploads fail once that change takes effect. The laptop needs only the URL for this check. [Creator permissions are checked on each use](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests.htm)

### Successful upload response

```http
HTTP/1.1 200 OK
ETag: "<object etag>"
opc-request-id: <OCI upload request ID>
Content-Length: 0
```

The response has an empty body. `--include` displays its headers; the client checks the status rather than trying to parse another JSON object. An ETag identifies an object representation and supports conditional operations. [PutObject response](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/object_storage/client/oci.object_storage.ObjectStorageClient.html#oci.object_storage.ObjectStorageClient.put_object)

Storage success lets the app start any required content validation. Authorization of the PUT has already happened; deciding whether to publish the uploaded video is a later application operation.

## 5. Scope, expiry, and uploaded content

![The URL contains a secret, tenancy namespace, bucket, and object name. PAR metadata holds access type, expiry, creator, and the separate management ID.](assets/presigned-urls/oci-url-scope.svg)

The URL carries the PAR secret alongside the namespace, bucket, and object name. Changing this single-object PAR's path to `video-8.mp4` cannot expand the grant. [PAR scope](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests.htm)

### Expiry and retries

OCI enforces `timeExpires`. The app's `expiresAt` field helps the client decide when to ask for fresh instructions; editing that field cannot extend the PAR. After expiry, the app rechecks access before creating another grant. The 15-minute lifetime is an application choice. [Expiry field](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/object_storage/models/oci.object_storage.models.CreatePreauthenticatedRequestDetails.html#oci.object_storage.models.CreatePreauthenticatedRequestDetails.time_expires)

A valid PAR can be reused. Retrying a single-object PUT resends the whole file and can replace the current object. `If-None-Match: *` can make a particular PUT create-only, but a native PAR does not require its holder to send that header. [Conditional PUT](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/object_storage/client/oci.object_storage.ObjectStorageClient.html#oci.object_storage.ObjectStorageClient.put_object)

### Content checks and publication

The PAR creation schema has no field binding an upload to a media type, size limit, or expected checksum. The app's `Content-Type: video/mp4` instruction sets a label. Applications must inspect uploaded bytes to establish their format and acceptability. OCI can check a supplied `Content-MD5` for transfer corruption, but a client choosing both bytes and checksum can make them agree. [PAR schema](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/object_storage/models/oci.object_storage.models.CreatePreauthenticatedRequestDetails.html), [Upload checksums](https://docs.oracle.com/en-us/iaas/tools/oci-cli/latest/oci_cli_docs/cmdref/os/object/put.html)

For this app, a worker reads the incoming video, validates it, and writes the accepted bytes to `approved/user-42/video-7.mp4`. The app records that approved object name and marks video `7` as `ready`. The upload PAR covers only the incoming name, so reusing it cannot modify the approved copy. A single upload attempt should produce one approved copy; later attempts use new object names.

The client can trigger that processing through an app completion route. The backend verifies the stored object before accepting the active upload attempt's transition to `validating`. Repeated completion requests reuse that attempt's result instead of republishing a ready record.

```bash
curl -fsS -X POST -H "Authorization: Bearer $APP_TOKEN" \
  "$APP/api/videos/7/complete"
# App response: {"status":"validating"}
```

## 6. Multipart uploads and the request path

For a second upload, user 42 selects the 2 GiB file `video-8.mp4`. The app allocates record `8` and object name `incoming/user-42/video-8.mp4` in the same bucket, with a one-hour PAR lifetime. Dividing the file into 64 MiB parts produces 32 independently retryable transfers. OCI recommends multipart uploads above 100 MiB. [Multipart overview](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingmultipartuploads.htm)

![The backend issues a write PAR. The laptop initiates a multipart upload with OCI, sends numbered parts directly, retries a failed part, commits, and notifies the app.](assets/presigned-urls/oci-multipart-upload.svg)

The first two arrows summarize the existing PAR issuance flow, including its signed call to OCI. Multipart adds a storage-side upload ID and requests for initiation, parts, and commit. The backend still handles small authorization and tracking requests; part bytes move directly from the laptop to OCI.

> [!NOTE]
> The initial PAR response can be the same for single and multipart uploads. The client starts multipart mode by sending `opc-multipart: true` on the PUT. OCI then returns JSON containing `uploadId` and a multipart `accessUri`; a successful single-file PUT returns an empty body.

### Initiating the upload

Request a write PAR for video `8`, then initiate against that URL. This PUT creates upload state; it does not contain the video bytes.

```bash
multipart_issued=$(curl -fsS -X POST \
  -H "Authorization: Bearer $APP_TOKEN" \
  "$APP/api/videos/8/upload-url")
MPU_PUT_URL=$(jq -er '.url' <<<"$multipart_issued")
started=$(curl -fsS -X PUT -H 'opc-multipart: true' \
  -H 'Content-Type: video/mp4' "$MPU_PUT_URL")
```

The JSON response includes these fields:

```json
{
  "uploadId": "<UPLOAD_ID>",
  "accessUri": "/p/<MULTIPART_SECRET>/n/acmeprod/b/uploads-prod/u/incoming/user-42/video-8.mp4/id/<UPLOAD_ID>/"
}
```

Combine the original endpoint with this returned URI. Preserve its secret path and trailing slash; part numbers are appended to it. The multipart URI can differ from the original object PAR URI. [PAR multipart initiation](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests_topic-Working_with_PreAuthenticated_Requests.htm)

```bash
STORAGE_ENDPOINT=${MPU_PUT_URL%%/p/*}
MPU_URL="$STORAGE_ENDPOINT$(jq -er '.accessUri' <<<"$started")"
UPLOAD_ID=$(jq -er '.uploadId' <<<"$started")
```

At step 5, register this upload ID with the app so it can track the attempt and clean it up if the laptop disappears. This is an app-defined endpoint. Before saving the association, the backend verifies the upload ID against the object name already assigned to record `8`, using authenticated multipart inspection.

```bash
curl -fsS -H "Authorization: Bearer $APP_TOKEN" \
  --json "$(jq -nc --arg id "$UPLOAD_ID" \
    '{uploadId: $id, partSize: 67108864}')" \
  "$APP/api/videos/8/multipart"
```

### Uploading and retrying parts

```bash
mkdir video-8-parts
split -b 67108864 video-8.mp4 video-8-parts/part-

part_number=1
for part_file in video-8-parts/part-*; do
  curl -fsS --upload-file "$part_file" "${MPU_URL}${part_number}"
  part_number=$((part_number + 1))
done
```

Run the loop with the earlier `set -e` setting so a failed transfer stops execution before commit. The local split files duplicate the source bytes on disk; a production client can read byte ranges instead. Independent part requests can run concurrently with a bounded worker count. [Part ordering and parallel uploads](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingmultipartuploads_topic-Using_the_Multipart_Upload_API.htm)

If part 2 fails before commit, retry its same bytes at the same part number:

```bash
curl -fsS --include --upload-file video-8-parts/part-ab "${MPU_URL}2"
```

Previously uploaded parts remain associated with `UPLOAD_ID`. Uploading the same part number again replaces that part for completion; keep one attempt per part in flight. The client must retain the source file and its part-number mapping to resume reliably. [Part retries and replacement](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingmultipartuploads_topic-Using_the_Multipart_Upload_API.htm)

### Committing or aborting

After all 32 parts have succeeded, commit through the multipart access URI:

```bash
curl -fsS --include -X POST "$MPU_URL"
```

OCI's documented PAR completion request is a POST to this URI without a commit JSON body. After successful completion, the assembled object is available at the assigned object name. This PAR convenience flow differs from the authenticated `CommitMultipartUpload` SDK call, which accepts part-number and ETag pairs. [PAR completion](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests_topic-Working_with_PreAuthenticated_Requests.htm), [SDK commit model](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/object_storage/models/oci.object_storage.models.CommitMultipartUploadDetails.html)

The client then notifies the app. The backend checks the caller and stored object before starting validation; a client report alone does not establish successful storage.

```bash
curl -fsS -X POST -H "Authorization: Bearer $APP_TOKEN" \
  "$APP/api/videos/8/complete"
```

To cancel an uncommitted upload instead, stop its part requests and abort it:

```bash
curl -fsS --include -X DELETE "$MPU_URL"
```

This removes unfinished upload parts. It is separate from deleting the PAR grant or deleting a completed object. Configure a lifecycle rule to remove abandoned multipart uploads; unfinished parts incur storage charges until cleanup. [Abort through a PAR](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests_topic-Working_with_PreAuthenticated_Requests.htm), [Multipart cleanup](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usinglifecyclepolicies.htm)

### Changes to application state

| Concern | Single PUT | Multipart |
| --- | --- | --- |
| Transfer requests | One PUT sends the whole file. | Initiation, numbered PUTs, then commit. |
| Retry | Resend the whole file. | Resend the failed part using the same upload ID and part number. |
| Client state | Object URL and local file. | Upload URI, upload ID, source-file identity, part size, and completed-part mapping. |
| Backend tracking | Owner, object name, PAR ID, expiry, upload status. | Also retain the upload ID and attempt identity for inspection and cleanup. |
| Completion | Successful PUT creates the object. | Parts remain incomplete until commit succeeds. |
| Abandonment | A failed request needs retry or a new attempt. | Uploaded parts remain until commit, abort, or configured cleanup. |

Keep metadata `uploading` until storage completion and the expected object size are verified, then move through `validating` to `ready`. If access expires during a long upload, the client returns to the app for recovery using the recorded upload ID. A newly issued object PAR is not a substitute for retaining multipart state.

This native PAR flow lets the client commit directly to OCI. The app completion endpoint controls application state and publication. A design requiring the backend to enforce the exact committed part list needs an access mechanism that separates permission to upload parts from permission to commit.

## 7. Downloading the approved object

![The backend creates an ObjectRead PAR for the approved video. The curl client requests its URL and receives file bytes in the response body.](assets/presigned-urls/oci-download-sequence.svg)

The backend checks app access and the `ready` state, then creates an `ObjectRead` PAR for the approved object name saved in section 5. Its OCI identity needs read permission for that object. The app returns `{"method":"GET","url":"<complete read PAR URL>"}`.

```bash
download=$(curl -fsS -X POST \
  -H "Authorization: Bearer $APP_TOKEN" \
  "$APP/api/videos/7/download-url")
GET_URL=$(jq -er '.url' <<<"$download")
curl -fsS --dump-header download-headers.txt \
  --output downloaded-video-7.mp4 "$GET_URL"
```

The GET undergoes the same PAR and creator-permission checks. Its successful response carries the video bytes in the body. `--output` saves those bytes, while `--dump-header` writes the headers separately. [PAR reads](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests_topic-Working_with_PreAuthenticated_Requests.htm)

```http
HTTP/1.1 200 OK
Content-Type: video/mp4
Content-Length: 20971520
ETag: "<approved object etag>"

<20 MiB of video bytes>
```

## 8. Revoking access

![The backend deletes the PAR using its management ID. A later request through the copied URL is denied.](assets/presigned-urls/oci-revoke-sequence.svg)

The backend deletes a PAR through an authenticated OCI call using its saved ID. The deleted grant can no longer authorize requests. Deletion cannot remove downloaded copies or undo an object already uploaded. [Deleting a PAR](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests_topic-To_delete_a_preauthenticated_request.htm)

Coordinate issuance and revocation so a concurrent creation cannot return an untracked grant after access is revoked. Stop issuing new URLs and delete outstanding PARs when the app withdraws access. Logging out of the application alone does not delete its issued grants. [PAR validity](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests.htm)

For multipart uploads, grant revocation and part cleanup are separate operations. Track and abort abandoned upload IDs rather than treating URL expiry as cleanup. Revocation also cannot erase cached or saved copies of downloaded content.

## 9. Diagnosing failures

| Observed failure | Check and reason |
| --- | --- |
| The app refuses to issue a URL | Check the login token, record owner, and upload state. |
| OCI rejects creation authentication | Check signing credentials, registered public key, clock, and signed fields. |
| An issued URL is denied | Check target, method, expiry, grant deletion, and creator permissions. |
| JSON parsing fails after a successful upload | PUT normally returns an empty body. PAR creation and multipart initiation return JSON. |
| Multipart data is missing after part uploads | Check whether commit succeeded for the intended upload ID and all intended parts completed. |
| The stored bytes are unexpected | Check that PUT used raw file bytes and that the app validated the object. |

Log app user ID, video ID, PAR ID, expiry, and OCI request IDs; include upload ID and part number for multipart failures. Redact secret URLs, including the multipart access URI. Storage logs expose object names, request IDs, status codes, and an `isPar` flag. [Object Storage logging](https://docs.oracle.com/en-us/iaas/Content/Logging/Reference/details_for_object_storage.htm)

## 10. Appendix: the equivalent AWS S3 flow

The backend performs the same app access check and presigns an S3 `PutObject`. With AWS credentials available, the SDK computes the URL locally; no individual grant is created through an S3 API call. [Boto3 presigning](https://docs.aws.amazon.com/boto3/latest/guide/s3-presigned-urls.html)

```python
import boto3
from botocore.config import Config

s3 = boto3.client(
    "s3", region_name="us-west-2",
    config=Config(signature_version="s3v4"),
)
url = s3.generate_presigned_url(
    "put_object",
    Params={
        "Bucket": "uploads-prod",
        "Key": "incoming/user-42/video-7.mp4",
        "ContentType": "video/mp4",
    },
    ExpiresIn=900,
)
instructions = {
    "url": url,
    "method": "PUT",
    "headers": {"Content-Type": "video/mp4"},
}
```

The app returns the same instruction shape as in section 4. The laptop can use the same `curl --upload-file` command. The URL carries signed query parameters; this abbreviated example is one continuous URL when used:

```text
https://uploads-prod.s3.us-west-2.amazonaws.com/incoming/user-42/video-7.mp4
?X-Amz-Algorithm=AWS4-HMAC-SHA256
&X-Amz-Credential=<access-key-id>/<date>/us-west-2/s3/aws4_request
&X-Amz-Date=<UTC-timestamp>
&X-Amz-Expires=900
&X-Amz-SignedHeaders=content-type;host
&X-Amz-Signature=<hex-signature>
```

SigV4 derives a signing key from the AWS secret access key using date, region, and service, then computes HMAC-SHA256 over a string containing the canonical request's hash. The canonical request covers the method, path, query, and signed headers. Temporary credentials add `X-Amz-Security-Token`. [S3 query-string authentication](https://docs.aws.amazon.com/AmazonS3/latest/developerguide/sigv4-query-string-auth.html)

This S3 example binds `Content-Type: video/mp4` into the signature. Its usual `UNSIGNED-PAYLOAD` setting still allows different file bytes with that label. Signed checksums or POST policies can impose further constraints. [Canonical request](https://docs.aws.amazon.com/AmazonS3/latest/developerguide/sigv4-query-string-auth.html), [POST policies](https://docs.aws.amazon.com/AmazonS3/latest/API/sigv4-HTTPPOSTConstructPolicy.html)

| Question | OCI native PAR | AWS S3 SigV4 presigned URL |
| --- | --- | --- |
| What does the backend sign? | The OCI call creating the PAR. | The future storage request. |
| Who produces the URL? | OCI returns `accessUri`; the app adds the endpoint. | SDK returns the complete signed URL. |
| Where is authorization carried? | Opaque secret in the `/p/` path. | Signed query parameters. |
| Is this upload's media type bound? | An app instruction outside the PAR grant. | A signed header in this example. |
| How is one URL revoked? | Delete its PAR ID. | Local presigning returns no individually deletable S3 grant. |

[OCI creation schema](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/object_storage/models/oci.object_storage.models.CreatePreauthenticatedRequestDetails.html), [S3 URL behavior](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html)

For temporary AWS credentials, the earlier of URL expiry and credential expiry bounds validity; policies can impose additional limits. Stopping app issuance leaves existing S3 URLs usable until their authorization expires or relevant credentials or policies change. [S3 expiry and revocation](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html)

### How OCI, Google Cloud and Azure differ

In all four flows below, the video goes straight to object storage. S3, OCI and Google Cloud create the upload ID or session URL. The API or the app can ask for it, depending on the flow. Azure's block uploads don't have an upload ID.

|                                          | S3 flow above                                                | OCI with a PAR                                               | Google Cloud resumable upload                           | Azure block blob with a SAS                          |
| ---------------------------------------- | ------------------------------------------------------------ | ------------------------------------------------------------ | ------------------------------------------------------- | ---------------------------------------------------- |
| What the app gets from the API           | a presigned URL for each part                                | one **pre-authenticated request (PAR)** URL                  | one session URL                                         | one **shared access signature (SAS)** URL            |
| Who starts the upload                    | the API calls `CreateMultipartUpload`                        | the app sends `PUT` to the PAR URL with `opc-multipart: true` | usually the API                                         | no start request                                     |
| What object storage returns at the start | an upload ID, to the API                                     | `uploadId` and `accessUri`, to the app                       | a session URL in the `Location` header, to the API      | nothing; the app chooses a block ID for each block   |
| How the app sends data                   | a `PUT` to each part's URL                                   | a `PUT` to `accessUri` followed by the part number           | a `PUT` to the session URL, in one request or in chunks | `Put Block` with each block ID                       |
| How it finishes                          | the API calls `CompleteMultipartUpload` with part numbers and ETags | the app sends `POST` to `accessUri`; Oracle's example has no body | the upload finishes when all the data has arrived       | the app or API calls `Put Block List` with block IDs |

**S3:** the AWS SDK signs URLs [without calling S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html), but starting the upload requires [a request to S3](https://docs.aws.amazon.com/AmazonS3/latest/API/API_CreateMultipartUpload.html).

**OCI:** the API calls Object Storage to [create the PAR](https://docs.oracle.com/en-us/iaas/tools/python/latest/api/object_storage/client/oci.object_storage.ObjectStorageClient.html). It then gives the PAR URL to the app, which [starts the multipart upload, sends its parts and commits it](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingpreauthenticatedrequests_topic-Working_with_PreAuthenticated_Requests.htm). The first response goes to the app, so the API doesn't know `uploadId` unless the app sends it. OCI's authenticated API works more like S3. `CreateMultipartUpload` returns an upload ID, and `CommitMultipartUpload` needs [each part number and ETag](https://docs.oracle.com/en-us/iaas/Content/Object/Tasks/usingmultipartuploads_topic-Using_the_Multipart_Upload_API.htm). The [presigned URLs note](../02-identity-and-access/08-presigned-urls.md#6-multipart-uploads-and-the-request-path) follows the PAR flow step by step.

**Google Cloud:** in most cases, Google suggests that [the server starts the upload](https://docs.cloud.google.com/storage/docs/access-control/signed-urls) and gives the session URL to the client. Anyone with [that URL](https://docs.cloud.google.com/storage/docs/resumable-uploads) can upload to the session without a signed request, so keep it private. It expires after a week. After an interruption, the client asks [how much data was saved](https://docs.cloud.google.com/storage/docs/performing-resumable-uploads) and continues from there. Google Cloud also has an XML multipart API that's [compatible with S3's](https://docs.cloud.google.com/storage/docs/multipart-uploads).

**Azure:** a SAS with write permission can allow both [`Put Block`](https://learn.microsoft.com/en-us/rest/api/storageservices/put-block) and [`Put Block List`](https://learn.microsoft.com/en-us/rest/api/storageservices/put-block-list). The list uses block IDs and doesn't need ETags. A user delegation SAS is signed with a key the API first [requests from Azure Storage](https://learn.microsoft.com/en-us/rest/api/storageservices/create-user-delegation-sas). Uncommitted blocks are removed if a week passes after the last successful `Put Block` without another successful `Put Block` or `Put Block List`.

To use the OCI flow, Vireo would change these steps:

1. After saving `surf-video` and `vireo-upload-1`, the API creates a PAR that can write only to `originals/surf-video/vireo-upload-1`. It returns the PAR URL to the app.
2. The app uses that URL to start the multipart upload. OCI returns `uploadId` and `accessUri` to the app, which sends `uploadId` to the API. Before saving it in `vireo-upload-1`, the API uses its own OCI credentials to check that the upload is for the right object.
3. The app sends the parts to OCI, then uses `accessUri` to commit the upload. It doesn't need to ask the API for each part's URL.
4. The app calls `POST /uploads/vireo-upload-1/complete`. The API checks the object's name and size in OCI. Then it saves source 1, job 1 and an outbox event in one transaction. If the app stops after the commit but before this call, a background job can find the object and finish this step.

In all four flows, Vireo checks the object in storage before it saves the source and job. A message from the app saying the upload finished isn't enough.
