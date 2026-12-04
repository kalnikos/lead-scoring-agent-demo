"""Generate a fresh batch of made-up leads for the demo.

Every batch mixes strong, medium and weak leads, plus the awkward cases the
agent has to handle: a lead already in the list, the same lead twice in the
file, a row with no email, and spam. All emails use .example domains.
"""

from __future__ import annotations

import random

import pandas as pd

FIRST = ["Aisha", "Ben", "Chloe", "Daniel", "Elena", "Femi", "Grace", "Harry", "Isla", "Jamal", "Katie",
         "Leo", "Maya", "Nikos", "Olivia", "Priya", "Rory", "Sana", "Tom", "Una", "Victor", "Yasmin", "Zoe"]
LAST = ["Adams", "Bennett", "Clarke", "Demir", "Evans", "Fraser", "Ghosh", "Hughes", "Iqbal", "Jones",
        "Kaur", "Lewis", "Murphy", "Novak", "Okafor", "Patel", "Quinn", "Reid", "Shah", "Taylor", "Walsh"]
PLACES = ["Northfield", "Riverside", "Oakwood", "Harbour", "Kingsway", "Elmstead", "Brightwater",
          "Highgate", "Westbrook", "Ashford", "Millbank", "Stonebridge"]
TYPES = [("Dental Group", 40, 160), ("Logistics", 30, 250), ("Accountants", 8, 70), ("Builders", 5, 40),
         ("Architects", 6, 45), ("Pharmacy Group", 20, 120), ("Nursery", 10, 35), ("Electrical", 4, 25),
         ("Estate Agents", 10, 90), ("Clinics", 25, 180), ("Studio", 3, 15), ("Hotels", 50, 300)]

HOT = [
    "We'd like a quote for {n} sites, ideally starting next month. Can someone call me?",
    "Budget is approved for Q1. Please send pricing for a team of {size}.",
    "Can we book a demo this week? We need something live by {month}.",
    "What does it cost for {size} staff? We want to start asap.",
]
REFERRAL = [
    "We were referred by a customer of yours and need help with our booking process.",
    "Recommended by a friend at another firm. Could you tell us more?",
]
WARM = [
    "Interested in what you do. Could you send some info?",
    "Looking at options for next year, no rush.",
    "We might need help with this later in the year.",
]
PARTNER = [
    "We build websites for clients and would like to resell your tool. Partnership options?",
    "Are you open to partners or resellers in {place}?",
]
INDIVIDUAL = [
    "Hi, I'm a freelancer, is there a plan for one person?",
    "Is this something I could use for personal projects?",
]
SPAM = ["click here!!!", "free offer", "hello", "WIN NOW"]
MONTHS = ["January", "February", "March", "April", "May", "June"]


def _person(rng: random.Random, used: set[str]) -> tuple[str, str]:
    while True:
        first, last = rng.choice(FIRST), rng.choice(LAST)
        if f"{first} {last}" not in used:
            used.add(f"{first} {last}")
            return first, last


def _lead(rng: random.Random, used: set[str], kind: str) -> dict:
    first, last = _person(rng, used)
    place = rng.choice(PLACES)
    trade, lo, hi = rng.choice(TYPES)
    size = rng.randint(lo, hi)
    company = f"{place} {trade}"
    slug = place.lower() + trade.split()[0].lower()
    fmt = {"n": rng.randint(2, 9), "size": size, "month": rng.choice(MONTHS), "place": place}

    if kind == "individual":
        return {"name": f"{first} {last}", "company": "", "company_size": "",
                "email": f"{first.lower()}.{last.lower()}@mail.example",
                "message": rng.choice(INDIVIDUAL)}
    if kind == "spam":
        return {"name": rng.choice(["Prize team", "Promo", "Info"]), "company": "", "company_size": "",
                "email": f"promo{rng.randint(10, 99)}@deals.example", "message": rng.choice(SPAM)}

    message = {"hot": HOT, "referral": REFERRAL, "warm": WARM, "partner": PARTNER}[kind]
    return {"name": f"{first} {last}", "company": company, "company_size": size,
            "email": f"{first.lower()}@{slug}.example", "message": rng.choice(message).format(**fmt)}


def generate(existing: pd.DataFrame | None = None, n: int = 12, seed: int | None = None) -> pd.DataFrame:
    """A new batch of about `n` made-up leads, shuffled.

    `existing` (the current lead list) is used to add one or two rows that are
    already in the list, so the duplicate check has something to catch.
    """
    rng = random.Random(seed)
    used: set[str] = set()
    kinds = ["hot", "hot", "hot", "referral", "warm", "warm", "partner", "individual", "spam"]
    while len(kinds) < n - 3:
        kinds.append(rng.choice(["hot", "warm", "warm", "referral"]))
    rows = [_lead(rng, used, k) for k in kinds]

    rows.append({**rows[0], "message": "Sending this again in case the first one got lost."})  # repeat in file
    first, last = _person(rng, used)
    rows.append({"name": f"{first} {last}", "company": f"{rng.choice(PLACES)} Haulage", "company_size": 30,
                 "email": "", "message": "Please ring me about prices."})  # no email

    if existing is not None and len(existing):
        for _, old in existing.sample(min(2, len(existing)), random_state=rng.randint(0, 9999)).iterrows():
            rows.append({"name": old["name"], "company": old.get("company", ""),
                         "company_size": old.get("company_size", ""), "email": old["email"],
                         "message": "Following up on my earlier message."})  # already in list

    rng.shuffle(rows)
    return pd.DataFrame(rows, columns=["name", "company", "email", "company_size", "message"])


if __name__ == "__main__":
    print(generate(seed=1).to_string())
