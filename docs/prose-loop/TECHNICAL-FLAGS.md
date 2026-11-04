# Technical claims a prose run would not change

A prose pass never silently corrects content. A row here is a claim that looked
wrong while reading, left in the text for the owner to decide. The procedure is
`docs/prose-loop/PROMPT.md`.

| Note | Where | The claim | Why it looked wrong |
| --- | --- | --- | --- |
| `10-problems/08-object-storage.md` | §3.5, Phase 3 "The failures" | "EC's math gives us many nines *on paper*. The two unwritten assumptions behind that math have not been engineered yet:" introduces a list of four items. | Items 1 and 2 (independent failure domains, repair speed) are assumptions behind the EC durability calculation. Items 3 and 4 (control-plane deletes, region loss) are separate failure modes that the EC math does not depend on, so the sentence either undercounts the list or the list holds two things it did not promise. Deciding which needs a call on whether items 3 and 4 belong in that block. Found 2026-11-03. |
