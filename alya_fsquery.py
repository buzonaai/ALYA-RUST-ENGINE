"""Turns a spoken or typed file request into search filters: name words, extensions, dates, sizes, folder hints."""

from __future__ import annotations

import datetime as dt
import re

UNITS = {"kb": 1024, "mb": 1024 ** 2, "gb": 1024 ** 3}
EXT_WORDS = {"pdf": "pdf", "png": "png", "jpg": "jpg", "jpeg": "jpg", "docx": "docx", "doc": "doc", "txt": "txt",
             "zip": "zip", "mp4": "mp4", "mp3": "mp3", "psd": "psd", "xlsx": "xlsx", "csv": "csv", "exe": "exe",
             "py": "py", "pptx": "pptx"}
KIND_WORDS = {"image": "image", "images": "image", "photo": "image", "photos": "image", "picture": "image",
              "pictures": "image", "video": "video", "videos": "video", "music": "audio", "song": "audio",
              "songs": "audio", "document": "document", "documents": "document", "archive": "archive",
              "zip": "archive"}
APP_EXT = {"notepad": ["txt"], "word": ["docx", "doc"], "excel": ["xlsx", "csv"], "photoshop": ["psd"],
           "powerpoint": ["pptx"]}
FOLDER_WORDS = {"downloads": "downloads", "downloaded": "downloads", "download": "downloads",
                "documents": "documents", "desktop": "desktop", "pictures": "pictures", "videos": "videos",
                "music": "music"}
STOP = {"find", "locate", "search", "look", "for", "where", "is", "are", "my", "the", "a", "an", "of", "file", "files",
        "folder", "folders", "latest", "last", "recent", "from", "in", "on", "at", "about", "that", "which", "i", "made",
        "saved", "save", "downloaded", "download", "yesterday", "today", "larger", "bigger", "smaller", "than", "over",
        "under", "more", "less", "containing", "contains", "phrase", "with", "word", "words", "me", "to", "it", "this",
        "week", "month", "year", "ago", "modified", "created", "and", "or", "all", "any", "work", "please", "alya",
        "where's", "show", "open", "get", "named", "called", "pdf", "png", "jpg", "docx", "txt", "zip", "mp4", "mp3",
        "psd", "xlsx", "csv", "exe", "py", "pptx", "doc", "jpeg", "photo", "photos", "image", "images", "picture",
        "pictures", "video", "videos", "music", "song", "songs", "document", "documents", "archive", "u"}

_FILE_WORD = re.compile(r"\b(find|locate|search|where|look for|file|files|folder|document|pdf|photo|image|png|jpg|jpeg|"
                        r"docx|txt|zip|video|music|downloaded|larger than|bigger than|smaller than|modified|"
                        r"portfolio|poster)\b", re.I)


def is_file_request(low: str) -> bool:
    s = (low or "").lower()
    if re.search(r"\bfind\b|\blocate\b|\bwhere\b|\bsearch\b|\blook for\b", s) and _FILE_WORD.search(s):
        return True
    return bool(re.search(r"\b(files?|documents?|photos?|images?)\b.*\b(larger|bigger|smaller|modified|downloaded|"
                          r"from (?:today|yesterday|last))\b", s))


def parse(query: str, now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now()
    s = (query or "").lower().strip()
    f = {"tokens": [], "exts": [], "kind": None, "newer_than": None, "older_than": None,
         "min_size": None, "max_size": None, "folder_hint": None, "latest_first": True, "content_terms": [],
         "drive": None}
    for word, ext in EXT_WORDS.items():
        if re.search(rf"\b{word}\b", s) and ext not in f["exts"]:
            f["exts"].append(ext)
    m = re.search(r"\b(?:on|in|from)\s+(?:the\s+)?([a-z])\s*(?:drive|:)\b", s)
    if m:
        f["drive"] = m.group(1).upper() + ":"
    for app, exts in APP_EXT.items():
        if re.search(rf"\b{app}\b", s):
            for ext in exts:
                if ext not in f["exts"]:
                    f["exts"].append(ext)
    for word, kind in KIND_WORDS.items():
        if re.search(rf"\b{word}\b", s):
            f["kind"] = kind
            break
    m = re.search(r"(larger|bigger|more|over|greater) than (\d+(?:\.\d+)?)\s*(kb|mb|gb)\b", s)
    if m:
        f["min_size"] = int(float(m.group(2)) * UNITS[m.group(3)])
    m = re.search(r"(smaller|less|under|below) than (\d+(?:\.\d+)?)\s*(kb|mb|gb)\b", s)
    if m:
        f["max_size"] = int(float(m.group(2)) * UNITS[m.group(3)])
    day0 = dt.datetime(now.year, now.month, now.day)
    if re.search(r"\byesterday\b", s):
        f["newer_than"], f["older_than"] = (day0 - dt.timedelta(days=1)).timestamp(), day0.timestamp()
    elif re.search(r"\btoday\b", s):
        f["newer_than"] = day0.timestamp()
    elif re.search(r"\blast week\b|\bpast week\b|\bthis week\b", s):
        f["newer_than"] = (now - dt.timedelta(days=7)).timestamp()
    elif re.search(r"\blast month\b|\bpast month\b|\bthis month\b", s):
        f["newer_than"] = (now - dt.timedelta(days=31)).timestamp()
    elif re.search(r"\blast year\b|\bpast year\b|\bthis year\b", s):
        f["newer_than"] = (now - dt.timedelta(days=366)).timestamp()
    for word, folder in FOLDER_WORDS.items():
        if re.search(rf"\b{word}\b", s):
            f["folder_hint"] = folder
            break
    m = re.search(r"(?:containing|contains|with|with the phrase|phrase|word|words)\s+(?:the\s+)?(?:phrase\s+)?"
                  r"[\"']?([^\"'?.!]+)", s)
    if m:
        f["content_terms"] = [t for t in re.findall(r"[a-z0-9]+", m.group(1)) if t not in STOP]
    tokens = [t for t in re.findall(r"[a-z0-9][a-z0-9'\-]*", s) if t not in STOP and t not in APP_EXT
              and not t.isdigit()
              and t not in ("kb", "mb", "gb") and t not in ("than",)]
    if re.search(r"\blatest\b|\brecent\b|\blast\b", s) and not re.search(r"last (week|month|year)", s):
        f["latest_first"] = True
    f["tokens"] = list(dict.fromkeys(tokens + f["content_terms"]))
    return f
