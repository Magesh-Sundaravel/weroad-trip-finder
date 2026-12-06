# 0005. Continent from a static country map

## Context
`continent` is null for 15 of 50 trips (e.g. Thailand, Egypt, Turkey), so a strict continent filter misses trips ("Africa" finds 3 of 7). "America" also merges North and South.

## Decision
Fill `continent` at load time from a static country→continent map. The source data is not rewritten. Transcontinental countries get one continent: Turkey → Europe.

## Consequences
- Continent filters cover all 50 trips.
- The map is a small maintained artifact. Turkey is transcontinental and is mapped to Europe, so Istanbul Express does not appear in an "Asia" search.
- The map is the single source of truth for continent in code.
