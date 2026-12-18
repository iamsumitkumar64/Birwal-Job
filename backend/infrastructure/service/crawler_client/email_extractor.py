import asyncio
import ipaddress
import re
import smtplib
import socket
import time
import uuid
from bs4 import BeautifulSoup, Comment
import dns.resolver
from email_validator import EmailNotValidError, validate_email

from infrastructure.database.config.config import settings

RECRUITING_TOKENS = {
    "hr", "career", "careers", "job", "jobs", "talent", "talents",
    "recruitment", "recruiting", "recruiter", "people", "hiring",
    "join", "joinus", "staffing", "hrd", "peopleops",
    "apply", "resume", "resumes", "cv", "founders", "cto", "engineering", "work",
}

NON_HR_TOKENS = {
    "marketing", "growth", "newsletter", "newsletters", "promo", "promotions",
    "campaign", "campaigns", "ads", "advertising", "media", "pr", "press",
    "brand", "social", "content", "seo", "events", "event", "community",
    "partnership", "partnerships", "partner", "partners", "affiliate", "affiliates",
    "sales", "bizdev", "bd", "revenue", "commercial",
    "support", "help", "helpdesk", "service", "services", "customercare",
    "customerservice", "care", "cs", "ticket", "tickets",
    "billing", "accounts", "account", "accounting", "finance", "invoice", "invoices", "payments",
    "legal", "privacy", "gdpr", "dpo", "compliance", "abuse", "security", "sec",
    "postmaster", "webmaster", "hostmaster", "root", "sysadmin",
    "noreply", "no-reply", "donotreply", "do-not-reply", "mailer-daemon", "bounce", "bounces", "unsubscribe",
    "info", "information", "hello", "hi", "hey", "contact", "contactus", "contact-us",
    "enquiry", "enquiries", "inquiry", "inquiries", "feedback", "office",
    "admin", "administrator", "desk", "reception", "orders", "order",
    "booking", "bookings", "investor", "investors", "ir", "team",
}

BLOCKED_THIRD_PARTY_DOMAINS = {
    "sentry.io", "wixpress.com", "example.com", "example.org", "example.net",
    "schema.org", "w3.org", "cloudflare.com", "amazonaws.com",
    "googleusercontent.com", "gstatic.com", "googleapis.com",
}

PLACEHOLDER_LOCAL_PARTS = {"example", "test", "user", "username", "name", "yourname", "email", "john.doe", "jane.doe", "demo"}
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", re.IGNORECASE)
EXCLUDED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".js", ".css", ".woff", ".woff2", ".ttf")

DOMAIN_TYPOS = {
    "gamil.com": "gmail.com", "gmial.com": "gmail.com", "gnail.com": "gmail.com",
    "gmal.com": "gmail.com", "gmail.con": "gmail.com", "gmail.co": "gmail.com",
    "yaho.com": "yahoo.com", "yahooo.com": "yahoo.com", "yhoo.com": "yahoo.com", "yahoo.con": "yahoo.com",
    "outlok.com": "outlook.com", "outloo.com": "outlook.com", "outlook.con": "outlook.com",
    "hotmal.com": "hotmail.com", "hotmai.com": "hotmail.com", "hotmial.com": "hotmail.com", "hotmail.con": "hotmail.com",
    "icloud.con": "icloud.com", "icoud.com": "icloud.com",
    "protonmal.com": "protonmail.com", "protonmial.com": "protonmail.com",
}

DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "tempmail.com",
    "10minutemail.com", "yopmail.com", "trashmail.com", "throwawaymail.com",
}

_dns_resolver = dns.resolver.Resolver()
_dns_resolver.timeout = 2.0
_dns_resolver.lifetime = 2.0
_port25_blocked_until: float = 0.0
_MX_CACHE: dict[str, tuple[float, list[str]]] = {}
_MX_CACHE_TTL = 300.0


def _deobfuscate_emails_in_text(text: str) -> str:
    """Normalize common email obfuscations like 'hr [at] acme [dot] com' before regex extraction."""
    if not text:
        return ""
    cleaned = re.sub(r"\s*(?:\[\s*at\s*\]|\(\s*at\s*\)|\{\s*at\s*\})\s*", "@", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*(?:\[\s*dot\s*\]|\(\s*dot\s*\)|\{\s*dot\s*\})\s*", ".", cleaned, flags=re.IGNORECASE)
    return cleaned


def _tokenize_local_part(local_part: str) -> list[str]:
    return [tok for tok in re.split(r"[._+\-]+", local_part.lower()) if tok]


def _is_non_public_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved
    except ValueError:
        return True


class EmailExtractor:
    @staticmethod
    def is_non_hr_or_marketing(email: str) -> tuple[bool, str | None]:
        normalized = email.strip().lower()
        if "@" not in normalized:
            return True, "Invalid email format"
        local_part, domain = normalized.rsplit("@", 1)
        if domain in BLOCKED_THIRD_PARTY_DOMAINS:
            return True, f"Blocked third-party/placeholder domain '{domain}'"
        if local_part in PLACEHOLDER_LOCAL_PARTS or local_part in NON_HR_TOKENS:
            return True, f"Non-HR/system address '{local_part}@'"
        for tok in _tokenize_local_part(local_part):
            if tok in NON_HR_TOKENS:
                return True, f"Non-HR/marketing token '{tok}' in '{local_part}@'"
            if any(tok.startswith(p) or tok.endswith(p) for p in ("marketing", "newsletter", "noreply", "donotreply", "support", "sales", "billing")):
                return True, f"Non-HR/marketing pattern '{tok}' in '{local_part}@'"
        return False, None

    @staticmethod
    def extract_emails_with_context(html_or_text: str, page_is_hiring: bool = False) -> list[tuple[str, str]]:
        found: dict[str, str] = {}
        if "<" in html_or_text and ">" in html_or_text:
            soup = BeautifulSoup(html_or_text, "html.parser")
            for tag in soup(["script", "style", "noscript", "svg"]):
                tag.decompose()
            for comment in soup.find_all(string=lambda t: isinstance(t, Comment)):
                comment.extract()
            for a_tag in soup.find_all("a", href=True):
                href = str(a_tag["href"]).strip()
                if href.lower().startswith("mailto:"):
                    raw_addr = href[7:].split("?", 1)[0].split("#", 1)[0].strip().lower()
                    if raw_addr and not any(raw_addr.endswith(ext) for ext in EXCLUDED_EXTENSIONS):
                        try:
                            found.setdefault(validate_email(raw_addr, check_deliverability=False).normalized.lower(), "mailto_link")
                        except EmailNotValidError:
                            pass
            visible_text = soup.get_text(" ", strip=True)
        else:
            visible_text = html_or_text

        searchable_text = _deobfuscate_emails_in_text(visible_text)
        for match in EMAIL_REGEX.findall(searchable_text):
            email = match.strip().lower()
            if any(email.endswith(ext) for ext in EXCLUDED_EXTENSIONS):
                continue
            try:
                norm = validate_email(email, check_deliverability=False).normalized.lower()
                found.setdefault(norm, "hiring_page_text" if page_is_hiring else "page_text")
            except EmailNotValidError:
                continue
        return list(found.items())

    @staticmethod
    def extract_emails(html_or_text: str) -> list[str]:
        return [em for em, _ in EmailExtractor.extract_emails_with_context(html_or_text)]

    @staticmethod
    def score_hr_email(email: str, page_is_hiring: bool = False) -> int:
        is_blocked, _ = EmailExtractor.is_non_hr_or_marketing(email)
        if is_blocked:
            return 0
        local_part = email.split("@", 1)[0].lower()
        tokens = _tokenize_local_part(local_part)
        if local_part in RECRUITING_TOKENS:
            return 100
        if any(tok in RECRUITING_TOKENS for tok in tokens):
            return 92
        if len(tokens) >= 2 and all(tok.isalpha() and len(tok) >= 2 for tok in tokens):
            return 82 if page_is_hiring else 60
        if len(tokens) == 1 and tokens[0].isalpha() and len(tokens[0]) >= 3 and page_is_hiring:
            return 75
        return 40

    @staticmethod
    def filter_and_rank_hr_emails(emails: list[str], page_is_hiring: bool = False, min_score: int | None = None) -> list[tuple[str, int]]:
        threshold = settings.MIN_HR_CONFIDENCE_SCORE if min_score is None else min_score
        ranked = []
        for email in emails:
            score = EmailExtractor.score_hr_email(email, page_is_hiring=page_is_hiring)
            if score >= threshold:
                ranked.append((email, score))
        ranked.sort(key=lambda x: x[1], reverse=True)
        return ranked

    @staticmethod
    async def resolve_mx_hosts(domain: str) -> list[str]:
        dom_key = domain.strip().lower()
        cached = _MX_CACHE.get(dom_key)
        if cached and (time.time() - cached[0]) < _MX_CACHE_TTL:
            return cached[1]

        def _resolve() -> list[str]:
            try:
                records = _dns_resolver.resolve(domain, "MX")
                candidates: list[tuple[int, str]] = []
                for r in records:
                    exchange = str(r.exchange).rstrip(".").lower()
                    if not exchange or exchange == ".":
                        return []
                    if exchange in {"localhost", "localhost.localdomain"}:
                        continue
                    candidates.append((int(r.preference), exchange))
                candidates.sort(key=lambda x: x[0])
                hosts = []
                for _, host in candidates:
                    try:
                        ips = [info[4][0] for info in socket.getaddrinfo(host, None)]
                        if ips and all(not _is_non_public_ip(ip) for ip in ips):
                            hosts.append(host)
                    except OSError:
                        continue
                return hosts
            except Exception:
                return []

        hosts = await asyncio.to_thread(_resolve)
        _MX_CACHE[dom_key] = (time.time(), hosts)
        return hosts

    @staticmethod
    async def verify_mx_record(domain: str) -> bool:
        return len(await EmailExtractor.resolve_mx_hosts(domain)) > 0

    @staticmethod
    async def probe_smtp_mailbox(email: str, mx_hosts: list[str], timeout: float | None = None) -> tuple[str, str | None]:
        global _port25_blocked_until
        if time.time() < _port25_blocked_until:
            return "EXTRACTED_MX_ONLY", "SMTP port 25 cached unreachable; MX verified"

        probe_timeout = timeout or settings.SMTP_PROBE_TIMEOUT
        domain = email.rsplit("@", 1)[1].lower()
        random_probe = f"probe-{uuid.uuid4().hex[:12]}@{domain}"

        def _probe_sync() -> tuple[str, str | None]:
            for host in mx_hosts[:2]:
                try:
                    with smtplib.SMTP(host, 25, timeout=probe_timeout) as smtp:
                        smtp.ehlo_or_helo_if_needed()
                        smtp.mail("verify@localhost.localdomain")
                        code_random, _ = smtp.rcpt(random_probe)
                        if code_random == 250:
                            return "CATCH_ALL", "Domain accepts all addresses (catch-all)"
                        code_target, msg_target = smtp.rcpt(email)
                        if code_target in (250, 251):
                            return "VERIFIED_MAILBOX", None
                        if code_target in (550, 551, 553, 554):
                            detail = msg_target.decode("utf-8", errors="ignore") if isinstance(msg_target, bytes) else str(msg_target)
                            detail_lower = detail.lower()
                            policy_tokens = (
                                "5.7.1", "spamhaus", "blocked", "blacklist", "rbl",
                                "client host", "service unavailable", "access denied",
                                "relay", "localdomain", "helo", "spf", "dmarc", "reputation",
                            )
                            if any(tok in detail_lower for tok in policy_tokens):
                                return "PORT25_UNREACHABLE", f"SMTP probe blocked by IP/policy ({code_target}); MX verified"
                            return "INVALID_MAILBOX", f"SMTP rejected mailbox ({code_target}): {detail}"
                        return "EXTRACTED_MX_ONLY", f"SMTP inconclusive ({code_target})"
                except (smtplib.SMTPException, OSError, TimeoutError):
                    continue
            return "PORT25_UNREACHABLE", "SMTP port 25 unreachable; MX verified"

        status_val, msg = await asyncio.to_thread(_probe_sync)
        if status_val == "PORT25_UNREACHABLE":
            _port25_blocked_until = time.time() + 600.0
            return "EXTRACTED_MX_ONLY", msg
        return status_val, msg

    @classmethod
    async def validate_email_deliverability(cls, email: str, check_smtp: bool = False) -> tuple[bool, str | None, str]:
        try:
            normalized = validate_email(email.strip(), check_deliverability=False).normalized.lower()
        except EmailNotValidError as exc:
            return False, f"Invalid email syntax: {exc}", "INVALID_MAILBOX"

        is_blocked, block_reason = cls.is_non_hr_or_marketing(normalized)
        if is_blocked:
            return False, block_reason, "BLOCKED"

        _, domain = normalized.rsplit("@", 1)
        if domain in DOMAIN_TYPOS:
            return False, f"Possible domain typo '{domain}' (did you mean '{DOMAIN_TYPOS[domain]}'?)", "INVALID_MAILBOX"
        if domain in DISPOSABLE_DOMAINS:
            return False, f"Disposable email domain '{domain}'", "BLOCKED"

        mx_hosts = await cls.resolve_mx_hosts(domain)
        if not mx_hosts:
            return False, f"Domain '{domain}' has no valid public MX servers", "INVALID_MAILBOX"

        if check_smtp and settings.ENABLE_SMTP_PROBE:
            status_val, reason = await cls.probe_smtp_mailbox(normalized, mx_hosts)
            if status_val == "INVALID_MAILBOX":
                return False, reason, status_val
            return True, reason, status_val

        return True, None, "EXTRACTED_MX_ONLY"

    @classmethod
    async def extract_hr_emails_with_llm(cls, html_or_text: str) -> list[tuple[str, int]]:
        """Use Gemini structured output as a fallback for obfuscated or unstructured HR emails.
        Never fabricates emails: only accepts addresses whose local+domain appear in the source text."""
        from pydantic import BaseModel
        from bs4 import BeautifulSoup
        from infrastructure.service.ai import generate_structured, is_ai_configured

        if not is_ai_configured() or not html_or_text:
            return []

        class _ExtractedEmails(BaseModel):
            emails: list[str] = []

        soup = BeautifulSoup(html_or_text, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        visible = " ".join(soup.get_text(separator=" ").split())[:4500]
        if not visible:
            return []

        prompt = (
            "Extract ONLY real HR, recruiting, careers, or talent acquisition email addresses "
            "explicitly written in the webpage text below (including obfuscated forms like "
            "'hr [at] company [dot] com'). Do NOT invent or guess any email address.\n\n"
            f"PAGE TEXT:\n{visible}"
        )
        res = await generate_structured(prompt, _ExtractedEmails)
        if not res or not res.emails:
            return []

        visible_lower = visible.lower()
        verified: list[tuple[str, int]] = []
        for raw_email in res.emails[:5]:
            cand = raw_email.strip().lower()
            if "@" not in cand:
                continue
            local, dom = cand.rsplit("@", 1)
            if local not in visible_lower or dom.split(".")[0] not in visible_lower:
                continue
            blocked, _ = cls.is_non_hr_or_marketing(cand)
            if not blocked:
                verified.append((cand, cls.score_hr_email(cand, page_is_hiring=True)))
        return verified
