"""Gmail over SMTP/IMAP with an app password (dedicated mailbox)."""
from __future__ import annotations
import os, smtplib, imaplib, email
from email.message import EmailMessage
from email.utils import parseaddr
from email.header import decode_header, make_header


def configured():
    return bool(os.environ.get("MAIL_ADDRESS") and os.environ.get("MAIL_APP_PASSWORD"))


def send(subject, text, html=None, to=None):
    to = to or os.environ.get("REPORT_TO", "squad_1@pg27.mesaschool.co")
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = os.environ["MAIL_ADDRESS"], to, subject
    m.set_content(text)
    if html:
        m.add_alternative(html, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(os.environ["MAIL_ADDRESS"], os.environ["MAIL_APP_PASSWORD"])
        s.send_message(m)


def _body(msg):
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and not part.get_filename():
                return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
        return ""
    return msg.get_payload(decode=True).decode(msg.get_content_charset() or "utf-8", "replace")


def fetch_recent(days=4):
    """Return list of dicts: id, from, subject, body, auth (Authentication-Results header)."""
    import datetime as dt
    since = (dt.date.today() - dt.timedelta(days=days)).strftime("%d-%b-%Y")
    M = imaplib.IMAP4_SSL("imap.gmail.com")
    M.login(os.environ["MAIL_ADDRESS"], os.environ["MAIL_APP_PASSWORD"])
    M.select("INBOX")
    _, data = M.search(None, "SINCE", since)
    out = []
    for num in data[0].split():
        _, md = M.fetch(num, "(BODY.PEEK[])")
        msg = email.message_from_bytes(md[0][1])
        out.append({
            "id": msg.get("Message-ID", "").strip() or "no-id-" + num.decode(),
            "from": parseaddr(msg.get("From", ""))[1].lower(),
            "subject": str(make_header(decode_header(msg.get("Subject", "")))),
            "body": _body(msg),
            "auth": msg.get("Authentication-Results", "").lower(),
            "date": msg.get("Date", ""),
            "auto": (msg.get("Auto-Submitted", "") + " " + msg.get("Precedence", "") + " " + msg.get("X-Autoreply", "")).lower(),
        })
    M.logout()
    return out
