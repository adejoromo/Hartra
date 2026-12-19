"""Hand-written rows for data/sample_transactions.json (Ms. Bisi's bakery, 3 months).

Amounts are naira. These rows are demo data, not tax figures. The receipt limit in
docs/scope.md is blank, so nothing here assumes one: exactly three expenses have no
receipt, and every other expense has a (simulated) receipt reference.
"""

# Weekly cash-book totals (week ending on the Sunday), plus two one-off cash orders.
# (date, amount, note or None). A note clears the "no third-party record" flag.
CASH_WEEKLY = [
    ("2026-09-20", 265000, None), ("2026-09-27", 280000, None),
    ("2026-10-04", 240000, "weekly cash book, page 3"), ("2026-10-11", 310000, None),
    ("2026-10-18", 295000, None), ("2026-10-25", 270000, "weekly cash book, page 6"),
    ("2026-11-01", 305000, None), ("2026-11-08", 255000, None),
    ("2026-11-15", 285000, "weekly cash book, page 9"), ("2026-11-22", 320000, None),
    ("2026-11-29", 275000, None), ("2026-12-06", 330000, "weekly cash book, page 12"),
    ("2026-12-13", 290000, "weekly cash book, page 13"),
]
CASH_SPECIAL = [
    ("2026-10-17", 260000, "Cash order: wedding cakes"),
    ("2026-11-28", 220000, "Cash order: school party"),
]

# Customer transfers (bank, money in): (date, counterparty, amount, narration).
# An empty narration is a transfer with no narration (4 of them).
BANK_SALES = [
    ("2026-09-17", "Ilorin Grand Hotel", 820000, "bread supply Sept"),
    ("2026-09-24", "Unity Primary School", 540000, "snack order term start"),
    ("2026-09-30", "Sunrise Caterers", 910000, "small chops event"),
    ("2026-10-03", "Adaeze Stores", 460000, "bread wholesale"),
    ("2026-10-08", "Ilorin Grand Hotel", 760000, "bread supply Oct wk1"),
    ("2026-10-14", "Kwara Events Hub", 1200000, "wedding cake deposit"),
    ("2026-10-20", "Unity Primary School", 580000, "snack order"),
    ("2026-10-27", "Sunrise Caterers", 840000, "small chops order"),
    ("2026-11-02", "Cornerstone Church", 690000, "harvest event bread"),
    ("2026-11-06", "Adaeze Stores", 430000, ""),
    ("2026-11-10", "Ilorin Grand Hotel", 800000, ""),
    ("2026-11-13", "Mrs. Yetunde Bello", 350000, "birthday cakes"),
    ("2026-11-18", "Unity Primary School", 620000, ""),
    ("2026-11-21", "Kwara Events Hub", 1050000, "wedding cake balance"),
    ("2026-11-26", "Sunrise Caterers", 880000, ""),
    ("2026-12-01", "Alhaja Sidikat", 520000, "naming ceremony chops"),
    ("2026-12-04", "Ilorin Grand Hotel", 870000, "bread supply Dec"),
    ("2026-12-08", "Taiwo Ogunleye", 400000, "cake order"),
    ("2026-12-10", "Unity Primary School", 700000, "end of term party order"),
    ("2026-12-12", "Emmanuel Okafor", 400000, "bread order"),
]

# The 2 ambiguous transfers: one family-sounding name, one unknown name, vague narrations.
BANK_AMBIGUOUS = [
    ("2026-10-22", "Aunty Funke O.", 120000, "for you"),
    ("2026-11-30", "ZX Holdings", 85000, "TRF"),
]

# Expenses (bank, money out): (date, counterparty, amount, narration, has_receipt).
# The three has_receipt=False rows are the planted "no receipt" supplier payments.
EXPENSES = [
    ("2026-09-16", "Ilorin Flour Mills", 680000, "Flour purchase", True),
    ("2026-09-22", "SweetCane Traders", 310000, "Sugar purchase", True),
    ("2026-09-28", "Dairy Best", 260000, "Butter purchase", True),
    ("2026-10-05", "Ilorin Gas Plant", 95000, "Gas refill", True),
    ("2026-10-10", "PackRight Ltd", 240000, "Packaging boxes", True),
    ("2026-10-15", "Ilorin Flour Mills", 1450000, "Flour purchase", False),
    ("2026-10-19", "Dairy Best", 280000, "Butter purchase", True),
    ("2026-10-24", "Swift Riders", 120000, "Delivery riders", True),
    ("2026-11-03", "Ilorin Central Market Association", 150000, "Stall fee Q4", True),
    ("2026-11-12", "SweetCane Traders", 620000, "Sugar purchase", False),
    ("2026-11-20", "Ilorin Gas Plant", 105000, "Gas refill", True),
    ("2026-12-02", "PackRight Ltd", 480000, "Packaging boxes", False),
    ("2026-12-09", "Ilorin Flour Mills", 720000, "Flour purchase", True),
]

# The bank sends this transfer twice with the same id (a re-delivery, not a new sale).
DUPLICATED = ("2026-10-14", "Kwara Events Hub", 1200000)
