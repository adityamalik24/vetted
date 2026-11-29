"""Messages to the vendor and to internal owners.

Facts come only from the decision's reason codes and asks. A template always produces a complete
message; when an Anthropic key is configured, Claude rewrites the template's wording (never its
facts) so it reads like a person wrote it. If the API is slow, down or declines, the template stands."""
from __future__ import annotations

import logging
import os

from .config import ANTHROPIC_MODEL

log = logging.getLogger("vetted.messages")

BUYER = "Halcyon Retail"


def _first_name(sub: dict) -> str:
    n = (sub.get("contact") or {}).get("name") or ""
    return n.split()[0] if n else "there"


def vendor_template(sub: dict, decision: dict, fix_url: str | None) -> tuple[str, str]:
    v = sub["vendor"]
    name = v.get("trade_name") or v.get("legal_name")
    hi = f"Hi {_first_name(sub)},"
    st = decision["status"]
    if st == "approved":
        terms = decision.get("payment_terms_days")
        return (f"{name} is approved as a {BUYER} vendor",
                f"{hi}\n\nThanks for completing onboarding. {name} is now set up as an approved vendor "
                f"(vendor ID {decision.get('vendor_id', 'pending')}).\n\nYour payment terms are {terms} days from invoice. "
                "Please quote your vendor ID on every invoice.\n\nWelcome aboard,\nVendor Onboarding, " + BUYER)
    if st == "pending" and decision.get("lane") == "vendor":
        asks = decision.get("vendor_asks") or []
        lines = "\n".join(f"{i}. {a['ask']}" for i, a in enumerate(asks, 1))
        n = len(asks)
        return (f"{n} thing{'s' if n != 1 else ''} needed to finish onboarding {name}",
                f"{hi}\n\nThanks for your application. We need {'one more thing' if n == 1 else f'{n} more things'} before we can approve it:\n\n"
                f"{lines}\n\nYou can answer here: {fix_url or '(link)'}\nYou only need to send what's listed above; "
                "everything else is already checked.\n\nThanks,\nVendor Onboarding, " + BUYER)
    if st == "pending":
        return (f"Your application for {name} is under review",
                f"{hi}\n\nThanks for your application. It is with our team for a short review, and we'll get back to you "
                "within 2 business days. You don't need to do anything right now.\n\nThanks,\nVendor Onboarding, " + BUYER)
    ask = next((r for r in (decision.get("reasons") or []) if r.get("outcome") == "reject"), None)
    reject_text = {
        "gst_cancelled": "your GST registration is not active. If you have registered again, you're welcome to apply with the active GSTIN.",
        "gst_inactive": "your GST registration is not active. If it is reinstated, you're welcome to apply again.",
        "company_struck_off": "the company is not shown as active with the Registrar of Companies.",
        "company_inactive": "the company is not shown as active with the Registrar of Companies.",
        "gstin_belongs_to_other_entity": "we could not verify the GST details you provided against the registry.",
    }.get(ask["code"] if ask else "", "we could not verify the details provided.")
    return (f"Update on your application for {name}",
            f"{hi}\n\nThanks for applying. We're unable to onboard {name} at this time because {reject_text}\n\n"
            "If you think this is a mistake, reply to this email and we'll take another look.\n\nRegards,\nVendor Onboarding, " + BUYER)


def owner_note(sub: dict, decision: dict) -> str | None:
    if decision["status"] == "approved":
        return None
    q = decision.get("owner_question")
    if decision["status"] == "pending" and decision.get("lane") == "vendor":
        return None
    return q


def polish(subject: str, body: str) -> tuple[str, str, str]:
    """Return (subject, body, source). source = 'claude' or 'template'."""
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        return subject, body, "template"
    try:
        import anthropic
        client = anthropic.Anthropic(timeout=20.0, max_retries=1)
        prompt = (
            "Rewrite this vendor-onboarding email so it reads warm, clear and human. Keep every fact, number, "
            "name, link and numbered request exactly as given; do not add any new fact, reason or promise; keep "
            "the numbered list; keep it short. Return only the email body, no subject line.\n\n" + body)
        resp = client.beta.messages.create(
            model=ANTHROPIC_MODEL, max_tokens=2000,
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": prompt}],
        )
        if resp.stop_reason == "refusal":
            return subject, body, "template"
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        return (subject, text, "claude") if text else (subject, body, "template")
    except Exception as e:  # any API problem: the template is already a complete message
        log.warning("message polish skipped: %s", e)
        return subject, body, "template"
