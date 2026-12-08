# Gamestry — Ideation

Original board game design. Goal: **simple mechanic, many expanding options**. Start easy, unlock depth.

---

## 1. Inspirations & what to borrow

| Game | What makes it great | Borrow |
|---|---|---|
| Settlers-style logistics (genre) | Goods physically travel, road capacity, production chains, borders | Roads/logistics, chains |
| Lords of Waterdeep | Worker placement, blocking, hidden Lord, buildable board, owner bonus | Blocking, building = new action spaces, tolls |
| Discworld: Ankh-Morpork | Secret win conditions, multi-symbol cards, trouble from proximity, deck as clock | Hidden goals, cards as action menu |
| Battlestar Galactica | Hidden traitor, face-down skill check contributions + random noise, crises every turn, no elimination | Deniable votes, shared pressure |
| Port Royal | Push-your-luck flips, others buy on your turn, cards as coins, mini engine | Push your luck, multi-use cards |
| Heroes 3 (PC) | Layers feed each other, movement points as resource, weekly cycle, hero growth, exploration rewards | Movement economy, exploring, leveling |
| Blades in the Dark (RPG) | Clocks, stress, push for effect, factions, downtime | Clocks for projects/threats/stress |

Design lessons:
- One verb, combinatorial depth.
- Complexity in components, not rulebook.
- Hidden info adds depth cheaply.
- Shared pressure + private progress (semi-coop).
- No player elimination.

---

## 2. Core pillars

1. **One verb:** activate a worker → it moves → acts at destination.
2. **Cards are everything.** Each card has 5 uses.
3. **Rules live on cards.** Rulebook = grammar page + starter cards.
4. **Workers start plain, grow into heroes.**
5. **Heroes never die** — cards apply conditions with recovery.
6. **Map is built from cards** by exploring.
7. **Clocks** for projects, threats, stress.
8. **Gradual learning** — same cards, more uses unlocked per game.

---

## 3. Card anatomy — 5 uses

```
┌───────────────────────────┐
│ THEN · gain 2 🌾      ●● 2│ ← WORD: type, power pips, vote value
├───────────────────────────┤
│ ⚡ Harvest: +1 🌾 now      │ ← INSTANT: one-shot
├───────────────────────────┤
│ 🌾 MEADOW   Work: +2 🌾    │ ← LAND: terrain strip
└───────────────────────────┘
```

| Use | How | Result |
|---|---|---|
| Instant | Play, discard | ⚡ effect once |
| Word | Install into rule slot | Part of sentence → rule when complete |
| Land | Lay on map | New location |
| Vote | Commit face-down | Vote value |
| Labor | Discard at location | +1 any resource (fallback) |

### Instants by word type
| Type | Instant |
|---|---|
| WHEN | Fire the trigger now (all matching rules activate) |
| THEN | Small version of effect |
| IF | Check now; if true, reward |
| WHO | Target swap (move token/condition to that player) |

---

## 4. Card grammar — rules as sentences

| Type | Role | Examples |
|---|---|---|
| WHEN | Trigger | you build · round end · anyone explores · you lose a vote |
| THEN | Effect | gain 2 🌾 · +1 XP · draw card · move worker |
| IF | Condition (opt.) | most 🪵 · on Frontier · Law repealed |
| WHO | Scope (opt.) | you · everyone · owner · left neighbour |

- 2-tuple WHEN+THEN = rule. 3–4-tuple = sharper, costlier.
- **Sets:** 3 same-symbol cards installed = **Institution** (strong preprinted rule). Easy route for beginners.

### Where rules live
| Target | Meaning | Analog |
|---|---|---|
| Land | Location behaviour | Buildings |
| Worker | Personal traits | Heroes |
| Tableau | Private engine | Powers |
| Law row | Everyone, voted in | Laws |

### Balance
- WHEN has **frequency pips**, THEN has **power pips**. Legal if power ≤ frequency budget / slot capacity.
- Each rule fires max **once per turn** (no loops).
- Limited slots; install over = replace.
- Repeal / Overwrite one-shot cards.
- Public rules hit their installer too.
- Precedence: Hero trait > Edict > Law > Era > Base.

### Other rule-card kinds
- **Laws** — public, voted, cap 3–5.
- **Eras** — auto-revealed when era clock fills; escalate game.
- **Edicts** — from hand, one-round rule break.
- **Module cards** — setup toggles.

---

## 5. Map = cards

- Setup: Town Hall + 2–3 starter lands.
- **Location = rule bound to a place:** "WHEN worker placed HERE → THEN +2 🌾".
- **Building = installing words on land** (2–3 slots per land). No separate building deck.
- Roads = word "WHEN worker leaves here → move +1". Toll roads = + WHO owner.
- Cap: 5×5 grid (or must touch 2 cards).

### Exploring
Worker moves to **empty space next to map** →
- **Lay from hand:** chosen land, **you own it**, no XP, costs a card.
- **Draw from Wilds deck:** random, **unowned wild land**, +1 XP, instant fires, free card — but hazards possible.
- Unowned land claimed by installing first word.

### Wilds deck contents
Normal land · Treasure (rare card to hand) · Hazard (Wounded / Lost / threat clock) · Encounter (small choice) · Village (free worker).

### Terrain
| Terrain | Base action | Slots |
|---|---|---|
| 🌾 Meadow | +2 🌾 | 2 |
| 🌲 Forest | +2 🪵 | 2 |
| ⛰️ Hills | +1 🪵 +1 ⭐ | 1 |
| 💧 Lake | +2 🌾 or move to any Lake | 1 |
| 🏚️ Ruins | Draw 2 cards | 1 |
| 🏘️ Village | Recruit worker (1 🌾) | 2 |
| 🏛️ Plaza | Propose Law (vote) | 3 |
| ⚔️ Wilds | +2 XP, may trigger threat | 1 |

---

## 6. Workers → Heroes

- Start: 2 plain workers. Stay on map (don't return home).
- XP from Explore, Build, risky locations. Safe locations give none.
- Level 0 Worker → 1 Specialist → 2 Veteran → 3 Hero.
- **Leveling = more word slots on the worker.** Traits are installed sentences.
- Cap ~2 heroes per player. Workers cost 🌾 upkeep; unfed → Exhausted.

### Conditions (only from cards; never death)
| Condition | Effect | Recovery |
|---|---|---|
| Wounded | Skip next activation | 1 round / Healer |
| Exhausted | Traits off this round | Rest |
| Captured | On event/threat card | Rescue / ransom / vote |
| Exiled | Off map N rounds | Timer / recall vote |
| Cursed | Trait flips negative | Quest / Temple |
| Disgraced | No voting | Win vote / fine |
| Lost | On unexplored tile | Explore to find, reward |
| Retired | Voluntary exit | VP + legacy card |

Golden rule: **a hero is never permanently removed unless its owner retires it.**

---

## 7. Movement

- Base starter Law: "WHEN you activate a worker → THEN move up to 1".
- More from: instants (forced march), worker words (scout), land words (roads), terrain (lake travel), public laws (open roads), hazards (swamp stops).
- Positioning matters: blocking, frontier distance, road networks.

---

## 8. Turn

> **Activate a worker: it moves, then acts at destination.**
> **Empty space:** lay land from hand, or draw from Wilds.
> **Land:** do its action; may install a card there.
> **Any time:** play a card's instant.

Round: Event + vote → activations (each worker once, in turn order) → upkeep → clocks tick → refresh hand to 5.

### Events & voting
Event card with 2 options; secret card commit; sum vote values; majority wins. Votes cost cards → tradeoff. Secret agendas make it political.

### Push your luck
After action, flip top card: good symbol doubles, bad = stress / threat tick.

---

## 9. Resources (draft)
🌾 Food · 🪵 Materials · 🪙 Coins · ⭐ Renown (VP). Start: 3🌾 2🪵 2🪙.

Starting deck (8): Work ×3, Build ×2, Trade ×1, Explore ×1, Rally ×1 (to be converted into grammar cards). Hand 5. Deckbuilding via market.

---

## 10. Gradual learning

| Game | Unlocked |
|---|---|
| 1 | Instant + Land + workers |
| 2 | + Words on land (buildings) |
| 3 | + Words on workers (heroes, levels) |
| 4 | + Law row & votes |
| 5 | + Events, threats, conditions, agendas |
| (opt) | Traitor module |

Plus in-game Era deck escalation (I → II → III).

---

## 11. Open questions
- Theme (medieval town / frontier colony / fantasy / sci-fi)?
- Semi-coop (leaning yes) vs competitive?
- Players / length (2–4, ~60 min?)
- Worker sharing a space? (suggest capacity on land strip)
- Activations per round (suggest each worker once)
- Wilds deck separate (suggested) vs shared
- Card list: ~15 WHEN, 20 THEN, 8 IF, 5 WHO with pips

## 12. Next steps
1. Draft ~30 cards with all 5 uses filled.
2. Sample round on mini map.
3. One-page grammar rules.

---

## 13. More inspirations — easy & loved

| Game | Mechanic | Borrow |
|---|---|---|
| Ticket to Ride | Set collection, secret routes | Secret route goals, claim map edges |
| Carcassonne | Tile laying, meeple scoring | Land laying, own completed areas |
| Splendor | Engine via discounts | Installed cards = permanent discounts |
| Azul | Pattern drafting | Leftovers hurt others |
| 7 Wonders / Sushi Go | Simultaneous drafting | Kill downtime |
| King of Tokyo | Dice, king of the hill | Contested center spot |
| Dominion | Deckbuilding | Market → deck growth |
| Wingspan | Row activation chain | Location activates all installed words |
| Cascadia | Paired drafting + pattern goals | Land + creature pairing |
| Love Letter | 16-card minimalism | Small can be whole |
| Coup | Bluff claims, challenges | Claim a word you lack |
| Codenames | Team association | Co-authoring rules |
| The Crew | Co-op missions | Mission cards |
| Dixit | Storytelling votes | Narrative voting |
| Everdell | Workers + card city | Closest relative — study pacing |
| Kingdomino | 5×5 grid, pick order = turn order | Grid cap, draft order |
| Root | Asymmetric factions | Factions as starter Laws |

### Terraforming Mars
- **Shared global parameters** (temp, oxygen, oceans) — everyone pushes them; game ends when all maxed. Raising them gives TR (score + income).
- **Production tracks** — income each generation; engine visible on board.
- **Huge card pool** (200+) with **tags** — tags combo with other cards → emergent synergy.
- **Card requirements** — some cards playable only when globals reach thresholds → world state unlocks options.
- **Buy-to-keep draft** — pay 3 to keep each card → hand is investment.
- **Milestones & awards** — race for few public goals; fund awards to bet on yourself.
- **Map placement** — tiles with adjacency bonuses; cities near greenery.
- **Corporations** — asymmetric start in one card.
- Weak spots: long (2h+), table clutter, card luck, little interaction, AP.

Borrow:
- **Global clocks pushed by everyone** = our shared threat/progress clocks; game end trigger.
- **Tags** on our cards → enable Sets/Institutions and IF conditions ("IF you have 3 🌲 tags").
- **Requirements tied to world state** → cards unlock as map/eras develop (natural gradual complexity).
- **Corporation card** → asymmetric starting player rule (one installed sentence).
- **Pay to keep cards** → hand as investment.
- Milestones/awards → public goals race.

### Traits of easy+loved games
1. Obvious first turn, deep tenth turn.
2. No downtime (simultaneous or interested in others' turns).
3. Tactile satisfaction.
4. Visible growth.
5. Light interaction (block, not destroy).
6. Short → "one more".
7. Icons over text.

Warnings for us: grammar cards need icons; movement+exploring+voting risks downtime → simultaneous phases.

---

## 14. Clocks — Blades in the Dark × Terraforming Mars

Clock = card/disc with N segments. Ticked by words ("THEN tick X"), events, rounds. Filling = WHEN trigger ("WHEN Plague fills").

### Clock types (Blades)
| Type | Meaning | Use |
|---|---|---|
| Progress | Fill to complete | Projects (Cathedral 6) |
| Danger | Fill = bad thing | Threats (Plague 4, Bandits 6) |
| Racing | Two clocks, first full wins | Wall vs Siege |
| Tug-of-war | Ticks both directions | Public mood, faction favour |
| Linked | Full → unlocks next | Story arcs, Eras |
| Faction | NPC factions advance each round | Living world |
| Heat | Player's notoriety | Breaking laws → consequences |

### Global clocks (TM)
- 3 shared world clocks (e.g. Prosperity, Safety, Knowledge).
- Everyone ticks them; ticking scores ⭐.
- **All full = game end.**
- **Card requirements:** IF Safety ≥ 3 → card/land unlocks. World state = option gate.
- Danger clocks push global clocks back → shared pressure (semi-coop).

### Integration
- Clocks are words' targets/triggers: WHEN [clock] fills / THEN tick [clock].
- Era clock = linked; fill → reveal next Era card.
- Hero stress = personal clock.
- Faction clocks: factions as NPC players; votes/laws favour them.
- Endgame: city falls (danger wins) → all lose; else highest ⭐ wins.

---

## 15. RPG elements prescripted (Blades-style mechanics, original setting)

Replace the GM with: Scenario cards · Consequence/Oracle deck · Encounter book (numbered paragraphs) · Faction clocks (auto).

| Blades concept | Board translation |
|---|---|
| Score (heist) | Mission card: goal clock, danger clock, 3–4 obstacle cards |
| Engagement roll | Plan type chosen (stealth/assault/deception) → starting position |
| Position / effect | Obstacle card shows Risky/Desperate + effect size |
| Action roll | Commit cards (symbols = dice) or roll pool; push = +1 die for stress |
| Consequences | Draw from Consequence deck by position tier |
| Resist | Pay stress to cancel/reduce consequence |
| Devil's bargain | Another player offers bonus + complication card; they gain if accepted |
| **Flashback** | Spend stress: retroactively install a card / "we prepared this" |
| Stress / trauma | Stress clock; full = condition card (never death) |
| Heat / wanted | Heat clock → Entanglement deck in downtime |
| Downtime | Our map/economy phase (build, recover, train, level) |
| Crew upgrades | Shared tableau words |
| Faction game | NPC faction clocks tick each round |

Game loop: Downtime (worker map/economy) ↔ Mission (narrative obstacle run). Two layers feeding each other (Heroes 3 lesson).
Precedents: storybook/encounter-book games, Gloomhaven-style scenarios, card-driven GM decks.
