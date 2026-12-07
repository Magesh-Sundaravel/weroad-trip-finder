# 0005. Continent from a static country map

## Context
`continent` is null for 15 of 50 trips (e.g. Thailand, Egypt, Turkey), so a strict continent filter misses trips ("Africa" finds 3 of 7). "America" also merges North and South.

## Decision
Fill `continent` at load time from a static country→continent map. The source data is not rewritten. Transcontinental countries get one continent: Turkey → Europe.

Regions users name that are not a continent in the data get a static region alias map next to it (`DESTINATIONS_BY_REGION`), listed in the system prompt. "Latin America" → the destinations Argentina, Colombia, Costa Rica, Dominican Republic, Ecuador, Guatemala, Mexico, Peru and Puerto Rico. The model sets those destinations, not the "America" continent, which would also bring in Canada and the United States. Puerto Rico is included on purpose, as Hispanic Caribbean, although it is a US territory.

Rejected: splitting "America" into North and South continents. It rewrites a data label, and it still doesn't fit Latin America: Mexico and the Caribbean are North America.

## Consequences
- Continent filters cover all 50 trips.
- The map is a small maintained artifact. Turkey is transcontinental and is mapped to Europe, so Istanbul Express does not appear in an "Asia" search.
- The map is the single source of truth for continent in code.
- A region alias is a list of destinations, so a search for it filters by destination, and zero-results relaxation treats it like any other destination list.
- The alias map is maintained by hand. Adding a Latin American destination to the data means adding it here too.
