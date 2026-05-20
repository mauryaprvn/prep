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
