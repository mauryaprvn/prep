#!/usr/bin/env python3
"""Draw compact OCI PAR figures for the presigned URL note."""

from html import escape
from pathlib import Path


ASSETS = Path(__file__).resolve().parents[1] / "markdown/system-design/02-identity-and-access/assets/presigned-urls"
BLUE = "#34658a"
GREEN = "#39745a"
GRAY = "#69737c"


class Figure:
    def __init__(self, title, height, description):
        self.height = height
        self.parts = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="860" height="{height}" viewBox="0 0 860 {height}" role="img" xml:space="preserve">
<title>{escape(title)}</title><desc>{escape(description)}</desc>
<defs>''']
        for name, color in [("blue", BLUE), ("green", GREEN), ("gray", GRAY)]:
            self.parts.append(f'<marker id="{name}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 8 4 0 8z" fill="{color}"/></marker>')
        self.parts.append('''</defs><style>
text { white-space: pre; font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; font-size: 13px; fill: #26323b }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12px }
.title { font-size: 14px; font-weight: 600 }
.small { font-size: 11.5px; fill: #65717a }
.actor { font-size: 13px; font-weight: 600 }
</style>''')
        self.parts.append(f'<rect x=".5" y=".5" width="859" height="{height - 1}" rx="6" fill="white" stroke="#dce1e5"/>')
        self.text(24, 27, title, "title")

    def text(self, x, y, value, cls="", anchor="start", color=None):
        fill = f' style="fill:{color}"' if color else ""
        self.parts.append(f'<text x="{x}" y="{y}" class="{cls}" text-anchor="{anchor}"{fill}>{escape(value)}</text>')

    def box(self, x, y, w, h, fill="#f8f9fa"):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="{fill}" stroke="#dce1e5"/>')

    def line(self, x1, y1, x2, y2, color="#c8ced3", dash=False):
        self.parts.append(f'<path d="M{x1} {y1} L{x2} {y2}" fill="none" stroke="{color}" stroke-width="1"' + (' stroke-dasharray="3 5"' if dash else '') + '/>')

    def arrow(self, x1, x2, y, label, kind="blue", dashed=False, label_x=None):
        color = {"blue": BLUE, "green": GREEN, "gray": GRAY}[kind]
        self.parts.append(f'<path d="M{x1} {y} H{x2}" fill="none" stroke="{color}" stroke-width="1.5" marker-end="url(#{kind})"' + (' stroke-dasharray="5 4"' if dashed else '') + '/>')
        self.text((x1 + x2) / 2 if label_x is None else label_x, y - 9, label, anchor="middle", color=color)

    def actors(self, names, bottom):
        for x, name in zip([80, 430, 780], names):
            self.box(x - 62, 48, 124, 30)
            self.text(x, 68, name, "actor", "middle")
            self.line(x, 79, x, bottom, dash=True)

    def legend(self, y, data=True):
        self.arrow(25, 53, y, "", "blue")
        self.text(63, y + 4, "request / metadata", "small")
        self.arrow(225, 253, y, "", "blue", dashed=True)
        self.text(263, y + 4, "response", "small")
        if data:
            self.arrow(370, 398, y, "", "green")
            self.text(408, y + 4, "file bytes", "small")

    def save(self, filename):
        ASSETS.mkdir(parents=True, exist_ok=True)
        (ASSETS / filename).write_text("\n".join(self.parts) + "\n</svg>\n", encoding="utf-8")


def upload_sequence():
    f = Figure("Uploading a local file to an OCI bucket", 496, "The file starts on the laptop. The backend authorizes the app user, creates a PAR through OCI, and returns the upload URL. The laptop sends a PUT. OCI validates the PAR and its creator's current IAM permissions before allowing the object write, then returns success after storage.")
    f.actors(["Laptop curl", "App backend", "OCI Object Storage"], 456)
    f.arrow(80, 430, 114, "1  POST /api/videos/7/upload-url")
    f.box(24, 133, 112, 45)
    f.text(80, 150, "Local file", "small", "middle")
    f.text(80, 168, "video-7.mp4", "mono", "middle")
    f.box(332, 130, 196, 31)
    f.text(430, 150, "Check app login + video access", "small", "middle")
    f.arrow(430, 780, 199, "2  Signed POST · create PAR")
    f.arrow(780, 430, 248, "3  200 · accessUri + id + expiry", dashed=True)
    f.arrow(430, 80, 298, "4  200 · PAR upload URL + instructions", dashed=True)
    f.arrow(80, 780, 352, "5  PUT returned URL · body = video-7.mp4", "green")
    f.box(624, 370, 212, 44)
    f.text(730, 387, "Check PAR + creator IAM", "small", "middle")
    f.text(730, 405, "then write the object", "small", "middle")
    f.arrow(780, 80, 447, "6  200 · ETag header · empty body", dashed=True)
    f.legend(477)
    f.save("oci-upload-sequence.svg")


def signing():
    f = Figure("Inputs to the PAR creation signature", 486, "The exact creation JSON bytes produce a Base64 SHA-256 body digest D and byte length L. The signing string includes the date, POST method and path, host, content length L, content type, and body digest D. RSA-SHA256 signs this entire string with the backend private key; Base64 encodes the signature for Authorization.")
    f.box(24, 49, 812, 86)
    f.text(42, 72, "Body = exact UTF-8 bytes of the PAR creation JSON", "actor")
    f.text(42, 97, "D = Base64(SHA-256(Body))", "mono", color=BLUE)
    f.text(465, 97, "L = byte length(Body)", "mono")
    f.text(42, 120, "name · objectName · accessType · timeExpires", "small")
    f.parts.append(f'<path d="M430 135 V162" fill="none" stroke="{BLUE}" stroke-width="1.5" marker-end="url(#blue)"/>')
    f.box(24, 167, 812, 197, "#eef4f8")
    f.text(42, 191, "Signing string · six lines joined with LF", "actor")
    fields = [
        "date: Tue, 01 Dec 2026 14:00:00 GMT",
        "(request-target): post /n/acmeprod/b/uploads-prod/p",
        "host: objectstorage.us-phoenix-1.oraclecloud.com",
        "content-length: L",
        "content-type: application/json",
        "x-content-sha256: D",
    ]
    for i, value in enumerate(fields):
        f.text(42, 218 + i * 25, value, "mono", color=BLUE)
    f.parts.append(f'<path d="M144 364 V391" fill="none" stroke="{BLUE}" stroke-width="1.5" marker-end="url(#blue)"/>')
    for x, w, title, detail in [(24, 244, "SHA-256", "entire signing string"), (310, 244, "RSA signing", "digest + backend private key"), (596, 240, "Base64", "signature value")]:
        f.box(x, 396, w, 56, "#eff6f1" if title == "Base64" else "#f8f9fa")
        f.text(x + w / 2, 418, title, "actor", "middle")
        f.text(x + w / 2, 439, detail, "small", "middle")
    f.arrow(268, 306, 424, "")
    f.arrow(554, 592, 424, "")
    f.text(24, 474, 'Authorization: Signature ... signature="<Base64 result>"', "mono")
    f.save("oci-create-signature.svg")


def response_use():
    f = Figure("Using the app response to build the upload request", 320, "The app response headers describe its JSON body. The body contains a URL, PUT method, and Content-Type instruction. The curl client extracts those values and sends the local file directly to Object Storage.")
    f.box(24, 50, 378, 244)
    f.box(458, 50, 378, 244)
    f.text(42, 76, "App → curl", "actor")
    f.text(476, 76, "curl → OCI", "actor")
    left = ["HTTP/1.1 200 OK", "Content-Type: application/json", "Cache-Control: no-store", "", '{"url": "https://…/p/TOKEN/…",', ' "method": "PUT",', ' "headers": {"Content-Type": "video/mp4"}}']
    right = ["PUT /p/TOKEN/… HTTP/1.1", "Host: objectstorage.…oraclecloud.com", "Content-Type: video/mp4", "", "<raw video-7.mp4 bytes>"]
    for i, value in enumerate(left):
        f.text(42, 106 + i * 23, value, "mono")
    for i, value in enumerate(right):
        f.text(476, 106 + i * 23, value, "mono", color=GREEN if i == 4 else None)
    f.arrow(408, 451, 189, "")
    f.text(476, 270, "200 response · ETag header · empty body", "small")
    f.save("oci-response-to-upload.svg")


def scope():
    f = Figure("OCI URL and PAR metadata", 231, "A PAR URL contains an opaque secret after /p/, then the namespace, bucket and object name. The access type, expiry, creator and management ID belong to PAR metadata and are not visible URL query parameters.")
    f.text(24, 60, "https://objectstorage.us-phoenix-1.oraclecloud.com", "mono")
    parts = [(24, 144, "/p/TOKEN", "secret"), (168, 165, "/n/acmeprod", "tenancy namespace"), (333, 174, "/b/uploads-prod", "app's bucket"), (507, 329, "/o/incoming/user-42/video-7.mp4", "object name")]
    for x, w, value, label in parts:
        f.box(x, 76, w, 34, "#eef4f8" if label == "secret" else "#f8f9fa")
        f.text(x + 9, 98, value, "mono", color=BLUE if label == "secret" else None)
        f.text(x + w / 2, 129, label, "small", "middle")
    f.box(24, 150, 812, 58)
    f.text(40, 173, "PAR metadata:  accessType = ObjectWrite   ·   expires = 14:15 UTC   ·   creator = backend IAM user")
    f.text(40, 195, "id = PAR_ID is retained by the backend to delete the PAR.", "mono")
    f.save("oci-url-scope.svg")


def download():
    f = Figure("Downloading the approved object with curl", 421, "The backend creates an ObjectRead PAR for the approved copy of video 7. It returns JSON instructions to curl on the laptop. The client sends GET to OCI, which checks the PAR and creator permissions before returning file bytes in the response body.")
    f.actors(["Laptop curl", "App backend", "OCI Object Storage"], 384)
    f.arrow(80, 430, 111, "1  POST /api/videos/7/download-url")
    f.arrow(430, 780, 159, "2  Signed create PAR · ObjectRead")
    f.arrow(780, 430, 204, "3  200 · accessUri + id", dashed=True)
    f.arrow(430, 80, 249, "4  200 · JSON {url, method: GET}", dashed=True)
    f.arrow(80, 780, 294, "5  GET returned URL")
    f.box(624, 311, 212, 32)
    f.text(730, 332, "Check PAR + creator IAM", "small", "middle")
    f.arrow(780, 80, 379, "6  200 · Content-Type: video/mp4 · body = file bytes", "green", dashed=True)
    f.legend(402)
    f.save("oci-download-sequence.svg")


def validation():
    f = Figure("Authorizing a PAR request before the object operation", 267, "A client presents a PAR URL. OCI checks the grant's target, operation and expiry, then checks that the creator still has the required IAM permissions. An authorized request may read or write the object. The creator is the OCI identity that created the PAR. These are logical checks, not private service topology.")
    f.box(24, 57, 140, 53)
    f.text(94, 79, "URL holder", "actor", "middle")
    f.text(94, 99, "GET / PUT", "mono", "middle")
    f.box(217, 50, 619, 192)
    f.text(235, 73, "OCI Object Storage · logical checks", "actor")
    f.box(236, 94, 177, 57, "#eef4f8")
    f.text(324, 116, "1  Check PAR", anchor="middle")
    f.text(324, 137, "target · action · expiry", "small", "middle")
    f.box(451, 94, 172, 57, "#eef4f8")
    f.text(537, 116, "2  Check creator IAM", anchor="middle")
    f.text(537, 137, "required access still held", "small", "middle")
    f.box(661, 94, 156, 57, "#eff6f1")
    f.text(739, 116, "3  Read / write", anchor="middle")
    f.text(739, 137, "named object", "small", "middle")
    f.arrow(164, 232, 90, "URL", label_x=190)
    f.arrow(413, 447, 124, "")
    f.arrow(623, 657, 124, "")
    f.text(235, 184, "Creator = the OCI identity that created the PAR.")
    f.text(235, 216, "Failed check → reject the request before the object operation.", "small")
    f.save("oci-par-validation.svg")


def revoke():
    f = Figure("Deleting an issued PAR", 296, "The backend deletes the PAR using its management ID in a signed API call. A new request using a copied URL then fails. This removes future access through that PAR; it cannot remove downloaded copies.")
    f.actors(["URL holder", "App backend", "OCI Object Storage"], 259)
    f.arrow(430, 780, 117, "1  Signed DELETE · saved PAR id")
    f.arrow(780, 430, 159, "2  Delete succeeds", dashed=True)
    f.arrow(80, 780, 211, "3  GET copied URL after deletion")
    f.arrow(780, 80, 254, "4  Access denied", dashed=True)
    f.legend(278, data=False)
    f.save("oci-revoke-sequence.svg")


def multipart():
    f = Figure("Multipart upload through an OCI PAR", 596, "The curl client gets a write PAR from the app using the already-taught creation flow. It initiates a multipart upload directly at OCI, registers the returned upload ID with the app, uploads numbered parts directly, retries a failed part, commits, and notifies the app to verify completion. Part bytes bypass the application backend.")
    f.actors(["Laptop curl", "App backend", "OCI Object Storage"], 557)
    f.arrow(80, 430, 113, "1  POST /api/videos/8/upload-url")
    f.box(332, 130, 196, 31)
    f.text(430, 150, "Create write PAR via OCI", "small", "middle")
    f.arrow(430, 80, 190, "2  Write PAR URL + instructions", dashed=True)
    f.arrow(80, 780, 235, "3  PUT object PAR URL · opc-multipart: true")
    f.arrow(780, 80, 278, "4  JSON {uploadId, accessUri}", dashed=True)
    f.arrow(80, 430, 323, "5  Register uploadId with the app")
    f.arrow(80, 780, 369, "6  PUT multipart URI + part number · part bytes", "green")
    f.arrow(80, 780, 413, "7  Retry PUT /2 · same bytes for part 2", "green")
    f.arrow(80, 780, 457, "8  POST multipart URI · commit")
    f.arrow(780, 80, 500, "9  Commit succeeds · assembled object", dashed=True)
    f.arrow(80, 430, 543, "10  POST app completion · verify storage")
    f.legend(577)
    f.save("oci-multipart-upload.svg")


if __name__ == "__main__":
    upload_sequence()
    signing()
    response_use()
    scope()
    validation()
    download()
    revoke()
    multipart()
