# Drills

Drills are gates. If a drill fails, return to the prerequisite nodes before moving forward.

## Early Drills

- [D0] Estimation warmup - depends: M4
- [D1] URL shortener - depends: F1, F2, F3, D0
- [D2] Rate limiter - depends: F2, F8, F9, F10

## Bucket Drills

- [D3] News feed drill - depends: B1
- [D4] Chat drill - depends: B2
- [D5] Uber matching drill - depends: B3
- [D6] Media upload / streaming drill - depends: B4
- [D7] Typeahead drill - depends: B5
- [D8] Ticket booking drill - depends: B6. [Trace hold expiry and payment](../10-problems/07-scarce-resource-reservation.md#29-drill-questions).
- [D9] Payment system drill - depends: B7. [Trace a transfer and provider timeout](../10-problems/14-payments-and-ledgers.md#28-drill-questions).
- [D10] Analytics dashboard drill - depends: B8
- [D11] Dropbox-style sync drill - depends: B9
- [D12] Google Docs drill - depends: B10
- [D13] Zanzibar-style IAM drill - depends: B12
- [D14] Web crawler drill - depends: B13
- [D15] Notification system drill - depends: B14
- [D16] Metrics platform drill - depends: B15
- [D17] Recommendation pipeline drill - depends: B16. [Trace matching releases and training data](../10-problems/15-recommendation-system.md#18-interview-drill).
- [D18] Shard ownership / leader election drill - depends: B11. [Trace a stale write across handoff](../06-consistency/05-consensus-leases-and-fencing.md#13-fencing-tokens).

## Drill Mechanism

- 45-minute timer.
- Narrate while designing.
- Record when possible.
- Write up the answer after the session.
- Score against [../rubric.md](../12-curriculum/02-rubric.md).

## Note Policy

Do not create all drill notes upfront. Create each drill note when it becomes the active practice item.
