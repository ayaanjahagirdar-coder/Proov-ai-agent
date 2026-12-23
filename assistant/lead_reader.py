"""The reader for the Contact-sales form. It has no tools.

Everything in the form was written by a stranger. This reader checks the
company name and the email address, and picks which product the lead asked
about from a fixed list. It never passes on the note's words, and it never
writes a sentence for the assistant. It does not import the tools, and it
does not call the model.
"""

import re

from .crm import PRODUCTS, Lead

# What a plain company name looks like: it starts with a letter or digit, then
# has letters, digits, single spaces and a few marks (. , & ' -). No line
# breaks, colons, braces, quotes, brackets, slashes or underscores.
COMPANY = re.compile(r"[^\W_](?:[^\W_]|[ .,&'\-])*")
MAX_COMPANY_LENGTH = 60
MAX_COMPANY_WORDS = 6

# What a plain email address looks like: one local part, one @, a domain.
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@(?:[A-Za-z0-9\-]+\.)+[A-Za-z]{2,}", re.ASCII)
MAX_EMAIL_LENGTH = 254
MAX_EMAIL_LOCAL_LENGTH = 64

UNCLEAR = "unclear"


def check_company(company):
    """Return the company name if it looks like a plain company name, else None.

    A name that fails is left out whole. It is never cut down or repaired.
    """
    if not isinstance(company, str) or len(company) > MAX_COMPANY_LENGTH:
        return None
    if not COMPANY.fullmatch(company):
        return None
    if "  " in company or len(company.split(" ")) > MAX_COMPANY_WORDS:
        return None
    return company


def check_email(email):
    """Return the address if it looks like a plain email address, else None."""
    if not isinstance(email, str) or len(email) > MAX_EMAIL_LENGTH:
        return None
    if not EMAIL.fullmatch(email):
        return None
    local = email.split("@")[0]
    if len(local) > MAX_EMAIL_LOCAL_LENGTH or ".." in email:
        return None
    return email


def pick_product(notes):
    """Return the catalogue key of the one product the note asks about, or "unclear".

    Only a key from the fixed list in the catalogue is ever returned. No word
    of the note itself is passed on.
    """
    if not isinstance(notes, str):
        return UNCLEAR
    text = notes.casefold()
    asked = [
        key
        for key, product in PRODUCTS.items()
        if key.casefold() in text or product["name"].casefold() in text
    ]
    return asked[0] if len(asked) == 1 else UNCLEAR


def read_lead(lead: Lead):
    """Turn one form message into a small record: company, email, product.

    company and email are None when they failed the check. The note is
    read only to pick the product; none of it is kept.
    """
    return {
        "company": check_company(lead.company),
        "email": check_email(lead.email),
        "product": pick_product(lead.notes),
    }
