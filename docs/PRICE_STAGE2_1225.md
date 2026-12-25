# Stage 2: volume installation pricing and travel data

## Verified website estimate
- Data rates in `data/service-rates.js` are unchanged. For each separate indoor/outdoor group of 9+ cameras: max(count × existing volume tariff, 8 × existing 3–8 tariff). Include recorder and smartphone setup once where selected; materials/equipment tariffs unchanged.
- Work only, excluding recorder/smartphone: indoor 8/9/10 → 4800/4800/5000 UAH; outdoor → 5600/5600/6000 UAH. Adding optional setup 800 + 150 yields indoor 5750/5750/5950, outdoor 6550/6550/6950.
- Shared website calculation, cart, price tables and content explain the eight-camera floor. The discount text is generated from the existing model: 5% base, then 5% extra if the post-first-discount total is strictly above 50,000 UAH, using original rounding. This is not a new discount.

## Deployment blocker — owner approval required
The server's existing `bot/web/order_pricing.py` recalculates cart installation using the old tariff multiplication. The user explicitly excluded bot/CRM changes from this PR. For 9 indoor cameras it would still calculate 4500 (not 4800) UAH for installation before setup; for 9 outdoor cameras 5400 (not 5600). No backend, CRM, bot, social network, publisher, or raw rate data was modified. Do not merge or deploy this pricing PR until owner authorizes a separately tested server parity fix (or chooses an approved alternative). The website amount remains an estimate confirmed by the manager; this does not resolve backend parity.

## Travel rule and TODO_OWNER
`data/areas.json` is unchanged. Display follows its current values: Kyiv and Vyshhorod are free zones, 5 UAH/km one way from the nearest Kyiv/Vyshhorod boundary, credited towards the order. Keep them as existing, not newly approved decisions.
- TODO_OWNER: independently confirm free zones (or changes), per-km/zone rate, distance origin/one-way policy, credited-to-order condition. No substitute terms selected.
- TODO_OWNER: actual distances for Dymer, Liutizh, Irpin, Bucha, Kotsiubynske and Khotianivka. Their current null entries remain null; not free travel and no guessed distances. Display says calculation on request. The example distances remain only examples.
- TODO_OWNER: any new individual location page requires verified travel duration, actual cases/photos and FAQs; no new doorway pages generated.

## Tests
Test both camera groups with 8/9/10 counts and mixed groups, 0–64 monotonic work totals, unchanged small examples, price copy, source data travel variations, and unchanged URL.

## Release approval update — 25.12.2026 11:06 CET
The previous server-parity blocker is resolved by PR #90, merged into this QA branch: the authoritative server formula uses the same independently applied eight-camera floor. Exhaustive browser/Python parity: 40,804 configurations; PostgreSQL 17 CI: 339 passed. Owner approved publishing the combined release. Existing travel terms and all TODO_OWNER fields remain unchanged; no new rates, distances or commitments were supplied. Re-run combined CI before publishing.
