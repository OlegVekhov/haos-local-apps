"""Per-pair invitation protection for the pinned Vdirsyncer 0.20.0."""
import configparser
import json
import re
import sys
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


def install(sync, owner, replies=None):
    original = sync.Action.run

    async def guarded(self, a, b, conflict_resolution, partial_sync):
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
        install(sync, owner, replies)
        print("Invitation guard active on side A", flush=True)
    sys.exit(app())
