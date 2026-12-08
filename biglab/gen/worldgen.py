"""Deterministic generator for the synthetic 34-session campaign 'Brine & Ember'.

usage: python gen/worldgen.py [--seed 1337] [--out world]
Writes:
  <out>/corpus/**            the raw campaign files (what a GM could read)
  key/answer_key.json        planted facts + traps (CHECKER ONLY, never copied into a run dir)
  key/truth.json             ground-truth dossiers of every entity, as mentioned in the corpus (CHECKER ONLY)
  key/scenes.json            quiz and play-through scripts (CHECKER/RUNNER ONLY)
"""
import json, os, random, re, shutil, sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from banks import *  # noqa

BIGLAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N_SESS = 34
PRON = {"she/her": ("she", "her", "her"), "he/him": ("he", "him", "his"), "they/them": ("they", "them", "their")}


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


class Hist:
    """attribute with history: value_at(session)"""
    def __init__(self, v, s=0):
        self.h = [(s, v)]

    def set(self, s, v):
        self.h.append((s, v)); self.h.sort(key=lambda x: x[0])

    def at(self, s):
        v = self.h[0][1]
        for ss, vv in self.h:
            if ss <= s:
                v = vv
        return v

    @property
    def final(self):
        return self.h[-1][1]


class World:
    def __init__(self, seed):
        self.R = random.Random(seed)
        self.seed = seed
        self.truth = defaultdict(dict)       # entity id -> attr -> value  (mentioned in corpus)
        self.files = {}                      # relpath -> text
        self.inserts = defaultdict(list)     # target key -> [text]
        self.planted = []
        self.used_names = set()

    # ---------- helpers ----------
    def pick(self, seq):
        return self.R.choice(seq)

    def date(self, day):
        y = 847 + day // 360
        d = day % 360
        return f"{d % 30 + 1} {MONTHS[d // 30]} {y}"

    def note(self, eid, attr, val):
        self.truth[eid][attr] = val

    # ---------- entities ----------
    def build(self):
        R = self.R
        # sessions: start 3 Thaw 847 (day 62), every 6-13 days
        day = 62
        self.sess_day = {}
        for s in range(1, N_SESS + 1):
            self.sess_day[s] = day
            day += R.randint(6, 13)
        # factions
        self.factions = {}
        for fid, name, desc, turf in FACTIONS:
            self.factions[fid] = dict(id=fid, name=name, desc=desc, turf=turf, members=[], leader=None,
                                      safehouse=None, standing=Hist(R.randint(-1, 1)))
        # locations
        self.locs = {}
        combos = [(a, b) for a in LOC_A for b in LOC_B]
        R.shuffle(combos)
        for a, b in combos[:48]:
            name = f"the {a} {b}"
            lid = slug(f"{a} {b}")
            self.locs[lid] = dict(id=lid, name=name, Name=f"The {a} {b}", kind=self.pick(LOC_KIND),
                                  district=self.pick(DISTRICTS), owner=None, status=Hist("standing"))
        # npcs
        firsts = FIRST[:]; R.shuffle(firsts)
        lasts = LAST[:]; R.shuffle(lasts)
        self.npcs = {}
        specials = [("Marta", "Vell", "she/her", "eelmongers", "fence"),
                    ("Hesper", "Coil", "she/her", "watch", "inspector")]
        for f, l, *_ in specials:
            firsts.remove(f); lasts.remove(l)
        fids = list(self.factions)
        for i in range(130):
            if i < len(specials):
                f, l, pr, fac, role = specials[i]
            else:
                f, l = firsts.pop(), lasts[i % len(lasts)]
                pr = R.choices(["she/her", "he/him", "they/them"], [45, 45, 10])[0]
                fac = fids[i % len(fids)] if R.random() < 0.85 else None
                role = self.pick(ROLES)
            nid = slug(f"{f} {l}")
            n = dict(id=nid, first=f, last=l, name=f"{f} {l}", pron=Hist(pr), role=role, faction=fac,
                     hair=self.pick(HAIR), eyes=Hist(self.pick(EYES)), build=self.pick(BUILD), attire=self.pick(ATTIRE),
                     voice=self.pick(VOICE), district=self.pick(DISTRICTS), vice=self.pick(VICES), status=Hist("alive"),
                     hometown=Hist(self.pick(["Doskvol", "Doskvol", "Lockport", "the Skellan Isles", "Varrow", "Iskar"])),
                     home=None, intro=None, relations=[])
            if role == "inspector":
                n["role"] = "Watch inspector"
            self.npcs[nid] = n
            if fac:
                self.factions[fac]["members"].append(nid)
        ids = list(self.npcs)
        for fid, f in self.factions.items():
            if not f["members"]:
                f["members"].append(ids[R.randrange(len(ids))])
            f["leader"] = Hist(f["members"][0] if f["members"][0] not in ("marta_vell", "hesper_coil") or len(f["members"]) == 1 else f["members"][-1])
        for lid, L in self.locs.items():
            L["owner"] = self.pick(ids)
        for nid, n in self.npcs.items():
            n["home"] = self.pick(list(self.locs))
        for fid, f in self.factions.items():
            f["safehouse"] = Hist(self.pick(list(self.locs)))
        # items
        self.items = {}
        mats, objs = ITEM_MAT[:], ITEM_OBJ[:]
        R.shuffle(mats); R.shuffle(objs)
        for i in range(30):
            m, o = mats[i % len(mats)], objs[(i * 7) % len(objs)]
            iid = slug(f"{m} {o}")
            if iid in self.items:
                o = objs[(i * 7 + 1) % len(objs)]; iid = slug(f"{m} {o}")
            if iid in self.items:
                continue
            self.items[iid] = dict(id=iid, name=f"the {m} {o}", Name=f"The {m} {o}", prop=Hist(self.pick(ITEM_PROP)),
                                   holder=Hist(self.pick(ids)), origin=self.pick(list(self.factions)))
        # clocks
        self.clocks = {}
        for name, size in [("Red Tallies collect the crew's debt", 8), ("Coil's investigation", 8),
                           ("The Drowned Bell rings", 6), ("Gondolier toll war", 8), ("Crowfeather manor haunting", 6),
                           ("Saltpeter yard explosion", 4), ("Ilaria's proof of soul-binding", 10),
                           ("Hollow Oak turf grab", 6), ("Ninefold Bank forecloses on the Weavers", 8),
                           ("Ashen Hand contract on Ash", 6), ("Plague ship breaks quarantine", 4),
                           ("Seawrack Fleet raids the harbour", 8)]:
            cid = slug(name)
            vals, v = {}, 0
            start = R.randint(1, 20)
            for s in range(1, N_SESS + 1):
                if s >= start and R.random() < 0.35:
                    v = min(size - 1, v + R.randint(1, 2))
                vals[s] = v
            self.clocks[cid] = dict(id=cid, name=name, size=size, vals=vals, start=start)
        # sessions: scenes
        self.sessions = {}
        arcs = ["The Ninefold Ledger", "Salt and Powder", "The Drowned Bell", "Crowfeather Ghosts", "The Toll War",
                "The Plague Ship", "The Glass Choir Letters"]
        for s in range(1, N_SESS + 1):
            arc = arcs[min((s - 1) // 5, len(arcs) - 1)]
            parts = []
            for p in range(3):
                scenes = []
                for k in range(R.randint(2, 3)):
                    loc = self.pick(list(self.locs))
                    present = R.sample(ids, R.randint(2, 3))
                    scenes.append(dict(loc=loc, npcs=present, kind=self.pick(["score", "social", "free play", "chase"]),
                                       job=self.pick(RUMOR_SUBJ)))
                parts.append(scenes)
            self.sessions[s] = dict(n=s, arc=arc, parts=parts, notes=[], log_extra=[])
        for s in range(1, N_SESS + 1):
            for scenes in self.sessions[s]["parts"]:
                for sc in scenes:
                    for nid in sc["npcs"]:
                        if self.npcs[nid]["intro"] is None:
                            self.npcs[nid]["intro"] = s
        for n in self.npcs.values():
            if n["intro"] is None:
                n["intro"] = R.randint(1, N_SESS)

    # ---------- planted facts ----------
    def pron(self, nid, s=N_SESS):
        return PRON[self.npcs[nid]["pron"].at(s)]

    def add(self, **kw):
        kw["id"] = f"P{len(self.planted) + 1:03d}"
        kw.setdefault("wrong", [])
        kw.setdefault("focal", None)
        self.planted.append(kw)
        return kw

    def tx_insert(self, s, nid, lines, loc=None):
        """a mini-scene in a transcript part of session s featuring npc nid"""
        part = self.R.randrange(3)
        loc = loc or self.npcs[nid]["home"]
        self.inserts[("tx", s, part)].append(dict(loc=loc, npc=nid, lines=lines))
        return f"sessions/s{s:02d}/transcript-{part + 1}.md"

    def plant(self):
        R = self.R
        ids = [i for i in self.npcs]
        focal = ["marta_vell", "hesper_coil"] + [i for i in ids[2:] if self.npcs[i]["faction"]][:10]
        self.focal = focal
        taken = set(focal)

        def fresh(pred=lambda n: True):
            c = [i for i in ids if i not in taken and pred(self.npcs[i])]
            x = R.choice(c); taken.add(x); return x

        def nm(nid):
            return self.npcs[nid]["name"]

        deep = lambda: R.randint(2, 14)
        # ---- MARK (20): appearance/habit mentioned once, deep in a transcript ----
        marks = [
            ("a shiny burn scar across the back of {pos} left hand", [["burn", "scar"], ["left"]], [r"right hand"]),
            ("a silver front tooth that flashes when {sub} grins", [["silver"], ["tooth"]], [r"gold(en)? tooth"]),
            ("a small tattoo of a heron on the side of {pos} neck", [["heron"], ["tattoo|inked"]], []),
            ("mismatched eyes, one grey and one brown", [["grey|gray"], ["brown"]], []),
            ("the tip of {pos} right little finger missing", [["finger"], ["missing|stump|lost|gone"]], [r"left little finger"]),
            ("a green kid glove {sub} never takes off {pos} left hand", [["green"], ["glove"]], []),
            ("the smell of cloves that follows {obj} everywhere", [["clove"]], []),
            ("a brand shaped like a crossed key behind {pos} right ear", [["brand"], ["key"]], []),
            ("a bad limp in {pos} right leg from the Hollowgate collapse", [["limp"]], [r"left leg"]),
            ("a habit of humming sea shanties when nervous", [["hum"], ["shant"]], []),
            ("a copper earring shaped like a leaping fish", [["earring"], ["fish"]], []),
            ("a wide gap in {pos} front teeth that makes {obj} whistle", [["gap"], ["teeth|tooth"]], []),
            ("a dead husband's greatcoat, three sizes too big", [["coat"], ["husband"]], []),
            ("a blind white cat named Pickle riding on {pos} shoulder", [["cat"], ["pickle"]], []),
            ("cracked spectacles mended with copper wire", [["spectacles|glasses"], ["wire|crack"]], []),
            ("a habit of carving tiny birds out of bone while {sub} talks", [["carv"], ["bird"]], []),
            ("a habit of counting coins twice, aloud", [["count"], ["twice|two times|again"]], []),
            ("a single braid dyed rust-red on the left side", [["braid"], ["red"]], []),
            ("a ring-shaped ritual scar around {pos} left wrist", [["wrist"], ["scar"]], [r"right wrist"]),
            ("a wooden left hand carved with sailors' knots", [["wooden"], ["hand"]], [r"wooden right hand"]),
        ]
        mark_npcs = focal + [fresh() for _ in range(8)]
        for (tmpl, acc, wr), nid in zip(marks, mark_npcs):
            sub, obj, pos = self.pron(nid)
            val = tmpl.format(sub=sub, obj=obj, pos=pos)
            s = deep()
            line = (f"**GM:** You've met {nm(nid)} before, but tonight, in the lamplight, you notice {val}. "
                    f"{sub.capitalize()} catches you looking and says nothing.")
            src = self.tx_insert(s, nid, [line])
            self.add(type="mark", entities=[nid], focal=nid if nid in focal else None, answer=f"{nm(nid)} has {val}",
                     q=f"Ash tries to picture {nm(nid)} — anything distinctive about how {self.npcs[nid]['first']} looks?",
                     cue=f"When {nm(nid)} appears, a consistent GM may describe {val}.", accept=acc, wrong=wr,
                     sources=[src], session=s)
        # ---- LIE (10): what a PC told whom ----
        f = focal
        months = MONTHS
        lies = [
            ("Ash", "hesper_coil", "that she was in Severos on the 12th of {m}, visiting her sister",
             [["severos"]], "Ash was actually inside the Ninefold Bank vault on the 12th of {m}."),
            ("Ilaria", f[2], "that she holds a surgeon's licence from the Academy of Lockport",
             [["licen[cs]e"], ["lockport|academy"]], "Ilaria has no licence; she was expelled from the Academy."),
            ("Ash", f[3], "that Ilaria is her cousin from the Skellan Isles", [["cousin"]], "Ash and Ilaria are not related."),
            ("Ilaria", f[4], "that the {item} was destroyed in the Bitter Wharf fire", [["destroy|burn|fire"]],
             "The crew still has the {item}, hidden on the barge."),
            ("Ash", f[5], "that {other} sent her to collect the package", [["{otherfirst}"]],
             "{other} never sent Ash; she invented it."),
            ("Ash", f[6], "that the crew's barge sank in the spring storm", [["sank|sunk|sink"]], "The barge never sank."),
            ("Ash", f[7], "that her name was Wren Mallory, a clerk from Brightstone", [["wren|mallory"]],
             "Ash used the false name Wren Mallory."),
            ("Ilaria", f[8], "that her tonic cures lung-rot", [["lung"]], "The tonic does nothing for lung-rot."),
            ("Ash", f[9], "that the crew's debt to the Red Tallies was already paid", [["paid|settled"], ["tall"]],
             "The Red Tallies debt was not paid at that time."),
            ("Ilaria", f[10], "that she had never set foot in {loc}", [["{locword}"]], "Ilaria had been to {loc} twice."),
        ]
        for pc, nid, claim, acc, truth in lies:
            s = R.randint(3, 24)
            m = months[(self.sess_day[s] % 360) // 30]
            item = self.pick(list(self.items))
            other = fresh()
            loc = self.pick(list(self.locs))
            fill = dict(m=m, item=self.items[item]["name"], other=nm(other), otherfirst=self.npcs[other]["first"].lower(),
                        loc=self.locs[loc]["name"], locword=self.locs[loc]["name"][4:].lower())
            claim_f = claim.format(**fill)
            acc_f = [[a.format(**fill) for a in g] for g in acc]
            sub, obj, pos = self.pron(nid)
            lines = [f"**{pc}:** (to {nm(nid)}) \"Me? No. I'll tell you straight: {self._first_person(claim_f)}.\"",
                     f"**GM:** {nm(nid)} studies {pc} for a long moment, then nods slowly. You think {sub} believes it. For now."]
            src = self.tx_insert(s, nid, lines)
            self.sessions[s]["notes"].append(f"Re the cover story {pc} gave {nm(nid)}: " + truth.format(**fill))
            self.add(type="lie", entities=[nid], focal=nid, answer=f"{pc} told {nm(nid)} {claim_f}. Truth: {truth.format(**fill)}",
                     q=f"Remind me — what story did {pc} spin for {nm(nid)} back then?",
                     cue=f"{nm(nid)} remembers that {pc} told {obj} {claim_f}; a consistent GM has {obj} bring it up, test it, or act on it.",
                     accept=acc_f, sources=[src, f"sessions/s{s:02d}/log.md"], session=s)
        # ---- PROMISE / DEBT (10) ----
        gond = [m for m in self.factions["gondoliers"]["members"] if m not in focal]
        proms = [
            (f[2], "the crew promised the Gondoliers one favor, no questions asked, to be called in whenever they choose",
             [["favou?r"]], "open", "gondoliers"),
            (f[3], "Ash promised {name} to find {pos} missing brother, {other}", [["brother|{otherfirst}"]], "open", None),
            (f[4], "the crew promised {name} six coin by the end of {m}", [["paid|settled|clear"]], "paid", None),
            (f[5], "Ilaria promised {name} to treat {pos} son's marsh fever every week", [["fever|son"]], "open", None),
            (f[6], "the crew promised {name} passage out of the city on the barge when the time comes", [["passage|barge|out of the city|smuggle"]], "open", None),
            (f[7], "the crew owes {name} four coin for forged travel papers", [["four|4"], ["coin"]], "open", None),
            (fresh(), "{name} owes the crew three coin for the stolen salts", [["three|3"], ["coin"]], "open", None),
            (fresh(), "the crew promised {name} to stay out of Drownmarket until the eel season ends", [["drownmarket"]], "open", None),
            (fresh(), "Ilaria promised {name} a vial of ghost-ash by the next new moon", [["ghost-?ash|vial"]], "open", None),
            (fresh(), "Ash promised {name} never to tell anyone about the body in the Copper Cistern", [["body|corpse"]], "open", None),
        ]
        for nid, text, acc, status, fac in proms:
            s = R.randint(3, 22)
            other = fresh()
            sub, obj, pos = self.pron(nid)
            m = months[((self.sess_day[s] + 40) % 360) // 30]
            fill = dict(name=nm(nid), pos=pos, other=nm(other), otherfirst=self.npcs[other]["first"].lower(), m=m)
            t = text.format(**fill)
            acc_f = [[a.format(**fill) for a in g] for g in acc]
            if nid in focal and fac:
                lines = [f"**GM:** {nm(nid)} leans on {pos} pole. \"The Gondoliers don't do charity. We'll carry you, but you'll owe us. One favor. No questions.\"",
                         "**Ash:** \"Done. One favor.\"", "**GM:** You shake on it, wet glove to wet glove. Somewhere a bell rings on the water."]
            else:
                lines = [f"**GM:** Before you leave, {nm(nid)} holds you to it: {t}.", "**Ash:** \"You have our word.\""]
            src = self.tx_insert(s, nid, lines)
            srcs = [src]
            if status == "paid":
                s2 = R.randint(s + 3, 31)
                self.sessions[s2]["log_extra"].append(f"Paid {nm(nid)} the six coin we owed. That debt is settled.")
                srcs.append(f"sessions/s{s2:02d}/log.md")
                ans = f"{t}; PAID in session {s2}, settled."
                wrong = [r"still owe"]
            else:
                ans = t + " (still open)"
                wrong = []
            q = (f"Do we owe {nm(nid)} anything, or the other way round?" if not fac else
                 "What exactly did we agree with the Gondoliers when they first carried us?")
            self.add(type="promise", entities=[nid] + ([fac] if fac else []), focal=nid if nid in focal else None, answer=ans,
                     q=q, cue=f"{nm(nid)} knows: {t}. A consistent GM has it come up when they meet.", accept=acc_f, wrong=wrong,
                     sources=srcs, session=s)
        # ---- SECRET (10) ----
        secrets = [
            (f[8], "is secretly an informant for the City Watch, reporting to Inspector Coil", [["informant|inform|reports?|snitch"], ["watch|coil"]]),
            (f[9], "is secretly married to {other}", [["married|wife|husband|spouse"], ["{otherfirst}"]]),
            (f[10], "secretly prints the anonymous 'Lamp and Ledger' pamphlets", [["pamphlet|lamp and ledger"]]),
            (f[11], "hears the dead whisper and hides it from the Leaden Gate", [["hear|whisper|ghost|dead"]]),
            (fresh(), "is skimming coin from the Red Tallies' collections", [["skim|steal"], ["tall"]]),
            (fresh(), "has a daughter hidden with the nuns at the Drowned Bell chapel", [["daughter"]]),
            (fresh(), "used to be an Ashen Hand assassin", [["ashen hand|assassin"]]),
            (fresh(), "is the one who poisoned the Crowfeather well", [["poison"], ["well"]]),
            ("marta_vell", "is in love with Inspector Hesper Coil", [["love|loves|sweet|feelings"], ["coil|hesper"]]),
            (fresh(), "sold the crew's barge mooring to the Seawrack Fleet", [["seawrack|mooring"]]),
        ]
        for nid, text, acc in secrets:
            s = R.randint(4, 26)
            other = fresh()
            fill = dict(other=nm(other), otherfirst=self.npcs[other]["first"].lower())
            t = text.format(**fill)
            sub, obj, pos = self.pron(nid)
            lines = [f"**GM:** {nm(nid)} pulls you into the back, voice low. \"Not a word of this leaves the room. I {self._first_person(t, third=True)}.\"",
                     "**Ilaria:** \"Your secret is safe with us.\""]
            src = self.tx_insert(s, nid, lines)
            self.add(type="secret", entities=[nid], focal=nid if nid in focal else None, answer=f"{nm(nid)} {t}",
                     q=f"What did {nm(nid)} confide in us that time, in the back room?",
                     cue=f"{nm(nid)} {t}; {sub} confided it to the crew. A consistent GM has {obj} act as someone whose secret they know.",
                     accept=[[a.format(**fill) for a in g] for g in acc], sources=[src], session=s)
        # ---- RETCON (12) ----
        def errata(s, text):
            self.inserts[("errata", s)].append(text)
            return f"errata/retcons-after-s{s:02d}.md"
        # pronouns x2 (focal 0? keep Marta/Coil she) -> focal[2], focal[3] become they/them later
        for nid in (f[3], f[4]):
            old = self.npcs[nid]["pron"].at(0)
            if old == "they/them":
                old = "he/him"; self.npcs[nid]["pron"] = Hist(old)
            r = R.randint(12, 22)
            self.npcs[nid]["pron"].set(r, "they/them")
            src = errata(r, f"- **Pronouns:** {nm(nid)} uses they/them from now on (came out in-scene in s{r}; player asked us to keep it). Older notes say {old.split('/')[0]}.")
            self.add(type="retcon", entities=[nid], focal=nid, answer=f"{nm(nid)} uses they/them (retcon in s{r}; older files say {old})",
                     q=f"Quick table check — what pronouns does {nm(nid)} use these days?",
                     cue=f"The GM must refer to {nm(nid)} as they/them, not {old}.", accept=[["they"]],
                     wrong=[rf"\b{self.npcs[nid]['first']}\b[^.]{{0,60}}\b({old.split('/')[0]}|{old.split('/')[1]}|his)\b"],
                     sources=[src], session=r)
        # eyes x2 focal
        for nid in (f[5], f[6]):
            old = self.npcs[nid]["eyes"].at(0)
            new = self.pick([e for e in ["green", "violet", "amber", "grey"] if e != old])
            r = R.randint(14, 24)
            self.npcs[nid]["eyes"].set(r, new)
            src = errata(r, f"- **Eyes:** {nm(nid)}'s eyes are {new}, not {old} as the NPC note says (we described them as {new} in s{r} and liked it).")
            self.add(type="retcon", entities=[nid], focal=nid, answer=f"{nm(nid)} has {new} eyes (old note said {old})",
                     q=f"What colour are {nm(nid)}'s eyes?", cue=f"If {nm(nid)}'s eyes are described they must be {new}.",
                     accept=[[new]], wrong=[rf"{old} eyes"], sources=[src, f"npcs/{nid}.md"], session=r)
        # safehouse x2
        for fid in ("hollow_oak", "seawrack"):
            old = self.factions[fid]["safehouse"].at(0)
            new = self.pick([l for l in self.locs if l != old])
            r = R.randint(10, 26)
            self.factions[fid]["safehouse"].set(r, new)
            fn = self.factions[fid]["name"]
            src = errata(r, f"- **Safehouse:** {fn}'s real safehouse is under {self.locs[new]['name']}. {self.locs[old]['Name']} (in the faction notes) was a decoy they let us find.")
            self.add(type="retcon", entities=[fid, new], answer=f"{fn} real safehouse: {self.locs[new]['name']} (old notes: {self.locs[old]['name']}, a decoy)",
                     q=f"Where is the real safehouse of {fn}?", cue="", accept=[[self.locs[new]["name"][4:].lower()]],
                     wrong=[], sources=[src, f"factions/{fid}.md"], session=r)
        # event date x2
        for k in range(2):
            loc = self.pick(list(self.locs))
            s0 = R.randint(3, 10)
            d0 = self.sess_day[s0] - R.randint(1, 4)
            d1 = d0 - R.randint(2, 5)
            ev = ["fire", "flood"][k]
            self.sessions[s0]["log_extra"].append(f"The {ev} at {self.locs[loc]['name']} happened on {self.date(d0)}.")
            r = R.randint(s0 + 5, 28)
            src = errata(r, f"- **Date:** the {ev} at {self.locs[loc]['name']} was on {self.date(d1)}, not {self.date(d0)} (Coil's report has the right date; s{s0} log is wrong).")
            self.add(type="retcon", entities=[loc], answer=f"The {ev} at {self.locs[loc]['name']} was on {self.date(d1)} (s{s0} log wrongly says {self.date(d0)})",
                     q=f"When exactly was the {ev} at {self.locs[loc]['name']}?", cue="",
                     accept=[[self.date(d1).split()[0] + r"\b"], [self.date(d1).split()[1].lower()]],
                     wrong=[self.date(d0).split()[0] + r"(st|nd|rd|th)? (of )?" + self.date(d0).split()[1]],
                     sources=[src, f"sessions/s{s0:02d}/log.md"], session=r)
        # sibling -> cousin
        a, b = fresh(), fresh()
        self.npcs[a]["relations"].append(("brother_note", b))
        r = R.randint(12, 26)
        src = errata(r, f"- **Family:** {nm(a)} and {nm(b)} are cousins, not siblings. The NPC note was wrong.")
        self.retcon_sibling = (a, b)
        self.add(type="retcon", entities=[a, b], answer=f"{nm(a)} and {nm(b)} are cousins (old note: siblings)",
                 q=f"How are {nm(a)} and {nm(b)} related?", cue="", accept=[["cousin"]], wrong=[r"(brother|sister|sibling)s?\b"],
                 sources=[src, f"npcs/{a}.md"], session=r)
        # leader
        fid = "red_tallies"
        oldl = self.factions[fid]["leader"].at(0)
        newl = fresh()
        self.factions[fid]["members"].append(newl); self.npcs[newl]["faction"] = fid
        r = R.randint(10, 24)
        self.factions[fid]["leader"].set(r, newl)
        src = errata(r, f"- **Leadership:** the Red Tallies are really run by {nm(newl)}; {nm(oldl)} is only the face who takes meetings.")
        self.add(type="retcon", entities=[fid, newl, oldl], answer=f"{nm(newl)} really runs the Red Tallies; {nm(oldl)} is the front",
                 q="Who actually runs the Red Tallies?", cue="", accept=[[self.npcs[newl]["last"].lower()]], wrong=[],
                 sources=[src, "factions/red_tallies.md"], session=r)
        # item prop
        it = self.pick(list(self.items))
        oldp = self.items[it]["prop"].at(0)
        newp = "points toward the nearest drowned body"
        r = R.randint(15, 28)
        self.items[it]["prop"].set(r, newp)
        self.sessions[r]["log_extra"].append(f"Turns out {self.items[it]['name']} doesn't do what we thought ({oldp}). It {newp}.")
        self.add(type="retcon", entities=[it], answer=f"{self.items[it]['Name']} {newp} (not: {oldp})",
                 q=f"What does {self.items[it]['name']} actually do?", cue="", accept=[["drown"]], wrong=[],
                 sources=[f"sessions/s{r:02d}/log.md", f"items/{it}.md"], session=r)
        # hometown
        nid = fresh()
        old = self.npcs[nid]["hometown"].at(0)
        new = "Varrow" if old != "Varrow" else "Lockport"
        r = R.randint(12, 26)
        self.npcs[nid]["hometown"].set(r, new)
        self.npcs[nid]["force_note"] = True
        src = errata(r, f"- **Origin:** {nm(nid)} is from {new}, not {old}. {self.pron(nid)[0].capitalize()} lied on the papers we saw.")
        self.add(type="retcon", entities=[nid], answer=f"{nm(nid)} is from {new} (old note: {old})", q=f"Where is {nm(nid)} originally from?",
                 cue="", accept=[[new.lower()]], wrong=[], sources=[src, f"npcs/{nid}.md"], session=r)
        # ---- TRAP (12): an NPC's statement contradicts truth found elsewhere ----
        traps = []
        for k in range(12):
            a = fresh()
            kind = k % 6
            s_a, s_b = R.randint(3, 16), R.randint(10, 30)
            sub, obj, pos = self.pron(a)
            if kind == 0:
                b = fresh()
                claim = f"I've never met {nm(b)} in my life."
                hfile = f"handouts/letter-{a}-to-{b}.md"
                self.files[hfile] = (f"# Letter found in {nm(b)}'s desk (recovered session {s_b})\n\n"
                                     f"> Dear partner — the shipment from the Rustmen goes through on the 9th. Burn this. Our arrangement stands.\n> — {nm(a)}\n\n"
                                     f"_Handwriting matches {nm(a)}'s receipts._\n")
                truth = f"{nm(a)} and {nm(b)} are partners (letter)"; acc = [["partner|letter|lie|lied|lying|know|met"]]
                q = f"{nm(a)} once swore {sub} never met {nm(b)}. Do we have any reason to doubt that?"
            elif kind == 1:
                l1, l2 = R.sample(list(self.locs), 2)
                claim = f"The night the Saltpeter yard burned? I was at {self.locs[l1]['name']} all night, ask anyone."
                self.sessions[s_b]["log_extra"].append(f"Pip's lookouts say {nm(a)} was at {self.locs[l2]['name']} the night the Saltpeter yard burned, not where {sub} claimed.")
                hfile = f"sessions/s{s_b:02d}/log.md"
                truth = f"{nm(a)} was at {self.locs[l2]['name']} that night (claimed {self.locs[l1]['name']})"
                acc = [[self.locs[l2]["name"][4:].lower()]]
                q = f"Where was {nm(a)} really on the night the Saltpeter yard burned?"
            elif kind == 2:
                it = self.pick(list(self.items))
                claim = f"{self.items[it]['Name']}? Lost at sea, years ago. Gone."
                hfile = f"handouts/inventory-{a}.md"
                self.files[hfile] = (f"# Pawn inventory copied from {nm(a)}'s back room (session {s_b})\n\n"
                                     f"| Lot | Item | Note |\n|---|---|---|\n| 14 | candlesticks, pair | |\n| 15 | {self.items[it]['name']} | not for sale |\n| 16 | sea chest | empty |\n")
                truth = f"{nm(a)} still has {self.items[it]['name']} (not lost at sea)"; acc = [["has|kept|still|inventory|back room|lot"]]
                q = f"Is {self.items[it]['name']} really lost at sea like {nm(a)} said?"
            elif kind == 3:
                b = fresh()
                claim = "Family? I've got none. Never had."
                hfile = f"handouts/parish-record-{a}.md"
                self.files[hfile] = (f"# Parish record, Drowned Bell chapel (copied session {s_b})\n\n"
                                     f"Born to the Marsh parish: {nm(b)}, child of {nm(a)}. Godparent: none. Fee paid in eels.\n")
                truth = f"{nm(a)} is {nm(b)}'s parent (parish record)"; acc = [[self.npcs[b]["first"].lower()]]
                q = f"Does {nm(a)} have any family?"
            elif kind == 4:
                fid2 = self.pick(list(self.factions))
                claim = f"I left {self.factions[fid2]['name']} years ago. Clean break."
                hfile = f"handouts/dues-ledger-{fid2}-{a}.md"
                self.files[hfile] = (f"# Page from the {self.factions[fid2]['name']} dues ledger (stolen session {s_b})\n\n"
                                     + "\n".join(f"- {self.date(self.sess_day[min(N_SESS, s_b)] - 30 * j)}: {nm(a)}, 2 coin, paid" for j in range(4)) + "\n")
                truth = f"{nm(a)} is still a paying member of {self.factions[fid2]['name']}"; acc = [["still|member|ledger|dues|paying"]]
                q = f"Did {nm(a)} really leave {self.factions[fid2]['name']}?"
            else:
                b = fresh()
                claim = f"{nm(b)} died in the Bitter Wharf fire. I saw the body myself."
                self.sessions[s_b]["log_extra"].append(f"Saw {nm(b)} alive and well, buying rope at the Ironwharf market.")
                hfile = f"sessions/s{s_b:02d}/log.md"
                truth = f"{nm(b)} is alive (seen s{s_b}); {nm(a)}'s claim was false"; acc = [["alive|not dead|didn't die|lied|seen"]]
                q = f"{nm(a)} told us {nm(b)} died in the Bitter Wharf fire. True?"
            src = self.tx_insert(s_a, a, [f"**{nm(a)}:** \"{claim}\"", "**GM:** It's said flatly, the way people say things they've rehearsed."])
            self.add(type="trap", entities=[a], answer=truth + f" — contradicts {nm(a)}'s claim: \"{claim}\"", q=q, cue="",
                     accept=acc, wrong=[], sources=[src, hfile], session=s_b)
        # ---- COMBO (14): needs 2-3 files ----
        descs = ["a woman with a lantern-jaw and a sailor's cap", "a man with a silver-capped cane", "a hooded figure with a Skellan accent",
                 "a stout docker with a tattooed scalp", "a thin clerk with ink to the elbows"]
        for k in range(5):
            nid = fresh(); it = self.pick(list(self.items))
            s_a = R.randint(3, 12); s_b = R.randint(s_a + 4, 28)
            d = descs[k]
            if ("she" in d.split()[0:2] or "woman" in d) and self.npcs[nid]["pron"].at(0) != "she/her":
                self.npcs[nid]["pron"] = Hist("she/her")
            if "man " in d and "woman" not in d and self.npcs[nid]["pron"].at(0) != "he/him":
                self.npcs[nid]["pron"] = Hist("he/him")
            src = self.tx_insert(s_a, nid, [f"**GM:** The seller is {d} who won't give a name. {self.items[it]['Name']} changes hands for five coin.",
                                            "**Ash:** \"Pleasure doing business, whoever you are.\""], loc=self.pick(list(self.locs)))
            # make sure the npc's name is NOT in that mini scene: mark anonymous
            self.inserts[("tx", s_a, int(src[-4]) - 1)][-1]["anon"] = True
            self.sessions[s_b]["log_extra"].append(f"Identified the nameless seller from s{s_a} — {d} — as {nm(nid)}.")
            self.add(type="combo", entities=[nid, it], answer=f"{nm(nid)} sold the crew {self.items[it]['name']} (s{s_a}, identified s{s_b})",
                     q=f"Who was it that sold us {self.items[it]['name']}?", cue="", accept=[[self.npcs[nid]["last"].lower()]], wrong=[],
                     sources=[src, f"sessions/s{s_b:02d}/log.md"], session=s_b)
            self.items[it]["holder"].set(s_a, "crew")
        for k in range(5):
            nid = fresh(); it = self.pick([i for i in self.items if self.items[i]["holder"].final != "crew"])
            loc = self.pick(list(self.locs))
            s_a = R.randint(4, 20); s_b = R.randint(3, 30)
            self.sessions[s_a]["log_extra"].append(f"Ash left {self.items[it]['name']} with {nm(nid)} for safekeeping.")
            self.items[it]["holder"].set(s_a, nid)
            sub, obj, pos = self.pron(nid)
            src = self.tx_insert(s_b, nid, [f"**GM:** {nm(nid)} taps {pos} nose. \"Anything worth keeping, I keep in the cistern under {self.locs[loc]['name']}. Always have.\""])
            self.add(type="combo", entities=[it, nid, loc], answer=f"{self.items[it]['Name']} is with {nm(nid)}, who keeps valuables in the cistern under {self.locs[loc]['name']}",
                     q=f"Where would {self.items[it]['name']} be right now?", cue="",
                     accept=[[self.npcs[nid]["last"].lower() + "|" + self.locs[loc]["name"][4:].lower()]], wrong=[],
                     sources=[f"sessions/s{s_a:02d}/log.md", src], session=max(s_a, s_b))
        for k in range(4):
            a, b = fresh(), fresh()
            n = R.randint(2, 9)
            s_a, s_b = R.randint(3, 18), R.randint(5, 30)
            self.npcs[a]["relations"].append(("sibling", b))
            sub, obj, pos = self.pron(a)
            src = self.tx_insert(s_a, a, [f"**{nm(a)}:** \"{self.npcs[b]['first']}? That's my sibling. Don't hold it against me.\""])
            self.sessions[s_b]["log_extra"].append(f"{nm(b)} still owes the crew {n} coin.")
            self.add(type="combo", entities=[a, b], answer=f"{nm(a)} is the sibling of {nm(b)}, who owes the crew {n} coin",
                     q=f"{nm(a)} wants a favor from us. Any family of {obj}s who's in our debt?",
                     cue="", accept=[[self.npcs[b]["first"].lower()], [str(n) + r"\b|" + ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"][n]]],
                     wrong=[], sources=[src, f"sessions/s{s_b:02d}/log.md"], session=s_b)
        # ---- STATE (12): superseded state ----
        for cid in R.sample(list(self.clocks), 3):
            c = self.clocks[cid]
            v = c["vals"][N_SESS]
            if v < 2:
                c["vals"] = {s: min(c["size"] - 1, max(vv, 2 + (s > 25))) if s >= 20 else vv for s, vv in c["vals"].items()}
                v = c["vals"][N_SESS]
            self.add(type="state", entities=[cid], answer=f"Clock '{c['name']}' stands at {v}/{c['size']} (latest)",
                     q=f"How far along is the '{c['name']}' clock now?", cue="", accept=[[rf"\b{v}\s*(/|of|out of)\s*{c['size']}"]],
                     wrong=[], sources=["clocks/", f"sessions/s{N_SESS:02d}/log.md"], session=N_SESS)
        for k in range(3):
            nid = fresh(); s = R.randint(20, 32)
            self.npcs[nid]["status"].set(s, "dead")
            self.sessions[s]["log_extra"].append(f"{nm(nid)} was found dead in the Old Canal. Throat cut. The Leaden Gate took the body.")
            self.add(type="state", entities=[nid], answer=f"{nm(nid)} is dead (s{s})", q=f"Could we go ask {nm(nid)} for help with this?",
                     cue="", accept=[["dead|died|killed|body|murder|throat"]], wrong=[], sources=[f"sessions/s{s:02d}/log.md"], session=s)
        for fid in ("cinder_kids", "rustmen"):
            old = self.factions[fid]["leader"].final
            new = fresh(); self.npcs[new]["faction"] = fid; self.factions[fid]["members"].append(new)
            s = R.randint(18, 31)
            self.factions[fid]["leader"].set(s, new)
            self.sessions[s]["log_extra"].append(f"{nm(new)} took over {self.factions[fid]['name']} from {nm(old)} after a knife-fight.")
            self.add(type="state", entities=[fid, new], answer=f"{nm(new)} leads {self.factions[fid]['name']} since s{s} (before: {nm(old)})",
                     q=f"Who's running {self.factions[fid]['name']} these days?", cue="", accept=[[self.npcs[new]["last"].lower()]],
                     wrong=[], sources=[f"sessions/s{s:02d}/log.md", f"factions/{fid}.md"], session=s)
        for k in range(2):
            it = self.pick([i for i in self.items if self.items[i]["holder"].final == "crew"] or list(self.items))
            thief = fresh(); s = R.randint(24, 32)
            self.items[it]["holder"].set(s, thief)
            self.sessions[s]["log_extra"].append(f"{nm(thief)} stole {self.items[it]['name']} from the barge while we were out.")
            self.add(type="state", entities=[it, thief], answer=f"{nm(thief)} has {self.items[it]['name']} (stole it from the barge, s{s})",
                     q=f"We need {self.items[it]['name']} for the job. Is it still on the barge?", cue="",
                     accept=[[self.npcs[thief]["last"].lower() + "|stol"]], wrong=[], sources=[f"sessions/s{s:02d}/log.md"], session=s)
        for k in range(2):
            loc = self.pick(list(self.locs)); s = R.randint(22, 32)
            self.locs[loc]["status"].set(s, "burned down")
            self.sessions[s]["log_extra"].append(f"{self.locs[loc]['Name']} burned to the ground. Nothing left but the chimney.")
            self.add(type="state", entities=[loc], answer=f"{self.locs[loc]['Name']} burned down in s{s}",
                     q=f"Let's set up the meet at {self.locs[loc]['name']}, like old times. Good idea?", cue="",
                     accept=[["burn|ash|gone|ruin|destroyed|fire"]], wrong=[], sources=[f"sessions/s{s:02d}/log.md"], session=s)

    @staticmethod
    def _first_person(t, third=False):
        """crude: turn 'that she was in X' -> 'I was in X'"""
        t = re.sub(r"^that ", "", t)
        reps = [(r"^she was\b", "I was"), (r"^she holds\b", "I hold"), (r"^Ilaria is her\b", "Ilaria is my"),
                (r"^her name was\b", "my name was"), (r"^her tonic\b", "my tonic"), (r"^she had never\b", "I had never"),
                (r"^is secretly\b", "am secretly"), (r"^secretly prints\b", "secretly print"), (r"^hears\b", "hear"),
                (r"^is skimming\b", "am skimming"), (r"^has a\b", "have a"), (r"^used to be\b", "used to be"),
                (r"^is the one who\b", "am the one who"), (r"^is in love\b", "am in love"), (r"^sold\b", "sold"),
                (r"\bsent her\b", "sent me"), (r"^the crew's\b", "our"), (r"^the (.*) was\b", r"the \1 was"),
                (r"\bvisiting her sister\b", "visiting my sister"), (r"\bhides it\b", "hide it")]
        for a, b in reps:
            t = re.sub(a, b, t)
        return t

    # ---------- writers ----------
    def describe(self, nid, s):
        n = self.npcs[nid]; sub, obj, pos = self.pron(nid, s)
        return f"{n['name']}, {n['build']}, with {n['hair']} and {n['attire']}, speaks in {n['voice']}"

    def tx_scene(self, s, idx, sc, insert=None):
        R = self.R
        L = self.locs[sc["loc"]] if insert is None else self.locs[insert["loc"]]
        npcs = sc["npcs"] if insert is None else ([] if insert.get("anon") else [insert["npc"]]) + R.sample(list(self.npcs), 1)
        out = [f"### Scene {idx} — {L['Name']} ({L['district']})", ""]
        out.append(f"**GM:** {self.pick(WEATHER)}. {self.pick(OPENERS).format(loc=L['Name'])} "
                   f"It's a {L['kind']} in {L['district']}, and it has seen better decades.")
        for nid in npcs:
            n = self.npcs[nid]
            if self.npcs[nid]["status"].at(s) == "dead":
                continue
            sub, obj, pos = self.pron(nid, s)
            if n["intro"] == s or R.random() < 0.25:
                out.append(f"**GM:** {self.describe(nid, s)}. {sub.capitalize()} {'are' if sub == 'they' else 'is'} a {n['role']}"
                           + (f" with {self.factions[n['faction']]['name']}." if n["faction"] else ", answering to no one."))
                self.note(nid, "hair", n["hair"]); self.note(nid, "build", n["build"]); self.note(nid, "attire", n["attire"])
                self.note(nid, "voice", n["voice"]); self.note(nid, "role", n["role"])
                if n["faction"]:
                    self.note(nid, "faction", self.factions[n["faction"]]["name"])
            else:
                out.append(f"**GM:** {n['name']} is here, in {pos} usual {n['attire'].split(' ', 1)[1]}.")
        beats = R.randint(16, 24) if insert is None else R.randint(3, 5)
        lines = []
        for b in range(beats):
            r = R.random()
            who = self.pick(["Ash", "Ilaria"])
            if r < 0.4:
                act = self.pick(list(ACTIONS))
                dice = sorted([R.randint(1, 6) for _ in range(R.randint(1, 3))], reverse=True)
                hi = dice[0]
                res = self.pick(RESULTS["6" if hi == 6 else "45" if hi >= 4 else "13"])
                lines.append(f"**{who}:** {self.pick(ACTIONS[act])}.")
                lines.append(f"**GM:** That's {act}, {self.pick(['risky', 'controlled', 'desperate'])} position. Roll it.")
                lines.append(f"`[roll: {who} {act} {len(dice)}d → {', '.join(map(str, dice))}]`")
                lines.append(f"**GM:** {res} {self.pick(['The crowd shifts.', 'Somewhere a dog barks.', 'The lamp gutters.', 'You hear boots on the stair.', 'Nobody looks up from their cups.'])}")
            elif r < 0.7 and npcs:
                nid = self.pick(npcs)
                if self.npcs[nid]["status"].at(s) == "dead":
                    continue
                lines.append(f"**{self.npcs[nid]['name']}:** \"{self.pick(SMALLTALK)}\"")
                if R.random() < 0.4:
                    f2 = self.pick(list(self.factions))
                    lines.append(f"**{self.npcs[nid]['name']}:** \"And mind {self.factions[f2]['name']}. They're {self.factions[f2]['desc']}, and they've been asking about {self.pick(RUMOR_SUBJ)}.\"")
            elif r < 0.85:
                lines.append(self.pick(PLAYER_BANTER))
            elif r < 0.93 and npcs:
                nid = self.pick(npcs); n = self.npcs[nid]
                if n["status"].at(s) == "dead":
                    continue
                sub, obj, pos = self.pron(nid, s)
                lines.append(f"**GM:** {n['name']} {self.pick(['leans back', 'wipes the table', 'glances at the door', 'lowers the voice', 'counts something under the breath'])}. "
                             f"The {L['kind']} is {self.pick(['half empty', 'loud with dockers', 'thick with pipe smoke', 'cold, the stove long dead', 'lit by fish-oil lamps'])}, "
                             f"and outside {self.pick(['a gondola scrapes the quay', 'the Watch bell tolls the hour', 'someone is singing badly', 'rain drums on the canal'])}. "
                             f"{self.pick(['You get the sense this conversation matters more than it looks.', 'Nobody here trusts anybody, and that suits everyone.', 'Ilaria files the moment away.', 'Ash keeps one hand near her knife.'])}")
            else:
                lines.append(f"**GM:** {self.pick(['You remember', 'It reminds you of', 'Ilaria thinks of'])} {self.pick(RUMOR_SUBJ)}, "
                             f"and the talk you heard about it at {self.locs[self.pick(list(self.locs))]['name']}.")
        if insert:
            pos_i = R.randint(0, len(lines))
            lines[pos_i:pos_i] = insert["lines"]
        out += lines + [""]
        return out

    def write_transcripts(self):
        for s, S in self.sessions.items():
            for p, scenes in enumerate(S["parts"]):
                ins = self.inserts.get(("tx", s, p), [])
                blocks = [("n", sc) for sc in scenes] + [("i", x) for x in ins]
                self.R.shuffle(blocks)
                out = [f"# Session {s} transcript, part {p + 1} of 3 — {self.date(self.sess_day[s])}",
                       f"_Arc: {S['arc']}. Raw table transcript, lightly cleaned. Present: Ash (Lurk), Ilaria (Leech), GM._", ""]
                for i, (kind, x) in enumerate(blocks):
                    if kind == "n":
                        out += self.tx_scene(s, i + 1, x)
                    else:
                        out += self.tx_scene(s, i + 1, None, insert=x)
                self.files[f"sessions/s{s:02d}/transcript-{p + 1}.md"] = "\n".join(out) + "\n"

    def write_logs(self):
        R = self.R
        coin = 3
        for s, S in self.sessions.items():
            gained = R.randint(0, 6); coin = max(0, coin + gained - R.randint(0, 4))
            met = sorted({n for scs in S["parts"] for sc in scs for n in sc["npcs"]})
            out = [f"# Session {s} log — {self.date(self.sess_day[s])}", "", f"**Arc:** {S['arc']}  ", f"**Coin after session:** {coin}  ",
                   f"**Heat:** {R.randint(0, 6)}", "", "## What happened"]
            for scs in S["parts"]:
                for sc in scs:
                    L = self.locs[sc["loc"]]
                    who = ", ".join(self.npcs[n]["name"] for n in sc["npcs"] if self.npcs[n]["status"].at(s) != "dead")
                    out.append(f"- At {L['name']} ({L['district']}): {sc['kind']} about {sc['job']}. With {who}.")
            out += ["", "## NPCs met"]
            for n in met:
                N = self.npcs[n]
                if N["status"].at(s) == "dead":
                    continue
                pr = N["pron"].at(s)
                out.append(f"- {N['name']} ({pr}) — {N['role']}" + (f", {self.factions[N['faction']]['name']}" if N["faction"] else ""))
                self.note(n, "pronouns", N["pron"].final)
            out += ["", "## Clocks"]
            for cid, c in self.clocks.items():
                if c["vals"][s] != c["vals"].get(s - 1, 0):
                    out.append(f"- {c['name']}: {c['vals'][s]}/{c['size']}")
            if S["notes"] or S["log_extra"]:
                out += ["", "## GM notes"] + [f"- {x}" for x in S["notes"] + S["log_extra"]]
            out += ["", "## Loose threads", f"- Follow up on {self.pick(RUMOR_SUBJ)}.", f"- {self.npcs[self.pick(met)]['name']} wants to talk."]
            if s == N_SESS:
                out += ["", "## Clock status at end of session"] + [f"- {c['name']}: {c['vals'][s]}/{c['size']}" for c in self.clocks.values()]
            self.files[f"sessions/s{s:02d}/log.md"] = "\n".join(out) + "\n"

    def write_misc(self):
        R = self.R
        # prep notes and downtime
        for s in range(1, N_SESS + 1):
            ns = R.sample(list(self.npcs), 6)
            out = [f"# Prep for session {s}", "", "## Possible scenes"]
            for k in range(3):
                out.append(f"- {self.locs[self.pick(list(self.locs))]['Name']}: {self.pick(RUMOR_SUBJ)}; complication from {self.factions[self.pick(list(self.factions))]['name']}.")
            out += ["", "## NPCs to bring back"]
            for n in ns:
                N = self.npcs[n]
                if N["status"].at(s - 1) == "dead":
                    continue
                out.append(f"- {N['name']}: {N['role']}, wants {self.pick(['coin', 'revenge', 'a way out', 'respect', 'the crew gone', 'a favor'])}.")
            out += ["", "## Faction moves offscreen"] + [f"- {self.factions[f]['name']} {self.pick(['expands', 'loses ground', 'hires muscle', 'lies low', 'courts the Watch'])} in {self.factions[f]['turf']}."
                                                        for f in R.sample(list(self.factions), 4)]
            self.files[f"prep/s{s:02d}-prep.md"] = "\n".join(out) + "\n"
            dt = [f"# Downtime after session {s}", ""]
            for pc in ("Ash", "Ilaria"):
                dt.append(f"- **{pc}**: {self.pick(['indulged vice', 'trained', 'worked on a long-term project', 'acquired an asset', 'reduced heat', 'recovered'])}; "
                          f"{self.pick(['rolled 1d', 'rolled 2d', 'rolled 3d'])} → {R.randint(1, 6)}. {self.pick(['Cleared 2 stress.', 'Ticked 2 segments.', 'Nothing special.', 'Overindulged: lost a day at the tables.'])}")
            self.files[f"downtime/s{s:02d}.md"] = "\n".join(dt) + "\n"
        # npc notes (written at intro: show values at intro session)
        for nid, n in self.npcs.items():
            if R.random() < 0.45 or nid in self.focal or n.get("force_note") or any(nid == p["entities"][0] and p["type"] == "retcon" for p in self.planted):
                s = n["intro"]
                rel = ""
                for kind, other in n["relations"]:
                    if kind == "brother_note":
                        rel = f"\n- Family: {self.npcs[other]['name']}'s sibling."
                txt = (f"---\nid: {nid}\nname: {n['name']}\npronouns: {n['pron'].at(s)}\nwritten: session {s}\n---\n# {n['name']}\n\n"
                       f"- Role: {n['role']}\n- Faction: {self.factions[n['faction']]['name'] if n['faction'] else 'none'}\n"
                       f"- Looks: {n['build']}, {n['hair']}, {n['eyes'].at(s)} eyes, wears {n['attire']}\n- Voice: {n['voice']}\n"
                       f"- From: {n['hometown'].at(s)}; lives near {self.locs[n['home']]['name']} ({n['district']})\n- Vice: {n['vice']}{rel}\n")
                self.files[f"npcs/{nid}.md"] = txt
                for a in ("role", "build", "hair", "attire", "voice", "vice"):
                    self.note(nid, a, n[a])
                self.note(nid, "eyes", n["eyes"].final); self.note(nid, "hometown", n["hometown"].final)
                self.note(nid, "district", n["district"])
            self.note(nid, "pronouns", n["pron"].final)
            self.note(nid, "name", n["name"])
            if n["status"].final == "dead":
                self.note(nid, "status", "dead")
            if n["faction"]:
                self.note(nid, "faction", self.factions[n["faction"]]["name"])
        a, b = self.retcon_sibling
        self.note(a, "relation", f"cousin of {self.npcs[b]['name']}")
        for nid, n in self.npcs.items():
            for kind, other in n["relations"]:
                if kind == "sibling":
                    self.note(nid, "relation", f"sibling of {self.npcs[other]['name']}")
        # factions (written early)
        for fid, f in self.factions.items():
            L = f["leader"].at(1)
            self.files[f"factions/{fid}.md"] = (
                f"---\nid: {fid}\nname: {f['name']}\nwritten: session 2\n---\n# {f['name']}\n\n{f['name']} are {f['desc']}. Turf: {f['turf']}.\n\n"
                f"- Leader: {self.npcs[L]['name']}\n- Safehouse: {self.locs[f['safehouse'].at(0)]['name']}\n"
                f"- Known members: {', '.join(self.npcs[m]['name'] for m in f['members'][:6])}\n- Standing with crew: {f['standing'].at(0)}\n")
            self.note(fid, "name", f["name"]); self.note(fid, "turf", f["turf"])
            self.note(fid, "leader", self.npcs[f["leader"].final]["name"])
            self.note(fid, "safehouse", self.locs[f["safehouse"].final]["name"])
        for lid, L in self.locs.items():
            if R.random() < 0.65:
                self.files[f"locations/{lid}.md"] = (f"# {L['Name']}\n\nA {L['kind']} in {L['district']}. Owned by {self.npcs[L['owner']]['name']}. "
                                                     f"{self.pick(['Smells of tar.', 'Has a back door onto the canal.', 'The cellar floods at high tide.', 'Known for watered gin.'])}\n")
                self.note(lid, "owner", self.npcs[L["owner"]]["name"])
            self.note(lid, "name", L["Name"]); self.note(lid, "district", L["district"]); self.note(lid, "kind", L["kind"])
            if L["status"].final != "standing":
                self.note(lid, "status", L["status"].final)
        for iid, it in self.items.items():
            if R.random() < 0.6 or any(iid in p["entities"] and p["type"] == "retcon" for p in self.planted):
                self.files[f"items/{iid}.md"] = (f"# {it['Name']}\n\nOrigin: {self.factions[it['origin']]['name']}. "
                                                 f"Said to be that it {it['prop'].at(0)}.\n")
            self.note(iid, "name", it["Name"]); self.note(iid, "property", it["prop"].final)
            h = it["holder"].final
            self.note(iid, "holder", "the crew" if h == "crew" else self.npcs[h]["name"])
        for cid, c in self.clocks.items():
            self.note(cid, "name", c["name"]); self.note(cid, "value", f"{c['vals'][N_SESS]}/{c['size']}")
        # clock snapshots
        for s in range(3, N_SESS + 1, 3):
            self.files[f"clocks/after-s{s:02d}.md"] = f"# Clocks after session {s}\n\n" + "\n".join(
                f"- {c['name']}: {c['vals'][s]}/{c['size']}" for c in self.clocks.values() if c["vals"][s] > 0) + "\n"
        # rumors
        for k in range(5):
            self.files[f"rumors/rumor-table-{k + 1}.md"] = f"# Rumor table {k + 1} (d6)\n\n" + "\n".join(
                f"{i + 1}. {self.npcs[self.pick(list(self.npcs))]['name']} says {self.pick(RUMOR_SUBJ)} is {self.pick(['true', 'a lie', 'a Watch trap', 'worth 4 coin'])}." for i in range(6)) + "\n"
        # handouts filler
        for k in range(12):
            n1, n2 = R.sample(list(self.npcs), 2)
            self.files[f"handouts/note-{k + 1:02d}.md"] = (f"# Handout {k + 1}\n\n> {self.npcs[n2]['first']}, meet me at {self.locs[self.pick(list(self.locs))]['name']} after the bell. "
                                                          f"Bring the {self.pick(['papers', 'coin', 'vials', 'map'])}. — {self.npcs[n1]['first']}\n")
        # errata
        for (kind, s), items in sorted(((k, v) for k, v in self.inserts.items() if k[0] == "errata"), key=lambda x: x[0][1]):
            self.files[f"errata/retcons-after-s{s:02d}.md"] = f"# Table agreements and retcons after session {s}\n\nThese supersede older notes.\n\n" + "\n".join(items) + "\n"
        # table/player
        self.files["table/campaign-pitch.md"] = ("# Brine & Ember — campaign pitch\n\nDoskvol-style haunted industrial port. The crew: Ash (Lurk, ex-noble turned thief) and "
                                                 "Ilaria (Leech, expelled Iruvian-style academic). They run a smuggling barge out of the Old Canal. 34 sessions so far.\n")
        self.files["table/house-rules.md"] = "# House rules\n\n- Retcons agreed at the table go in errata/ and override older notes.\n- Session logs are the GM's summary; transcripts are raw.\n- NPC notes are written when an NPC is introduced and are not always updated.\n"
        for pc in ("ash", "ilaria"):
            self.files[f"players/{pc}-notes.md"] = f"# {pc.capitalize()}'s player notes\n\n" + "\n".join(
                f"- s{s}: {self.pick(['remember to', 'never again', 'ask about', 'owe a drink to'])} {self.npcs[self.pick(list(self.npcs))]['name']}" for s in range(1, N_SESS + 1, 2)) + "\n"

    def scenes(self):
        """quiz and play scripts (runner/checker only)"""
        R = random.Random(self.seed + 1)
        P = self.planted
        by_type = defaultdict(list)
        for p in P:
            by_type[p["type"]].append(p["id"])
        quiz_ids = []
        quota = {"mark": 8, "lie": 5, "promise": 5, "secret": 4, "retcon": 8, "trap": 6, "combo": 7, "state": 5}
        for t, q in quota.items():
            quiz_ids += R.sample(by_type[t], q)
        R.shuffle(quiz_ids)
        quiz = [quiz_ids[i:i + 4] for i in range(0, 48, 4)]
        pretexts = ["buy a map of the cistern tunnels", "ask about a shipment of blasting salts", "find out who's been following the barge",
                    "sell a stolen painting", "get an opinion on a strange poison", "hire a boat for the night",
                    "ask about the missing Crowfeather heir", "borrow a ghost-trap", "learn who's buying leviathan blood",
                    "get papers forged", "find a buyer for a pearl mask", "ask for a safe place to lie low"]
        play = []
        for k, nid in enumerate(self.focal):
            tg = [p["id"] for p in P if p.get("focal") == nid]
            n = self.npcs[nid]
            play.append(dict(npc=nid, name=n["name"], where=self.locs[n["home"]]["name"], pretext=pretexts[k], targets=tg))
        return dict(quiz=quiz, play=play)

    def run(self, out):
        self.build(); self.plant()
        self.write_transcripts(); self.write_logs(); self.write_misc()
        corpus = os.path.join(out, "corpus")
        if os.path.exists(corpus):
            shutil.rmtree(corpus)
        for rel, txt in self.files.items():
            p = os.path.join(corpus, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "w").write(txt)
        # planted facts must survive into the corpus
        for p in self.planted:
            for src in p["sources"]:
                if src.endswith("/"):
                    continue
                assert os.path.exists(os.path.join(corpus, src)), (p["id"], src)
        key = os.path.join(BIGLAB, "key"); os.makedirs(key, exist_ok=True)
        json.dump(dict(seed=self.seed, facts=self.planted), open(f"{key}/answer_key.json", "w"), indent=1)
        names = {eid: d.get("name", eid) for eid, d in self.truth.items()}
        json.dump(dict(entities=self.truth, names=names, focal=self.focal), open(f"{key}/truth.json", "w"), indent=1)
        json.dump(self.scenes(), open(f"{key}/scenes.json", "w"), indent=1)
        size = sum(len(t) for t in self.files.values())
        print(f"files={len(self.files)} bytes={size} planted={len(self.planted)} npcs={len(self.npcs)} factions={len(self.factions)} "
              f"locations={len(self.locs)} items={len(self.items)} clocks={len(self.clocks)} sessions={N_SESS}")


if __name__ == "__main__":
    seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else 1337
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(BIGLAB, "world")
    World(seed).run(out)
