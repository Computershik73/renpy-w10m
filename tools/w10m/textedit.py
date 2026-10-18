"""Search-and-replace edits that keep a file's line endings (for scripts)."""


def edit(path, pairs, count=1):
    with open(path, "rb") as f:
        raw = f.read()
    crlf = b"\r\n" in raw
    text = raw.decode("utf-8").replace("\r\n", "\n")
    for old, new in pairs:
        if old not in text:
            raise SystemExit(f"{path}: not found:\n{old[:200]}")
        text = text.replace(old, new, count)
    if crlf:
        text = text.replace("\n", "\r\n")
    with open(path, "wb") as f:
        f.write(text.encode("utf-8"))
