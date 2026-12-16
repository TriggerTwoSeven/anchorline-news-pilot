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


_HDR = "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM SUBJECT DATE AUTHENTICATION-RESULTS AUTO-SUBMITTED PRECEDENCE X-AUTOREPLY)])"


def _scan(M, folder, since, only, out, seen):
    typ, _ = M.select(folder, readonly=True)
    if typ != "OK":
        return
    _, data = M.search(None, "SINCE", since)
    for num in data[0].split():
        _, hd = M.fetch(num, _HDR)
        h = email.message_from_bytes(hd[0][1])
        mid = h.get("Message-ID", "").strip() or "no-id-%s-%s" % (folder, num.decode())
        if mid in seen:
            continue
        seen.add(mid)
        frm = parseaddr(h.get("From", ""))[1].lower()
        subj = str(make_header(decode_header(h.get("Subject", ""))))
        d = {"id": mid, "from": frm, "subject": "", "body": "", "date": h.get("Date", ""),
             "auth": h.get("Authentication-Results", "").lower(),
             "auto": (h.get("Auto-Submitted", "") + " " + h.get("Precedence", "") + " " + h.get("X-Autoreply", "")).lower()}
        if frm in only:                                   # only the authorised sender's mail is ever downloaded in full
            _, md = M.fetch(num, "(BODY.PEEK[])")
            msg = email.message_from_bytes(md[0][1])
            d.update(subject=subj, body=_body(msg))
        elif frm.startswith(("mailer-daemon@", "postmaster@")):
            d["subject"] = subj                           # needed to notice bounced reports
        out.append(d)


def fetch_recent(days=4, only=None):
    """Return dicts: id, from, subject, body, auth, date, auto. Bodies and subjects are fetched for
    addresses in `only` (the authorised senders) and bounce notices; everyone else is headers-only."""
    import datetime as dt
    only = {a.strip().lower() for a in (only or []) if a.strip()}
    since = (dt.date.today() - dt.timedelta(days=days)).strftime("%d-%b-%Y")
    M = imaplib.IMAP4_SSL("imap.gmail.com")
    M.login(os.environ["MAIL_ADDRESS"], os.environ["MAIL_APP_PASSWORD"])
    out, seen = [], set()
    try:
        _scan(M, "INBOX", since, only, out, seen)
        try:
            spam = []
            _scan(M, '"[Gmail]/Spam"', since, only, spam, set())
            out += [x for x in spam if x["from"] in only]         # a real instruction filed under Spam must not be lost
        except Exception:
            pass
    finally:
        M.logout()
    return out
