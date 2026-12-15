# Pro Clubs builder data (FC 27, Season 3)

Rules data for the build planner. Outfield archetypes only.

| File | What | Source |
|---|---|---|
| archetype_attributes.csv | start value, cap, AP cost tier per archetype x attribute | start/cap: pro11.net/archetypes/*; tiers: proclubshq.com AP cost guide (Season 2 prices, 2026-10-22) |
| archetypes.csv | default body, signature PlayStyles, mastery attributes | pro11.net, proclubshq.com masteries guide |
| specializations.csv | 3 per archetype, requirements, published AP | pro11.net |
| playstyles.csv | regular PlayStyle thresholds (same for every archetype) | proclubshq.com |
| level_milestones.csv | cumulative AP at milestone levels | proclubshq.com level rewards |

Verified 2026-12-10:
- Marauder start values match an in-game screenshot on all 29 attributes.
- Computed AP cost (shared tier table + start + tier) matches the published cost of all 33 specializations exactly.
- Level 66 = 1,744 AP matches the in-game screen.

Game rules confirmed by players:
- PlayStyle / Specialization thresholds count only bought points (start + purchased); masteries, body and facilities don't help.
- Facility PlayStyles are on top of the 4 regular slots.
- Signatures don't use a slot. Signature 1 turns PlayStyle+ at level 20, Signature 2 at level 55 (pro11.net).
- A Specialization's PlayStyle+ is equipped by hand in place of one Signature (your choice); one at a time
  (EA Clubs deep dive / help.ea.com PlayStyles guide).
- playstyle_icons.json: PlayStyle icon glyphs (alpha-mask PNGs) cut from a reference sheet of the in-game
  icons (Enforcer, Precision Header, Low Driven Shot, Chip Shot from their own screenshots); older names mapped
  (Aerial -> Aerial Fortress, Trivela -> Gamechanger, Flair -> Inventive). All 30 have one.

## roles.json sources (opinion, not game data)
Role tiers, bodies and specializations are drawn from published FC 27 builds:
- proclubshq.com best CB / CM builds (key stats at 92, the rest at 89; CB 95% Lengthy)
- proclubshq.com Harry Kane / De Bruyne builds (no points in Att. Position, FK Acc., Penalties, Volleys)
- proclubshq.com height & weight data (most-built body per archetype)
- dexerto.com best clubs builds for defenders / midfielders (primary / secondary attribute lists)
- realsport101.com best CDM / winger / striker builds
- fonts/: Inter (SIL Open Font License, Inter-LICENSE.txt), used by cheatsheet.py for the build cheat sheet PNG.
