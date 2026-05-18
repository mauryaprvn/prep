# Designing A New REST Service: A Bottom-Up Tutorial

## 1. The Goal

This document teaches how to design a new cloud control-plane REST service from the bottom up.

We will use one hypothetical service throughout:

**Event Router Service**

The service lets customers create event routers in a cloud platform. An event router receives events, evaluates route rules, and forwards matching events to destinations such as a streaming service, notification service, or customer HTTPS endpoint.

The service has:

- A top-level first-class resource: `EventRouter`
- A subresource: `RouteRule`
- A service-level configuration resource: `configuration`
- Asynchronous operations exposed through `Operation`
- Optional action APIs only where CRUD cannot express the behavior

We will design the public REST API, the core models, list behavior, idempotency, operation resources, error behavior, Terraform implications, and spec-review hygiene.

The tutorial is intentionally opinionated. Most API mistakes come from modeling implementation tasks instead of customer-visible resources. The central discipline is:

> A URI identifies a resource. HTTP methods operate on that resource. Query parameters help identify or filter the resource. Actions are rare escape hatches.

## 2. Start With The Customer Mental Model

Before writing an OpenAPI path, define what customers believe they are managing.

For Event Router Service, customers think in terms of:

- A router that exists in a project
- Rules attached to that router
- A route condition per rule
- A destination per rule
- Operational state, such as creating, active, updating, deleting, failed

They do not think in terms of:

- Control-plane workflows
- Internal tables
- Schedulers
- Worker jobs
- Intermediate backing streams
- Internal tenant-level feature switches

The API should expose the first list, not the second.

### Why This Matters

If you expose internal implementation concepts too early, you force customers, SDKs, CLI, Terraform, web console, and docs to learn your internal architecture. That architecture will change. A resource model should survive backend rewrites.

For example, suppose creating an `EventRouter` internally creates a stream, authorization policy, and worker config. The public API should not make the customer call:

```http
POST /streams
POST /routerWorkerConfigs
POST /routerBindings
POST /eventRouters
```

That leaks implementation. But the opposite mistake is also bad: do not make `CreateEventRouter` create multiple customer-visible first-class resources. If the backing stream is a customer-visible stream, it should be created separately by the customer or referenced by ID. If it is internal implementation, it should not appear as a first-class public resource.

The API consistency and Terraform guidance strongly prefer that a create operation create only one first-class resource.

## 3. Decide Resource Types

### First-Class Resource

A first-class resource represents an entity with a stable resource ID. Most control-plane APIs are centered around first-class resources.

For this service:

```text
EventRouter
```

It has its own resource ID:

```text
er_...
```

It appears in audit logs. It is managed through CRUDL. It is addressable directly.

### Subresource

A subresource has scope within a first-class resource.

For this service:

```text
RouteRule
```

It is scoped under one `EventRouter`.

```http
/20260516/eventRouters/{eventRouterId}/routeRules/{routeRuleId}
```

This says: "this route rule belongs to this event router." The parent-child containment is visible in the URI.

### When Not To Make Something A Subresource

Do not make `Destination` a subresource if destinations are reusable independently across routers and have their own lifecycle. In that case, model destination as a first-class resource:

```http
/20260516/destinations/{destinationId}
```

Then `RouteRule.destinationId` references it.

Use a subresource when the child cannot reasonably exist outside the parent or is primarily managed inside the parent.

## 4. Establish The Service Endpoint And Version

Every spec needs an endpoint template.

```yaml
x-service-endpoint-template: 'https://eventrouter.{region}.{dnsSuffix}'
x-service-name: 'eventrouter'
```

The endpoint should be unique to this spec. Do not share another service's endpoint unless there is a strong platform reason and API review agrees.

Use a dated API version in the path:

```text
/20260516
```

Example:

```http
GET https://eventrouter.us-west-1.api.example.com/20260516/eventRouters/{eventRouterId}
```

### Why A Date Version In The Path

The version in the path is how cloud APIs preserve compatibility. If you later need a breaking change, you add a new version:

```text
/20260516/eventRouters
/20270801/eventRouters
```

The old version remains supported through the required deprecation window. That is much cleaner than changing behavior under the same path and forcing customers to discover breakage at runtime.

## 5. Define Canonical Models

Start from the returned resource model. Then derive create, update, summary, and action details from it.

### EventRouter

```yaml
EventRouter:
  description: An event router that evaluates route rules and forwards matching events to destinations.
  type: object
  required:
    - id
    - projectId
    - lifecycleState
    - timeCreated
  properties:
    id:
      description: The resource ID of the event router.
      type: string
      minLength: 1
      maxLength: 255
    projectId:
      description: The resource ID of the project that contains the event router.
      type: string
      minLength: 1
      maxLength: 255
    displayName:
      description: A mutable display name for the event router. It does not have to be unique.
      type: string
      minLength: 1
      maxLength: 255
    description:
      description: Mutable customer-supplied description text.
      type: string
      maxLength: 400
    lifecycleState:
      description: The current lifecycle state of the event router.
      type: string
      enum:
        - CREATING
        - ACTIVE
        - UPDATING
        - DELETING
        - DELETED
        - FAILED
    lifecycleDetails:
      description: A message describing the current substate in more detail.
      type: string
    timeCreated:
      description: The date and time the event router was created.
      type: string
      format: date-time
    timeUpdated:
      description: The date and time the event router was last updated.
      type: string
      format: date-time
    tags:
      description: Free-form tags for this resource.
      type: object
      additionalProperties:
        type: string
    governedTags:
      description: Organization-governed tags for this resource, if the platform supports them.
      type: object
      additionalProperties:
        type: object
    providerManagedTags:
      description: System tags for this resource.
      type: object
      additionalProperties:
        type: object
```

### Why These Names

Use reserved names only for their reserved meanings:

- `id`: resource ID of the resource. Do not use `resourceId`, `ID`, or `eventRouterGuid` when your platform convention is `id`.
- `projectId`: resource ID of the containing project. Even when only tenant/root project is accepted, use `projectId`, not `tenantId`.
- `displayName`: mutable label, not necessarily unique.
- `name`: unique immutable non-keying label. Do not use it just because it sounds nicer.
- `description`: mutable customer-meaningful text, max length should usually be 400.
- `lifecycleState`: coarse resource state.
- `lifecycleDetails`: fine-grained substate.
- `timeCreated`: creation timestamp.
- `<resourceType>Id`: resource ID of a related resource, such as `destinationId`.
- `encryptionKeyId`: key management reference, if customer-managed encryption key selection is exposed.

Do not add `createdBy`, `createdByPrincipalId`, or `createdByPrincipalName` to a new API. Customers can use default tags and audit logs for this.

## 6. Create Details

The create details model should contain values the customer supplies when creating one `EventRouter`.

```yaml
CreateEventRouterDetails:
  description: Details for creating an event router.
  type: object
  required:
    - projectId
  properties:
    projectId:
      description: The resource ID of the project in which to create the event router.
      type: string
      minLength: 1
      maxLength: 255
    displayName:
      description: A mutable display name for the event router. It does not have to be unique.
      type: string
      minLength: 1
      maxLength: 255
    description:
      description: Mutable customer-supplied description text.
      type: string
      maxLength: 400
    tags:
      description: Free-form tags for this resource.
      type: object
      additionalProperties:
        type: string
    governedTags:
      description: Defined tags for this resource.
      type: object
      additionalProperties:
        type: object
```

### Important Design Rule

Fields specified in create should normally appear in get. Fields specified in update should normally be available in create and get. Field names should be consistent across resource, create, and update models.

Good:

```yaml
CreateEventRouterDetails.displayName
UpdateEventRouterDetails.displayName
EventRouter.displayName
```

Bad:

```yaml
CreateEventRouterDetails.initialDisplayName
UpdateEventRouterDetails.routerLabel
EventRouter.displayName
```

That inconsistency creates SDK friction, CLI confusion, Terraform customization, and documentation ambiguity.

## 7. Update Details

Use `PUT` for normal updates. Update details should contain the mutable fields.

```yaml
UpdateEventRouterDetails:
  description: Details for updating an event router.
  type: object
  properties:
    displayName:
      description: A mutable display name for the event router. It does not have to be unique.
      type: string
      minLength: 1
      maxLength: 255
    description:
      description: Mutable customer-supplied description text.
      type: string
      maxLength: 400
    tags:
      description: Free-form tags for this resource.
      type: object
      additionalProperties:
        type: string
    governedTags:
      description: Defined tags for this resource.
      type: object
      additionalProperties:
        type: object
```

Do not let update directly set `lifecycleState`. State is a service-owned result, not a user-edited property. If the customer needs to cause a state transition, model that as a valid operation, for example delete, update, or a rare action.

## 8. Summary Models For List APIs

New services should return summary resources for list operations.

```yaml
EventRouterSummary:
  description: Summary information about an event router.
  type: object
  required:
    - id
    - projectId
    - lifecycleState
    - timeCreated
  properties:
    id:
      type: string
      minLength: 1
      maxLength: 255
    projectId:
      type: string
      minLength: 1
      maxLength: 255
    displayName:
      type: string
      minLength: 1
      maxLength: 255
    lifecycleState:
      type: string
      enum:
        - CREATING
        - ACTIVE
        - UPDATING
        - DELETING
        - DELETED
        - FAILED
    timeCreated:
      type: string
      format: date-time
    tags:
      type: object
      additionalProperties:
        type: string
    governedTags:
      type: object
      additionalProperties:
        type: object
```

The list response should be a wrapped array:

```yaml
EventRouterCollection:
  description: A collection of event router summaries.
  type: object
  required:
    - items
  properties:
    items:
      type: array
      items:
        $ref: '#/definitions/EventRouterSummary'
```

### Why Wrapped Collections

Do this:

```json
{
  "items": [
    { "id": "er_..." }
  ]
}
```

Do not do this:

```json
[
  { "id": "er_..." }
]
```

A naked array blocks future extension. If later you need `count`, `links`, warnings, or collection metadata, adding fields is impossible without a breaking change.

## 9. Resource URLs And HTTP Methods

The standard CRUDL shape for a top-level resource:

```text
POST   /20260516/eventRouters
GET    /20260516/eventRouters/{eventRouterId}
PUT    /20260516/eventRouters/{eventRouterId}
DELETE /20260516/eventRouters/{eventRouterId}
GET    /20260516/eventRouters
```

Path parameter:

```yaml
EventRouterIdPathParam:
  name: eventRouterId
  in: path
  required: true
  description: The resource ID of the event router.
  type: string
  minLength: 1
  maxLength: 255
```

Use `<resourceType>Id` even if the path makes the type obvious.

Good:

```http
GET /20260516/eventRouters/{eventRouterId}
```

Bad:

```http
GET /20260516/eventRouters/{id}
GET /20260516/eventRouters/{eventRouterOcid}
GET /20260516/eventRouters/{eventRouterID}
```

### Why The Collection Path For Create

Create targets the collection:

```http
POST /20260516/eventRouters
```

The server assigns the new resource ID. The request means "add one event router to this collection."

Do not use:

```http
POST /20260516/eventRouters/{eventRouterId}
PUT /20260516/eventRouters/{eventRouterId}
```

unless the customer controls the stable resource ID, which cloud first-class resources generally do not.

## 10. Full Top-Level API Surface

### CreateEventRouter

```http
POST /20260516/eventRouters
X-Request-Id: customer-trace-1
Idempotency-Key: create-payments-router-1
Content-Type: application/json

{
  "projectId": "proj_1234567890abcdef",
  "displayName": "payments-router",
  "description": "Routes payment events",
  "tags": {
    "environment": "prod"
  }
}
```

Preferred response if the resource can immediately be fetched:

```http
HTTP/1.1 201 Created
Location: https://eventrouter.us-west-1.api.example.com/20260516/eventRouters/er_1234567890abcdef
Content-Location: https://eventrouter.us-west-1.api.example.com/20260516/eventRouters/er_1234567890abcdef
Operation-Id: op_1234567890abcdef
X-Request-Id: customer-trace-1/internal-trace/span
etag: "d41d8cd98f"
Content-Type: application/json

{
  "id": "er_1234567890abcdef",
  "projectId": "proj_1234567890abcdef",
  "displayName": "payments-router",
  "description": "Routes payment events",
  "lifecycleState": "CREATING",
  "timeCreated": "2026-05-16T10:00:00Z",
  "tags": {
    "environment": "prod"
  },
  "governedTags": {}
}
```

Alternative response if no resource can be fetched yet:

```http
HTTP/1.1 202 Accepted
Operation-Id: op_1234567890abcdef
X-Request-Id: customer-trace-1/internal-trace/span
Content-Length: 0
```

Prefer the `201` shape when the resource identity exists. It gives customers a resource ID and a normal GET target. Use `202` when the resource does not yet exist as a retrievable entity.

### GetEventRouter

```http
GET /20260516/eventRouters/{eventRouterId}
```

Response:

```http
HTTP/1.1 200 OK
etag: "d41d8cd98f"
X-Request-Id: customer-trace/internal-trace/span
Content-Type: application/json

{
  "id": "er_1234567890abcdef",
  "projectId": "proj_1234567890abcdef",
  "displayName": "payments-router",
  "description": "Routes payment events",
  "lifecycleState": "ACTIVE",
  "timeCreated": "2026-05-16T10:00:00Z",
  "timeUpdated": "2026-05-16T10:05:00Z",
  "tags": {
    "environment": "prod"
  },
  "governedTags": {},
  "providerManagedTags": {}
}
```

### ListEventRouters

```http
GET /20260516/eventRouters?projectId=proj_1234567890abcdef&displayName=payments-router&lifecycleState=ACTIVE&sortBy=TIMECREATED&sortOrder=DESC&limit=50
```

Response:

```http
HTTP/1.1 200 OK
X-Next-Page: eyJvZmZzZXQiOiJvcGFxdWUifQ
X-Request-Id: customer-trace/internal-trace/span
Content-Type: application/json

{
  "items": [
    {
      "id": "er_1234567890abcdef",
      "projectId": "proj_1234567890abcdef",
      "displayName": "payments-router",
      "lifecycleState": "ACTIVE",
      "timeCreated": "2026-05-16T10:00:00Z",
      "tags": {
        "environment": "prod"
      },
      "governedTags": {}
    }
  ]
}
```

List APIs should support:

- `projectId` where applicable
- `displayName` or `name`, depending on the resource model
- `lifecycleState`
- `sortBy`
- `sortOrder`
- `limit`
- `page`

Recommended sort values:

```text
TIMECREATED
DISPLAYNAME
```

Use `NAME` only if the resource actually has `name`.

### Pagination Design

Use:

```text
page=<opaque-token>
limit=<integer>
X-Next-Page: <opaque-token>
```

Do not use:

```text
page=2
offset=50
nextOffset=100
```

Cloud APIs should default to live pagination. A page token represents a continuation boundary, not a stable page number. Returning fewer items than requested by `limit` is acceptable, including an empty page, if `X-Next-Page` indicates more results.

### UpdateEventRouter

```http
PUT /20260516/eventRouters/{eventRouterId}
If-Match: "d41d8cd98f"
Content-Type: application/json

{
  "displayName": "payments-router-v2",
  "description": "Routes high-priority payment events",
  "tags": {
    "environment": "prod",
    "owner": "payments"
  }
}
```

Synchronous response:

```http
HTTP/1.1 200 OK
etag: "e99a18c428"
Content-Type: application/json

{
  "id": "er_1234567890abcdef",
  "projectId": "proj_1234567890abcdef",
  "displayName": "payments-router-v2",
  "description": "Routes high-priority payment events",
  "lifecycleState": "ACTIVE",
  "timeCreated": "2026-05-16T10:00:00Z",
  "timeUpdated": "2026-05-16T11:00:00Z",
  "tags": {
    "environment": "prod",
    "owner": "payments"
  },
  "governedTags": {}
}
```

Asynchronous response:

```http
HTTP/1.1 202 Accepted
Operation-Id: op_1234567890abcdef
Content-Length: 0
```

If the operation sometimes needs async handling, prefer designing it as async from the start. Mixed sync/async behavior is harder for customers. If async is possible, the client should have one handling path.

### DeleteEventRouter

```http
DELETE /20260516/eventRouters/{eventRouterId}
If-Match: "e99a18c428"
```

Synchronous response:

```http
HTTP/1.1 204 No Content
Content-Length: 0
```

Asynchronous response:

```http
HTTP/1.1 202 Accepted
Operation-Id: op_1234567890abcdef
Content-Length: 0
```

If no response body is returned, include `x-related-resource` in the spec so CLI and tooling can group the operation correctly:

```yaml
x-related-resource: '#/definitions/EventRouter'
```

## 11. Subresource Design: RouteRule

Route rules belong to a router:

```http
POST   /20260516/eventRouters/{eventRouterId}/routeRules
GET    /20260516/eventRouters/{eventRouterId}/routeRules/{routeRuleId}
PUT    /20260516/eventRouters/{eventRouterId}/routeRules/{routeRuleId}
DELETE /20260516/eventRouters/{eventRouterId}/routeRules/{routeRuleId}
GET    /20260516/eventRouters/{eventRouterId}/routeRules
```

### RouteRule Model

```yaml
RouteRule:
  description: A route rule for an event router.
  type: object
  required:
    - id
    - eventRouterId
    - condition
    - destinationId
    - lifecycleState
  properties:
    id:
      description: The resource ID of the route rule.
      type: string
      minLength: 1
      maxLength: 255
    eventRouterId:
      description: The resource ID of the event router that contains this route rule.
      type: string
      minLength: 1
      maxLength: 255
    displayName:
      description: A mutable display name for the route rule. It does not have to be unique.
      type: string
      minLength: 1
      maxLength: 255
    condition:
      description: A JMESPath expression evaluated against an event. If the expression evaluates to true, the rule matches.
      type: string
    destinationId:
      description: The resource ID of the destination resource.
      type: string
      minLength: 1
      maxLength: 255
    priority:
      description: Rule priority. Lower values are evaluated first.
      type: integer
      minimum: 1
      maximum: 1000
    lifecycleState:
      type: string
      enum:
        - CREATING
        - ACTIVE
        - UPDATING
        - DELETING
        - DELETED
        - FAILED
```

### Why JMESPath For Conditions

The guidelines say customer-specified conditions should be expressed as JMESPath with implicit outermost boolean casting.

Good:

```json
{
  "condition": "event.type == 'PAYMENT' && event.amount > `1000`"
}
```

Bad:

```json
{
  "field": "event.type",
  "operator": "equals",
  "value": "PAYMENT",
  "and": [
    {
      "field": "event.amount",
      "operator": "greaterThan",
      "value": 1000
    }
  ]
}
```

The second form forces your service to invent an expression language. That language then needs escaping, precedence, array semantics, null semantics, documentation, SDK examples, and future compatibility. JMESPath is already recognizable and portable.

## 12. Query Parameters Are For Questions, Not Commands

Query parameters help the server find or shape the resource representation.

Good:

```http
GET /20260516/eventRouters?projectId=...&lifecycleState=ACTIVE
```

Bad:

```http
GET /20260516/eventRouters/{eventRouterId}?restart=true
GET /20260516/eventRouters/{eventRouterId}?deleteChildren=true
```

`restart=true` is a command. It should not be hidden in a query string.

If restart is really needed:

```http
POST /20260516/eventRouters/{eventRouterId}/actions/restart
```

But before adding the action, ask whether it is actually an update to a resource field or a standard lifecycle operation.

## 13. Actions: Rare, Explicit, And Resource-Oriented

REST does not naturally model arbitrary commands. Many resource-oriented APIs use action subpaths when CRUD is insufficient.

Example action:

```http
POST /20260516/eventRouters/{eventRouterId}/actions/evaluate
```

Request:

```json
{
  "event": {
    "type": "PAYMENT",
    "amount": 1500,
    "currencyCode": "USD"
  }
}
```

Response:

```json
{
  "matchedRuleIds": [
    "rr_1234567890abcdef"
  ],
  "destinationIds": [
    "stream_1234567890abcdef"
  ]
}
```

### Why This Is An Action

`evaluate` is not creating, replacing, deleting, or listing persistent route rules. It asks the router to perform a computation against supplied data. It is acceptable as an action.

### Bad Action Design

Do not create actions for operations that are really CRUD:

```http
POST /20260516/eventRouters/{eventRouterId}/actions/addRouteRule
POST /20260516/eventRouters/{eventRouterId}/actions/removeRouteRule
```

Those should be:

```http
POST   /20260516/eventRouters/{eventRouterId}/routeRules
DELETE /20260516/eventRouters/{eventRouterId}/routeRules/{routeRuleId}
```

This matters for Terraform. Nonstandard actions are hard or impossible to model accurately. If a customer can create and delete a subresource, model it as CRUD.

## 14. Change Project

If `EventRouter` is a project-scoped first-class resource, support changing project with the standard pattern/include:

```http
POST /20260516/eventRouters/{eventRouterId}/actions/changeProject
```

Request:

```json
{
  "projectId": "proj_..."
}
```

Why action and not update?

Changing project has special authorization, audit, and platform semantics. Use your platform's standard movement operation if one exists. Do not invent a custom `UpdateEventRouterDetails.projectId` unless explicitly approved.

## 15. Resource Locking

If the resource supports platform resource locking, use the resource-locking include and standard lock semantics. Locking should integrate with normal state-changing operations. If a resource is locked, state-changing operations may return standard lock-related errors such as `ResourceLocked` or `LockConflict`.

Do not invent service-specific fields such as:

```json
{
  "isProtected": true,
  "lockOwner": "admin"
}
```

unless they represent a genuinely separate product concept rather than standard cloud resource locking.

## 16. Retryable Creates

POST is not inherently idempotent. Customers need a way to retry creates safely after timeouts, dropped responses, 500s, or async workflow interruptions.

Use:

```http
Idempotency-Key: create-payments-router-1
```

Rules:

- Header name: `Idempotency-Key`
- Value length: 1 to 64 characters
- Characters: ASCII alphanumerics, `_`, and `-`
- Token lets the customer retry for up to 24 hours without mutating system state more than once
- Scope is project and entity type, not user
- If the same token is reused with a semantically different request, return `409 InvalidatedRetryToken`
- If the original resource has since been deleted, return `409 InvalidatedRetryToken`

### Example

First request succeeds but response is lost:

```http
POST /20260516/eventRouters
Idempotency-Key: create-router-abc

{ "projectId": "...", "displayName": "payments-router" }
```

Retry:

```http
POST /20260516/eventRouters
Idempotency-Key: create-router-abc

{ "projectId": "...", "displayName": "payments-router" }
```

The service should not create a second router. It should return the same response structure as the original, potentially reflecting current resource state.

Bad retry behavior:

- Creating a duplicate router
- Treating retry token as scoped to user
- Letting token reuse mutate the existing resource
- Accepting different bodies under the same token

## 17. Request IDs

Every operation should accept and return `X-Request-Id`.

Customer request:

```http
X-Request-Id: my-trace-id
```

Service response:

```http
X-Request-Id: my-trace-id/internal-trace-id/span-id
```

Purpose:

- Let customers identify requests even if they did not receive a complete response
- Correlate support tickets, logs, metrics, and downstream service calls
- Preserve bounded request ID size through deep call chains

When calling downstream services, propagate the customer trace and internal trace, not the full span chain.

## 18. ETags And Conditional Updates

Unsafe operations such as update, delete, change project, and some actions should support `If-Match` where lost updates are possible.

Update with ETag:

```http
PUT /20260516/eventRouters/{eventRouterId}
If-Match: "d41d8cd98f"
```

If the ETag does not match:

```http
HTTP/1.1 412 Precondition Failed

{
  "code": "NoEtagMatch",
  "message": "The Etag specified does not match the Etag for the event router."
}
```

Why not ignore ETags? Because customers automate read-modify-write flows. Without conditional update, one client's update can silently overwrite another client's change.

## 19. Operations For Asynchronous Operations

If the requested operation is not complete when the HTTP response is returned, use operation resources.

This applies to:

- Create that provisions backing infrastructure
- Update that reconfigures live routing
- Delete that drains or detaches resources
- Actions that perform long-running work

### Initial Async Response

For fully async operations:

```http
HTTP/1.1 202 Accepted
Operation-Id: op_1234567890abcdef
Content-Length: 0
```

Do not return a speculative future resource body with `202`. The operation resource is the tracking mechanism.

### Operation Paths

```http
GET    /20260516/operations/{operationId}
GET    /20260516/operations?projectId={projectId}
GET    /20260516/operations/{operationId}/logs
GET    /20260516/operations/{operationId}/errors
DELETE /20260516/operations/{operationId}
```

The operation resource is a top-level resource, not nested under `EventRouter`.

Good:

```http
GET /20260516/operations/{operationId}
```

Bad:

```http
GET /20260516/eventRouters/{eventRouterId}/operations/{operationId}
```

### Operation Model

```json
{
  "id": "op_1234567890abcdef",
  "operationType": "CREATE_EVENT_ROUTER",
  "status": "IN_PROGRESS",
  "projectId": "proj_1234567890abcdef",
  "resources": [
    {
      "actionType": "IN_PROGRESS",
      "entityType": "eventRouter",
      "identifier": "er_1234567890abcdef",
      "entityUri": "/20260516/eventRouters/er_1234567890abcdef",
      "metadata": {
        "IS_DRY_RUN": "false"
      }
    }
  ],
  "percentComplete": 50.0,
  "timeAccepted": "2026-05-16T10:00:00Z",
  "timeStarted": "2026-05-16T10:00:05Z",
  "timeUpdated": "2026-05-16T10:01:00Z",
  "timeFinished": null
}
```

Use common operation resource statuses:

- `ACCEPTED`
- `IN_PROGRESS`
- `WAITING`
- `NEEDS_ATTENTION`
- `FAILED`
- `SUCCEEDED`
- `PARTIALLY_SUCCEEDED`
- `CANCELING`
- `CANCELED`

Terminal states should set `timeFinished`.

### Operation Logs

```http
GET /20260516/operations/{operationId}/logs
```

Response:

```json
{
  "items": [
    {
      "message": "Started provisioning event router.",
      "timestamp": "2026-05-16T10:00:05Z"
    }
  ]
}
```

Messages should be useful to customers. Do not expose internal service implementation details.

### Operation Errors

```http
GET /20260516/operations/{operationId}/errors
```

Response:

```json
{
  "items": [
    {
      "code": "IncorrectState",
      "message": "The destination stream is not active.",
      "timestamp": "2026-05-16T10:01:00Z"
    }
  ]
}
```

`code` is machine-usable and changing it for the same condition is a breaking change. `message` is human-readable and can evolve.

### Cancellation

If cancellation is supported:

```http
DELETE /20260516/operations/{operationId}
```

Successful cancellation attempt:

```http
HTTP/1.1 202 Accepted
Content-Length: 0
```

The operation resource should transition to `CANCELING`, then `CANCELED`.

## 20. Error Model

Use the standard error schema:

```yaml
Error:
  description: Error information.
  type: object
  required:
    - code
    - message
  properties:
    code:
      description: A short error code that defines the error, meant for programmatic parsing.
      type: string
    message:
      description: A human-readable error string.
      type: string
    originalMessage:
      description: A human-readable error string in English.
      type: string
    originalMessageTemplate:
      description: Template in ICU MessageFormat for the human-readable error string in English.
      type: string
    messageArguments:
      description: Values to substitute into the originalMessageTemplate.
      type: object
      additionalProperties:
        type: string
```

Minimal response:

```json
{
  "code": "NotAuthorizedOrNotFound",
  "message": "Authorization failed or requested resource not found."
}
```

### Common Error Choices

Use the most specific standard error code that applies.

| Situation | Response |
|---|---|
| Missing required field | `400 MissingParameter` |
| Bad field syntax | `400 InvalidParameter` |
| Bad dynamic path component syntax | `404 InvalidParameter` |
| Unknown static path | `404 NotFound` |
| Resource missing or unauthorized | `404 NotAuthorizedOrNotFound` |
| Retry token reused after invalidation | `409 InvalidatedRetryToken` |
| Resource not ready but may become ready | `409 IncorrectState` |
| Valid request conflicts with current state | `409 Conflict` |
| Resource already exists after AuthZ passed | `409 ResourceAlreadyExists` |
| ETag mismatch on unsafe operation | `412 NoEtagMatch` |
| Too many requests | `429 TooManyRequests` |
| Service bug or unexpected failure | `500 InternalServerError` |
| Temporary service outage | `503 ServiceUnavailable` |

### Security Intuition

For dynamic resource IDs, use `404 NotAuthorizedOrNotFound` when the resource does not exist or the caller lacks authorization. Do not return `403` for normal unauthorized access to a resource, because that reveals that the resource exists.

`403 NotAuthorized` is for narrow cases where the caller is authorized for the operation and resource but is not allowed to send certain data or modify a managed resource.

## 21. Response Codes By Operation

Every operation should include a success response, `400`, and `500`.

Typical success codes:

| Operation | Synchronous | Asynchronous |
|---|---:|---:|
| Create | `201` | `202`, or `201` with `Operation-Id` if resource exists immediately |
| Get | `200` | Not applicable |
| List | `200` | Not applicable |
| Update | `200` | `202` |
| Patch | `200` | `202` |
| Delete | `204` | `202` |
| Action | `200` or `204` | `202` |

Avoid multiple success responses with different schemas unless you have a specific approved pattern. Tooling and SDK generation can struggle with that.

## 22. Patch Operations

Use `PATCH` when customers need to modify a large list or dictionary without replacing the whole field.

Example: a router has a large `headersToForward` array. Customers want to add one entry.

```http
PATCH /20260516/eventRouters/{eventRouterId}
If-Match: "abc123"
Content-Type: application/json

{
  "items": [
    {
      "operation": "INSERT",
      "selection": "headersToForward",
      "value": "x-payment-id"
    }
  ]
}
```

Rules:

- Patch operates on a single resource path: `/<pluralResourceType>/{<resourceTypeId}`
- Do not patch a collection to create/delete many first-class resources
- Any resource with patch should also have update
- Use the JSON List Patch include instead of inventing a patch grammar
- The patch details object should wrap instructions in `items`

Why not just use update? Update is fine for small resources. Patch is useful when update would force clients to GET a huge document, edit locally, and PUT it back, risking lost concurrent changes.

## 23. Service-Level Configuration

If the service has tenant or project-level configuration that is not tied to a specific router, use:

```http
GET /20260516/configuration?projectId={projectId}
PUT /20260516/configuration?projectId={projectId}
```

Example:

```json
{
  "projectId": "tenant_1234567890abcdef",
  "defaultRetryPolicy": "EXPONENTIAL_BACKOFF",
  "maximumRulesPerRouter": 1000
}
```

Even if only a root project is accepted, use `projectId`.

Do not use:

```http
GET /20260516/tenantConfiguration?tenantId=...
```

That creates a service-specific naming pattern for a concept that has a standard convention.

## 24. Currency Code Fields

If a resource or subobject has a currency, use `currencyCode`.

Example:

```yaml
currencyCode:
  description: |
    The currency of the resource in ISO-4217 currency format.
    Accepted values:
    - USD
    - EUR
    - GBP
  type: string
  format: iso-4217-currency-code
  default: USD
  example: EUR
  minLength: 3
  maxLength: 5
```

Use `<prefix>CurrencyCode` when the field does not apply to the whole resource:

```yaml
billingCurrencyCode:
  type: string
  format: iso-4217-currency-code
```

Prefer alphabetic ISO-4217 codes. Do not accept numeric codes unless there is a specific requirement, and then normalize to alphabetic code while preserving original input if needed.

## 25. Multicloud And Placement Fields

Use reserved fields consistently if your service supports multicloud or placement-aware deployment:

- `availabilityDomain`: cloud logical availability domain
- `faultDomain`: cloud logical fault domain
- `clusterPlacementGroupId`: resource ID of the cluster placement group
- `subscriptionId`: resource ID of the subscription
- `externalLocation`: CSP region or zone
- `externalLocationZone`: CSP logical zone
- `infrastructureType`: `CLOUD` vs `CLOUD_AT_CUSTOMER`

Do not invent alternatives like:

```json
{
  "azureRegion": "eastus",
  "cloudType": "multicloud",
  "placementGroupOcid": "..."
}
```

Use the shared vocabulary unless your API reviewer approves a different shape.

## 26. Tags

First-class resources should include:

- `tags`
- `governedTags`
- `providerManagedTags` where applicable

Create and update should support tags if the resource supports tags.

Important Terraform rule: do not automatically propagate arbitrary field values from parent resources to child resources. Tags are the main exception for create operations that create multiple resources under the standard tagging guidance, but new APIs should avoid creating multiple first-class resources in one operation anyway.

## 27. Terraform Compatibility

Terraform compatibility is not a side quest. It should shape the API.

Design rules:

- First-class resources should have both create and delete if they have either.
- Create should create only one first-class resource.
- Nonstandard actions are difficult for Terraform.
- If an action manipulates subresources, also expose CRUD for the subresource.
- Field names should match across create, update, and get.
- Fields available in update should generally be available in create and get.
- Fields available in create should generally appear in get.
- Preserve array order if order matters.
- Document whether array items must be unique.
- Avoid `additionalProperties` maps whose values are non-primitive, except required known patterns like `governedTags`.
- Do not put passwords or secrets directly in resource schemas. Use secret management services.

### Example Terraform-Friendly Design

Good:

```http
resource "event_router_event_router" "payments" {
  project_id = var.project_id
  display_name   = "payments-router"
}

resource "event_router_route_rule" "high_value" {
  event_router_id = event_router_event_router.payments.id
  condition       = "event.amount > `1000`"
  destination_id  = streaming_stream.payments.id
}
```

Bad:

```http
resource "event_router_event_router" "payments" {
  project_id = var.project_id
  display_name   = "payments-router"

  route_rules = {
    high_value = {
      condition      = "event.amount > `1000`"
      destination_id = streaming_stream.payments.id
    }
  }
}
```

The second shape may be tempting, but maps of objects and deeply nested mutable structures often force provider customizations and create drift problems.

## 28. Unsupported Model Shapes

### No Naked Array Models

Do not define:

```yaml
RouteRuleList:
  type: array
  items:
    $ref: '#/definitions/RouteRuleSummary'
```

Use:

```yaml
RouteRuleCollection:
  type: object
  properties:
    items:
      type: array
      items:
        $ref: '#/definitions/RouteRuleSummary'
```

### No Naked Map Models

Do not define:

```yaml
DestinationMap:
  type: object
  additionalProperties:
    $ref: '#/definitions/Destination'
```

Use:

```yaml
DestinationCollection:
  type: object
  properties:
    map:
      type: object
      additionalProperties:
        $ref: '#/definitions/Destination'
```

Even better, prefer arrays of named summary objects unless there is a strong reason to expose a map.

### No Alias Models

Do not define a model that is just another name for `string`, `integer`, or another simple type.

Bad:

```yaml
ShortString:
  type: string
  maxLength: 20
```

Then:

```yaml
displayName:
  $ref: '#/definitions/ShortString'
```

Use YAML anchors or inline the constraints instead.

### No Nested Model Definitions

Bad:

```yaml
EventRouter:
  type: object
  properties:
    deliveryPolicy:
      type: object
      properties:
        retryCount:
          type: integer
```

Good:

```yaml
EventRouter:
  type: object
  properties:
    deliveryPolicy:
      $ref: '#/definitions/DeliveryPolicy'

DeliveryPolicy:
  type: object
  properties:
    retryCount:
      type: integer
```

Nesting plain maps without `properties` can be acceptable, but if it is a structured object, name it.

## 29. Polymorphism

Design polymorphism up front if you need it.

Example destination details:

```yaml
CreateDestinationDetails:
  discriminator: destinationType
  required:
    - destinationType
  properties:
    destinationType:
      type: string
      enum:
        - STREAM
        - NOTIFICATION_TOPIC
        - HTTPS_ENDPOINT
```

Subtypes:

```yaml
CreateStreamDestinationDetails:
  allOf:
    - $ref: '#/definitions/CreateDestinationDetails'
    - type: object
      required:
        - streamId
      properties:
        streamId:
          type: string
```

Do not take an existing non-polymorphic model that customers already use and later make it polymorphic. That is not allowed because it breaks generated SDK assumptions and client code.

## 30. Naming, Case, And Enums

Use stable, descriptive, conventional names.

Operations:

```text
CreateEventRouter
GetEventRouter
UpdateEventRouter
DeleteEventRouter
ListEventRouters
ChangeEventRouterProject
CreateRouteRule
ListRouteRules
```

Models:

```text
EventRouter
EventRouterSummary
EventRouterCollection
CreateEventRouterDetails
UpdateEventRouterDetails
RouteRule
RouteRuleSummary
CreateRouteRuleDetails
UpdateRouteRuleDetails
```

Enums should be capitalized values:

```yaml
enum:
  - CREATING
  - ACTIVE
  - UPDATING
  - DELETING
  - DELETED
  - FAILED
```

Use top-level enums when the same enum appears across multiple models or parameters.

## 31. Spec Extensions You Will Probably Need

### Endpoint

```yaml
x-service-endpoint-template: 'https://eventrouter.{region}.{dnsSuffix}'
x-service-name: 'eventrouter'
```

### Issue Routing

```yaml
x-issue-routing:
  default:
    serviceOwnerEmail: event-router-dev@example.com
    issueQueue: EVENTROUTER
    operationsQueue: EVENTROUTER-OPS
    sourceOwners:
      - event-router-team
```

### Client Retries

```yaml
x-client-retries-enabled: true
```

You can set this at root or operation level. Be deliberate. Default SDK retries should align with operation semantics and retryable error guidance.

### Related Resource

Use on operations with no response model and action APIs:

```yaml
x-related-resource: '#/definitions/EventRouter'
```

### Async Operation Lookup

If operations return `Operation-Id` and do not use a shared operation resource service:

```yaml
x-service-get-operation-resource-operation: GetOperation
```

### Pattern Description

If using a regex, include a human-readable description:

```yaml
displayName:
  type: string
  pattern: '^[A-Za-z_][A-Za-z_0-9-]*$'
  x-pattern-description: >
    Must start with an alphabetic character or underscore.
    May include alphabetic characters, numbers, underscores, and hyphens.
```

## 32. Conditional Directives

Every spec should be a `.cond.yaml` file and use conditional directives around changes.

Example:

```text
@ifdef change-123_ADD_ROUTE_RULES
  /eventRouters/{eventRouterId}/routeRules:
    get:
      operationId: ListRouteRules
@endif # change-123_ADD_ROUTE_RULES
```

Directive names should include design-review or API review ticket numbers when possible. If no ticket exists, use a globally unique name. Internal-only features should include `INTERNAL_ONLY`:

```text
@ifdef EVENT_ROUTER_INTERNAL_DIAGNOSTICS_INTERNAL_ONLY
...
@endif # EVENT_ROUTER_INTERNAL_DIAGNOSTICS_INTERNAL_ONLY
```

Once a feature is publicly released and rollback is no longer relevant, remove the conditional and leave only the released API.

## 33. Browser-Only APIs

An API called from a customer's browser in a cloud web console is public in practice. Customers can inspect browser traffic and call it outside the web console.

Therefore:

- It must follow API consistency guidelines.
- It must pass API review.
- It should meet the SDK, CLI, REST docs, and Terraform bar unless you have an approved exception.

"Customers do not need this in an SDK" is not a strong justification. If the web console needs it, customers often need it too.

## 34. Native Experiences And Data Plane APIs

If you are porting an existing service or open protocol into a cloud platform:

- Control-plane APIs for creating and managing cloud resources should follow cloud guidelines.
- Data-plane APIs should follow cloud guidelines where possible.
- Deviations are more acceptable for established protocols or compatibility surfaces.
- Browser-based management should be natively integrated in the cloud web console, not a redirect to a separate management experience.

Example:

- Managing `EventRouter` resources should follow cloud CRUDL.
- If the data plane accepts CloudEvents over HTTP, that event ingestion protocol may follow CloudEvents conventions where appropriate.

## 35. API Gateway And Response Size Constraints

If the service runs behind an API gateway, public API contracts must respect gateway constraints around response body size and list item counts.

This affects:

- Maximum `limit`
- Default `limit`
- Whether a list endpoint can return very large summaries
- Whether list responses need smaller summary models

Design list summaries to be compact. Do not put every nested field in a summary model.

## 36. Error Localization

Services may support `Accept-Language`. If they do:

- Localize `message`
- Return `Content-Language`
- Optionally include `originalMessage`, `originalMessageTemplate`, and `messageArguments`

If unsupported, ignore `Accept-Language`.

Do not vary error `code` by locale. It is machine-usable and stable.

## 37. Deprecation And Breaking Changes

Breaking changes require a new version and a deprecation process.

Breaking changes include:

- Removing an operation
- Removing a field customers use
- Changing an error code for the same condition
- Changing HTTP status for the same error condition
- Changing request or response shape in a way that requires code changes
- Changing semantics under an existing path

Recommended approach:

```text
/20260516/eventRouters
/20270801/eventRouters
```

Keep the old version supported through the required deprecation period. Announce through the service change notification process. Add deprecation text to docs/spec descriptions. Return `Sunset` service-side where appropriate.

Do not silently change old API behavior because the new behavior is "better." Customers depend on old behavior.

## 38. Exceptions

Exceptions should be rare. If you need one:

1. Check the exception list for similar approved exceptions.
2. Discuss with the assigned API reviewer.
3. If needed, contact the API Review Board with:
   - Description of the exception
   - Guideline being violated
   - Justification
   - Alternatives considered
   - Spec snippet or URL
4. Record the approved exception.

The staff-level bar is not "can I argue this is special?" It is "can I show that the customer and platform outcomes are better than the standard pattern?"

## 39. Spec Validator And Review Hygiene

Before API review:

- Use the latest OpenAPI validator.
- Use your organization's default validation profile unless API governance agrees otherwise.
- Check validator output into the review diff.
- Check suppression config into the review diff.
- Use entity-specific suppressions, not global suppressions.
- Fix spelling warnings or add approved custom dictionary entries.
- Use latest non-snapshot API spec include versions where applicable.
- Run the spec preprocessor for `.cond.yaml` files.

Example validator config:

```yaml
validationProfile: DEFAULT
```

A clean validator run is part of the review bar, not a final cleanup task.

## 40. Putting It Together: Minimal OpenAPI Skeleton

This is illustrative, not copy-paste complete.

```yaml
swagger: '2.0'
info:
  title: Event Router Service API
  version: 20260516
host: localhost
basePath: /20260516
schemes:
  - https

x-service-endpoint-template: 'https://eventrouter.{region}.{dnsSuffix}'
x-service-name: 'eventrouter'
x-client-retries-enabled: true
x-service-get-operation-resource-operation: GetOperation
x-issue-routing:
  default:
    serviceOwnerEmail: event-router-dev@example.com
    issueQueue: EVENTROUTER
    operationsQueue: EVENTROUTER-OPS
    sourceOwners:
      - event-router-team

paths:
  /eventRouters:
    post:
      tags: ['eventRouter']
      operationId: CreateEventRouter
      description: Creates an event router.
      parameters:
        - $ref: '#/parameters/IdempotencyKeyHeader'
        - $ref: '#/parameters/RequestIdHeader'
        - name: CreateEventRouterDetails
          in: body
          required: true
          schema:
            $ref: '#/definitions/CreateEventRouterDetails'
      responses:
        201:
          description: The event router was created.
          headers:
            X-Request-Id:
              type: string
            Operation-Id:
              type: string
            Location:
              type: string
            Content-Location:
              type: string
            etag:
              type: string
          schema:
            $ref: '#/definitions/EventRouter'
        400:
          description: Bad request.
          schema:
            $ref: '#/definitions/Error'
        500:
          description: Internal server error.
          schema:
            $ref: '#/definitions/Error'

    get:
      tags: ['eventRouter']
      operationId: ListEventRouters
      description: Lists event routers in a project.
      parameters:
        - $ref: '#/parameters/ProjectIdQueryParam'
        - $ref: '#/parameters/PaginationLimitParam'
        - $ref: '#/parameters/PaginationPageParam'
        - $ref: '#/parameters/SortOrderQueryParam'
        - $ref: '#/parameters/EventRouterSortByQueryParam'
        - $ref: '#/parameters/DisplayNameQueryParam'
        - $ref: '#/parameters/EventRouterLifecycleStateQueryParam'
      responses:
        200:
          description: A page of event router summaries.
          headers:
            X-Request-Id:
              type: string
            X-Next-Page:
              type: string
          schema:
            $ref: '#/definitions/EventRouterCollection'
        400:
          description: Bad request.
          schema:
            $ref: '#/definitions/Error'
        500:
          description: Internal server error.
          schema:
            $ref: '#/definitions/Error'

  /eventRouters/{eventRouterId}:
    get:
      tags: ['eventRouter']
      operationId: GetEventRouter
      description: Gets an event router.
      parameters:
        - $ref: '#/parameters/EventRouterIdPathParam'
        - $ref: '#/parameters/RequestIdHeader'
      responses:
        200:
          description: The event router.
          headers:
            X-Request-Id:
              type: string
            etag:
              type: string
          schema:
            $ref: '#/definitions/EventRouter'
        400:
          description: Bad request.
          schema:
            $ref: '#/definitions/Error'
        404:
          description: Not authorized or not found.
          schema:
            $ref: '#/definitions/Error'
        500:
          description: Internal server error.
          schema:
            $ref: '#/definitions/Error'

    put:
      tags: ['eventRouter']
      operationId: UpdateEventRouter
      description: Updates an event router.
      parameters:
        - $ref: '#/parameters/EventRouterIdPathParam'
        - $ref: '#/parameters/IfMatchHeader'
        - name: UpdateEventRouterDetails
          in: body
          required: true
          schema:
            $ref: '#/definitions/UpdateEventRouterDetails'
      responses:
        200:
          description: The updated event router.
          headers:
            X-Request-Id:
              type: string
            etag:
              type: string
          schema:
            $ref: '#/definitions/EventRouter'
        400:
          description: Bad request.
          schema:
            $ref: '#/definitions/Error'
        412:
          description: ETag mismatch.
          schema:
            $ref: '#/definitions/Error'
        500:
          description: Internal server error.
          schema:
            $ref: '#/definitions/Error'

    delete:
      tags: ['eventRouter']
      operationId: DeleteEventRouter
      description: Deletes an event router.
      x-related-resource: '#/definitions/EventRouter'
      parameters:
        - $ref: '#/parameters/EventRouterIdPathParam'
        - $ref: '#/parameters/IfMatchHeader'
      responses:
        202:
          description: The delete operation was accepted.
          headers:
            X-Request-Id:
              type: string
            Operation-Id:
              type: string
        400:
          description: Bad request.
          schema:
            $ref: '#/definitions/Error'
        404:
          description: Not authorized or not found.
          schema:
            $ref: '#/definitions/Error'
        500:
          description: Internal server error.
          schema:
            $ref: '#/definitions/Error'
```

## 41. Design Review Checklist

Use this before posting API review.

Resource model:

- Is each customer-visible thing modeled as a resource or subresource?
- Does each first-class resource have a resource ID exposed as `id`?
- Are `projectId`, tags, lifecycle fields, timestamps, and display name used consistently?
- Are unsupported model shapes avoided?
- Are create/update/get field names consistent?

Operations:

- Does each first-class resource have CRUDL unless there is a clear reason not to?
- Does create create only one first-class resource?
- Are actions rare and justified?
- Are subresource batch operations also represented as CRUD where needed?
- Do all operations include success, `400`, and `500` responses?

List:

- Does list return a wrapped collection with `items`?
- Does list use summary models?
- Does list support `limit`, `page`, and `X-Next-Page`?
- Are sort and filter parameters standard?
- Are page tokens opaque?

Async:

- Do long-running operations return operation resources?
- Are operation resources top-level?
- Are logs and errors separate list APIs?
- Is cancellation supported where useful?
- Are operation records retained long enough?

Reliability:

- Does create support `Idempotency-Key`?
- Do unsafe operations support ETags where needed?
- Is `X-Request-Id` accepted, propagated, and returned?
- Are retryable errors standard?

Review:

- Is the endpoint template present?
- Is issue routing present?
- Are conditional directives used?
- Is the validator clean?
- Are suppressions entity-specific and justified?
- Are spec includes used instead of reimplementing standard patterns?

## 42. Common Staff-Level Design Questions

### Should `RouteRule` Be A Separate First-Class Resource?

Ask whether customers need to:

- Move it across routers
- Reference it from unrelated resources
- Apply authorization directly to it
- Track it independently in audit logs
- Manage it with a separate Terraform resource
- Give it lifecycle independent from the router

For Event Router Service, route rules are scoped to one router and do not move independently. Subresource is a good starting point. Still give it a resource ID if it appears in audit, operation resources, or independent operations.

### Should We Let Customers Create A Router With Inline Route Rules?

Tempting request:

```json
{
  "projectId": "...",
  "displayName": "payments-router",
  "routeRules": [
    {
      "displayName": "high-value",
      "condition": "event.amount > `1000`",
      "destinationId": "..."
    }
  ]
}
```

This creates multiple managed things in one create call. It complicates retry semantics, partial failure, Terraform, operation resources, audit, and future route-rule lifecycle. Prefer:

```http
POST /eventRouters
POST /eventRouters/{eventRouterId}/routeRules
```

If product insists on a convenience create, treat it as exceptional and discuss with API review. The default should be one first-class resource per create.

### Should We Use `name` Or `displayName`?

Use `displayName` unless the name is unique and immutable.

If users can rename it, it is `displayName`.

If two routers can have the same value, it is `displayName`.

If it is a stable machine identifier and uniqueness is enforced in a context, `name` may be appropriate.

### Should We Use `GET /routeRules?eventRouterId=...` Instead Of Nested Path?

If `RouteRule` is genuinely scoped under an event router, nested path is clearer:

```http
GET /eventRouters/{eventRouterId}/routeRules
```

Use top-level list with `eventRouterId` filter only if `RouteRule` is a top-level first-class resource and `eventRouterId` is just a relationship.

### Should Delete Cascade To Route Rules?

Deleting an event router will likely delete its route rules because they are subresources. That is acceptable if documented and represented in the operation resource.

Be careful if deleting a router deletes other first-class resources, such as customer destinations. That is much riskier and may need a separate action or explicit customer opt-in.

### Should We Expose Internal Worker Status?

Usually no. Expose resource lifecycle and operation resource status. Internal worker state is an implementation detail.

Good:

```json
{
  "lifecycleState": "UPDATING",
  "lifecycleDetails": "Applying route rule changes."
}
```

Bad:

```json
{
  "workerShard": "ad2-worker-17",
  "schedulerQueueDepth": 143,
  "internalTaskState": "WAITING_FOR_LOCK_ROW"
}
```

## 43. Final Shape Of The Example Service

The finished public control-plane surface:

```text
POST   /20260516/eventRouters
GET    /20260516/eventRouters
GET    /20260516/eventRouters/{eventRouterId}
PUT    /20260516/eventRouters/{eventRouterId}
PATCH  /20260516/eventRouters/{eventRouterId}
DELETE /20260516/eventRouters/{eventRouterId}

POST   /20260516/eventRouters/{eventRouterId}/actions/changeProject
POST   /20260516/eventRouters/{eventRouterId}/actions/evaluate

POST   /20260516/eventRouters/{eventRouterId}/routeRules
GET    /20260516/eventRouters/{eventRouterId}/routeRules
GET    /20260516/eventRouters/{eventRouterId}/routeRules/{routeRuleId}
PUT    /20260516/eventRouters/{eventRouterId}/routeRules/{routeRuleId}
DELETE /20260516/eventRouters/{eventRouterId}/routeRules/{routeRuleId}

GET    /20260516/configuration?projectId={projectId}
PUT    /20260516/configuration?projectId={projectId}

GET    /20260516/operations
GET    /20260516/operations/{operationId}
GET    /20260516/operations/{operationId}/logs
GET    /20260516/operations/{operationId}/errors
DELETE /20260516/operations/{operationId}
```

This is a conventional cloud control-plane API:

- Resource paths identify resources.
- HTTP methods carry standard meaning.
- Query params filter and paginate.
- Actions are explicit and rare.
- Long-running work is tracked by operation resources.
- Create is retryable.
- Updates are protected with ETags.
- Errors are standard and stable.
- List responses are wrapped and paginated.
- Models are friendly to SDK, CLI, docs, web console, and Terraform.

That is the core intuition behind the guidelines: consistency is not aesthetic. It is what lets every downstream consumer work without bespoke logic.
