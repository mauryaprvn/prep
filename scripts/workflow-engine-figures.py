#!/usr/bin/env python3
"""Draw the workflow engine note's diagrams from its worked example."""

from html import escape
from pathlib import Path


ASSETS = (
    Path(__file__).resolve().parents[1]
    / "markdown/system-design/10-problems/assets/workflow-engine-hld"
)
GRAPHITE = "#272b28"
MUTED = "#535b55"
LINE = "#667168"
BORDER = "#d8dcd6"
OLIVE = "#66765c"
CLAY = "#775645"
SLATE = "#596d7d"
PALE_OLIVE = "#eff2eb"
PALE_CLAY = "#f7f1ee"
PALE_SLATE = "#eef1f2"


class Figure:
    def __init__(self, width, height, title, description):
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
            f'<title id="title">{escape(title)}</title>',
            f'<desc id="desc">{escape(description)}</desc>',
            '<defs>',
        ]
        for name, color in (("line", LINE), ("active", OLIVE), ("derived", SLATE)):
            self.parts.append(
                f'<marker id="{name}" markerWidth="7" markerHeight="7" refX="6" refY="3.5" '
                f'orient="auto"><path d="M0 0 L7 3.5 L0 7Z" fill="{color}"/></marker>'
            )
        self.parts.extend([
            '</defs>',
            '<style>text { font-family: ui-sans-serif, system-ui, -apple-system, '
            'BlinkMacSystemFont, "Segoe UI", sans-serif; }'
            '.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }</style>',
        ])
        self.rect(0, 0, width, height, fill="#ffffff", stroke="none")

    def text(self, x, y, value, *, size=16, weight=400, fill=GRAPHITE, align="start", mono=False):
        self.parts.append(
            f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
            f'text-anchor="{align}" class="{"mono" if mono else "sans"}">{escape(value)}</text>'
        )

    def rect(self, x, y, w, h, *, fill="#ffffff", stroke=BORDER, radius=0, dash=""):
        self.parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" '
            f'stroke="{stroke}" stroke-dasharray="{dash}"/>'
        )

    def path(self, d, *, style="line", arrow=False, dashed=False, thin=False):
        color = {"line": LINE, "active": OLIVE, "derived": SLATE, "rule": BORDER, "blocked": CLAY}[style]
        marker = f' marker-end="url(#{style})"' if arrow else ""
        dash = ' stroke-dasharray="5 5"' if dashed else ""
        width = 1 if thin or style == "rule" else 2 if style == "active" else 1.45
        self.parts.append(
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}"{marker}{dash}/>'
        )

    def dot(self, x, y, color, r=4):
        self.parts.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>')

    def marker(self, x, y, number):
        self.parts.append(f'<circle cx="{x}" cy="{y}" r="11" fill="{OLIVE}" stroke="#ffffff"/>')
        self.text(x, y + 4, str(number), size=12, weight=700, align="middle", fill="#ffffff")

    def box(self, x, y, w, h, title, detail="", *, accent=None, dash=""):
        self.rect(x, y, w, h, radius=5, dash=dash)
        if accent:
            self.rect(x + 1, y + 5, 3, h - 10, fill=accent, stroke="none")
        self.text(x + w / 2, y + (23 if detail else h / 2 + 5), title, weight=650, align="middle")
        if detail:
            self.text(x + w / 2, y + 43, detail, size=14, fill=MUTED, align="middle")

    def store(self, x, y, w, h, title, detail="", *, derived=False):
        accent = SLATE if derived else OLIVE
        self.rect(x, y, w, h, radius=4)
        for offset in (0, 5, 10):
            self.rect(x + 12, y + 16 + offset, 15, 3, fill=accent, stroke="none", radius=1)
        self.text(x + 35, y + 23, title, weight=650)
        if detail:
            self.text(x + 12, y + 45, detail, size=14, fill=MUTED)

    def table(self, x, y, name, key, columns, rows):
        widths = [width for _, width in columns]
        width = sum(widths)
        self.text(x, y, name, weight=700, mono=True)
        self.text(x + width, y, key, size=13, fill=MUTED, align="end")
        top = y + 9
        height = 27 + 27 * len(rows)
        self.rect(x, top, width, height, radius=3)
        self.rect(x + 1, top + 1, width - 2, 25, fill="#f5f6f4", stroke="none")
        for i, (values, tone) in enumerate(rows):
            if tone:
                self.rect(x + 1, top + 27 * (i + 1), width - 2, 26, fill=tone, stroke="none")
            self.path(f'M{x} {top + 27 * (i + 1)}h{width}', style="rule")
            current_x = x
            for cell_width, value in zip(widths, values, strict=True):
                self.text(current_x + 9, top + 46 + 27 * i, value, size=14, mono=True)
                current_x += cell_width
        current_x = x
        for heading, cell_width in columns:
            if current_x != x:
                self.path(f'M{current_x} {top}v{height}', style="rule")
            self.text(current_x + 9, top + 19, heading, size=13, weight=650, mono=True)
            current_x += cell_width

    def save(self, name):
        (ASSETS / name).write_text("\n".join([*self.parts, "</svg>", ""]), encoding="utf-8")


def cluster_request():
    f = Figure(896, 191, "Cluster provisioning for c123",
               "The request is accepted while cluster c123 is creating. Provisioning goes through "
               "capacity, networking, control plane, node pools, and health checks.")
    f.box(18, 16, 208, 45, "Create cluster c123")
    f.path("M226 39H310", style="active", arrow=True)
    f.box(311, 16, 273, 45, "202 Accepted  ·  CREATING", accent=OLIVE)
    f.path("M447 61V84H96V104", style="active", arrow=True)
    steps = [(18, 154, "Reserve capacity"), (194, 132, "Create network"),
             (348, 170, "Create control plane"), (540, 147, "Add node pools"),
             (709, 169, "Add-ons and health")]
    for x, w, label in steps:
        f.box(x, 105, w, 36, label)
    for (x, w, _), (next_x, _, _) in zip(steps, steps[1:]):
        f.path(f"M{x + w} 123H{next_x - 1}", style="active", arrow=True)
    f.path("M831 141V161", style="active", arrow=True)
    f.path("M95 141V151H753V141 M260 141V151 M433 141V161 M614 141V151",
           style="blocked", dashed=True)
    f.text(433, 179, "Failed + reason", align="middle", weight=650, fill=CLAY)
    f.text(822, 179, "c123 ACTIVE", align="middle", weight=700, fill=OLIVE)
    f.save("25-cluster-request.svg")


def baseline():
    f = Figure(896, 188, "Baseline workflow execution",
               "ClusterService and service workers interact with the engine API. PostgreSQL holds "
               "the installed plan and run progress. Workers call provider APIs.")
    f.box(18, 36, 180, 53, "ClusterService", "start and status")
    f.box(268, 36, 170, 53, "Engine API", "run transitions", accent=OLIVE)
    f.box(516, 36, 151, 53, "Team workers", "poll and report")
    f.box(738, 36, 140, 53, "Provider APIs", "capacity, network")
    f.path("M198 63H267", style="active", arrow=True)
    f.path("M516 63H439", style="active", arrow=True)
    f.path("M667 63H737", arrow=True)
    f.path("M353 89V120", style="active", arrow=True)
    f.store(246, 121, 214, 53, "PostgreSQL", "installed plan · run progress")
    f.save("26-baseline.svg")


def execution_rows():
    f = Figure(936, 413, "Rows changed by a successful network activity",
               "A before and after view of PostgreSQL execution rows. The event cursor moves from "
               "7 to 9, activity a41 succeeds with net7, and activity a42 becomes ready.")
    run_cols = [("ns", 55), ("run_id", 79), ("workflow_id", 198), ("workflow_type", 160),
                ("version", 110), ("state", 119), ("last_event_id", 175)]
    f.table(20, 23, "runs", "PK (ns, run_id)", run_cols, [
        (("ns", "r123", "cluster:c123:create", "create_cluster", "17", "RUNNING", "7 → 9"), PALE_OLIVE),
    ])
    act_cols = [("ns", 55), ("run_id", 73), ("activity_id", 116), ("step", 184),
                ("queue", 132), ("status", 143), ("attempt", 79), ("result", 114)]
    f.table(20, 113, "activities", "PK (ns, run_id, activity_id)", act_cols, [
        (("ns", "r123", "a41", "CreateNetwork", "network.v1", "LEASED", "1", "NULL"), None),
        (("ns", "r123", "a41", "CreateNetwork", "network.v1", "SUCCEEDED", "1", "net7"), PALE_OLIVE),
        (("ns", "r123", "a42", "CreateControlPlane", "cp.create.v1", "READY", "0", "NULL"), PALE_OLIVE),
    ])
    f.text(30, 250, "Row 1 before the commit · Rows 2 and 3 after the commit", size=14, fill=MUTED)
    f.text(30, 273, "READY index  (ns, queue, ready_at, run_id, activity_id)", mono=True, size=14, fill=OLIVE)
    f.table(20, 308, "run_events", "PK (ns, run_id, event_id)", [
        ("ns", 60), ("run_id", 88), ("event_id", 94), ("type", 246), ("selected payload fields", 408),
    ], [
        (("ns", "r123", "8", "ActivityCompleted", "activity=a41   attempt=1   result=net7"), PALE_OLIVE),
        (("ns", "r123", "9", "ActivityScheduled", "activity=a42   network_id=net7"), PALE_OLIVE),
    ])
    f.save("27-execution-rows.svg")


def outbox_rows():
    f = Figure(936, 260, "ClusterService acceptance and delivery rows",
               "Cluster c123 and its outbox row are inserted together. After StartWorkflow accepts "
               "req88421, a conditional update records r123 and marks the start delivered.")
    f.table(20, 23, "clusters", "PK (cluster_id) · UNIQUE (tenant, customer_key)", [
        ("cluster_id", 114), ("tenant", 126), ("customer_key", 162), ("status", 150), ("region", 344),
    ], [(("c123", "pune-team", "customer-51", "CREATING", "Mumbai"), PALE_OLIVE)])
    f.table(20, 113, "start_outbox", "PK and FK (cluster_id) · successive views of one row", [
        ("cluster_id", 110), ("workflow_id", 191), ("start_key", 101), ("claim_gen", 93),
        ("next_try_at", 129), ("state", 146), ("run_id", 126),
    ], [
        (("c123", "cluster:c123:create", "req88421", "0", "09:00:00Z", "PENDING", "NULL"), None),
        (("c123", "cluster:c123:create", "req88421", "1", "09:00:30Z", "PENDING", "NULL"), PALE_SLATE),
        (("c123", "cluster:c123:create", "req88421", "1", "NULL", "DELIVERED", "r123"), PALE_OLIVE),
    ])
    f.text(30, 247, "PENDING index  (next_try_at, cluster_id)   ·   Saved start input omitted", size=14, mono=True, fill=MUTED)
    f.save("28-start-outbox-rows.svg")


def lease_timeline():
    f = Figure(940, 265, "Worker attempts and the provider result",
               "Attempt 1's lease expires after the provider has created cp7. Attempt 2 uses "
               "the same request key, recovers cp7, and is the only attempt that commits its outcome.")
    f.text(16, 26, "Provider key", weight=650)
    f.text(150, 26, "c123:control-plane:create", mono=True, weight=650, fill=OLIVE)
    f.path("M151 53H910", arrow=True)
    f.text(923, 58, "t", fill=MUTED, size=14)
    f.text(16, 91, "Attempt 1", weight=650)
    f.text(16, 139, "Attempt 2", weight=650)
    f.text(16, 194, "Provider", weight=650)
    f.text(16, 242, "Run r123", weight=650)
    f.path("M151 85H897 M151 133H897 M151 188H897 M151 236H897", style="rule")
    f.rect(170, 76, 245, 18, fill=PALE_CLAY, stroke=CLAY, radius=3)
    f.rect(539, 124, 303, 18, fill=PALE_OLIVE, stroke=OLIVE, radius=3)
    f.path("M415 58V238", style="blocked", dashed=True)
    f.path("M426 111H529", style="derived", arrow=True, dashed=True)
    f.text(478, 103, "backoff", align="middle", size=14, fill=MUTED)
    f.text(415, 70, "lease expiry", align="middle", size=14, fill=CLAY)
    f.path("M236 94V183", style="active", arrow=True)
    f.path("M606 142V183", style="active", arrow=True)
    f.path("M630 184V144", style="active", arrow=True)
    f.dot(236, 188, OLIVE)
    f.dot(618, 188, OLIVE)
    f.text(247, 177, "create cp7", mono=True, size=14)
    f.text(640, 177, "return cp7", mono=True, size=14)
    f.path("M358 188V104", style="blocked", dashed=True)
    f.text(358, 108, "×", align="middle", weight=750, fill=CLAY)
    f.text(349, 121, "response lost", size=14, fill=CLAY, align="end")
    f.path("M743 84V232", style="blocked", dashed=True)
    f.text(743, 75, "late outcome", align="middle", size=14, fill=CLAY)
    f.text(743, 241, "×", align="middle", weight=750, fill=CLAY)
    f.path("M842 142V235", style="active", arrow=True)
    f.dot(842, 236, OLIVE)
    f.text(829, 257, "cp7 committed", mono=True, size=14, fill=OLIVE, align="middle")
    f.marker(219, 188, 1)
    f.marker(539, 133, 2)
    f.marker(810, 236, 3)
    f.save("29-lease-timeline.svg")


def approval_deadline():
    f = Figure(906, 184, "Approval acceptance around deadline for w8",
               "Two timelines show an approval checked before the deadline and a late approval "
               "rejected while a delayed scanner has yet to process the timeout.")
    f.text(18, 52, "Approval in time", weight=650)
    f.text(18, 116, "Scanner delayed", weight=650)
    f.path("M175 46H865 M175 110H865", style="rule")
    f.path("M510 29V146", style="blocked", dashed=True)
    f.text(510, 20, "10:00:00Z deadline", size=14, weight=650, align="middle", fill=CLAY)
    f.dot(375, 46, OLIVE, 6)
    f.text(375, 33, "09:59:59Z", mono=True, align="middle", size=14)
    f.path("M375 46H864", style="active", arrow=True)
    f.text(375, 72, "APPROVED", mono=True, weight=650, align="middle", fill=OLIVE)
    f.text(718, 72, "Timer sees resolved wait", align="middle", size=14, fill=MUTED)
    f.text(620, 99, "10:00:01Z", align="middle", mono=True, size=14)
    f.text(620, 116, "×", align="middle", weight=750, fill=CLAY)
    f.text(620, 134, "Callback rejected", align="middle", size=14, fill=CLAY)
    f.text(790, 99, "10:00:03Z", align="middle", mono=True, size=14)
    f.dot(790, 110, OLIVE, 6)
    f.path("M790 110H864", style="active", arrow=True)
    f.text(790, 134, "TIMED_OUT", align="middle", mono=True, weight=650, fill=OLIVE)
    f.text(18, 169, "Times checked under the run lock", size=14, fill=MUTED)
    f.save("30-approval-deadline.svg")


def join_rows():
    f = Figure(896, 296, "Branch records and the join counter",
               "The system and apps activity rows reference join jPools. A duplicate outcome "
               "for system leaves the join count unchanged. The apps outcome releases the join.")
    f.table(18, 24, "activities", "PK (ns, run_id, activity_id) · FK (ns, run_id, join_id)", [
        ("ns", 60), ("run_id", 92), ("activity_id", 129), ("branch_key", 146),
        ("join_id", 110), ("status", 323),
    ], [
        (("ns", "r123", "a43", "system", "jPools", "READY → LEASED → SUCCEEDED"), PALE_OLIVE),
        (("ns", "r123", "a44", "apps", "jPools", "READY → LEASED → SUCCEEDED"), PALE_OLIVE),
    ])
    f.table(18, 145, "joins", "PK (ns, run_id, join_id) · successive views of one row", [
        ("ns", 60), ("run_id", 92), ("join_id", 97), ("remaining", 111),
        ("state", 134), ("after input", 366),
    ], [
        (("ns", "r123", "jPools", "2", "PENDING", "both branches scheduled"), None),
        (("ns", "r123", "jPools", "1", "PENDING", "system success"), PALE_OLIVE),
        (("ns", "r123", "jPools", "1", "PENDING", "duplicate system success"), None),
        (("ns", "r123", "jPools", "0", "RELEASED", "apps success → InstallAddons READY"), PALE_OLIVE),
    ])
    f.save("31-join-rows.svg")


def definition_rows():
    f = Figure(936, 388, "Definition versions, alias, and worker contracts",
               "Version 17 and version 18 coexist. The prod alias moves from generation 41 "
               "to 42, while run r123 retains version 17 and its handler contract.")
    f.table(20, 24, "definitions", "PK (ns, workflow_type, version)", [
        ("ns", 60), ("workflow_type", 162), ("version", 87), ("plan_hash", 137), ("entry_step", 450),
    ], [
        (("ns", "create_cluster", "17", "…a904", "ReserveCapacity"), PALE_OLIVE),
        (("ns", "create_cluster", "18", "…34bf", "ReserveCapacity"), None),
    ])
    f.table(20, 140, "definition_aliases", "PK (ns, workflow_type, alias) · FK (ns, workflow_type, version)", [
        ("ns", 60), ("workflow_type", 162), ("alias", 80), ("version", 87), ("generation", 507),
    ], [(("ns", "create_cluster", "prod", "17 → 18", "41 → 42"), PALE_SLATE)])
    f.table(20, 233, "queue_contracts", "PK (ns, queue) · contract excerpt", [
        ("ns", 60), ("queue", 162), ("handler_contract", 245), ("worker_group", 429),
    ], [
        (("ns", "cp.create.v1", "CreateControlPlaneV1", "controlplane-v1"), PALE_OLIVE),
        (("ns", "cp.create.v2", "CreateControlPlaneV2", "controlplane-v2"), None),
    ])
    f.text(20, 355, "Execution database", weight=650, size=14)
    f.text(180, 355, "runs[ns, r123].version = 17", mono=True, size=14, fill=OLIVE)
    f.save("32-definition-rows.svg")


def architecture():
    f = Figure(978, 438, "Workflow engine in the Mumbai cell",
               "The control plane installs versions. ClusterService writes and delivers start "
               "intent. Execution shards own run state. Matching, deadline scans, and visibility "
               "use committed rows. Workers submit outcomes and make provider calls.")
    f.rect(264, 111, 695, 233, fill="#ffffff", stroke=BORDER, radius=6, dash="6 4")
    f.text(280, 136, "Mumbai cell", weight=700)
    f.box(314, 16, 154, 52, "Control plane", "publish and promote")
    f.store(508, 16, 228, 52, "Configuration database", "definitions · aliases · schedules")
    f.path("M468 42H507", arrow=True)
    f.path("M391 68V152", style="derived", arrow=True, dashed=True)
    f.text(413, 95, "install plan + policy", size=14, fill=SLATE)
    f.box(18, 154, 174, 52, "ClusterService", "customer API · launcher", accent=OLIVE)
    f.store(18, 245, 174, 56, "Cluster database", "c123 · start outbox")
    f.path("M105 206V244", style="active", arrow=True)
    f.path("M192 181H308", style="active", arrow=True)
    f.text(246, 171, "start / read", size=14, align="middle", fill=OLIVE)
    f.box(309, 153, 166, 53, "Engine API", "start · claim · result", accent=OLIVE)
    f.path("M392 206V245", style="active", arrow=True)
    f.store(309, 246, 230, 58, "Execution shards", "runs · events · activities · waits")
    f.box(771, 153, 170, 53, "Deadline scans", "timers and leases")
    f.path("M539 292H678 M696 292H855V207", style="derived", arrow=True, dashed=True)
    f.text(761, 285, "due rows", size=14, align="middle", fill=SLATE)
    f.path("M855 153V131H445V152", style="derived", arrow=True, dashed=True)
    f.text(649, 123, "fire timer / expire lease", size=14, align="middle", fill=SLATE)
    f.box(565, 153, 174, 53, "Matching", "hints and waiting polls", accent=SLATE)
    f.path("M539 268H617V207", style="derived", arrow=True, dashed=True)
    f.text(626, 249, "ready hints", size=14, fill=SLATE)
    f.path("M565 181H476", style="active", arrow=True)
    f.text(520, 172, "claim", size=14, align="middle", fill=OLIVE)
    f.box(560, 369, 184, 52, "Team workers", "poll · provider · report")
    f.path("M687 369V207", style="active", arrow=True)
    f.text(697, 323, "poll", size=14, fill=OLIVE)
    f.path("M580 369V321H287V196H308", style="active", arrow=True)
    f.text(453, 337, "report outcome", size=14, fill=OLIVE)
    f.box(797, 369, 144, 52, "Provider APIs", "control plane cp7")
    f.path("M744 395H796", arrow=True)
    f.store(309, 369, 211, 52, "Search index", "recent run summaries", derived=True)
    f.path("M422 304V312 M422 329V368", style="derived", arrow=True, dashed=True)
    f.text(431, 359, "search projector", size=14, fill=SLATE)
    f.box(18, 369, 174, 52, "Operators", "find and inspect runs")
    f.path("M192 395H308", style="derived", arrow=True)
    f.marker(391, 91, 1)
    f.marker(245, 181, 2)
    f.marker(520, 181, 3)
    f.marker(854, 238, 4)
    f.marker(247, 395, 5)
    f.save("33-evolved-architecture.svg")


def wait_rows():
    f = Figure(936, 175, "Durable approval wait and its due index",
               "Wait w8 belongs to run r123. The pending row appears in the due index and "
               "drops out after the accepted callback stores the receipt.")
    f.table(20, 25, "waits", "PK (ns, run_id, wait_id) · successive views of one row", [
        ("ns", 47), ("run_id", 78), ("wait_id", 85), ("generation", 108), ("kind", 100),
        ("state", 138), ("due_at", 125), ("token_hash", 114), ("receipt", 101),
    ], [
        (("ns", "r123", "w8", "1", "APPROVAL", "PENDING", "10:00:00Z", "H(token)", "NULL"), PALE_SLATE),
        (("ns", "r123", "w8", "1", "APPROVAL", "APPROVED", "10:00:00Z", "H(token)", "ack-8"), PALE_OLIVE),
    ])
    f.text(30, 142, "PENDING index  (due_at, ns, run_id, wait_id)", size=14, mono=True, fill=SLATE)
    f.text(30, 163, "10:00:00Z / ns / r123 / w8    →    removed on commit", size=14, mono=True, fill=MUTED)
    f.save("34-wait-rows.svg")


def start_rows():
    f = Figure(936, 195, "Rows for start deduplication and logical identity",
               "The workflow head and start receipt share the namespace and logical workflow ID. "
               "An idempotent retry can return r123 pinned to version 17.")
    f.table(20, 24, "workflow_head", "PK (ns, workflow_id)", [
        ("ns", 60), ("workflow_id", 245), ("current_run_id", 591),
    ], [(("ns", "cluster:c123:create", "r123"), PALE_OLIVE)])
    f.table(20, 121, "start_receipts", "PK (ns, workflow_id, start_key)", [
        ("ns", 60), ("workflow_id", 245), ("start_key", 110), ("request_hash", 130), ("run_id", 90),
        ("version", 86), ("expires_at", 175),
    ], [(("ns", "cluster:c123:create", "req88421", "…395c", "r123", "17", "D+7 09:00:00Z"), PALE_OLIVE)])
    f.save("35-start-receipt-rows.svg")


if __name__ == "__main__":
    cluster_request()
    baseline()
    execution_rows()
    outbox_rows()
    lease_timeline()
    approval_deadline()
    join_rows()
    definition_rows()
    architecture()
    wait_rows()
    start_rows()
