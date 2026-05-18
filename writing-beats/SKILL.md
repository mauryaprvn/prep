---
name: writing-beats
description: Transform raw material into tutorial or learning guides by assembling them beat-by-beat, choose-your-own-adventure style. Use when the user has a markdown file of raw content, scattered notes, or a topic, and wants to build a narrative article where concepts stack from simple to complex. The skill guides you to identify natural opening hooks in the material, preview where each beat leads, and weave the content into a flowing learning journey. Beats can be text, diagrams (SVG/Mermaid), or hybrid. Stop when all material is naturally woven.
---

# Journey Beats: Build Articles as Narrative Learning Paths

Turn raw material—scattered notes, topic outlines, reference docs—into cohesive tutorial or learning guides by assembling them one beat at a time.

## What is a Beat?

A **beat** is one narrative move in the learning journey. It does one thing: sets a scene, introduces a concept, builds on prior knowledge, anchors understanding with an example, or shifts perspective. Then it stops, leaving the reader ready for the next pivot.

A beat is sized by what it needs:
- **Single sentence**: "And then we realize the problem isn't in the code—it's in our assumptions."
- **Short paragraph**: A tight example or setup
- **Multiple paragraphs**: A complete vignette, explanation, or worked example
- **Visual beat**: An SVG diagram, Mermaid flowchart, or interactive widget that clarifies a concept

If a beat needs five paragraphs and three subheadings, it's not one beat—it's two glued together. Split it.

## The Workflow

### 1. Ingest & Identify Opening Hooks

When the user provides raw material (markdown file) or names a topic:
- **If markdown file**: Read it. Look for sections or paragraphs that feel like natural entry points into the material—"hooks" that draw the reader in and make sense as a starting beat.
- **If topic with no file**: Ask the user to share key points, examples, or concepts they want covered. Then extract opening hooks from their input.

Opening hooks often:
- Pose a relatable problem or question
- Start with a concrete example before abstraction
- Introduce a surprising insight
- Set the learning objective implicitly

### 2. Offer 2–3 Candidate Starting Beats

Write **brief descriptions** of 2–3 possible opening beats. Each should:
- Highlight what makes it a good entry point
- Hint at what concepts or directions it would naturally lead to
- Be different in tone, angle, or starting level (e.g., one starts with a problem, another with a definition, another with a story)

**Show these to the user first—don't write the full beat yet.** Let them pick which direction resonates.

### 3. Write the Chosen Beat

Once the user picks an opening beat, write **only that beat** to a new markdown article file. Nothing more. Stop cleanly.

A beat should feel complete on its own—the reader understands what this move accomplished—but also feels like the start of a path. It should end at a natural pause point, not mid-thought.

### 4. Preview the Next Directions

Re-read the article file from disk. Then offer **2–3 candidate next beats** based on:
- **Knowledge stacking**: Next beats should build naturally on concepts introduced so far (simpler → more complex).
- **Narrative flow**: Consider what questions a reader has at this point. What clarifies, deepens, or challenges them next?
- **Material coverage**: Make sure you're pulling from the raw material, not inventing.

Again, **show descriptions, not full beats.** Let the user pick the direction.

### 5. Loop: Write, Preview, Choose

For each subsequent beat:
- Write only the chosen beat to the article file
- Re-read the file to maintain continuity
- Offer next directions that honor learning progression
- Let the user steer

### 6. Know When to Stop

Stop the loop when:
- All raw material has been woven into the narrative
- The learning arc feels complete (concepts introduced, reinforced, applied)
- The article reaches a natural resting point (not abrupt)

If material remains that doesn't fit the natural flow, mention it to the user ("We still have notes on X and Y—should we work those in, or do they feel like separate articles?").

## Beats with Visuals

When a concept is best clarified with a diagram, flowchart, or interactive element, **that visual can be a beat on its own** or paired with surrounding prose.

Choose the format based on what fits:
- **SVG diagrams**: Custom illustrations, system architecture, spatial concepts
- **Mermaid flowcharts**: Decision trees, processes, progressions
- **Interactive widgets**: Exploratory concepts where the reader benefits from interaction

Visuals should sit where they illuminate, not disrupt rhythm. A visual beat still follows the same rule: it does one thing, then stops.

## Learning Progression: Stack Knowledge Carefully

As you suggest next beats, follow this principle:
1. **Introduce before you complicate** — Define or show the simple case first.
2. **Build on what the reader now knows** — Each beat assumes prior beats have been read.
3. **Reinforce through examples** — After abstract explanation, offer concrete instances.
4. **Deepen or extend** — Later beats can add nuance, edge cases, or advanced applications.

If a beat assumes knowledge not yet introduced, reorder or adjust. The flow should feel inevitable, not jarring.

## Long Technical Guides

For long technical learning guides, add a **Journey Map** near the top when the doc crosses multiple domains. Each major technology should get a "why this exists" beat before mechanics. When a section has more than about seven bullets, convert it to a table, matrix, named gates, or an "Invariant / Failure / Design Move" block. In security/IAM writing, always separate narrow cryptographic proof from the trust binding and the policy decision.

## Tone & Style: Tutorial/Learning Guide

Beats should sound like someone walking a learner through a topic, not a textbook lecturing or a blog rambling:
- **Clear and direct**: No jargon without introduction.
- **Conversational but structured**: Feel human, stay focused.
- **Example-forward**: Prefer showing over telling.
- **Assumptive about what comes next**: Each beat hints at what's possible in later moves, without spoiling.

## Example Beat Sequence

**Raw material**: Notes on how TCP/IP works, layers of the stack, packet structure, three-way handshake.

**Opening hooks offered**:
1. "What happens when you type a URL and hit enter?" (problem-first)
2. "The Internet is just computers saying hello to each other" (insight-first)
3. "A packet is like a letter with instructions and a return address" (metaphor-first)

**User picks #1.** You write that beat.

**Next beats offered**:
1. "The browser's role: turning your URL into something the network understands" (following the user's action)
2. "A detour: what's actually a 'packet' and why does it matter?" (zoom in on a concept)
3. "The journey a message takes from your computer to a server" (expand the scope)

**User picks #3.** You write that beat, which naturally leads to discussing layers, routing, and so on.

Each pick shapes the journey—different users might end up with different articles from the same raw material, but all feel coherent and well-paced.

## When to Use This Skill

- User has a markdown file of scattered notes and wants to shape them into a flowing tutorial
- User wants to teach a topic but isn't sure of the best narrative order
- User has interviewed experts or compiled research and needs to structure it as a learning journey
- User is building a guide where knowledge must stack (prerequisites matter)
- User wants article beats to feel "knitted together" rather than just concatenated

---

**Core loop reminder**:
1. Identify opening hooks
2. Show candidate beats (descriptions only)
3. User picks one
4. Write only that beat
5. Re-read and preview next directions
6. Loop steps 3–5 until material is woven

The result: an article that reads like someone carefully thought about how to teach this, not a dump of facts in random order.
