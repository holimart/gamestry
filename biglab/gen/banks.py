"""Static word banks for the synthetic campaign 'Brine & Ember' (original content)."""

FIRST = """Marta Brennick Hesper Oswy Talia Corvin Dace Ysolde Fenwick Lirien Abel Mott Sabine Teodor Calla Rook Imre
Petra Juno Ansel Wren Garrick Nell Orrin Saskia Vesna Lorcan Brigid Emeric Hollis Isra Jory Kesh Liesl Marek Nadia Odo
Perrin Quill Rosalind Silas Thea Ulric Vashti Wendel Xan Yara Zoltan Agnes Bastien Cressida Dorran Elske Florian Greer
Hale Ilse Jasper Kaia Lucan Mirela Niko Ophra Piet Reva Stellan Tamsin Ugo Verity Wolfe Ada Barnaby Cato Delphine Edda
Fitch Gisela Hamish Ione Jessamy Kit Leopold Maud Nestor Odile Pascal Runa Severin Tove Una Valko Willa Yusuf Zelda
Anselm Berit Cormac Dagny Eamon Freya Gideon Hedda Ivo Jarl Katrin Lenz Magda Nils Olwen Pell Ragna Sigrun Tobiah
Ursa Vidar Wilhelmina Aurek Bryony Caspian Dorit Esko Fern Gustav Hilde Ingram Jonas Kerstin Ludo Mabyn Norrie Osric
Primrose Quentin Rosamund Sten Tilde Uriah Varro Winnie Ysbel Zeb Alder Bram Cosima Drusa Evander Faye Godric Hesketh""".split()

LAST = """Vell Coil Sorrow Thane Mardock Quillon Harrow Bellweather Ashgrove Blackwood Corrigan Dunmore Eskarn Fallow
Greaves Hollin Ironside Jessop Kettleby Lark Morrow Netherby Orme Pickering Quarry Redmane Saltonstall Tallow Underhill
Vane Whitlock Yarrow Brack Cinder Dray Embry Fosse Gant Hask Ibbot Jorvik Kell Lusk Marrow Nock Oakum Prentice Rusk
Skerry Tolland Umber Vantress Wick Abernathy Bilge Callow Dorne Elbridge Fitch Galloway Hemlock Inkwell Jarrow Keel
Lantry Mossop Nettle Ostrander Pyke Ravel Strand Thorne Upshaw Varga Wexley Brine Chalk Dusk Ember Flint Gallow Hatch
Ivers Juniper Knell Ledger Mullion Nail Oriel Pallant Quaile Rook Stave Tarrant Ullage Veck Warrender""".split()

DISTRICTS = ["Saltmarsh Row", "Kettle Ward", "Lampblack", "Ironwharf", "Gallowmere", "Hollowgate", "Brightstone",
             "Cinderfall", "Old Canal", "Weepers' Quay", "Tallow Heights", "Drownmarket"]

MONTHS = ["Frostmere", "Gloaming", "Thaw", "Rainmonth", "Bloom", "Highsun", "Ember", "Harvest", "Ashfall",
          "Mistmonth", "Longnight", "Deepwinter"]

FACTIONS = [
    ("gondoliers", "The Gondoliers", "boatmen's guild who rule the canals and keep the old water-rites", "Old Canal"),
    ("watch", "The City Watch", "the bluecoat constabulary, bribable but proud", "Brightstone"),
    ("saltpeter_guild", "The Saltpeter Guild", "alchemists and powder-makers with a monopoly on blasting salts", "Cinderfall"),
    ("brass_lantern", "The Brass Lantern Society", "a gentlemen's club of collectors who buy forbidden artifacts", "Tallow Heights"),
    ("drowned_bell", "Chapel of the Drowned Bell", "a sect that rings a bell under the water for the drowned dead", "Weepers' Quay"),
    ("hollow_oak", "The Hollow Oak Runners", "a smuggling gang that moves goods through the root-tunnels", "Hollowgate"),
    ("leaden_gate", "Wardens of the Leaden Gate", "the spirit-wardens who burn the dead and hoard ghost-traps", "Gallowmere"),
    ("red_tallies", "The Red Tallies", "debt collectors who mark doors in red chalk", "Kettle Ward"),
    ("ironwharf_union", "The Ironwharf Dockers' Union", "stevedores who strike when the leviathan ships come in", "Ironwharf"),
    ("glass_choir", "The Glass Choir", "singers in the Brightstone galleries who are secretly blackmailers", "Brightstone"),
    ("ashen_hand", "The Ashen Hand", "an assassins' fraternity that signs its work with soot", "Lampblack"),
    ("weavers", "The Mulberry Weavers", "a silk and gossip cartel run from the Saltmarsh mills", "Saltmarsh Row"),
    ("cartographers", "The Night Cartographers", "mapmakers of the deathlands road and the sewers", "Lampblack"),
    ("eelmongers", "The Eelmongers' Combine", "fishmongers who control the eel trade and the fish-oil lamps", "Drownmarket"),
    ("vigil", "The Lamplight Vigil", "a temperance charity that runs soup kitchens and informants", "Kettle Ward"),
    ("crowfeather", "House Crowfeather", "a fading noble house with old debts and a haunted manor", "Tallow Heights"),
    ("rustmen", "The Rustmen", "scrap-scavengers who strip derelict ships", "Ironwharf"),
    ("ninefold", "The Ninefold Bank", "a counting-house that lends to anyone at ruinous rates", "Brightstone"),
    ("cinder_kids", "The Cinder Kids", "a gang of orphan pickpockets and lookouts", "Cinderfall"),
    ("mirrorwrights", "The Mirrorwrights", "glassmakers rumoured to trap echoes in their mirrors", "Gallowmere"),
    ("pale_doctors", "The Pale Doctors", "unlicensed surgeons who buy bodies at night", "Drownmarket"),
    ("tollkeepers", "The Bridge Tollkeepers", "the hereditary keepers of the nine canal bridges", "Old Canal"),
    ("seawrack", "The Seawrack Fleet", "pirates who winter in the harbor under false flags", "Weepers' Quay"),
    ("archive", "The Quiet Archive", "a scholars' library that sells secrets by the page", "Hollowgate"),
]

ROLES = ["fence", "bartender", "apothecary", "smuggler", "boatman", "clerk", "informant", "enforcer", "priest",
         "surgeon", "forger", "collector", "dock boss", "singer", "card dealer", "locksmith", "courier", "scholar",
         "pawnbroker", "bookmaker", "cook", "ropewalker", "lamplighter", "rat-catcher", "glazier", "tailor"]
HAIR = ["close-cropped grey hair", "a mane of black curls", "thin sandy hair", "a shaved scalp", "copper-red hair tied back",
        "white hair in a long plait", "greasy brown hair", "salt-and-pepper stubble and no hair to speak of",
        "dark hair cut in a fringe", "ash-blond hair under a cap", "tight black braids", "a widow's peak of iron grey"]
EYES = ["brown", "grey", "green", "pale blue", "dark", "amber", "hazel"]
BUILD = ["tall and gaunt", "short and broad", "wiry", "heavyset", "slight", "big-shouldered", "stooped", "lanky",
         "compact and quick", "round and soft-spoken in build"]
ATTIRE = ["a patched oilskin coat", "a faded bluecoat jacket", "a velvet waistcoat gone shiny at the elbows",
          "a leather apron", "a long black cassock", "a sailcloth vest", "a moth-eaten fur collar",
          "a neat grey suit", "fingerless gloves and a muffler", "a fisherman's smock", "a brocade dressing gown",
          "a canvas duster with brass buttons"]
VOICE = ["a soft, careful voice", "a harbour drawl", "a clipped Brightstone accent", "a rasping whisper",
         "a booming laugh", "a nervous stammer", "a sing-song lilt", "a flat, bored tone", "a hoarse smoker's voice"]
VICES = ["gambling", "drink", "the pipe", "faith", "pleasure", "obligation", "luxury", "weird rituals"]

LOC_A = ["Crooked", "Drowned", "Lantern", "Salt", "Gilded", "Rotten", "Silent", "Copper", "Weeping", "Iron", "Velvet",
         "Black", "Sunken", "Painted", "Hollow", "Burnt", "Tallow", "Blue", "Bitter", "Glass"]
LOC_B = ["Kettle", "Steps", "Arch", "Cistern", "Eel", "Bellhouse", "Wharf", "Lantern", "Rope", "Cellar", "Gallery",
         "Mill", "Stair", "Bridge", "Gate", "Yard", "Chapel", "Market", "Tower", "Baths"]
LOC_KIND = ["tavern", "warehouse", "chapel", "bathhouse", "gambling den", "boarding house", "workshop", "bridge",
            "market hall", "cistern", "salon", "pawnshop", "dockside shed", "teahouse", "printing house"]

ITEM_MAT = ["Brass", "Glass", "Bone", "Silver", "Lead", "Pearl", "Iron", "Amber", "Jade", "Copper", "Obsidian", "Ivory"]
ITEM_OBJ = ["Key", "Compass", "Lantern", "Bell", "Ledger", "Locket", "Mask", "Dagger", "Hourglass", "Seal", "Mirror",
            "Crown", "Flute", "Scale", "Spyglass"]
ITEM_PROP = ["hums when a ghost is near", "never runs out of oil", "shows the face of the last person who died holding it",
             "opens any lock on the old canal bridges", "is worth 12 coin to the right collector",
             "keeps the bearer dry in any rain", "whispers numbers at midnight", "is warm to the touch, always",
             "was used in a Crowfeather wedding rite", "carries a curse of bad luck at cards"]

WEATHER = ["Rain needles down off the harbour", "A greasy fog rolls up the canals", "The sky is the colour of old pewter",
           "Sleet rattles against the shutters", "The lightning towers crackle and the streets smell of ozone",
           "It is a rare dry night, cold enough to see your breath", "Ash falls from the refinery stacks like grey snow",
           "Wind off the Void Sea pushes the gondolas against their moorings"]
OPENERS = ["You arrive at {loc} a little after the second bell.", "{loc} is busier than you expected tonight.",
           "The door of {loc} sticks, then gives with a groan.", "You take the long way round to {loc}, avoiding the Watch.",
           "By the time you reach {loc}, the lamplighters have finished their rounds.",
           "{loc} smells of tar, fish-oil and old smoke."]
ACTIONS = {
    "prowl": ["I keep to the shadows along the wall", "I go over the rooftops instead", "I slip in behind a delivery cart"],
    "sway": ["I lean on the bar and smile", "I tell them we're old friends of the family", "I flatter them shamelessly"],
    "study": ["I look over the ledgers", "I check the room for anything out of place", "I read the body language at the table"],
    "tinker": ["I pick the lock", "I rig the hinge so it won't squeak", "I jam the bell-pull with a wedge"],
    "consort": ["I buy a round and ask around", "I find whoever runs the dice table and chat", "I talk shop with the dockers"],
    "finesse": ["I lift the key off the hook", "I palm the letter", "I swap the vials while they're distracted"],
    "skirmish": ["I put my shoulder into him", "I draw and keep them back", "I go for the knife hand"],
    "attune": ["Ilaria listens for the ghost", "I open my senses to the echoes here", "I touch the mirror and reach through"],
    "hunt": ["I follow them at a distance", "I track the cart's wheel ruts", "I watch the doorway from across the canal"],
    "command": ["I tell them to drop it, now", "I bark orders like a Watch sergeant", "I stare him down"],
}
RESULTS = {"6": ["It works cleanly.", "Perfect. Nobody notices a thing.", "You get exactly what you wanted."],
           "45": ["It works, but there's a cost.", "You get it, though someone glances your way.", "Partial: you're in, but the clock ticks."],
           "13": ["It goes wrong.", "A shout goes up.", "You fumble, and things get worse."]}
SMALLTALK = ["Can't say I've seen weather like this since the flood year.", "You want something, or you just here to drip on my floor?",
             "Business is slow. Everybody's scared of the Ashen Hand this month.", "The eel prices are a crime, I tell you.",
             "My cousin says the Leaden Gate burned forty bodies last week.", "Don't touch that. Just... don't.",
             "If you're buying, I'm talking. If not, the door's behind you.", "I hear the Gondoliers are angry about the new toll.",
             "Bad luck to whistle near the water, you know that.", "You look like you haven't slept in a week."]
PLAYER_BANTER = ["Ash rolls her eyes.", "Ilaria makes a note in her little book.", "Ash checks the exits, out of habit.",
                 "Ilaria sniffs the air. 'Someone has been brewing something foul.'", "Ash flips a coin across her knuckles.",
                 "Ilaria adjusts her spectacles.", "(OOC: wait, what time is it in-game?) GM: Near midnight.",
                 "(OOC: I'm marking that as a desperate roll.) GM: Yes, take the xp."]
RUMOR_SUBJ = ["a leviathan blood shipment", "a ghost in the Bellhouse", "a new toll on the Ninth Bridge",
              "a duel at the Glass Choir", "a fire in the Saltpeter yards", "a missing Crowfeather heir",
              "the Ninefold Bank calling in loans", "a plague ship in quarantine", "a war between the Rustmen and the dockers"]
