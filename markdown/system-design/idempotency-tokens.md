# Idempotency Tokens, From First Principles

## 1. The 2 AM call

The phone buzzes at 2:14 AM. On-call for the payments service. The message is short: "customer charged twice, finance escalating." You roll over, open the laptop, and start pulling logs while still half asleep.

The story rebuilds itself one timestamp at a time. A customer tapped *Pay* on the mobile app at 01:47:03. The request hit the API gateway, the gateway forwarded it to the payments service, the payments service called the card network, the card network said *approved*, and a row landed in the `charges` table. So far, so boring — this is the path you've watched run a billion times.

Then the customer's phone hopped between two cell towers. The TCP connection died somewhere between the gateway sending the `200 OK` and the phone receiving it. From the phone's point of view, the request just… stopped. No success. No error. A spinner, then a timeout.

The mobile app did what any reasonable mobile app does. It retried. At 01:47:19, the same `POST /charges` went out again — same card, same amount, same order ID in the body. The gateway didn't know it had already seen this one. The payments service didn't know either. The card network certainly didn't — to them this was just another authorization request with a different transaction ID, and they happily approved it again. Two rows in `charges`. Two real dollars off the customer's card. One very awake on-call engineer.

You stare at the two rows. The code did exactly what it was written to do. Every service behaved correctly in isolation. No bug threw an exception, no database constraint was violated, no alert fired until finance noticed. And yet the system, taken as a whole, did the wrong thing.

This is the moment the idea of an *idempotency token* stops being a line item in an API design doc and starts feeling like something you wish you'd built six months ago. Somewhere in that retry, the second request should have arrived carrying a little piece of paper that said *"I am the same intent as the one you saw at 01:47:03."* And the server, on seeing that paper, should have refused to charge the card a second time and instead handed back the result of the first attempt — as if the retry had simply caught up to a job that was already done.

That's the whole idea, in one sentence. Everything from here is just *how to actually build the little piece of paper, and what the server has to remember to honor it.*

---

## 2. The network can never tell you

Before we touch any code, it's worth sitting with *why* the 2 AM incident wasn't a bug you can fix by being more careful. It's a property of the medium. Once you see it that way, the design moves later become obvious — they're the only moves available.

Picture the request again, but in slow motion. The client sends bytes. Those bytes travel through some number of routers, switches, NATs, load balancers, and TLS terminators, eventually landing at a server process. The server does some work — let's say it inserts a row, charges a card, debits a balance. Then the server sends bytes *back*. Those bytes travel through the same hostile gauntlet in reverse. The client either receives them, or it doesn't.

Now ask the only question that matters: *if the client doesn't receive a response, what happened on the server?*

The honest answer is: **the client cannot know.** It could be any of these:

- The request never reached the server. Nothing happened. Safe to retry.
- The request reached the server, but the server crashed before doing the work. Nothing happened. Safe to retry.
- The server did the work, committed it, and then crashed before replying. The work *did* happen. Retrying will do it again.
- The server did the work, replied, and the reply was lost in transit. The work happened. Retrying will do it again.
- The server is still working on it right now. Retrying might race with the original.

These five cases look *identical* to the client. There is no packet you can sniff, no header you can read, no timeout you can tune that will distinguish them. This is sometimes called the *Two Generals Problem*: two parties communicating over an unreliable channel can never both be certain the other side knows what they know. It's not a Go problem or an HTTP problem or a cloud problem — it's an information-theoretic problem, and it predates computers.

So the client has exactly two choices. Give up after one try and risk losing work that actually succeeded. Or retry, and risk doing the work twice. Every real system picks "retry." Mobile apps retry, SDKs retry, service meshes retry, message queues redeliver, Kubernetes restarts pods mid-request. Duplicates aren't an edge case in a distributed system — they're the default delivery semantic. The industry has a name for it: **at-least-once delivery.**

You'll sometimes hear people promise *exactly-once delivery*. Be skeptical when they do. At the wire level, exactly-once delivery is impossible for the reasons above. What systems actually deliver — when they get it right — is *at-least-once delivery plus idempotent processing*. The network is allowed to deliver the message any number of times; the receiver makes sure only the first one has an effect. Together, these two halves produce the *appearance* of exactly-once. The idempotency token is the mechanism that turns the second half on for operations that aren't naturally idempotent.

Which means the problem can only be solved in one place. Not in the network — the network is allowed to duplicate. Not in the client — the client is allowed to retry. The duplicate suppression has to live at the application semantic layer, on the server, where someone actually understands what "the same charge" means. The network can tell you two TCP segments are the same bytes. Only your code knows that *charge $42 to card ending 4242 for order #91827* is the same business intent as the one that came in sixteen seconds ago.

So we can now state the contract the server has to honor, and the rest of this guide is just implementation:

> Given two requests carrying the same idempotency token, the server must commit the underlying operation **at most once**, and must return the **same response** to every caller — whether they were the first to arrive, the tenth retry, or a confused replay six hours later. Outside the token's lifetime, the server makes no such promise.

Three things sit inside that contract, and we'll have to design for each of them in turn: a way to *recognize* a repeat (the token and where it's stored), a way to *prevent* concurrent duplicates from both committing (a lock or a uniqueness constraint), and a way to *replay the original answer* (the cached response). Miss any of the three and you have a system that looks correct in testing and quietly double-charges customers under load.

---
