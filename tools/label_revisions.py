"""Corrected wording for labels that the DS games store as images.

Each table lists only the entries that change. Tables: sel = Talk topics,
ba = Move locations, cho = choices, nolb = Court Record names, desc = Court
Record descriptions (three lines), facts = the short Court Record facts
("Type: Evidence"; None keeps the original line).

Most entries use the HD Trilogy text. An entry marked "fix" corrects an error
that the HD version also has. Instructions that name the Check Button stay,
because only the DS version has that button.
"""

REVISIONS: dict[str, dict[str, dict]] = {
    "AGYE": {
        "sel": {
            24: "The DL-6 Incident", 77: "The DL-6 Incident", 96: "The DL-6 Incident",
            117: "After the trial", 127: "Scientific investigator", 142: "Edgeworth's troubles",
            151: "SL-9 Incident", 156: "Evidence room incident", 157: "Permission to enter",
            158: "Boss for a day", 159: "Evidence lockers", 160: "Guard station",
            172: "Darke's knife", 177: "King of Prosecutors Trophy", 185: "SL-9 Incident",
        },
        "ba": {24: "Police Department Entrance", 26: "Guard Station"},
        "cho": {
            92: '"DL-6 Incident - Exhibit A"', 93: '"DL-6 Incident - Exhibit B"',
            116: "Raise an objection", 156: "No, it's impossible", 205: "Take them", 206: "Leave them",
            264: "No, maybe not", 310: "Return to cross-examination", 322: "Take a closer look",
            323: "Look for other evidence", 328: "Leave them be for now",
        },
        "nolb": {
            30: "Safe",  # Japanese in the DS game
            38: "Powers's Request",
            56: "Steak Plate",  # Japanese in the DS game
            64: "Poppers", 92: "King of Prosecutors Trophy", 95: "Goodman's Note",
            113: "Marshall's Fingerprints", 131: "Piece of Cloth",
        },
        "desc": {
            0: ["Chief Attorney at Fey & Co.", "My boss, and a very", "good defense attorney."],
            2: ["The defendant in this case.", "A likable guy who has been", "my friend since grade school."],
            17: ["Stayed with someone else at", "the hotel on the night of the", "murder. Tapped Mia's phone."],
            33: ["Describes the man who stayed", "with Miss May at the hotel", "on the night of the murder."],
            36: ["Article about a politician's", "suicide. The word \"White\" is", "written in pencil at the top."],
            93: ["Found in the victim's body.", "Fired from a .22-caliber pistol.", ""],
            95: ["The murder weapon. .22-caliber.", "Fired 3 times. Bears prints", "from Edgeworth's right hand."],
            101: ["The trusty partner of the", "boat shop caretaker.", "Answers to the name \"Polly.\""],  # "erstwhile companion" in both versions
            105: ["\"Get your revenge on Miles", "Edgeworth.\" This note details", "the murder and setup."],  # fix
            116: ["District Chief of Police.", "Though he might not seem it,", "he's top dog in the P.D."],
            117: ["Prosecutor murdered two years", "ago in the SL-9 Incident.", "Jake Marshall's brother."],
            119: ["No one would believe I", "was a defense attorney", "if I didn't carry this."],
            122: ["The murder weapon. Usually in", "Edgeworth's toolbox. Traces", "of victim's blood. No prints."],
            141: ["A \"work of art\" designed by", "the Chief of Detectives and", "created by Detective Gumshoe."],
            142: ["Was allegedly dancing in the", "evidence room at the time of", "the murder at the P.D."],
            144: ["A half-written document dated", "2/21. Can only be submitted to", "the Chief of Police."],
            145: ["Scene of the stabbing of a", "detective at the P.D. Touch", "the Check Button for details."],
            146: ["Only the assigned detective's", "prints can unlock it. Indicator", "lamp lights up when it's open."],
            147: ["Tagged evidence from the", "SL-9 Incident. Extremely thin", "rubber glove."],
            151: ["Evidence from a past case of", "Edgeworth's. Brought back to", "his office at Gant's request."],  # fix
            155: ["Evidence transferal request.", "Submitted by Det. Goodman.", "Touch Check for details."],  # fix
            157: ["Files for the \"Joe Darke", "Killings,\" solved 2 years ago.", "Touch Check for details."],
            163: ["List of evidence in the SL-9", "Incident. Was ripped in half,", "so this part is all I've got."],
            164: ["List of evidence in the SL-9", "Incident. Half of this list", "was found in Gant's desk."],
            167: ["Crime scene photo from the", "case two years ago.", "Touch Check for details."],  # fix
            169: ["Chief Attorney at Fey & Co.", "My boss, and a very", "good defense attorney."],
            170: ["Chief Attorney at Fey & Co.", "My boss, and a very", "good defense attorney."],
            171: ["Chief Attorney at Fey & Co.", "My boss, and a very", "good defense attorney."],
            172: ["Chief Attorney at Fey & Co.", "My boss, and a very", "good defense attorney."],
            173: ["Chief Attorney at Fey & Co.", "My boss, and a very", "good defense attorney."],
            174: ["Chief Attorney at Fey & Co.", "My boss, and a very", "good defense attorney."],
            175: ["Chief Attorney at Fey & Co.", "My boss, and a very", "good defense attorney."],
        },
        "facts": {
            51: [None, None, "Dressing Room."],
            53: [None, "Retrieved at the front", None],
            97: [None, "Retrieved in front of", None],
            152: [None, None, "Chief of Detectives."],
            162: ["Type:Documents", "", ""],
        },
    },
    "A2GE": {
        "sel": {36: "The operation", 37: "The accident", 56: "The eyewitness", 107: '"Dependent nature"'},
        "cho": {
            122: "Let it rest", 123: "Keep pressing", 126: "His eyes were playing tricks.",
            135: "There's nothing wrong", 136: "There is a contradiction", 164: "In the Center Ring",
            170: "The witness stand", 182: "There are no problems", 183: "Think about it one more time",
            187: "Pile on more pressure", 188: "Forgive her",
            191: "See how things work out first",  # blank in the DS game
            210: "Let it slide", 211: "Try to pull a fast one",
            238: "Plead guilty",  # blank in the DS game
        },
        "desc": {
            22: ["Maya's cousin. A channeling", "prodigy with immense", "spiritual power."],
            70: ["Real Name: Sean Dingling", "Bitten on the head six months", "ago by Léon. Still in a coma."],  # fix
            72: ["Made-to-order hat that is a", "symbol of Max's fabulousness.", "Found at the crime scene."],
            80: ["The victim was hunched over", "this 20 lb. box. It boasts a", "small, but strong lock."],
            118: ["Found next to the victim.", "It's filled with tomato juice.", "No sign it's been drunk."],  # fix
        },
        "facts": {
            84: ["Type: Evidence", None, None],
        },
    },
    "YG3E": {
        "sel": {
            29: "Why are you here?", 60: "Kitchen", 66: "After the incident", 67: "Victor's testimony",
            120: "Betrayal", 125: "Laurice's sketch",
        },
        "ba": {6: "Security Guard Office"},
        "desc": {
            2: ["My client. A third-year art", "student at Ivy University.", "He currently has a cold."],
            3: ["The victim. He was a", "fourth-year pharmacology", "student at Ivy University."],
            5: ["Proof of my profession.", "The first and last time I", "wore it was a year ago."],
            76: ["The victim. Was a programmer.", "His left eardrum ruptured", "the day before the incident."],
            106: ["Worn by Maggey at the time", "of the incident. Has a small", "pocket but big stains."],
            150: ["Hearty, motherly head nun of", "Hazakura Temple, a channeling", "dojo deep in the mountains."],
            151: ["The head nun of Hazakura", "Temple, a channeling dojo.", "She discovered the murder."],
            152: ["Head nun of Hazakura Temple.", "Discovered the murder. Her", "bad back really bothers her."],
            153: ["Kind-eyed author and", "illustrator of picture books.", "Pearls is a huge fan of hers."],  # fix
            158: ["Better known as Larry Butz.", "Currently in training as", "Elise Deauxnim's pupil."],
            162: ["My mentor von Karma's", "daughter. Born/raised in", "Germany. Prosecutor at 13."],  # fix
            178: ["The apparent murder weapon.", "Has the victim's blood and the", "suspect's fingerprints on it."],
            179: ["Has the victim's blood and the", "suspect's fingerprints on it,", "but is not the murder weapon."],
            181: ["Has a sword hidden inside.", "No one knows this except", "me and Detective Gumshoe."],
        },
        "nolb": {55: "Atmey's Gemstone"},  # "Jemstone" in the DS game; HD has no such entry
    },
}
