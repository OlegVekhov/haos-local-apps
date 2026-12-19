from reply import Replies, ANSWERS

owner = "owner@example.org"
src = """BEGIN:VCALENDAR
BEGIN:VEVENT
UID:one
SEQUENCE:2
DTSTART:20270101T120000Z
SUMMARY:Meeting
ORGANIZER:mailto:organizer@example.org
ATTENDEE;CN="A:B";PARTSTAT=NEEDS-ACTION:mailto:owner@example.org
ATTENDEE;PARTSTAT=TENTATIVE:mailto:other@example.org
END:VEVENT
END:VCALENDAR
""".replace("\n", "\r\n")
for answer in ANSWERS:
    db = Replies(":memory:", owner, "test")
    db.remember("/a", src)
    target = src.replace("NEEDS-ACTION", answer)
    changed = target.replace("Meeting", "Edited").replace("TENTATIVE:mailto:other", "ACCEPTED:mailto:other")
    assert db.merge("/a", src, changed) == target
    assert db.merge("/a", src, changed.replace("owner@", "own\r\n er@")) == target
    for field in ("UID:one", "SEQUENCE:2", "organizer@", "owner@", "DTSTART:2027"):
        assert not db.merge("/a", src, changed.replace(field, field+"x"))
    assert not db.merge("/a", src, changed.replace("BEGIN:VEVENT", "BEGIN:VEVENT\r\nSTATUS:CANCELLED"))
    assert not db.merge("/b", src, changed)
    assert not db.merge("/b", src, changed)
    db.remember("/a", target)
    assert not db.merge("/a", target, changed)
    assert not db.merge("/a", src, changed)
    assert not db.merge("/a", target, src)
print("Reply tests OK")
