# 0002. Bookable definition

## Context
Rule 1 says only bookable departures are shown. The data has 7 `salesStatus` values; 4 `WAITING_LIST` departures have `seatsLeft = 0`, and 129 `NOT_AVAILABLE` departures have `seatsLeft > 0`. An earlier draft showed waiting-list departures with a label and exempted them from `travelers`.

## Decision
A departure is bookable only if `salesStatus` is not in {SOLD_OUT, NOT_AVAILABLE, WAITING_LIST} AND `seatsLeft > 0`, and it starts on or after Demo today. Waiting-list departures are hidden. `travelers = n` means a strict `seatsLeft >= n`, with no exemptions. ALMOST_FULL departures are shown with an "only N seats left" label and ranked normally.

## Consequences
- 330 of 500 departures are bookable (334 under the earlier draft).
- A waiting-list place is not a seat, so the user never reaches a dead end.
- Filtering happens in the search layer, before anything reaches the LLM or UI.
- The frontend no longer needs a "waiting list" label.
