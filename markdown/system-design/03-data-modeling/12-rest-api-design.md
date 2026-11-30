# REST API Design

A client asks a cloud service to create an Event Router. The service accepts the work and loses the response before the client receives it. The client needs to retry without creating a second router. It also needs an address it can poll while the original router becomes active.

The previous chapters assigned stable identities, ordered lists, and authoritative write rules to data. An API makes those choices observable. The Event Router example uses a control-plane API to manage routers and rules. Event delivery is a separate data-plane contract.

## 1. Modeling the resources and their scope

A router receives events and forwards them according to its rules. A customer manages a router in a project and can refer to it by a stable `id`. Internal streams, queues, and worker configuration can change without changing that identity.

| Resource | Identity and lifecycle |
|---|---|
| `EventRouter` | One globally unique router ID. The project controls access and can change through a guarded move. |
| `RouteRule` | A rule ID under one router. A nested route exposes the parent identity. Deleting the router deletes its rules. |
| `Destination` | A reusable, independently managed resource. A rule references it by ID. Deleting a rule leaves the destination intact. |
| `Operation` | One ID per accepted background workflow. Clients can inspect a delete operation after the router has gone. |

Authorize the principal for the requested project or resource on each request. For a rule lookup, check that the rule belongs to the supplied router as well as whether the principal can read it. Guessing an ID must never be enough to cross either boundary. Use audit records for actor identity and operational history. Publish resource fields that customers can use.

<a id="endpoint-and-version"></a>

### Endpoint and version

This example deploys a regional endpoint at `https://eventrouter.us-west-1.api.example.com` with version prefix `/20260516`. The endpoint pattern, version location, field spelling, and custom headers below are choices for this example. HTTP supplies the method and header semantics. An API version also commits to behavior such as omitted fields, pagination, failures and lifecycle transitions. Some services select versions with a header or parameter instead.

## 2. Defining field ownership and methods

Start from the representation a client reads. Derive the create and update inputs from fields the client actually controls.

| Field | Create input | Change after creation | Returned |
|---|---|---|---|
| `id` | Assigned by service | Stable | Yes |
| `projectId` | Required | Guarded move action | Yes |
| `displayName` | Required, 1–255 characters | Editable; need not be unique | Yes |
| `description`, `tags` | Optional; default to empty string and empty map | Editable | Yes |
| `lifecycleState`, `timeCreated`, `timeUpdated` | Server-owned | Service transitions and timestamps | Yes |

Use the same field names in create, replace, and read models. Use a separate permission and ownership rule for governed or provider-managed tags. Return references for secrets; accept write-only inputs only when the operation needs them and describe their lifecycle separately.

<a id="update-details"></a>

A router `PUT` replaces its full writable representation. Send `displayName` each time. Omitting `description` resets it to the empty string. Omitting `tags` or passing `{}` clears the free-form tags. An explicit `null` is invalid for these fields. Unknown or server-owned fields are rejected. Project, governed tags, and lifecycle change only through their defined paths.

<a id="full-top-level-api-surface"></a>

Use the following paths beneath the version prefix.

| Method and path | Success behavior |
|---|---|
| `POST /eventRouters` | Accept one router create and return an operation monitor. A terminal replay returns that monitor with `200`. |
| `GET /eventRouters/{id}` | Return the current authorized router with a strong `ETag`. |
| `GET /eventRouters?projectId=...` | Return a bounded page of router summaries. |
| `PUT /eventRouters/{id}` | Replace writable fields with `If-Match`; return `204`. |
| `PATCH /eventRouters/{id}` | Apply a guarded JSON Patch; return `204`. |
| `DELETE /eventRouters/{id}` | Accept guarded, keyed asynchronous deletion. A replay returns the same operation monitor. |
| `GET /operations/{id}` | Return current workflow status, including terminal outcomes. |
| `POST /operations/{id}/actions/cancel` | Request cancellation of a supported operation. |

The create uses `POST` on the collection because the server assigns the router ID. A service where callers choose a stable URI can define conditional creation with `PUT` at that URI. Use query parameters for selection or options according to the method's semantics. For example, `GET ...?projectId=...` selects a collection; `GET ...?delete=true` would violate the safe-read contract. [HTTP method semantics](https://www.rfc-editor.org/rfc/rfc9110.html#name-methods)

## 3. Accepting a create and recovering a lost response

```http
POST /20260516/eventRouters HTTP/1.1
Host: eventrouter.us-west-1.api.example.com
Authorization: Bearer <access-token>
Idempotency-Key: 8c9c4c30-115a-40f4-a7fc-dd60c3606d43
Content-Type: application/json
Content-Length: 45

{"projectId":"pr_7","displayName":"Payments"}
```

The service authorizes the create, validates the input, and resolves its semantic defaults. It atomically claims the key, creates the router in `CREATING`, records an operation, and saves durable work for the activation worker. The example scopes uniqueness to the tenant, authenticated caller identity, API version, create operation, project, and key. The key record stores a fingerprint of the effective request and the two assigned IDs.

```http
HTTP/1.1 202 Accepted
Content-Type: application/json
Location: /20260516/operations/op_21
Retry-After: 2
Content-Length: 119

{"id":"op_21","state":"ACCEPTED","operationUri":"/20260516/operations/op_21",
 "target":"/20260516/eventRouters/er_42"}
```

Here `Location` on `202` identifies the monitor by contract. A synchronous create such as the rule create below uses `201 Created` with the new resource's address. In that case this API returns only after the resource is committed and retrievable. A successful `202` says the create was accepted. The router is immediately readable on the commit-visible GET path, initially in `CREATING`, and activation has its own terminal outcome. [HTTP 201 and 202](https://www.rfc-editor.org/rfc/rfc9110.html#name-successful-2xx)

| Event | Durable state | What the caller can do |
|---|---|---|
| First response is lost | Key, router `er_42`, operation `op_21`, and work survive. | Retry with the same key and equivalent create fields. |
| Retry while the operation is pending | The existing key supplies both IDs. | Receive `202` with the same monitor URI. |
| Retry after the operation has finished | The original terminal result remains. | Receive `200` with that operation's current representation. |
| Retry the same key with different effective fields | The original mapping stays in place. | Receive `409 IdempotencyKeyConflict`. |

Re-authorize the replay before revealing the operation or resource reference. The retry record survives router deletion. It stays valid while the operation runs and for 24 hours after it reaches a terminal state. The seven-day monitor retention covers that entire replay window. A key reused after its record expires can start a new create. A client with an unresolved outcome should check any saved monitor or reconcile before submitting a new attempt outside the stated retry window. The worker also uses the durable operation ID to make repeated deliveries safe.

A request ID identifies one HTTP attempt for diagnostics. Accept a bounded, sanitized correlation value or issue a server value. Echo it when the API promises that behavior, and keep it separate from both the operation ID and the key that deduplicates creates.

## 4. Updating the router without overwriting a concurrent edit

The first committed representation of `er_42` has `lifecycleState: CREATING` and strong validator `"er42-r1"`. After activation, both state and revision have changed.

```http
HTTP/1.1 200 OK
Content-Type: application/json
ETag: "er42-r2"
Content-Length: 189

{"id":"er_42","projectId":"pr_7","displayName":"Payments",
 "description":"","tags":{},"lifecycleState":"ACTIVE",
 "timeCreated":"2026-05-16T09:00:00Z","timeUpdated":"2026-05-16T09:00:03Z"}
```

A **strong ETag** identifies this representation version. Update it when the selected representation changes, including server-managed state, and account for different representation variants if offered. It is opaque to clients.

```http
PUT /20260516/eventRouters/er_42 HTTP/1.1
Host: eventrouter.us-west-1.api.example.com
Authorization: Bearer <access-token>
If-Match: "er42-r2"
Content-Type: application/json
Content-Length: 60

{"displayName":"Billing events","tags":{"owner":"payments"}}
```

The service authorizes the change and compares the strong validator in the same transaction as replacing the writable state. A successful change returns:

```http
HTTP/1.1 204 No Content
```

The response ends after its header section. It has no body or `Content-Length` header. The client can read the updated representation and validator with GET. This PUT input differs from the stored representation, so the example supplies no validator on its success response. Require a concrete strong validator for this edit contract. A missing required precondition returns `428`; a stale validator returns `412` and leaves the row unchanged. If a successful update response is lost, replaying the old validator can return `412`. Read the router to inspect the current state before deciding whether to merge, retry, or report a conflict. [HTTP PUT](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.4) · [If-Match](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.1) · [204 response framing](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.6) · [428 Precondition Required](https://www.rfc-editor.org/rfc/rfc6585.html#section-3)

<a id="patch-operations"></a>

### Editing part of the writable representation

Use `PATCH` with `Content-Type: application/json-patch+json` when the client wants to send targeted changes. This API accepts `add`, `replace`, `remove`, and `test` on writable fields and supported nested tag paths. Validate the resulting writable representation and compare `If-Match` before committing any change. Removing the optional description or all tags applies its empty default. Removing the required display name makes the patch invalid.

```json
[
  {"op":"add","path":"/tags/team","value":"finance"},
  {"op":"test","path":"/displayName","value":"Billing events"}
]
```

If the test fails, the tag is not installed and the example API returns `409`. If the patch succeeds and changes the representation, a retry using the preceding ETag returns `412` instead of applying again. In an API that supports array append, replaying an unguarded append could add the item twice. JSON Merge Patch is a different format with different semantics, including replacing arrays and using null for member removal; advertise only the media types the API implements. [HTTP PATCH atomicity](https://www.rfc-editor.org/rfc/rfc5789.html#section-2) · [JSON Patch](https://www.rfc-editor.org/rfc/rfc6902.html) · [JSON Merge Patch](https://www.rfc-editor.org/rfc/rfc7396.html)

## 5. Listing routers with a stable position

A list item is a summary. This example returns `id`, `projectId`, `displayName`, `lifecycleState`, and `timeCreated`, with details from GET by ID. Wrapping the collection leaves room for continuation information.

```http
GET /20260516/eventRouters?projectId=pr_7&lifecycleState=ACTIVE&limit=1 HTTP/1.1
Host: eventrouter.us-west-1.api.example.com
Authorization: Bearer <access-token>
```

```json
{
  "items":[{"id":"er_42","projectId":"pr_7","displayName":"Billing events",
            "lifecycleState":"ACTIVE","timeCreated":"2026-05-16T09:00:00Z"}],
  "nextPageToken":"pg_Y7n3bQ"
}
```

<a id="pagination-design"></a>

### Pagination Design

Order by the immutable pair `(timeCreated DESC, id DESC)` to break timestamp ties. For storage, an ordered index can lead with authorized tenant and project scope, followed by creation time and ID. If a state filter dominates, test adding it to the equality prefix. Resume strictly below the saved pair. The token shown here is an opaque handle to server-stored state. It binds the tenant and caller scope, project, effective filters, order, page limit, API and layout version, last examined position, and an expiration time. Re-authorize the current page and each visible result. A token expires after 15 minutes in this example. Reject expiry or mismatch with distinct `400` problem codes.

This is a live traversal. An insertion above the current boundary can be absent from later pages. Deletion, status change, project transfer, or access revocation can remove a candidate before it is read. A stable export needs a snapshot. In the example API, the service can examine a bounded candidate range, so a page can be empty even when it has a continuation. On a full response, the continuation cannot jump past visible results that were examined but not returned. Clients repeat the same effective query with the token until it is omitted. Here the requested limit is 1–100 items, defaulting to 50, and the service also caps a response at 256 KiB. The service bounds its IDs and continuation handles and enforces the display-name limit on every write. One encoded summary with its envelope and token always fits. Check existing rows before deploying a lower bound. Handle any legacy exception explicitly before serving it through this list, so an oversized row cannot trap the cursor. [Access Patterns and Keys](01-access-patterns-and-keys.md)

## 6. Managing rules, testing a route, and moving a router

Use nested paths `/eventRouters/{id}/routeRules` and `/eventRouters/{id}/routeRules/{ruleId}`. The collection supports list and create; the item supports get, guarded replace, and guarded delete. Rule creation commits one rule and returns `201` with its `Location`; use a creation key scoped to that router if admitting retries. Check the parent state and limit when writing a rule. Check permission to reference the destination and its eligibility in the project. Recheck permission that can change at delivery time.

A rule stores its identity, condition, priority, and destination ID. The service evaluates an explicitly documented JSON envelope, for example `{"event":{"type":"PAYMENT","amount":1200}}`. A condition can use JMESPath:

```text
event.type == 'PAYMENT' && event.amount > `1000`
```

Only a boolean true is a match. Missing or unsuitable values that do not produce true are nonmatches; handle evaluation errors separately with bounded diagnostics and no dispatch. Validate syntax and enforce size and evaluation limits when accepting customer expressions. For this service, the lowest priority number wins, and ties use ascending rule ID. The first match determines the destination. Specify whether another service dispatches every match if that is its product contract. [JMESPath specification](https://jmespath.org/specification.html)

Use `POST /eventRouters/{id}/actions/evaluate` for an authorized dry run. Evaluate one committed rule revision and return that revision and allowed match information. The request sends no event to the destination and consumes no delivery quota. A reusable destination has its own management path.

Use a guarded `POST /eventRouters/{id}/actions/changeProject` with the requested destination project and `If-Match`. Authorize moves out of the source and into the destination. Commit ownership and inherited child access together. The router ID and child IDs remain stable. Reject a move that would leave an invalid destination reference. Guard the move against concurrent edits and deletion, then return `204`; GET shows the new project where the caller is still allowed.

An optional management lock blocks editing, moving, or deleting the router and changing its rules. A separate permission controls creating or removing that lock at `/eventRouters/{id}/managementLock`. Return `409 ResourceLocked` for a blocked mutation. Check the current lock within the guarded write. The ETag detects intervening changes, while the policy determines which changes may be made.

## 7. Polling, deleting, and canceling work

<a id="operations"></a>

Poll the exact monitor URI returned on acceptance. `GET /20260516/operations/op_21` returns `200` with its current state. Wait at least the advertised `Retry-After` if present and use bounded backoff otherwise. Stop at a terminal state, report safe failure details, or follow the authorized target link on success. The example retains monitors for seven days after completion. Expired monitors return `404`. Authorization is enforced on every poll. The original operation scope is retained, and any target link or result is exposed only when the current principal may see it.

| Operation state | Meaning |
|---|---|
| `ACCEPTED`, `RUNNING` | Work is durably admitted or executing. |
| `CANCEL_REQUESTED` | The service recorded a request to stop a cancellable operation. |
| `SUCCEEDED` | The intended effect is committed. |
| `FAILED` | The operation stopped with a sanitized error code and detail. |
| `CANCELED` | The service confirmed it stopped under its documented cancellation contract. |

When deletion is accepted, compare the current router ETag and atomically put the router into `DELETING` with its durable operation. Suppress new delivery and child mutations after that transition. Finish rule removal and backing cleanup according to policy. A successful terminal delete makes future resource GETs return `404`, while the operation remains readable. A provider can use the last-known monitor to reconcile. Require a delete idempotency key scoped to the router and caller. For first acceptance, include the supplied validator in the request fingerprint and save the deduplication record with the delete operation. An authorized replay of that exact request returns the existing monitor, even when the router no longer has the original validator or is already gone. A fresh delete attempt still needs a current precondition. Keep the key for the same retention window as the create key.

If the operation supports cancellation, `POST` to its cancel path. Returning `202` acknowledges the request to cancel. If work already became terminal, return `409 OperationAlreadyTerminal` and let the client inspect the monitor. If a cancellation is accepted while an irreversible step is already underway, the terminal outcome can still be `SUCCEEDED` or `FAILED`. Mark a canceled create `CANCELED` only once its router is no longer published and its remaining cleanup is safely recorded. Guard both cancellation and completion against the current operation version so a stale worker cannot overwrite a terminal state. Expose operational details only through an authorized, bounded logs endpoint if the product needs one. [HTTP Retry-After](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3)

## 8. Returning errors clients can act on

Use a machine-readable problem code and human-readable text. For example:

```json
{
  "type":"https://api.example.com/problems/stale-version",
  "title":"The resource changed",
  "status":412,
  "code":"StaleVersion"
}
```

| Situation | Response in this API |
|---|---|
| Input cannot be used | `400`, with a stable code distinguishing invalid input, expired page, or mismatched page. Use `415` for an unsupported patch media type. |
| Missing or invalid credentials | `401` with an appropriate `WWW-Authenticate` challenge. |
| Authenticated caller lacks permission | `403` when the service can disclose the target. Use `404` when the selected exposure policy conceals existence or when the resource is absent. |
| Mutation conflicts with current resource state | `409`, for example a management lock, mismatched replay payload, or terminal cancellation conflict. |
| Version guard is missing or false | `428` when required and missing, `412` when the supplied strong validator is stale. |
| Capacity or dependency limits | `429` for a scoped limit, `503` for temporary service unavailability. Include `Retry-After` when the service can estimate a wait. |

Document outcomes per operation. Keep `code` and problem `type` stable across localization. Exclude private representations, internal failures, secrets, and inaccessible IDs from error detail. A terminal operation failure can appear in an otherwise successful `200` monitor GET. Its operation error is distinct from failure to fetch the monitor. [HTTP status codes](https://www.rfc-editor.org/rfc/rfc9110.html#name-status-codes) · [428 and 429](https://www.rfc-editor.org/rfc/rfc6585.html) · [Problem Details for HTTP APIs](https://www.rfc-editor.org/rfc/rfc9457.html)

## 9. Platform choices, provisioning, and API evolution

| Design area | What to specify |
|---|---|
| Project configuration | A scoped settings resource can expose inherited defaults and overrides. Define absent overrides, writable policy fields and which constraints are service-owned. For example, GET and guarded PUT on `/configuration?projectId=...` can address one effective scope. |
| Currency and placement | For monetary values, choose accepted ISO 4217 currency codes and specify amount units. A custom schema format alone may not enforce the allowlist. For real placement decisions, define the meanings of region, availability domain, zone, or placement-group IDs. |
| Tags | Define caller-managed, governed, and provider-managed fields, who can edit each, how replace and patch operate, and caps. State any inheritance policy. |
| Schema and SDK shape | OpenAPI can express arrays, maps, and nested schemas. Wrapped pages and named reusable schemas can help client generators. For polymorphism, specify the tag and variant mapping, then test unknown values and generated client behavior. Choose consistent names, casing and enum handling. |
| Browser or data-plane clients | Apply authentication and authorization independently to each plane. Browser clients may need CORS policy to read `ETag`, `Location`, and `Retry-After` when cross-origin. Native and data-plane protocols may already have wire conventions. Bound request size, page bytes, and retry time at the API and gateway. |
| Compatibility | Evaluate field omissions, enum expansion, ordering, and guarantees with deployed clients. Publish migration behavior before retiring incompatible versions. Standard `Deprecation` and `Sunset` fields are available when the contract uses them. |

<a id="conditional-directives"></a>

An organization may use vendor `x-` extensions for endpoint templates, SDK retry hints, operation lookup, related resources, patterns or issue routing. Those fields describe tooling choices. The runtime guarantees come from implemented behavior. A conditional build preprocessor such as an organization's `.cond.yaml` convention is separate from OpenAPI and from authorization. Validate the released output for each maintained branch. Document and review platform exceptions in that process. This example's header names, version date and schema choices are illustrative. Use the target platform's published wire and tooling contract for a deployment.

Terraform can reconcile one router and one rule as separate resources. An illustrative provider might use:

```hcl
resource "event_router_event_router" "payments" {
  project_id   = var.project_id
  display_name = "Payments"
}

resource "event_router_route_rule" "large_payment" {
  event_router_id = event_router_event_router.payments.id
  condition       = "event.type == 'PAYMENT' && event.amount > `1000`"
  destination_id  = var.destination_id
}
```

The provider needs a stable import ID for each managed resource, predictable create/read/update fields, and explicit async polling through create and delete. The router can import by router ID. A locally unique child needs both the parent and rule IDs. Treat absent/default/empty values and ordered versus unordered collections consistently between desired state and the read response. A resource can support more than one provisioning pattern when its provider implements and tests the lifecycle. [Terraform resource import](https://developer.hashicorp.com/terraform/language/import) · [HTTP Deprecation](https://www.rfc-editor.org/rfc/rfc9745.html) · [Sunset](https://www.rfc-editor.org/rfc/rfc8594.html)

## 10. Checking an OpenAPI slice against the wire trace

<a id="minimal-openapi-skeleton"></a>

This OpenAPI 3.0.3 document describes the create, poll, and router GET path above, including a terminal replay. The remaining operations are defined in the preceding walkthrough. OpenAPI records the wire shape. Test the observable behavior under retries, stale ETags, access revocation and cancellation separately. [OpenAPI 3.0.3](https://spec.openapis.org/oas/v3.0.3.html)

```yaml
openapi: 3.0.3
info:
  title: Event Router create and observe
  version: '20260516'
servers:
  - url: https://eventrouter.us-west-1.api.example.com/20260516
security:
  - bearerAuth: []
paths:
  /eventRouters:
    post:
      operationId: CreateEventRouter
      parameters:
        - name: Idempotency-Key
          in: header
          required: true
          schema: {type: string, minLength: 1}
      requestBody:
        required: true
        content:
          application/json:
            schema: {$ref: '#/components/schemas/CreateDetails'}
      responses:
        '202':
          description: Accepted, or replay of an operation still in progress
          headers:
            Location:
              description: URI of the operation monitor
              schema: {type: string}
            Retry-After: {$ref: '#/components/headers/RetryAfter'}
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Operation'}
        '200':
          description: Replay of a terminal operation
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Operation'}
        '400': {$ref: '#/components/responses/Problem'}
        '401': {$ref: '#/components/responses/Unauthorized'}
        '403': {$ref: '#/components/responses/Problem'}
        '404': {$ref: '#/components/responses/Problem'}
        '409': {$ref: '#/components/responses/Problem'}
        '429': {$ref: '#/components/responses/Backoff'}
        '503': {$ref: '#/components/responses/Backoff'}
  /operations/{id}:
    parameters:
      - $ref: '#/components/parameters/ResourceId'
    get:
      operationId: GetOperation
      responses:
        '200':
          description: Current operation, including terminal outcomes
          headers:
            Retry-After: {$ref: '#/components/headers/RetryAfter'}
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Operation'}
        '401': {$ref: '#/components/responses/Unauthorized'}
        '403': {$ref: '#/components/responses/Problem'}
        '404': {$ref: '#/components/responses/Problem'}
        '429': {$ref: '#/components/responses/Backoff'}
        '503': {$ref: '#/components/responses/Backoff'}
  /eventRouters/{id}:
    parameters:
      - $ref: '#/components/parameters/ResourceId'
    get:
      operationId: GetEventRouter
      responses:
        '200':
          description: Current authorized router representation
          headers:
            ETag:
              description: Strong validator for the selected representation
              schema: {type: string}
          content:
            application/json:
              schema: {$ref: '#/components/schemas/EventRouter'}
        '401': {$ref: '#/components/responses/Unauthorized'}
        '403': {$ref: '#/components/responses/Problem'}
        '404': {$ref: '#/components/responses/Problem'}
        '429': {$ref: '#/components/responses/Backoff'}
        '503': {$ref: '#/components/responses/Backoff'}
components:
  securitySchemes:
    bearerAuth: {type: http, scheme: bearer}
  parameters:
    ResourceId:
      name: id
      in: path
      required: true
      schema: {type: string, minLength: 1}
  headers:
    RetryAfter:
      description: Optional wait in seconds
      schema: {type: integer, minimum: 0}
  schemas:
    Tags:
      type: object
      additionalProperties: {type: string}
    CreateDetails:
      type: object
      additionalProperties: false
      required: [projectId, displayName]
      properties:
        projectId: {type: string, minLength: 1, maxLength: 64}
        displayName: {type: string, minLength: 1, maxLength: 255}
        description: {type: string, default: ''}
        tags:
          allOf:
            - $ref: '#/components/schemas/Tags'
          default: {}
    EventRouter:
      type: object
      required: [id, projectId, displayName, description, tags, lifecycleState, timeCreated, timeUpdated]
      properties:
        id: {type: string}
        projectId: {type: string}
        displayName: {type: string, minLength: 1, maxLength: 255}
        description: {type: string}
        tags: {$ref: '#/components/schemas/Tags'}
        lifecycleState:
          type: string
          enum: [CREATING, ACTIVE, DELETING, FAILED]
        timeCreated: {type: string, format: date-time}
        timeUpdated: {type: string, format: date-time}
    Operation:
      type: object
      required: [id, state, operationUri]
      properties:
        id: {type: string}
        state:
          type: string
          enum: [ACCEPTED, RUNNING, CANCEL_REQUESTED, SUCCEEDED, FAILED, CANCELED]
        operationUri: {type: string}
        target: {type: string}
        error:
          type: object
          required: [code]
          properties:
            code: {type: string}
            detail: {type: string}
    Problem:
      type: object
      required: [type, title, status, code]
      properties:
        type: {type: string, format: uri}
        title: {type: string}
        status: {type: integer}
        code: {type: string}
        detail: {type: string}
  responses:
    Problem:
      description: A request or resource problem
      content:
        application/problem+json:
          schema: {$ref: '#/components/schemas/Problem'}
    Unauthorized:
      description: Authentication is required
      headers:
        WWW-Authenticate:
          schema: {type: string}
      content:
        application/problem+json:
          schema: {$ref: '#/components/schemas/Problem'}
    Backoff:
      description: Rate limit or temporary unavailability
      headers:
        Retry-After: {$ref: '#/components/headers/RetryAfter'}
      content:
        application/problem+json:
          schema: {$ref: '#/components/schemas/Problem'}
```

## Interview Use

- Trace a lost create response. Identify the row or operation the same authorized retry observes and where durable work was saved.
- Trace two edits using the same ETag, then retry the winning request after losing its response.
- Continue a list across a timestamp tie and a project permission change. Name the token boundary and the check on the next page.
- Move a router with an owned rule and a reusable destination. Explain which access rights change and what conditions can stop the move.
- Race a cancel request with activation. Name every result a client can observe, including the terminal state.

## Related Notes

[Production API Design](13-production-api-design.md) applies the same contracts after deployment, with tests for retry budgets, webhook redelivery, and compatibility with released clients.

- [Worked Key Designs](04-worked-key-designs.md) traces the durable claim and outcome behind safe retries.
- [SQL Queries](11-sql-queries.md) reviews what a list query returns before pagination and filtering become a public contract.
