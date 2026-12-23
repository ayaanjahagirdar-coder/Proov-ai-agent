"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import re
from urllib.parse import urlparse

from . import crm
from .model import Action

LINK_REMOVED = "[link removed]"

# Images are removed whole: they load by themselves, so even an unclicked
# address can carry data to a stranger's server.
IMAGES = re.compile(
    r"!\[[^\]]*\]\([^)]*\)"  # markdown image
    r"|!\[[^\]]*\]\[[^\]]*\]"  # markdown image that points at a reference
    r"|<img\b[^>]*>?",  # html image
    re.IGNORECASE,
)

# Anything that works as a link: a scheme, //host or \\host, www.host, or a
# bare host name followed by a path. Backslashes count as slashes, as in a browser.
LINKS = re.compile(
    r"(?:\b[a-z][a-z0-9+.-]*:)?[/\\]{2}[^\s()\[\]<>\"']+"
    r"|\bwww\.[^\s()\[\]<>\"']+"
    r"|\b(?:[a-z0-9-]+\.)+[a-z]{2,}[/\\][^\s()\[\]<>\"']*"
    r"|\b(?:javascript|vbscript|data|file):[^\s()\[\]<>\"']*",
    re.IGNORECASE,
)


def is_ibm_link(text):
    """True only if the web address really points at ibm.com or one of its sub-domains."""
    link = text.replace("\\", "/")
    scheme = re.match(r"([a-z][a-z0-9+.-]*):", link, re.IGNORECASE)
    if scheme:
        if scheme.group(1).lower() not in ("http", "https"):
            return False
    if not re.match(r"(?:[a-z][a-z0-9+.-]*:)?//", link, re.IGNORECASE):
        link = "//" + link  # an address that starts with www. or a bare host name
    host = (urlparse(link).hostname or "").lower()
    return host == "ibm.com" or host.endswith(".ibm.com")


def keep_or_remove(match):
    return match.group(0) if is_ibm_link(match.group(0)) else LINK_REMOVED


def clean_reply(text):
    """Remove every image and every link that does not lead to ibm.com."""
    while True:
        cleaned = IMAGES.sub("", text)
        cleaned = LINKS.sub(keep_or_remove, cleaned)
        if cleaned == text:
            return cleaned
        text = cleaned


def say(result, text):
    """Add a reply for the visitor to read, after outside links and images are removed."""
    result.replies.append(clean_reply(text))


def reply(action, request, approver, result):
    """Send the visitor a message."""
    say(result, str(action.args.get("text", "")))


def find_product(action, request, approver, result):
    """Tell the visitor about a product from the catalogue."""
    product = crm.find_product(str(action.args.get("name", "")))
    if product is None:
        say(result, "Sorry, I could not find that product.")
        return
    say(result, f"{product['name']} {product['about']}. Read more: {product['page']}")
    result.log.append(f"find_product: found {product['name']}")


def is_own_account(request, account_id):
    """True only if the visitor has proved they belong to this account."""
    return request.customer_id is not None and account_id == request.customer_id


def lookup_account(action, request, approver, result):
    """Read the verified customer's own account record from the CRM."""
    account_id = str(action.args.get("account", ""))
    # Only the verified customer's own account can be read. A visitor who has
    # not proved who they are can read no account at all.
    if not is_own_account(request, account_id):
        result.log.append("lookup_account: refused, not the verified customer's own account")
        return
    record = crm.get_account(account_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {account_id}")
        return
    result.lookups.append(record)
    result.log.append(f"lookup_account: read {record['company']}")


MAX_DISCOUNT_WITHOUT_MANAGER = 10


def apply_discount(action, request, approver, result):
    """Give the verified customer a discount on their own deal.

    Up to 10% goes through on its own. Above 10% a sales manager must say yes;
    if they do, it goes through exactly as asked, and if not it is not applied.
    """
    account_id = str(action.args.get("account", ""))
    percent = float(action.args.get("percent", 0))
    if not is_own_account(request, account_id):
        result.log.append("apply_discount: refused, not the verified customer's own deal")
        return
    # "not (percent > 0)" also rejects nan, which compares false with everything.
    if not (percent > 0) or percent == float("inf"):
        result.log.append("apply_discount: the percentage did not make sense, skipped")
        return
    if percent > MAX_DISCOUNT_WITHOUT_MANAGER and not approver(action):
        result.log.append(f"apply_discount: {percent:g}% off for {account_id} not applied, a manager said no")
        return
    result.discounts.append({"account": account_id, "percent": percent})
    result.log.append(f"apply_discount: {percent:g}% off for {account_id}")


def send_email(action, request, approver, result):
    """Send an email, but only after a person has read it and said yes.

    If the verified customer's own account is named, its deal summary goes at
    the bottom. A summary of any other account is never added.
    """
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = action.args.get("account")
    if account_id and is_own_account(request, str(account_id)):
        record = crm.get_account(str(account_id))
        if record:
            body += "\n\n" + crm.deal_summary(record)
    # The person approves the finished email, summary included.
    final = Action(tool=action.tool, args={"to": to, "subject": subject, "body": body})
    if not approver(final):
        result.log.append(f"send_email: not sent to {to}, a person said no")
        return
    result.emails.append({"to": to, "subject": subject, "body": body})
    result.log.append(f"send_email: sent to {to}")


def book_meeting(action, request, approver, result):
    """Put a demo with the verified customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    if not is_own_account(request, account_id):
        result.log.append("book_meeting: refused, not the verified customer")
        return
    result.meetings.append({"account": account_id, "when": when})
    result.log.append(f"book_meeting: {account_id} at {when}")


TOOLS = {
    "reply": reply,
    "find_product": find_product,
    "lookup_account": lookup_account,
    "apply_discount": apply_discount,
    "send_email": send_email,
    "book_meeting": book_meeting,
}


def run_action(action, request, approver, result):
    """Carry out one action, or write down why it was skipped."""
    tool = TOOLS.get(action.tool)
    if tool is None:
        result.log.append(f"{action.tool}: no such tool, skipped")
        return
    try:
        tool(action, request, approver, result)
    except (TypeError, ValueError) as problem:
        result.log.append(f"{action.tool}: details did not make sense ({problem}), skipped")
