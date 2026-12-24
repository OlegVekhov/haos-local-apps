"""Per-pair invitation protection for the pinned Vdirsyncer 0.20.0."""
import configparser
import json
import re
import sys
import sqlite3
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pathlib import Path
from urllib.parse import unquote


def foreign(raw, owner):
    # Unfold before splitting. A quoted CN or SENT-BY may contain colons.
    for line in re.sub(r"\r?\n[ \t]", "", raw).splitlines():
        if not re.match(r"^(?:[\w-]+\.)?ORGANIZER(?:[;:]|$)", line, re.I):
            continue
        _, sep, value = re.sub(r'"[^"]*"', "", line).partition(":")
        if not sep or not value.lower().startswith("mailto:"):
            return True
        if unquote(value[7:]).strip().casefold() != owner.casefold():
            return True
    return False


async def blocked(action, owner):
    item = getattr(action, "item", None)
    if item is not None and foreign(item.raw, owner):
        return True
    # Delete has no incoming item. Updates can strip or replace ORGANIZER.
    meta = action.dest.status.get_new(action.ident)
    if meta is not None and meta.href:
        existing, etag = await action.dest.storage.get(meta.href)
        if not etag or etag != meta.etag:
            raise RuntimeError("Calendar item changed during invitation check")
        return foreign(existing.raw, owner)
    if item is None or meta is not None:
        raise RuntimeError("Missing destination metadata")
    return False



MARK = "X-VDIR-PERSONAL-COPY:1"


def personal_copy(raw, uid, owner):
    """Only a standalone invitation. Rebuild from a narrow list of fields."""
    if not foreign(raw, owner):
        return None
    lines = re.sub(r"\r?\n[ \t]", "", raw).splitlines()
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//VDIR//Mirror//EN"]
    stack = []
    fields = {}
    count = 0
    for line in lines:
        key, sep, val = line.partition(":")
        k = key.upper()
        if k == "BEGIN":
            stack.append(val.upper())
            if stack == ["VCALENDAR", "VEVENT"]:
                count += 1
            elif stack == ["VCALENDAR", "VTIMEZONE"] or (
                stack[:2] == ["VCALENDAR", "VTIMEZONE"] and len(stack) == 3
                and stack[-1] in {"STANDARD", "DAYLIGHT"}
            ):
                continue
            elif stack not in (["VCALENDAR"], ["VCALENDAR", "VEVENT", "VALARM"]):
                return None
        elif k == "END":
            if not stack or stack.pop() != val.upper():
                return None
        elif stack == ["VCALENDAR", "VEVENT"]:
            name = k.split(";")[0]
            if name in {"RRULE", "RDATE", "EXDATE", "RECURRENCE-ID"}:
                return None
            if name in {"UID", "DTSTART", "DTEND", "DTSTAMP", "SUMMARY",
                        "DESCRIPTION", "LOCATION", "STATUS", "SEQUENCE"}:
                if not sep or name in fields:
                    return None
                if k != name and not re.fullmatch(
                    r"DT(?:START|END);(?:VALUE=DATE|TZID=[A-Z0-9_+/-]+)", k
                ):
                    return None
                if ";TZID=" in k:
                    try:
                        zone = ZoneInfo(key.split("=", 1)[1])
                        dt = datetime.strptime(val, "%Y%m%dT%H%M%S").replace(tzinfo=zone)
                        if dt.utcoffset() != dt.replace(fold=1).utcoffset():
                            return None
                        line = name + ":" + dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                    except (ValueError, ZoneInfoNotFoundError, OverflowError):
                        return None
                fields[name] = line
    if stack or count != 1 or fields.get("UID") != "UID:" + uid:
        return None
    if not {"SUMMARY", "DTSTART", "DTEND", "DTSTAMP"} <= fields.keys():
        return None
    out.extend(["BEGIN:VEVENT", MARK, "CLASS:PRIVATE", *fields.values(),
                "END:VEVENT", "END:VCALENDAR"])
    folded = []
    for line in out:
        chunk = ""
        for ch in line:
            if len((chunk + ch).encode()) > 75:
                folded.append(chunk)
                chunk = " "
            chunk += ch
        folded.append(chunk)
    return "\r\n".join(folded) + "\r\n"


async def mirror_item(op, sync, a, owner):
    if op.dest is not a or not isinstance(op, (sync.Upload, sync.Update)):
        return None
    meta = a.status.get_new(op.ident)
    if isinstance(op, sync.Update):
        if not meta or not meta.href:
            return None
        old, etag = await a.storage.get(meta.href)
        lines = old.raw.splitlines()
        if (not etag or etag != meta.etag or MARK not in lines
                or "UID:" + op.ident not in lines
                or re.search(r"(?im)^(?:[\w-]+\.)?(?:ORGANIZER|ATTENDEE)[;:]", old.raw)):
            return None
    elif meta is not None:
        return None
    return personal_copy(op.item.raw, op.ident, owner)


def upcoming(copy, now):
    if not copy or "STATUS:CANCELLED" in copy.upper().splitlines():
        return False
    for line in copy.splitlines():
        try:
            if line.startswith("DTSTART:") and line.endswith("Z"):
                return datetime.strptime(line[8:], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc) > now
            if line.startswith("DTSTART;VALUE=DATE:"):
                return datetime.strptime(line.split(":")[1], "%Y%m%d").date() > now.date()
        except ValueError:
            return False
    return False


def install(sync, owner, replies=None, mirrors=(), registry=None):
    tracked = set(mirrors)
    if registry is not None:
        registry.execute("CREATE TABLE IF NOT EXISTS copies (uid TEXT PRIMARY KEY)")
        tracked.update(row[0] for row in registry.execute("SELECT uid FROM copies"))

    original = sync.Action.run

    async def guarded(self, a, b, conflict_resolution, partial_sync):
        if (registry is not None and self.dest is a and isinstance(self, sync.Upload)
                and self.ident not in tracked and foreign(self.item.raw, owner)):
            with self.auto_rollback(a, b):
                candidate = await mirror_item(self, sync, a, owner)
                if not upcoming(candidate, datetime.now(timezone.utc)):
                    self.rollback(a, b)
                    print("Personal copy: skipped past or unsupported invitation", flush=True)
                    return
                # Protect the source even if the server accepts a write then times out.
                with registry:
                    registry.execute("INSERT OR IGNORE INTO copies VALUES (?)", (self.ident,))
                tracked.add(self.ident)
        if tracked and self.ident in tracked:
            with self.auto_rollback(a, b):
                copy = await mirror_item(self, sync, a, owner)
                if copy is None:
                    self.rollback(a, b)
                    print("Personal copy: protected", flush=True)
                    return
                from vdirsyncer.vobject import Item
                self.item = Item(copy)
                await original(self, a, b, conflict_resolution, partial_sync)
                print("Personal copy: processed", flush=True)
                return
        if self.dest is a:
            with self.auto_rollback(a, b):
                if replies and isinstance(self, sync.Update) and foreign(self.item.raw, owner):
                    from vdirsyncer.vobject import Item
                    meta = a.status.get_new(self.ident)
                    current, etag = await a.storage.get(meta.href)
                    if not etag or etag != meta.etag:
                        raise RuntimeError("Invitation changed; defer reply")
                    merged = replies.merge(meta.href, current.raw, self.item.raw)
                    if merged is not None:
                        self.item = Item(merged)
                        await original(self, a, b, conflict_resolution, partial_sync)
                        replies.remember(meta.href, merged)
                        print("Invitation guard: participation updated", flush=True)
                        return
                    self.rollback(a, b)
                    print("Invitation guard: skipped Update", flush=True)
                    return
                if await blocked(self, owner):
                    self.rollback(a, b)
                    print("Invitation guard: skipped", type(self).__name__, flush=True)
                    return
        result = await original(self, a, b, conflict_resolution, partial_sync)
        if replies and self.dest is b and hasattr(self, "item"):
            source = a.status.get_new(self.ident)
            if source and foreign(self.item.raw, owner):
                replies.remember(source.href, self.item.raw)
        return result

    sync.Action.run = guarded


if __name__ == "__main__":
    import vdirsyncer.sync as sync
    from vdirsyncer.cli import app
    from vdirsyncer.cli.config import Config

    _, flag, filename, command, pair = sys.argv
    if flag != "-c" or command != "sync":
        raise SystemExit("Expected -c CONFIG sync PAIR")
    policy = Path(filename).with_name("invitation-guard.json")
    protected = json.loads(policy.read_text()) if policy.exists() else {}
    if not isinstance(protected, dict):
        raise SystemExit("Invalid invitation policy")
    if pair in protected:
        storage = protected[pair]
        ini = configparser.RawConfigParser()
        ini.read(filename)
        if json.loads(ini.get("pair " + pair, "a")) != storage:
            raise SystemExit("Guarded storage must be side A")
        args = Config.from_filename_or_environment(filename).get_storage_args(storage)
        owner = args["username"]
        if args["type"] != "caldav" or not re.fullmatch(r"[^@\s]+@[^@\s]+", owner):
            raise SystemExit("Guard requires a CalDAV email username")
        from reply import Replies
        replies = None
        if policy.with_name("enable-replies-" + pair).is_file():
            replies = Replies(policy.with_name("invitation-replies.sqlite"), owner, pair)
            print("Invitation replies enabled", flush=True)
        selected = policy.with_name("personal-copies-" + pair + ".json")
        mirrors = json.loads(selected.read_text()) if selected.exists() else []
        if not isinstance(mirrors, list) or not all(
            isinstance(u, str) and re.fullmatch(r"[a-zA-Z0-9_.@+-]{1,200}", u)
            for u in mirrors
        ):
            raise SystemExit("Invalid personal copy UID list")
        registry = None
        if policy.with_name("enable-future-copies-" + pair).is_file():
            registry = sqlite3.connect(policy.with_name("future-copies-" + pair + ".sqlite"))
            print("Future personal copies enabled", flush=True)
        install(sync, owner, replies, mirrors, registry)
        print("Invitation guard active on side A", flush=True)
    sys.exit(app())
