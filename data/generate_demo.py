"""SYNTHETIC demo contacts: fintech buyers at the 600 demo accounts from Project 1 (Signal Scoring Engine).
Every person, email and phone number here is made up. Columns starting with _ are hidden truth the
router never reads directly; only the simulated providers and verifier use them.

Usage: python data/generate_demo.py [project1_dir] [out_dir]
"""
import csv, random, sys
from pathlib import Path

random.seed(11)
P1 = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "project1")
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else Path(__file__).parent / "demo")
OUT.mkdir(parents=True, exist_ok=True)

accounts = list(csv.DictReader(open(P1 / "accounts.csv")))
tiers = {r["account_id"]: r["tier"] for r in csv.DictReader(open(P1 / "ranked_accounts.csv"))}

NAMES = {
    "Nigeria": (["Chidi", "Amaka", "Tunde", "Ngozi", "Emeka", "Funmi", "Ifeanyi", "Zainab", "Segun", "Kemi"],
                ["Okafor", "Adeyemi", "Balogun", "Eze", "Okonkwo", "Bello", "Nwosu", "Adebayo"]),
    "Ghana": (["Kwame", "Ama", "Kofi", "Efua", "Yaw", "Akosua"], ["Mensah", "Owusu", "Boateng", "Asante", "Appiah"]),
    "Kenya": (["Wanjiru", "Otieno", "Achieng", "Kamau", "Njeri", "Mwangi"], ["Odhiambo", "Kariuki", "Wambui", "Mutua", "Kiptoo"]),
    "South Africa": (["Thabo", "Lerato", "Sipho", "Naledi", "Pieter", "Zanele"], ["Nkosi", "Dlamini", "van der Merwe", "Mokoena", "Botha"]),
    "UK": (["Oliver", "Amelia", "Harry", "Isla", "George", "Priya"], ["Smith", "Patel", "Jones", "Taylor", "Brown", "Khan"]),
    "US": (["James", "Emily", "Michael", "Sofia", "David", "Aisha"], ["Johnson", "Garcia", "Miller", "Davis", "Chen", "Williams"]),
    "EU": (["Lukas", "Emma", "Mateo", "Sofie", "Jonas", "Clara"], ["Müller", "Rossi", "Dubois", "Jansen", "Novak", "Schmidt"]),
    "LatAm": (["Santiago", "Valentina", "Diego", "Camila", "Lucas", "Mariana"], ["Silva", "Gonzalez", "Rodriguez", "Hernandez", "Costa"]),
}
DIAL = {"Nigeria": "+234", "Ghana": "+233", "Kenya": "+254", "South Africa": "+27", "UK": "+44", "US": "+1", "EU": "+49", "LatAm": "+52"}
TITLES = ["Head of Compliance", "MLRO", "Payments Operations Lead", "VP Growth", "Head of Risk & Fraud",
          "Chief Compliance Officer", "Head of Partnerships", "COO"]

def slug(s):
    return "".join(ch for ch in s.lower().replace("ü", "u").replace(" ", "") if ch.isalnum())

catch_all = {a["domain"]: random.random() < 0.12 for a in accounts}
contacts, i = [], 0
for a in accounts:
    firsts, lasts = NAMES.get(a["hq"], NAMES["US"])
    for _ in range(2):
        i += 1
        f, l = random.choice(firsts), random.choice(lasts)
        dial = DIAL.get(a["hq"], "+1")
        contacts.append({
            "contact_id": f"C{i:05d}", "first_name": f, "last_name": l, "title": random.choice(TITLES),
            "company": a["company"], "domain": a["domain"], "hq": a["hq"], "segment": a["segment"],
            "account_id": a["account_id"], "tier": tiers.get(a["account_id"], "D"),
            "_true_email": f"{slug(f)}.{slug(l)}@{a['domain']}",
            "_true_phone": dial + "".join(str(random.randint(0, 9)) for _ in range(10 if dial in ("+234", "+1", "+52", "+49") else 9)),
            "_visibility": round(min(1.0, random.betavariate(2.2, 1.2) + 0.1), 3),   # some people barely exist online
            "_catch_all": "1" if catch_all[a["domain"]] else "0",
        })
# ~4% duplicates: same person imported again from another list (should cost nothing the second time)
for c in random.sample(contacts, int(len(contacts) * 0.04)):
    i += 1
    contacts.append(dict(c, contact_id=f"C{i:05d}", title=c["title"]))
random.shuffle(contacts)

# Do-not-contact: existing customers' domains + people who unsubscribed
cust = random.sample([a["domain"] for a in accounts], 15)
unsub = [c["_true_email"] for c in random.sample(contacts, 12)]

def dump(name, rows, fields=None):
    with open(OUT / name, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields or list(rows[0].keys())); w.writeheader(); w.writerows(rows)

dump("contacts.csv", contacts)
dump("suppression.csv", [{"value": v, "reason": "existing customer"} for v in cust] + [{"value": v, "reason": "unsubscribed"} for v in unsub])
print(f"{len(contacts)} contacts, {len(cust)} suppressed domains, {len(unsub)} unsubscribed emails -> {OUT}")
