"""Relay participation changes using only the source invitation as template."""
import json
import re
import sqlite3
from urllib.parse import unquote

ANSWERS = {"ACCEPTED", "TENTATIVE", "DECLINED"}


def split(text, char):
    quoted = False
    for i, c in enumerate(text):
        if c == '"':
            quoted = not quoted
        if not quoted and c == char:
            return text[:i], text[i+1:]
    return text, None


def parse(raw, owner):
    events, stack, event = {}, [], None
    for match in re.finditer(r"(?m)^[^ \t\r\n][^\r\n]*(?:\r?\n[ \t][^\r\n]*)*", raw):
        line = re.sub(r"\r?\n[ \t]", "", match.group())
        head, value = split(line, ":")
        name, _, params = head.partition(";")
        name = name.upper()
        if value is None:
            return {}
        if name == "BEGIN":
            stack.append(value.upper())
            if value.upper() == "VEVENT":
                if stack != ["VCALENDAR", "VEVENT"]:
                    return {}
                event = {}
        elif name == "END":
            if not stack or stack.pop() != value.upper():
                return {}
            if value.upper() == "VEVENT":
                rid = event.get("RECURRENCE-ID", "")
                if rid in events or event.get("STATUS", "").upper() == "CANCELLED":
                    return {}
                events[rid] = event
        elif stack == ["VCALENDAR", "VEVENT"]:
            if name in {"UID", "SEQUENCE", "ORGANIZER", "RECURRENCE-ID", "STATUS", "DTSTART"}:
                if name in event:
                    return {}
                event[name] = value
            elif name == "ATTENDEE" and unquote(value).casefold() == "mailto:" + owner.casefold():
                if "attendee" in event:
                    return {}
                fields = []
                while params:
                    field, params = split(params, ";")
                    fields.append(field)
                indices = [i for i, field in enumerate(fields)
                           if field.partition("=")[0].upper() == "PARTSTAT"]
                if len(indices) > 1:
                    return {}
                index = indices[0] if indices else None
                status = fields[index].partition("=")[2].upper() if indices else "NEEDS-ACTION"
                if status not in ANSWERS | {"NEEDS-ACTION"}:
                    return {}
                event["attendee"] = (status, match.span(), fields, index, value)
    if stack:
        return {}
    result = {}
    for rid, e in events.items():
        org = unquote(e.get("ORGANIZER", "")).casefold()
        if (not org.startswith("mailto:") or org == "mailto:" + owner.casefold()
                or not e.get("UID") or "attendee" not in e or not e.get("DTSTART")):
            continue
        key = (e["UID"], org, e.get("SEQUENCE", "0"), rid, e["DTSTART"])
        result[key] = e["attendee"]
    return result


def fold(line):
    parts = [""]
    for ch in line:
        if len((parts[-1]+ch).encode()) > 75:
            parts.append(" ")
        parts[-1] += ch
    return "\r\n".join(parts)


class Replies:
    def __init__(self, path, owner, pair):
        self.owner, self.pair = owner, pair
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS seen (id TEXT PRIMARY KEY, status TEXT)")

    def key(self, href, identity):
        return json.dumps([self.owner, self.pair, href, identity])

    def remember(self, href, raw):
        if not href:
            return
        with self.db:
            for identity, attendee in parse(raw, self.owner).items():
                self.db.execute("INSERT OR REPLACE INTO seen VALUES (?,?)",
                                (self.key(href, identity), attendee[0]))

    def merge(self, href, original, incoming):
        proposed = parse(incoming, self.owner)
        changes = []
        for identity, (old, span, fields, idx, value) in parse(original, self.owner).items():
            if identity not in proposed:
                continue
            new = proposed[identity][0]
            key = self.key(href, identity)
            prior = self.db.execute("SELECT status FROM seen WHERE id=?", (key,)).fetchone()
            if prior is None or old == new:
                with self.db:
                    self.db.execute("INSERT OR REPLACE INTO seen VALUES (?,?)", (key, new))
                continue
            if new not in ANSWERS or new == prior[0]:
                continue
            if idx is None:
                fields.append("PARTSTAT="+new)
            else:
                fields[idx] = "PARTSTAT="+new
            changes.append((*span, fold("ATTENDEE;"+";".join(fields)+":"+value)))
        if not changes:
            return None
        for start, end, line in sorted(changes, reverse=True):
            original = original[:start] + line + original[end:]
        return original
