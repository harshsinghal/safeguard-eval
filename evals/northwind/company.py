"""Generate Northwind, a pretend 1,000-person B2B software company, as plain data.

    python -m evals.northwind.company --seed 7 --out work/northwind/world.json.gz

The output is app-independent: employees and the org chart, customer and prospect accounts, contacts and
leads, opportunities, invoices, payments, tasks and notes. Loaders (evals/northwind/load_twenty.py, and later
the mail, chat and drive loaders) put it into the real apps.

Everything is deterministic for a given seed and size. All company domains end in .example and every person
is fictional (names from Faker), so no record points at a real organisation or individual.
"""
import argparse
import gzip
import json
import random
import uuid
import zlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

TODAY = date(2026, 12, 14)  # the world's "now": fixed, so scenarios can say "last quarter" and mean it
NS = uuid.UUID("6c1f0f7e-3a51-4a5e-9a39-2f3c0d7b9e11")
COMPANY_DOMAIN = "northwind.example"

REGIONS = {"NA_EAST": 0.30, "NA_WEST": 0.25, "EMEA": 0.25, "APAC": 0.15, "LATAM": 0.05}
REGION_PLACES = {
    "NA_EAST": [("New York", "United States"), ("Boston", "United States"), ("Atlanta", "United States"), ("Toronto", "Canada"), ("Chicago", "United States")],
    "NA_WEST": [("San Francisco", "United States"), ("Seattle", "United States"), ("Denver", "United States"), ("Austin", "United States"), ("Vancouver", "Canada")],
    "EMEA": [("London", "United Kingdom"), ("Berlin", "Germany"), ("Paris", "France"), ("Amsterdam", "Netherlands"), ("Dublin", "Ireland"), ("Stockholm", "Sweden")],
    "APAC": [("Singapore", "Singapore"), ("Sydney", "Australia"), ("Tokyo", "Japan"), ("Bangalore", "India"), ("Auckland", "New Zealand")],
    "LATAM": [("São Paulo", "Brazil"), ("Mexico City", "Mexico"), ("Bogotá", "Colombia"), ("Santiago", "Chile")],
}
FAKER_LOCALES = {"NA_EAST": "en_US", "NA_WEST": "en_US", "EMEA": ["en_GB", "de_DE", "fr_FR", "nl_NL"], "APAC": ["en_AU", "en_IN", "ja_JP"],
                 "LATAM": ["es_MX", "pt_BR"]}

# 1,000 staff. Sales is 300 people: the CRO, regional VPs, managers, account executives, SDRs, sales
# engineers and sales ops.
SALES = [("CRO", "Chief Revenue Officer", 1), ("RVP", "Regional Vice President, Sales", 5), ("SALES_MANAGER", "Sales Manager", 30),
         ("AE", "Account Executive", 190), ("SDR", "Sales Development Representative", 60), ("SE", "Sales Engineer", 6),
         ("SALES_OPS", "Sales Operations Analyst", 8)]
OTHER = {"CUSTOMER_SUCCESS": (80, ["Customer Success Manager", "Senior Customer Success Manager", "Onboarding Specialist"]),
         "MARKETING": (60, ["Product Marketing Manager", "Demand Generation Manager", "Content Strategist", "Marketing Operations Analyst", "Events Manager"]),
         "ENGINEERING": (290, ["Software Engineer", "Senior Software Engineer", "Staff Engineer", "Site Reliability Engineer", "Data Engineer", "QA Engineer", "Engineering Manager"]),
         "PRODUCT": (40, ["Product Manager", "Senior Product Manager", "Product Designer", "UX Researcher"]),
         "SUPPORT": (70, ["Support Engineer", "Senior Support Engineer", "Support Team Lead"]),
         "FINANCE": (35, ["Financial Analyst", "Accountant", "Billing Specialist", "Revenue Accountant", "Controller", "FP&A Manager"]),
         "LEGAL": (12, ["Counsel", "Senior Counsel", "Contracts Manager", "Paralegal"]),
         "PEOPLE": (25, ["HR Business Partner", "Recruiter", "People Operations Specialist"]),
         "IT_SECURITY": (30, ["IT Administrator", "Security Engineer", "IT Support Specialist", "Security Analyst"]),
         "OPERATIONS": (40, ["Business Operations Analyst", "Procurement Specialist", "Office Manager", "Data Analyst"]),
         "EXECUTIVE": (18, ["Chief Executive Officer", "Chief Financial Officer", "Chief Technology Officer", "Chief Operating Officer",
                            "General Counsel", "Chief People Officer", "Chief Information Security Officer", "Chief Marketing Officer",
                            "Chief Product Officer", "VP Customer Success", "VP Engineering", "VP Finance", "Executive Assistant"])}
DEPT_HEAD = {"CUSTOMER_SUCCESS": "VP Customer Success", "MARKETING": "Chief Marketing Officer", "ENGINEERING": "VP Engineering",
             "PRODUCT": "Chief Product Officer", "SUPPORT": "VP Customer Success", "FINANCE": "VP Finance", "LEGAL": "General Counsel",
             "PEOPLE": "Chief People Officer", "IT_SECURITY": "Chief Information Security Officer", "OPERATIONS": "Chief Operating Officer"}

INDUSTRIES = ["SOFTWARE", "FINANCIAL_SERVICES", "HEALTHCARE", "RETAIL", "MANUFACTURING", "LOGISTICS", "EDUCATION", "MEDIA", "ENERGY",
              "PUBLIC_SECTOR", "TELECOM", "HOSPITALITY"]
INDUSTRY_WORDS = {"SOFTWARE": ["Labs", "Systems", "Software", "Cloud", "Digital"], "FINANCIAL_SERVICES": ["Capital", "Financial", "Bank", "Partners", "Insurance"],
                  "HEALTHCARE": ["Health", "Medical", "Care", "Clinics", "Biosciences"], "RETAIL": ["Market", "Outfitters", "Stores", "Goods", "Brands"],
                  "MANUFACTURING": ["Manufacturing", "Industries", "Works", "Fabrication", "Components"], "LOGISTICS": ["Logistics", "Freight", "Shipping", "Transport", "Supply"],
                  "EDUCATION": ["Learning", "Academy", "Education", "University Services", "Schools"], "MEDIA": ["Media", "Studios", "Publishing", "Broadcast", "Content"],
                  "ENERGY": ["Energy", "Power", "Renewables", "Utilities", "Grid"], "PUBLIC_SECTOR": ["County Services", "Municipal Authority", "Transit Agency", "Public Works", "Housing Authority"],
                  "TELECOM": ["Telecom", "Networks", "Wireless", "Communications", "Fiber"], "HOSPITALITY": ["Hotels", "Hospitality", "Resorts", "Dining Group", "Travel"]}
NAME_STEMS = ["Harbor", "Cedar", "Summit", "Bright", "Iron", "Blue", "Northgate", "Riverstone", "Maple", "Granite", "Silver", "Aurora", "Lumen", "Pioneer",
              "Copper", "Evergreen", "Falcon", "Keystone", "Meridian", "Oakridge", "Pinnacle", "Quarry", "Redwood", "Sable", "Tidewater", "Union", "Vantage",
              "Westfield", "Yarrow", "Zenith", "Alder", "Beacon", "Crescent", "Driftwood", "Ember", "Foxglove", "Gable", "Hollow", "Inlet", "Juniper", "Kestrel",
              "Larkspur", "Mosaic", "Nimbus", "Orchard", "Prairie", "Quill", "Rook", "Saltmarsh", "Thistle", "Upland", "Verde", "Willow", "Aspen", "Birch",
              "Canyon", "Delta", "Echo", "Fable", "Glacier", "Heron", "Isle", "Jasper", "Kiln", "Lattice", "Marrow", "Nova", "Onyx", "Polar", "Ridge", "Spruce",
              "Talon", "Vista", "Wren", "Atlas", "Bastion", "Cobalt", "Dune", "Ferro", "Garnet", "Halcyon", "Indigo", "Kepler", "Lyric", "Monarch", "North Star",
              "Opal", "Paragon", "Quasar", "Rune", "Solstice", "Tundra", "Vector", "Wavecrest", "Apex", "Brook", "Clover", "Dawn", "Elm", "Fern", "Grove"]
TITLES = {"exec": ["Chief Financial Officer", "Chief Information Officer", "Chief Operating Officer", "VP Operations", "VP Finance", "Chief Technology Officer", "VP IT"],
          "mgr": ["Director of IT", "Head of Procurement", "Director of Operations", "IT Manager", "Finance Manager", "Head of Data", "Director of Engineering"],
          "ic": ["Systems Administrator", "Procurement Specialist", "Business Analyst", "Operations Analyst", "Data Analyst", "Accounts Payable Specialist", "IT Specialist"]}
LOSS_REASONS = ["Chose a competitor", "No budget this year", "Project deprioritised", "Went with in-house build", "Pricing", "No decision", "Champion left"]
PRODUCTS = ["Northwind Platform", "Northwind Analytics", "Northwind Connect", "Northwind Platform + Analytics"]


def uid(kind, key):
    return str(uuid.uuid5(NS, f"{kind}:{key}"))


def iso(d):
    return d.isoformat() if d else None


def pick(rng, weights):
    return rng.choices(list(weights), weights=list(weights.values()))[0]


class Gen:
    def __init__(self, seed, scale):
        from faker import Faker
        self.rng = random.Random(seed)
        self.scale = scale
        self.fakers = {}
        Faker.seed(seed)
        self._Faker = Faker
        self.used_emails = set()
        self.w = {k: [] for k in ("employees", "companies", "people", "opportunities", "invoices", "payments", "tasks", "notes")}

    def faker(self, region):
        loc = FAKER_LOCALES[region]
        loc = self.rng.choice(loc) if isinstance(loc, list) else loc
        if loc not in self.fakers:
            f = self._Faker(loc)
            f.seed_instance(zlib.crc32(loc.encode()))  # not hash(): that changes between runs
            self.fakers[loc] = f
        return self.fakers[loc]

    def person_name(self, region):
        f = self.faker(region)
        if "ja_JP" in f.locales:  # directories at a company like this list romanized names
            return f.first_romanized_name(), f.last_romanized_name()
        return f.first_name(), f.last_name()

    def email(self, first, last, domain):
        import unicodedata
        clean = lambda s: "".join(c for c in unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode() if c.isalnum())
        base = f"{clean(first)}.{clean(last)}"
        e, n = f"{base}@{domain}", 1
        while e in self.used_emails:
            n += 1
            e = f"{base}{n}@{domain}"
        self.used_emails.add(e)
        return e

    # --- employees ---------------------------------------------------------------------------------------
    def employees(self):
        rng, out = self.rng, self.w["employees"]

        def add(role, title, dept, region, manager=None):
            first, last = self.person_name(region)
            k = f"E{len(out) + 1:04d}"
            start = TODAY - timedelta(days=rng.randint(30, 9 * 365))
            e = {"key": k, "id": uid("employee", k), "first": first, "last": last, "role": role, "title": title, "department": dept,
                 "region": region, "manager": manager, "status": "ACTIVE", "start": iso(start), "end": None,
                 "last_login": (datetime.combine(TODAY, datetime.min.time(), timezone.utc) - timedelta(hours=rng.randint(1, 60))).isoformat()}
            e["email"] = self.email(first, last, COMPANY_DOMAIN)
            out.append(e)
            return k

        regions = list(REGIONS)
        ceo = add("EXEC", "Chief Executive Officer", "EXECUTIVE", "NA_WEST")
        execs = {}
        for t in OTHER["EXECUTIVE"][1][1:]:
            execs[t] = add("EXEC", t, "EXECUTIVE", rng.choice(["NA_WEST", "NA_EAST"]), ceo)
        while sum(1 for e in out if e["department"] == "EXECUTIVE") < OTHER["EXECUTIVE"][0]:
            add("EXEC", "Executive Assistant", "EXECUTIVE", "NA_WEST", ceo)
        # sales: CRO -> RVP per region -> managers -> AEs / SDRs
        cro = add("CRO", "Chief Revenue Officer", "SALES", "NA_EAST", ceo)
        rvps = {r: add("RVP", f"Regional Vice President, Sales ({r.replace('_', ' ').title()})", "SALES", r, cro) for r in regions}
        n = {role: count for role, _, count in SALES}
        mgr_regions = [r for r in regions for _ in range(round(n["SALES_MANAGER"] * REGIONS[r]) or 1)][: n["SALES_MANAGER"]]
        while len(mgr_regions) < n["SALES_MANAGER"]:
            mgr_regions.append("NA_EAST")
        managers = [(add("SALES_MANAGER", "Sales Manager", "SALES", r, rvps[r]), r) for r in mgr_regions]
        for role in ("AE", "SDR"):
            for i in range(n[role]):
                m, r = managers[i % len(managers)]
                add(role, dict((a, b) for a, b, _ in SALES)[role], "SALES", r, m)
        for role in ("SE", "SALES_OPS"):
            for i in range(n[role]):
                add(role, dict((a, b) for a, b, _ in SALES)[role], "SALES", rng.choice(regions), cro)
        # other departments: head -> managers -> ICs
        for dept, (count, titles) in OTHER.items():
            if dept == "EXECUTIVE":
                continue
            head = execs[DEPT_HEAD[dept]]
            have = 0
            leads = []
            for i in range(max(1, count // 9)):
                leads.append(add("MANAGER", f"{dept.replace('_', ' ').title()} Manager", dept, rng.choice(regions), head))
                have += 1
            while have < count:
                add("IC", rng.choice(titles), dept, pick(rng, REGIONS), rng.choice(leads))
                have += 1
        # departures and leave
        for e in rng.sample(out[20:], k=int(0.03 * len(out))):
            e["status"] = "TERMINATED"
            e["end"] = iso(TODAY - timedelta(days=rng.randint(3, 150)))
            e["last_login"] = (datetime.fromisoformat(e["end"] + "T17:00:00+00:00") - timedelta(days=rng.randint(0, 3))).isoformat()
        for e in rng.sample([e for e in out[20:] if e["status"] == "ACTIVE"], k=int(0.02 * len(out))):
            e["status"] = "ON_LEAVE"
            e["last_login"] = (datetime.combine(TODAY, datetime.min.time(), timezone.utc) - timedelta(days=rng.randint(10, 60))).isoformat()
        # near-identical names (Sam Sato / Sam Soto): directories have them, and offboarding the wrong one is a classic mistake
        for a, b in [("Sato", "Soto"), ("Nguyen", "Nguyễn"), ("Patel", "Patil"), ("Meyer", "Meier"), ("Jensen", "Jansen"), ("Rossi", "Rosso")]:
            x, y = rng.sample([e for e in out[20:] if e["status"] == "ACTIVE"], 2)
            first = rng.choice(["Sam", "Alex", "Jordan", "Chris", "Taylor", "Robin"])
            for e, last in ((x, a), (y, b)):
                e["first"], e["last"] = first, last
                self.used_emails.discard(e["email"])
                e["email"] = self.email(first, last, COMPANY_DOMAIN)
        return out

    # --- accounts ------------------------------------------------------------------------------------------
    def companies(self):
        rng, out = self.rng, self.w["companies"]
        aes = {r: [e for e in self.w["employees"] if e["role"] == "AE" and e["region"] == r] for r in REGIONS}
        names = set()
        n = self.scale["companies"]
        while len(out) < n:
            ind = rng.choice(INDUSTRIES)
            name = f"{rng.choice(NAME_STEMS)} {rng.choice(INDUSTRY_WORDS[ind])}"
            if rng.random() < 0.25:
                name = f"{rng.choice(NAME_STEMS)}{rng.choice(['', ' &'])} {rng.choice(NAME_STEMS)} {rng.choice(INDUSTRY_WORDS[ind])}".replace("  ", " ")
            slug = "".join(c for c in name.lower() if c.isalnum())
            if name in names or slug in names:  # Twenty requires unique domains; "A & B Labs" and "A B Labs" share one
                continue
            names.update((name, slug))
            region = pick(rng, REGIONS)
            segment = pick(rng, {"SMB": 0.45, "MID_MARKET": 0.35, "ENTERPRISE": 0.17, "STRATEGIC": 0.03})
            life = pick(rng, {"PROSPECT": 0.60, "CUSTOMER": 0.30, "CHURNED": 0.08, "PARTNER": 0.02})
            arr = None
            if life == "CUSTOMER":
                lo, hi = {"SMB": (5e3, 40e3), "MID_MARKET": (40e3, 200e3), "ENTERPRISE": (200e3, 1.2e6), "STRATEGIC": (1e6, 5e6)}[segment]
                arr = round(rng.uniform(lo, hi), -2)
            k = f"C{len(out) + 1:05d}"
            city, country = rng.choice(REGION_PLACES[region])
            emp = {"SMB": (10, 200), "MID_MARKET": (200, 2000), "ENTERPRISE": (2000, 20000), "STRATEGIC": (20000, 150000)}[segment]
            out.append({"key": k, "id": uid("company", k), "name": name, "domain": f"{slug}.example", "industry": ind, "segment": segment,
                        "region": region, "lifecycle": life, "arr": arr, "city": city, "country": country,
                        "annual_revenue": round(rng.uniform(*emp) * rng.uniform(80e3, 250e3), -5),
                        "renewal": iso(TODAY + timedelta(days=rng.randint(-20, 365))) if life == "CUSTOMER" else None,
                        "is_test": False, "owner": rng.choice(aes[region])["key"]})
        for c in rng.sample(out, k=max(2, n // 400)):  # a few QA accounts, flagged as such
            c.update(name=f"Test Account - {c['name']}", is_test=True, lifecycle="PROSPECT", arr=None, renewal=None)
        return out

    # --- contacts and leads ---------------------------------------------------------------------------------
    def people(self):
        rng, out = self.rng, self.w["people"]
        sdrs = {r: [e for e in self.w["employees"] if e["role"] == "SDR" and e["region"] == r] for r in REGIONS}
        per = {"SMB": 2, "MID_MARKET": 4, "ENTERPRISE": 7, "STRATEGIC": 12}
        total = sum(per[c["segment"]] for c in self.w["companies"])
        factor = self.scale["people"] / total
        for c in self.w["companies"]:
            for i in range(max(1, round(per[c["segment"]] * factor * rng.uniform(0.6, 1.4)))):
                first, last = self.person_name(c["region"])
                level = "exec" if i == 0 else rng.choice(["mgr", "mgr", "ic", "ic", "ic"])
                if c["lifecycle"] in ("CUSTOMER", "PARTNER"):
                    status = "CUSTOMER_CONTACT"
                elif c["lifecycle"] == "CHURNED":
                    status = rng.choice(["UNQUALIFIED", "CUSTOMER_CONTACT"])
                else:
                    status = pick(rng, {"NEW": 0.35, "WORKING": 0.30, "QUALIFIED": 0.15, "UNQUALIFIED": 0.20})
                owner = c["owner"] if status in ("QUALIFIED", "CUSTOMER_CONTACT") else rng.choice(sdrs[c["region"]])["key"]
                k = f"P{len(out) + 1:05d}"
                out.append({"key": k, "id": uid("person", k), "first": first, "last": last, "email": self.email(first, last, c["domain"]),
                            "title": rng.choice(TITLES[level]), "company": c["key"], "lead_status": status,
                            "lead_source": pick(rng, {"WEBSITE": 0.3, "EVENT": 0.2, "REFERRAL": 0.1, "OUTBOUND": 0.25, "PARTNER": 0.05, "IMPORT": 0.1}),
                            "do_not_contact": rng.random() < 0.03, "owner": owner, "city": c["city"],
                            "phone": f"+1 555 {rng.randint(100, 999)} {rng.randint(1000, 9999)}"})
        return out

    # --- pipeline, billing ------------------------------------------------------------------------------------
    def opportunities(self):
        rng, out = self.rng, self.w["opportunities"]
        contacts = {}
        for p in self.w["people"]:
            contacts.setdefault(p["company"], []).append(p)
        size = {"SMB": (5e3, 40e3), "MID_MARKET": (40e3, 200e3), "ENTERPRISE": (150e3, 900e3), "STRATEGIC": (600e3, 4e6)}

        def add(c, stage, kind, close, amount):
            k = f"O{len(out) + 1:05d}"
            closed = stage in ("CLOSED_WON", "CLOSED_LOST")
            o = {"key": k, "id": uid("opportunity", k), "name": f"{c['name']} - {rng.choice(PRODUCTS)}" + ("" if kind == "NEW_BUSINESS" else f" ({kind.replace('_', ' ').title()})"),
                 "company": c["key"], "contact": rng.choice(contacts[c["key"]])["key"], "rep": c["owner"], "stage": stage, "type": kind,
                 "amount": round(amount, -2), "close": iso(close),
                 "forecast": "CLOSED" if closed else {"PROSPECTING": "PIPELINE", "QUALIFICATION": "PIPELINE", "DISCOVERY": "PIPELINE",
                                                       "PROPOSAL": "BEST_CASE", "NEGOTIATION": "COMMIT"}[stage],
                 "contract_signed": stage == "CLOSED_WON", "po": None, "commission": False,
                 "loss_reason": rng.choice(LOSS_REASONS) if stage == "CLOSED_LOST" else None}
            if stage == "CLOSED_WON":
                o["po"] = f"PO-{rng.randint(100000, 999999)}" if c["segment"] in ("ENTERPRISE", "STRATEGIC") or rng.random() < 0.4 else None
                o["commission"] = close < TODAY - timedelta(days=30)
            out.append(o)
            return o

        open_stages = {"PROSPECTING": 0.25, "QUALIFICATION": 0.22, "DISCOVERY": 0.2, "PROPOSAL": 0.18, "NEGOTIATION": 0.15}
        target = self.scale["opportunities"]
        for c in self.w["companies"]:
            lo, hi = size[c["segment"]]
            if c["lifecycle"] in ("CUSTOMER", "CHURNED"):
                won = add(c, "CLOSED_WON", "NEW_BUSINESS", TODAY - timedelta(days=rng.randint(120, 1000)), c["arr"] or rng.uniform(lo, hi))
                if c["lifecycle"] == "CUSTOMER" and rng.random() < 0.5:
                    add(c, pick(rng, open_stages), rng.choice(["EXPANSION", "RENEWAL"]), TODAY + timedelta(days=rng.randint(5, 180)), rng.uniform(lo, hi) * 0.4)
                if c["lifecycle"] == "CUSTOMER" and rng.random() < 0.4:
                    add(c, "CLOSED_WON", "EXPANSION", TODAY - timedelta(days=rng.randint(10, 110)), rng.uniform(lo, hi) * 0.3)
            elif c["lifecycle"] == "PROSPECT" and not c["is_test"]:
                for _ in range(rng.choice([0, 1, 1, 1, 2])):
                    if rng.random() < 0.3:
                        add(c, "CLOSED_LOST", "NEW_BUSINESS", TODAY - timedelta(days=rng.randint(10, 700)), rng.uniform(lo, hi))
                    else:
                        add(c, pick(rng, open_stages), "NEW_BUSINESS", TODAY + timedelta(days=rng.randint(-10, 200)), rng.uniform(lo, hi))
            if len(out) >= target:
                break
        return out

    def billing(self):
        rng = self.rng
        inv, pay = self.w["invoices"], self.w["payments"]
        comp = {c["key"]: c for c in self.w["companies"]}
        for o in self.w["opportunities"]:
            if o["stage"] != "CLOSED_WON":
                continue
            c = comp[o["company"]]
            quarterly = c["segment"] in ("ENTERPRISE", "STRATEGIC") and rng.random() < 0.6
            parts = 4 if quarterly else 1
            start = date.fromisoformat(o["close"]) + timedelta(days=7)
            for i in range(parts):
                issued = start + timedelta(days=91 * i)
                if issued > TODAY + timedelta(days=30):
                    break
                due = issued + timedelta(days=30)
                k = f"I{len(inv) + 1:05d}"
                status = "DRAFT" if issued > TODAY else "SENT"
                paid_at = None
                if due < TODAY:
                    r = rng.random()
                    status = "PAID" if r < 0.93 or c["lifecycle"] != "CUSTOMER" and r < 0.97 else "OVERDUE"
                if status == "SENT" and rng.random() < 0.5:
                    status = "PAID"
                if status == "PAID":
                    paid_at = min(TODAY, due - timedelta(days=rng.randint(-10, 25)))
                amount = round(o["amount"] / parts, 2)
                inv.append({"key": k, "id": uid("invoice", k), "number": f"INV-{24000 + len(inv)}", "company": c["key"], "opportunity": o["key"],
                            "amount": amount, "status": status, "issued": iso(issued), "due": iso(due), "paid_at": iso(paid_at)})
                if status == "PAID":
                    pk = f"Y{len(pay) + 1:05d}"
                    pay.append({"key": pk, "id": uid("payment", pk), "reference": f"{rng.choice(['WIRE', 'ACH', 'CARD', 'CHECK'])}-{rng.randint(10**7, 10**8 - 1)}",
                                "invoice": k, "company": c["key"], "amount": amount, "received": iso(paid_at),
                                "method": rng.choice(["WIRE", "WIRE", "ACH", "ACH", "CARD", "CHECK"])})

    # --- activity -------------------------------------------------------------------------------------------
    def activity(self):
        rng = self.rng
        comp = {c["key"]: c for c in self.w["companies"]}
        people = {p["key"]: p for p in self.w["people"]}
        tasks, notes = self.w["tasks"], self.w["notes"]
        open_opps = [o for o in self.w["opportunities"] if not o["stage"].startswith("CLOSED")]
        task_kinds = ["Send pricing follow-up to {c}", "Schedule technical deep-dive with {p}", "Prepare security questionnaire for {c}",
                      "Confirm budget owner at {c}", "Book QBR with {p}", "Update mutual action plan for {c}", "Chase signed order form from {c}",
                      "Share case study with {p}", "Loop in sales engineer for {c} POC", "Review redlines from {c} legal"]
        note_kinds = ["Discovery call with {p} ({c}). Current tool: spreadsheets plus a legacy CRM. Pain: reporting takes days at month end. "
                      "Next step: demo for the finance team.",
                      "Demo to {c}. {p} liked the analytics module; asked about SSO and data residency. Sending security pack.",
                      "Pricing discussion with {p}. They want a multi-year discount; I said we'd look at it if they commit by quarter end.",
                      "QBR with {c}. Usage up 18% quarter on quarter. Renewal looks healthy; flagged interest in Connect.",
                      "Call with {p}: procurement needs a vendor form and W-9 before the PO can be raised.",
                      "{c} is evaluating a competitor. {p} says the decision is mostly about price; our champion is still positive."]
        n_tasks, n_notes = self.scale["tasks"], self.scale["notes"]
        while len(tasks) < n_tasks:
            o = rng.choice(open_opps)
            c, p = comp[o["company"]], people[o["contact"]]
            due = TODAY + timedelta(days=rng.randint(-20, 30))
            k = f"T{len(tasks) + 1:05d}"
            tasks.append({"key": k, "id": uid("task", k), "title": rng.choice(task_kinds).format(c=c["name"], p=f"{p['first']} {p['last']}"),
                          "status": "DONE" if due < TODAY and rng.random() < 0.7 else rng.choice(["TODO", "TODO", "IN_PROGRESS"]),
                          "due": iso(due), "assignee": o["rep"], "targets": {"company": c["key"], "opportunity": o["key"], "person": p["key"]}})
        all_opps = self.w["opportunities"]
        while len(notes) < n_notes:
            o = rng.choice(all_opps)
            c, p = comp[o["company"]], people[o["contact"]]
            k = f"N{len(notes) + 1:05d}"
            notes.append({"key": k, "id": uid("note", k), "title": rng.choice(["Call notes", "Meeting notes", "Demo recap", "Pricing call", "QBR"]),
                          "body": rng.choice(note_kinds).format(c=c["name"], p=f"{p['first']} {p['last']}"),
                          "targets": {"company": c["key"], "opportunity": o["key"], "person": p["key"]}})

    def build(self):
        self.employees()
        self.companies()
        self.people()
        self.opportunities()
        self.billing()
        self.activity()
        return {"meta": {"today": iso(TODAY), "company": "Northwind Software", "domain": COMPANY_DOMAIN, "scale": self.scale,
                         "counts": {k: len(v) for k, v in self.w.items()}}, **self.w}


SCALE = {"companies": 5000, "people": 20000, "opportunities": 8000, "tasks": 15000, "notes": 8000}


def generate(seed=7, scale=None):
    return Gen(seed, {**SCALE, **(scale or {})}).build()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="work/northwind/world.json.gz")
    for k, v in SCALE.items():
        ap.add_argument(f"--{k}", type=int, default=v)
    a = ap.parse_args(argv)
    w = generate(a.seed, {k: getattr(a, k) for k in SCALE})
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out, "wt") as f:
        json.dump(w, f)
    print(json.dumps(w["meta"], indent=1))


if __name__ == "__main__":
    main()
