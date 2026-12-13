"""Risk Checker Agent: flags suspicious job indicators (FR-07).

Output is a warning only, never a definitive scam determination.
"""
import re

import llm

DISCLAIMER = ("These are warning signs, not proof. The checker can produce false positives and false "
              "negatives, so always verify the client yourself.")

# (id, pattern, weight, explanation)
RULES = [
    ("upfront_fee", r"\b(registration fee|pay (a |an )?(deposit|fee|security)|you (must|need to) pay|"
                    r"buy (your own )?(equipment|software|laptop)|refundable deposit)\b", 35,
     "Asks the freelancer to pay money upfront. Legitimate clients normally do not."),
    ("off_platform", r"\b(telegram|whatsapp|signal|skype)\b.{0,60}\b(contact|chat|message|interview|continue)\b|"
                     r"\b(contact|chat|message|interview).{0,60}\b(telegram|whatsapp|signal|skype)\b|"
                     r"\boutside (of )?(upwork|fiverr|the platform)\b", 20,
     "Moves the conversation off the platform, which removes payment and dispute protection."),
    ("unrealistic_pay", r"\b(earn|make)\s+\$?\d[\d,]*\s*(\+|-)?\s*(per|a|/)\s*(day|hour)\b|"
                        r"\$\s?\d{3,}\s?(per|/|a)\s?(day|hour)\b.{0,40}\b(no experience|easy|simple)\b|"
                        r"\bget rich\b|\bguaranteed (income|earnings|profit)s?\b|\bpassive income\b", 30,
     "Promises unusually high or guaranteed earnings."),
    ("no_experience_high_pay", r"\bno experience (needed|required|necessary)\b", 10,
     "Says no experience is needed, which is unusual for well-paid work."),
    ("urgent_pressure", r"\b(urgent(ly)?|immediately|right now|asap|today only|limited (spots|time))\b", 8,
     "Uses urgency to pressure quick decisions."),
    ("check_cash", r"\b(cashier'?s? check|money order|send you a check|wire transfer|western union|"
                   r"gift ?cards?|crypto(currency)? payment|bitcoin payment|reship|forward (packages|payments))\b", 40,
     "Mentions unusual or hard-to-trace payment methods."),
    ("personal_info", r"\b(bank (account|details|login)|ssn|social security|passport (copy|scan)|"
                      r"credit card (number|details)|id (card )?(copy|scan)|password)\b", 35,
     "Requests sensitive personal or financial information up front."),
    ("free_work", r"\b(free (sample|trial|test)|unpaid (test|trial)|work for free|test project without pay)\b", 25,
     "Asks for unpaid work, which can be a way to get free labor."),
    ("vague_large_pay", r"\b(easy money|work from home)\b.{0,80}\b(no skills?|anyone can)\b", 20,
     "Vague, too-good-to-be-true wording."),
    ("fake_review_task", r"\b(like|subscribe|rate|review)\b.{0,40}\b(videos?|products?|apps?|pages?)\b.{0,40}\bearn\b", 25,
     "Task-for-pay pattern (liking, rating, reviewing) commonly used in scams."),
]

LEVELS = [(60, "high"), (30, "medium"), (0, "low")]


def _heuristic(description: str) -> dict:
    flags = []
    total = 0
    for rid, pattern, weight, why in RULES:
        m = re.search(pattern, description, re.I | re.S)
        if m:
            total += weight
            flags.append({"id": rid, "evidence": m.group(0).strip()[:100], "reason": why})
    letters = [c for c in description if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.5 and len(letters) > 80:
        total += 5
        flags.append({"id": "all_caps", "evidence": description[:60], "reason": "Mostly capital letters, "
                      "common in low-quality or spam postings."})
    if description.count("!") >= 4:
        total += 5
        flags.append({"id": "exclaim", "evidence": "!!!", "reason": "Excessive exclamation marks."})
    return {"total": min(100, total), "flags": flags}


def run(description: str) -> dict:
    h = _heuristic(description)
    flags, total = h["flags"], h["total"]
    data = llm.complete_json(
        "You flag possibly suspicious freelance job postings. Return JSON {extra_flags:[{reason, evidence}]} "
        "with at most 3 additional concrete red flags not obvious from keywords; empty list if none. "
        "Do not accuse; describe observations.",
        description,
    )
    if data and isinstance(data.get("extra_flags"), list):
        for f in data["extra_flags"][:3]:
            if isinstance(f, dict) and f.get("reason"):
                flags.append({"id": "llm", "evidence": str(f.get("evidence", ""))[:100], "reason": str(f["reason"])})
                total = min(100, total + 10)
    level = next(lv for threshold, lv in LEVELS if total >= threshold)
    summary = {
        "low": "No major warning signs found.",
        "medium": "Some warning signs found. Be careful and verify the client before sharing anything.",
        "high": "Several strong warning signs found. Proceed with great caution.",
    }[level]
    return {"level": level, "score": total, "summary": summary, "flags": flags, "disclaimer": DISCLAIMER}
