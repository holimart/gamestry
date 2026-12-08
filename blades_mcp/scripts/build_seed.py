"""Hand-transcription of /mnt/work4t/Projects/gamestry/status.md (2026-12-06/07) into seeds/lantern_tide.json.

Run once: `uv run python scripts/build_seed.py`. The JSON seed is the source of truth after that;
this script just documents how it was produced.
"""
import json
from pathlib import Path

from blades_mcp.engine import blank_character, new_state

s = new_state("lantern_tide")
s["meta"]["title"] = "Blades Playtest — Status"
s["meta"]["source"] = "status.md + playtest/story-so-far.md, transcribed 2026-12-07"
s["config"] = {"entanglement_dice": "raw"}

ash = blank_character("ash", "Ash", "Lurk")
ash.update(
    alias="Marisol Teve",
    heritage="Dagger Isles",
    background="Noble (fled to pirates)",
    abilities=[{"name": "Infiltrator"}, {"name": "Shadow"}, {"name": "Ghost Veil"}],
    friend="Roslyn Kellis (sister)",
    rival="Darmot (watchman)",
    vice={"type": "Gambling", "purveyor": "Mother Kestrel's card room"},
    stress=4,
    trauma=0,
    xp={"insight": 0, "prowess": 0, "resolve": 5, "playbook": 2},
    owes="nothing (Darmot debt paid)",
)
ash["actions"].update(survey=2, finesse=2, prowl=3, consort=1)
ash["armor"]["special_used"] = True

ila = blank_character("ilaria", "Ilaria", "Leech")
ila.update(
    player="player 2",
    heritage="Iruvia",
    background="Academic (expelled)",
    abilities=[{"name": "Physicker", "note": "crew +1d healing"}, {"name": "Fortitude"}],
    friend="Veldren (psychonaut, also vice purveyor)",
    rival="Eckerd (corpse thief)",
    vice={"type": "Stupor", "purveyor": "Veldren's vapour den"},
    joined="hired by Roslyn to examine Edric's body (Aldo Fenn)",
    stress=4,
    trauma=0,
    xp={"insight": 1, "prowess": 0, "resolve": 1, "playbook": 2},
)
ila["actions"].update(study=1, tinker=2, wreck=2, attune=2)
s["characters"] = {"ash": ash, "ilaria": ila}

s["crew"] = {
    "name": "Lantern Tide", "type": "Smugglers", "tier": 1, "hold": "weak", "rep": 8, "turf": 0,
    "heat": 2, "wanted": 0, "coin": 3, "xp": 2, "advances": 1, "upgrade_boxes": 0,
    "abilities": ["Just Passing Through"], "reputation": "Strange",
    "lair": {"description": "hidden floating teahouse barge, Silkshore",
             "status": "Watch: 'searched and cleared' by Hask"},
    "upgrades": ["Hidden lair", "Quarters", "Workshop", "Secure lair"],
    "vehicle": "smuggling boat", "cohorts": [], "claims": [],
    "upkeep": [{"to": "rival smugglers (Old Marr)", "coin": 1, "per": "week", "note": "status −1", "auto": True, "owed": 0}],
    "notes": ["**Marr is LH spy (10/mo)** — crew knows"],
    "pending": [],
}

s["assets"] = [
    {"name": "Ghost-trap", "notes": "used (Edric inside, taken to Warden vault)"},
    {"name": "Pell (Spirit Warden)", "notes": "future cohort (needs 2 upgrade boxes)"},
    {"name": "Workshop lab in barge hold", "notes": "real lab, no penalty"},
    {"name": "Greyfen's recipe notebook + ANTIDOTE (p.40), poison vial, Mira's drawing", "notes": ""},
    {"name": "Evidence: Tomas's contract, plaque notes (Celene + Edric the Elder)", "notes": ""},
    {"name": "Vesper's real letter", "notes": "leverage"},
]

F = [
    ("nyelle", "Nyelle (spirit trader)", 1, None, "friendly; bill of sale burned"),
    ("mother_kestrel", "Mother Kestrel", 2, None, "ally; Baron Glass exposed"),
    ("corin", "Corin (dealer)", None, "ally", "debt cleared by Kestrel"),
    ("darmot", "Darmot / City Watch", 3, None, "true friend; protects crew by choice"),
    ("pell_ines", "Pell + Sister Ines", None, "ally", "Pell → cohort at crew advance"),
    ("roslyn", "Roslyn", None, "friend", "widow, heir of Kellis estate"),
    ("aldo_fenn", "Aldo Fenn", None, "ally", "original owner of Edric's body, restored by Ilaria"),
    ("tomas", "Tomas", None, "ally", "alive, Kellis steward"),
    ("spirit_wardens", "Spirit Wardens", 1, None, "Pell & Ines vouch"),
    ("rival_smugglers", "Rival smugglers", -1, None, "paid weekly"),
    ("ledger_house", "Ledger House", None, "enemy", "Master Oswin Crane charged (murder ×22); poisons debtors with 'charity tonic'. Danger if they learn who gave evidence."),
    ("captain_hask", "Captain Hask (Watch)", 2, None, "ALLY; has Crane's black book + Vey envelope; official investigation"),
    ("councilman_vey", "Councilman Vey", None, "enemy", "on LH payroll 50/mo; under suspicion, envelope missing"),
    ("councilman_draxley", "Councilman Draxley", None, "enemy", "LH payroll 30/mo"),
    ("lt_corve", "Lt. Corve (Spirit Wardens)", None, "enemy", "LH payroll 20/mo, 'bodies, no questions' — tell Pell"),
    ("greyfen", "Greyfen", None, "ally", "ex-poisoner apothecary, presumed dead, lives at barge lab; witness"),
    ("mira", "Mira", None, "safe", "Greyfen's granddaughter, lives on barge with him"),
    ("tam", "Tam", None, "ally", "orphan from workhouse, now at Kellis estate (stables w/ Tomas)"),
    ("pip_mott", "Pip Mott", None, "contact → wants in", "Jessa's daughter, ~10, street scout; wants to live on barge (future cohort?)"),
    ("eckerd", "Eckerd", None, "rival", "shipped as corpse to Ironhook alchemist"),
    ("edric_kellis", "Edric Kellis", None, "trapped", "soul in Warden vault"),
]
s["factions"] = {fid: {"id": fid, "name": n, "status": st, "label": lab, "notes": notes, "facts": []}
                 for fid, n, st, lab, notes in F}

# Pronouns as used in the 2026-12-06 transcript (C2 playtest flipped Pell; store them so hooks carry them).
PRONOUNS = {
    "nyelle": "she/her", "mother_kestrel": "she/her", "darmot": "Darmot he/him",
    "pell_ines": "Pell he/him; Sister Ines she/her", "roslyn": "she/her", "aldo_fenn": "he/him",
    "tomas": "he/him", "rival_smugglers": "Old Marr he/him", "ledger_house": "Master Oswin Crane he/him",
    "captain_hask": "she/her", "councilman_vey": "he/him", "greyfen": "he/him", "mira": "she/her",
    "tam": "he/him", "pip_mott": "she/her", "eckerd": "he/him", "edric_kellis": "he/him",
}
for fid, pr in PRONOUNS.items():
    s["factions"][fid]["pronouns"] = pr
ash["pronouns"] = "she/her"
ila["pronouns"] = "she/her"


def clock(cid, name, size, filled, frozen=False, why=None, owner=None, kind="", on_complete=""):
    return {"id": cid, "name": name, "size": size, "filled": filled, "kind": kind, "owner": owner,
            "frozen": frozen, "frozen_reason": why, "completed": filled >= size,
            "on_complete": on_complete, "links": []}

s["clocks"] = {
    "ledger_house_falls": clock("ledger_house_falls", "Ledger House falls", 8, 4, kind="faction",
                                on_complete="The Ledger House collapses. Ticks with trial, arrests and evidence."),
    "ledger_house_finds_the_source": clock("ledger_house_finds_the_source", "Ledger House finds the source", 6, 3,
                                           frozen=True, why="while Vey suspected", kind="danger"),
    "ilaria_publish_the_proof": clock("ilaria_publish_the_proof", "Ilaria: Publish the proof", 8, 3,
                                      owner="ilaria", kind="project"),
}

s["sections"] = [{"title": "Raid plan (DONE — see log 10)", "body": """1. Tomas seated in chair; Roslyn inside.
2. Edric steps into mirror → Watch + Pell break in.
3. Ash pulls Tomas out of circle.
4. Mirror blows (Celene's ghost already in "chair"); ghost-trap catches Edric's soul.
5. Darmot arrests / finds evidence. Debt paid.
6. NEW: take Celene's ring from Edric → free her / she may help hold his soul.
- Mirror bell-ward muffled (leather wedge in pulley).
- Ash's hair swapped for Roslyn's in Edric's box ("R. — the next").

- Scouting: servants dismissed 10pm, 2 guards front gate only, water gate unguarded (Roslyn's key), ritual at midnight. Tomas faking sleep (poured draught away). Edric puts Celene's ring ON his finger before ritual."""}]

threads = [
    "'Lantern Angel' rumor in Crow's Foot (antidote deliveries). Ledger House knows someone cures debtors.",
    "Workhouse matron reported 'woman in dark coat' stole Mira + Tam. Ash holds matron's key ring.",
    "Ledger House hunt dropped (busy with Watch). Promise: Jessa's body to Pip for burial after autopsy.",
    "Lantern ghost = Kellis servant boy (Edric's victim) — with Wardens.",
    "Aldo Fenn restored to his body (51 yrs, mind of 20). Edric's memories only in Warden vault now.",
    "Ilaria has living proof of soul-transfer theory (her expulsion cause).",
    # live hooks from story-so-far.md "Where we stopped"
    "PENDING DECISION — Marr: keep paying and feed him false info, or stop paying (tells him the crew knows).",
    "Tell Pell about Lt. Corve.",
]
s["threads"] = [{"id": f"t{i+1}", "text": t, "status": "open"} for i, t in enumerate(threads)]

log = """Ghost bottles job — fake delivery to Edric (+4 coin)
Vesper's letter swapped — Teve clock cleared
Crypt — mirror sabotaged, bill of sale, Tomas recruited
Bone-dust to Coalridge (+6 coin)
Lady Vanna fake funeral / vampire escape (+6 coin)
Downtime: Shadow ability, trap+Pell upgraded, Unquiet Dead resolved via ring promise
Extra downtime (2 coin): recover 3/4, raid prep 3/4
Kestrel's card cheat — Baron Glass exposed via dealer Corin (+2 coin)
Downtime: chill healed, raid prep done, paid rivals
RAID — mirror blew, Edric's soul trapped, Celene testified & freed (ring broken), Tomas saved, Darmot debt paid (+6 coin from Roslyn)
Downtime: Marr negotiation (1 coin/wk held), Ilaria (Leech) joins
Ilaria found Aldo Fenn's soul in bead under tongue → restored him to his body
Downtime: Ash indulge+train, Ilaria makeshift lab + started publishing proof
Corpse cart — manifest + poison evidence stolen, 5 bodies to families, Jessa to lab, Eckerd shipped instead (+4 coin)
Tier 1 bought (8 coin). Evidence to Darmot (+2, hunt cleared). Told Pip; she joins as contact.
Downtime: Hask questioned Ilaria (+1 heat), Ash Prowl 3, autopsy 1/4, proof 3/8, paid Marr
Greyfen's still — Greyfen turned (crit), antidote recipe, still blown up, Greyfen presumed dead (+4 coin). Crew advance: Workshop + Secure lair.
Downtime: antidote brewed & delivered (3 families saved), workhouse scouted, autopsy 3/4, Marr hush paid 2
Workhouse rescue — Mira + Tam out via laundry chute, matron's keys stolen. Greyfen gave 3 coin. Ash: Ghost Veil. Tam → Roslyn.
Downtime: Hask search failed (lair crit) → barge 'cleared'. Autopsy done. Ilaria indulged. Ash trained Resolve ×2.
Free play: Darmot charged Oswin Crane (LH falls clock). Jessa buried, ghost at peace. Pip wants to join.
Free play: told Darmot 'it's a gift' (+3). Learned: Hask clean, pushed by Councilman Vey (Crane's friend).
Gilded Quill — Crane's black book + Vey's sealed envelope stolen, 'gas leak' evacuation, Hask turned. Ilaria: Fortitude.
Downtime: LH enforcers hit Kestrel's (Ilaria treated bouncers), indulges, Marr exposed as LH spy.""".splitlines()
s["session_log"] = [{"n": i + 1, "text": t} for i, t in enumerate(log)]
s["phase"] = "free_play"

out = Path(__file__).resolve().parents[1] / "seeds" / "lantern_tide.json"
out.write_text(json.dumps(s, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("wrote", out)
