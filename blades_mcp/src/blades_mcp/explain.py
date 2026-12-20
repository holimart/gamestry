"""`just explain <topic>`: short, plain rules explanations for the table (round 15).

Answers the questions players actually asked mid-game ("why one die?", "can I push a resist?", "does heat go
down twice?", "is stash 8 coin?"). Each answer names the command that does it. House rules come from rules.json.
"""
from __future__ import annotations

import difflib
from typing import Any

TOPICS: dict[str, tuple[list[str], str]] = {
    "engagement": (["engagement roll", "start", "why one die", "plan dice"], """\
ENGAGEMENT ROLL - how a score starts. It is a FORTUNE roll: luck plus planning, no action ratings.
  Pool: 1d base
    +1d  a plan detail that hits the target's weak spot           (--detail-bonus 1)
    +1d  help from friends or contacts (an ally's house, a tip)   (--friends 1)
    +1d  other advantages: gathered info, scouting, a key item    (--intel 1)
    -1d  per tier the target is above the crew (applied automatically)
    -1d  target especially well defended / a weak detail          (--mods -1)
  Result: 6 = controlled start, 4-5 = risky, 1-3 = desperate (crit = controlled, past the first obstacle).
  Ratings come in right after: every action roll in the score uses the PC's own dice.
  Missed a bonus? Before the first action roll: `score bonus 1 "<why>"` rolls it and keeps the best."""),
    "position": (["risky", "desperate", "controlled"], """\
POSITION - how bad a failure is. Controlled: you can back off or the cost is small. Risky (the default): real
  harm or trouble. Desperate: serious harm, and the PC marks 1 XP in that action's attribute.
  The GM sets it from the fiction; the player can trade it (devil's bargain, flashback, setup by a teammate)."""),
    "effect": (["great", "limited", "standard", "extreme"], """\
EFFECT - how much a success achieves: zero < limited < standard < great < extreme. Factors: quality/tier vs the
  target, scale, potency (a weakness found). Push for +1 effect (2 stress), or a teammate's setup action."""),
    "push": (["pushing", "push yourself", "extra die"], """\
PUSH - on an ACTION roll, before rolling: take 2 stress for +1d, or for +1 effect (not both from one push).
  You can't push a resistance roll: resisting always works, the dice only set its stress cost.
  A devil's bargain is the other way to get +1d (the GM offers a cost; take it or leave it)."""),
    "resist": (["resistance", "resisting", "avoid harm", "can i push resist"], """\
RESIST - after a consequence lands, the player may resist it: roll the matching attribute (Insight / Prowess /
  Resolve). Stress cost = 6 minus the highest die (a crit clears 1 stress). Resisting reduces or avoids the
  consequence (harm goes down a level or vanishes, the GM says which) - it always works; the dice set the price.
  Armor is separate and free: see `explain armor`. Command: consequence <pc> prowess|insight|resolve|special|accept."""),
    "armor": (["special armor", "shadow", "fortitude", "heavy armor"], """\
ARMOR - mark armor (from the declared load: armor 2 load, +heavy 3) to reduce harm one level, no stress. Special
  armor (Lurk Shadow, Leech Fortitude, Ghost Veil...) covers its own kind of consequence, once per score.
  Armor and a resist roll stack: armor takes one level, the resist takes the next.
  Command: consequence <pc> normal|heavy|special."""),
    "stress": (["trauma", "max stress"], """\
STRESS - 0-9. Spent to push, resist, assist, flashback. At 9: trauma (pick a condition), stress resets to 0;
  the 4th trauma retires the PC. Indulging your vice in downtime clears it."""),
    "harm": (["wound", "healing", "recover"], """\
HARM - level 1 lesser (less effect), 2 moderate (-1d), 3 severe (needs help to act), 4 fatal. Two slots at 1 and
  2, one at 3. Heal in downtime with Recover (a healer's Tinker; Physicker +1d): fill a 4-tick healing clock to
  drop every harm one level."""),
    "heat": (["passive heat", "heat down", "wanted"], """\
HEAT - after a score: quiet/standard/loud/chaos (+0..+4 roughly, extras for high profile, hostile turf, bodies).
  At 9 heat the crew gains a Wanted level and heat resets. Heat 4+ uses the harsher entanglement column.
  Passive reduction THIS TABLE: {passive} - applied ONCE per downtime, when the entanglement is rolled at payoff
  (or when a downtime without a score opens). The downtime output repeats it. Heat added later in the same
  downtime (overindulge brag +2, an entanglement) stays until the next downtime. Reduce Heat is also a downtime
  activity (an action roll)."""),
    "entanglement": (["entanglements"], """\
ENTANGLEMENT - rolled once per downtime after a score (dice = Wanted level; 0 = 2d keep lowest), read on the heat
  column. The GM picks one listed entanglement (Gang Trouble, Usual Suspects, Rivals, Unquiet Dead...) and the
  crew picks how to pay it (coin, rep, a scene)."""),
    "downtime": (["downtime actions", "activities", "extra action"], """\
DOWNTIME - after each score, each PC gets 2 activities free; more cost 1 coin or rep each. Activities: indulge
  (clear stress), train (+1 XP to a track; once per track per downtime by the book), recover (healing), acquire asset, long-
  term project (an action roll ticks a clock), reduce heat, or a custom action (`downtime <pc> action "<what>"`).
  +1d for each coin spent, +Nd for help: --bonus N. Free-play scenes cost no activity."""),
    "indulge": (["overindulge", "vice", "brag"], """\
INDULGE VICE - roll your LOWEST attribute; clear that much stress. If the roll is MORE than the stress you had,
  you overindulge: the player picks attract trouble (extra entanglement), brag (+2 heat), lost (gone for a while),
  or tapped (purveyor cuts you off). Command: downtime <pc> indulge, then advance choose <pc> <pick>."""),
    "xp": (["experience", "advance", "session xp", "heritage", "beliefs", "attribute xp"], """\
XP - during play: a desperate roll marks 1 XP in that action's attribute. Training in downtime marks 1 XP.
  At the END OF A SESSION, for each item: 1 XP (2 if it happened a lot), marked IN YOUR PLAYBOOK OR AN ATTRIBUTE:
    - your playbook's trigger (Lurk: stealth or evasion; Leech: technical skill or mayhem)
    - you expressed your beliefs, drives, heritage or background
    - you struggled with your vice or traumas
  Playbook track 8 = a new special ability (veteran: one from another playbook). Attribute track 6 = +1 action dot.
  Command: advance session_end --xp ash=playbook:2+beliefs:1@insight --why ash="<the scene>" --crew-xp 2
  Preview first: advance session_end ... --dry-run
  House rule xp_at_downtime (configure --house xp_at_downtime=true): award these at each downtime instead."""),
    "crew xp": (["crew advance", "upgrade", "cohort"], """\
CREW XP - end of session: the crew type's trigger (Smugglers: contraband / transport), a target above your tier,
  bolstering reputation, the crew's goals. 8 crew XP = crew advance: a new crew ability or 2 upgrade boxes
  (a cohort costs 2)."""),
    "stash": (["retire", "a little something on the side", "personal coin"], """\
STASH - a PC's private savings, NOT crew coin: 1 stash = 1 coin put away (max 40, which is retirement). Stash sets
  your lifestyle; crew purchases, tier, cohorts and bribes come from crew coin only. After a payoff a PC may move
  coin into stash. Slide's 'A Little Something on the Side' adds +2 stash per downtime."""),
    "coin": (["money", "payoff", "upkeep"], """\
COIN - the crew's purse: payoffs, then spent on upkeep, bribes, +1d per coin in downtime, extra downtime
  activities, upgrades, tier. Weekly upkeep at this table is charged when downtime opens."""),
    "tier": (["hold", "rep", "reputation", "strengthen hold"], """\
TIER / HOLD / REP - rep fills a 12-box track (less turf you hold). Full rep + coin (8x the new tier) buys the next
  tier with weak hold; at full rep with weak hold you can strengthen hold instead (rep resets). Tier adds dice to
  acquire asset and quality to your gear, and sets who you can take on (engagement -1d per tier gap)."""),
    "flashback": (["flashbacks", "preparation"], """\
FLASHBACK - during a score, the player says what the PC did earlier to set this up. Stress 0 (ordinary), 1
  (complex or unlikely), 2 (elaborate). It may need its own action roll. Load can be declared the same way.
  Command: score flashback <pc> <stress> "<what>"."""),
    "load": (["items", "gear", "medium", "heavy load"], """\
LOAD - before a score each PC picks light (3), normal (5, also called medium) or heavy (6). Items are declared
  as they come up (score item <pc> "<item>"); armor 2, heavy armor 3, most tools 1."""),
    "assist": (["help", "group action", "setup"], """\
ASSIST / GROUP / SETUP - assist: a teammate takes 1 stress, the roller gets +1d. Group action: everyone rolls,
  best result counts, the leader takes 1 stress per failure. Setup: an action that gives the next roller +1
  effect or a better position."""),
    "fortune": (["fortune roll"], """\
FORTUNE ROLL - when no PC acts: luck, an NPC's competence, how much a clue reveals. Dice = a trait (tier,
  quality, magnitude). 1-3 bad / 4-5 mixed / 6 good. It's the GM's tool."""),
    "devil's bargain": (["bargain", "devils bargain"], """\
DEVIL'S BARGAIN - +1d on an action roll for a cost the GM (or the table) names: heat, a debt, a clue for an
  enemy, a damaged item. The player can refuse; it's paid whatever the dice say."""),
    "clock": (["clocks", "progress clock", "project"], """\
CLOCKS - 4, 6 or 8 segments for obstacles, dangers and long projects. Action rolls tick them by effect (limited 1,
  standard 2, great 3); downtime projects tick 1/2/3/5 on 1-3/4-5/6/crit."""),
    "table": (["voice", "guard", "settings", "hands"], """\
TABLE SETTINGS (the player's call):
  voice on|off  - on: the GM may give your PCs short lines and small actions to tell a whole scene;
                  off: the GM never voices or moves a PC (asks "What does Ash say?" instead).
  guard block|warn|off - a roll you didn't pick is stopped before it runs (block), noted (warn), or allowed.
  doctor        - is this session really at the table (hooks on, campaign, dashboard)?"""),
}


def _passive(cfg: dict[str, Any], state: dict[str, Any] | None) -> str:
    srcs = cfg.get("passive_heat_reduction") or []
    have = []
    crew = (state or {}).get("crew") or {}
    owned = set(crew.get("abilities") or []) | set(crew.get("upgrades") or [])
    for s in srcs:
        mark = "" if not state else (" (yours)" if s["name"] in owned else " (not yours)")
        have.append(f"{s['name']} -{s['amount']}{mark}")
    return ", ".join(have) or "none"


def topics() -> list[str]:
    return list(TOPICS)


def explain(topic: str | None, cfg: dict[str, Any], state: dict[str, Any] | None = None) -> str:
    if not topic:
        return "explain <topic>. Topics: " + ", ".join(TOPICS) + "."
    t = topic.lower().strip()
    key = t if t in TOPICS else next((k for k, (al, _) in TOPICS.items() if t in al or any(t in a for a in al)), None)
    if key is None:
        cands = difflib.get_close_matches(t, list(TOPICS) + [a for _, (al, _) in TOPICS.items() for a in al], n=3, cutoff=0.5)
        key = next((k for k, (al, _) in TOPICS.items() for c in cands if c == k or c in al), None)
    if key is None:
        return f"No topic '{topic}'. Topics: " + ", ".join(TOPICS) + "."
    return TOPICS[key][1].replace("{passive}", _passive(cfg, state))
