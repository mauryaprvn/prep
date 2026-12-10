# Diagram Instructions

## Think before drawing

Before writing SVG or a figure script, design the figure deliberately around five decisions:

1. **One question per figure:** Name the single mechanism, comparison, or state transition the reader should grasp at a glance. If a figure tries to explain two different questions (such as whole-system topology and internal queue mechanics), split it into two compact figures.
2. **No forward-referenced terms:** Every component name, subtitle, and arrow label must use concepts already taught earlier in the note or introduced in the current section. Never stuff future sections' jargon into box subtitles.
3. **Match the stage of the note:** Keep early baseline figures small (typically 5 to 6 components on the main path). Keep deep-dive figures zoomed in on one local mechanism or state change. Reserve multi-plane full-system architecture diagrams for synthesis after every component in them has been motivated and taught.
4. **Convey more in less real estate:** Do not default to sprawling grids of wide boxes filled with multi-line prose subtitles. Shrink the canvas to the tightest legible layout by encoding meaning visually through shape, spatial alignment, containment, stroke style, colour cues, and compact markers rather than adding extra boxes or sentences inside boxes.
5. **Split labor cleanly between figure and prose:** Put structure, real worked values, visual cues, state transitions, and markers inside the figure. Put causal reasoning, trade-offs, and edge cases in the prose immediately below.

## Choose the layout

Carry one worked example and its real values into the figure. Choose the layout that matches the reader's question instead of defaulting to generic boxes and arrows.

| What the reader needs to see | Default layout |
| --- | --- |
| Several peer parts of one concept | **Radial ring.** Name the concept in the centre. Put the parts on the same ring with short labels. Use equal spacing for peers and add arrows only if the parts interact or have an order. |
| Several copies of one service, shard, or store | **Offset stack.** Draw the front copy in full and offset the others behind it as thin outlines. Label the count, such as `3 replicas`. Name a leader only when there is one. When comparing each copy's version, lag, or response, use separate aligned replicas with the same fields in the same positions. |
| An interval, schedule, or overlap | **Gantt timeline.** Use a common time axis and one row per task, lease, request, or actor. Align starts and ends to the same clock and mark instantaneous events with ticks or dots. Use a step chart when the quantity changing over time is the subject. |
| Request or data flow between actors | **Sequence diagram.** Give each actor a lifeline and let time run downward. Label arrows with the message or result they carry. Use consistent line styles for calls, replies, and asynchronous events. |
| Parallel work or responsibilities across phases | **Swimlanes.** Give each owner or subsystem a lane. Align handoffs and phases across lanes. Use open dividers where ownership stays clear. |
| A single input transformed by successive steps | **Pipeline.** Show the same item entering and what each stage produces, such as bytes → decoded rows → total. |
| A candidate set getting smaller | **Funnel.** Label the count at each filter. If width represents quantity, scale the widths to those counts. Use a labelled branch when traffic splits into separate groups. |
| A directory and its contents | **Folder and file tree.** Indent children or connect them with tree branches. Use 📁 for directories and 📄 for files. Keep actual paths, filenames, and their order in monospace. |
| Parentage, ownership, or typed relationships | **Hierarchy.** Use levels and links for parent–child relationships. Use nested outlines when the reader needs to see what belongs inside one boundary, such as the blocks inside an SSTable. |
| A hub talking to several peers | **Star.** Draw the coordinator in the centre with links to the peers on the outside. Give directions to links that carry a message. |
| Distance, recurrence, or parts of a total | **Concentric rings** for distance such as hop count. **A loop with arrows** for repeated transitions. **A donut** for shares of a fixed total. Use aligned bars when comparing close values. |
| A design that changes as requirements grow | **Growth staircase.** Put the baseline on the first tread. Label each riser with the measured trigger for the next design, such as lag, throughput, storage, or cost. Name the change on the next tread. Label the staircase as schematic when its height and spacing only show order. |

## Show the mechanism

- **Use the shape of the data:** Match geometry to behaviour instead of defaulting to identical rectangles. Draw queue slots when order matters, a binary tree of circles when a heap root determines the next item, a tapering funnel when a filter narrows volume, a byte strip when offsets or range reads matter, an octagonal or chamfered gate for security and fencing boundaries, a diamond for runtime branching, a segmented bar for partitioned append-only logs, and a small dial when a cooldown timer governs admission.
- **Encode meaning with colour cues instead of extra text:** Keep background context quiet (white fill, graphite text, grey connectors) and reserve accent colour for the single path, owner, state transition, or failure that carries the figure's point. A reader should see where to look from the colour contrast before reading the prose.
- **Use compact inline annotations and markers instead of prose-in-boxes:**
  - **Numbered markers (`1`, `2`, `3`…):** Place distinct numbered circles directly on the arrows, boundaries, or transitions that need explanation, then unpack only those marked points in the prose below. Keep each marker's note tight (2 to 4 lines on what happens at that point; move deeper trade-offs or edge cases into regular paragraphs or subheadings). Do not number self-evident boxes just to fill a sequence.
  - **State pills and inline deltas:** Attach compact pills (`READY`, `LOCKED`, `CLOSED`, `STALE`) or short transitions (`10 → 9`, `epoch 7 < 8`, `40K → 1 GB`) beside the affected node or arrow rather than writing sentences inside the box.
  - **Boundary, fence, and outcome marks:** Place a gate, dashed boundary, threshold tick, or small mark (`×` blocked, `✓` committed, lock for owner, dial for cooldown) directly on an arrow or axis to encode limits, rejection, or ownership in minimal space.
  - **Before/after and overlay economy:** When comparing naive vs. fixed behavior or showing one added safeguard, keep the base layout identical across panels or overlay the single change in accent colour so the eye reads the difference immediately instead of re-learning a new layout.
  - **Compact key only when non-obvious:** When colour cues, line styles, or marker shapes carry distinct meanings, add one compact key line in the header or corner instead of dedicating extra boxes or prose to a legend.
- Show the main request path with a slightly stronger stroke. Use thinner or dashed paths to distinguish background events, retries, or feedback and add a direct label. Put a small dot or tick on the data being used.
- Prefer white fills with a thin 3–4 px left edge bar or border accent over full pastel fills on every box, reserving soft local tints for the one or two states that carry the diagram's contrast.
- Use a recognisable emoji for concrete component types where it helps scanning, such as 📦 for a container and 🗄️ for a database. Pair each with its component name. Check glyphs in the rendered figure and use an SVG folder, page, box, or database cylinder if the target renderer drops or changes the icon.
- Draw boundaries to show ownership, containment, or comparison. Use whitespace or one hairline to divide sections. Keep labels beside their marks and leave space at arrowheads.

## Colour and type

| Role | Default |
| --- | --- |
| Canvas and primary text | White `#ffffff` and graphite `#272b28` |
| Secondary labels, connectors, and dividers | `#535b55` for labels, `#667168` for connectors, `#d8dcd6` for light dividers |
| Active path, selected item, or ready state | Muted olive `#66765c` |
| Changed, lagging, or blocked state | Muted clay `#775645`. Use `#f7f1ee` for a small local tint. |
| Secondary view or series | Muted slate `#596d7d`. Use `#eef1f2` for a small local tint. |

- Use one accent by default. Add another when two states or series need to be distinguished in the same view. Keep the meaning of each accent consistent across related figures and repeat it in labels, line styles, or shapes so the diagram also works in grayscale.
- Use compact type and size the canvas tightly around the contents. At a canvas width around 900–1100 px, 17–18 px section labels and 14–15 px ordinary labels are a starting point; use narrower or shorter canvases when a local mechanism needs less space. Make headings distinct with weight. Reserve monospace for keys, code, offsets, and values that need alignment.
- Use the portable label stack `ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif` and the mono stack `ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace`. Use the existing kit tokens for figures inside the Head First HTML templates.

## Files and verification

- Draw note figures as SVG, by hand or through a small Python helper under `scripts/`, such as `scripts/feed-figures.py`. Use SVG for sequence diagrams too. Replace legacy Mermaid with SVG when editing the section that holds it.
- Store figures in the note's `assets/<note-name>/` folder and link them by relative path. Give each SVG an accessible title and description. Use `white-space: pre` on text and `xml:space="preserve"` on the root when alignment depends on spaces.
- Place a figure directly above the prose that explains it. Check that the values, names, and operations match. Use numbered circles from 1 onward when a figure has ordered steps or non-obvious focal points, explain every numbered marker below in concise notes, and keep explanatory prose out of the SVG itself.
- Render every new or edited SVG with `rsvg-convert` and inspect the PNG at the note's display width. Check clipped text, overlapping labels and strokes, line directions, emoji rendering, wasted whitespace, and whether every visible label has already been introduced in the note. Use Typora or the reader when changes depend on how the figure sits in the note.

## Examples

- [Layout guide](../../markdown/system-design/04-storage/assets/storage-families/diagram-layout-guide.svg) shows nine layout choices, including the aligned view for replica state.
- [Storage layout samples](../../markdown/system-design/04-storage/assets/storage-families/diagram-layout-samples.svg) show subdued accents, proportional bars, and two read paths with a shared result.
- [Crawler architecture](../../markdown/system-design/10-problems/assets/web-crawler/03-architecture.svg) shows offset stacks for pools, distinctive component shapes (cylinders, octagon fence, segmented Kafka logs), and a background feedback path. Use a full multi-plane figure of this density only as a synthesis diagram after its components have been taught, not as an opening baseline.
- [Crawler deduplication funnel](../../markdown/system-design/10-problems/assets/web-crawler/09-dedup-and-simhash.svg) shows a tapering volume funnel paired with proportional candidate-shrink bars.
- [Crawler growth stages](../../markdown/system-design/10-problems/assets/web-crawler/14-growth-stages.svg) show a schematic growth staircase with a trigger on each transition.
