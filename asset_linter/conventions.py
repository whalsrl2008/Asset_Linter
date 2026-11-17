"""Naming convention logic.

Pure Python (no bpy) so it can be tested outside Blender.
A name is checked as  <prefix><body><suffix>,  e.g.  T_WoodFloor_N.
"""

import re
from dataclasses import dataclass
from typing import NamedTuple

OK = 'OK'
WARNING = 'WARNING'
ERROR = 'ERROR'

CASE_ITEMS = [
    ('ANY', "Any", "Do not enforce letter case"),
    ('PASCAL', "PascalCase", "WoodenChair_01"),
    ('CAMEL', "camelCase", "woodenChair_01"),
    ('SNAKE', "snake_case", "wooden_chair_01"),
    ('UPPER_SNAKE', "UPPER_SNAKE", "WOODEN_CHAIR_01"),
]
CASE_LABELS = {key: label for key, label, _ in CASE_ITEMS}

NUMBERED_RE = re.compile(r"\.\d{3,}$")
EXTENSION_RE = re.compile(r"\.(png|jpe?g|tga|tiff?|exr|hdr|bmp|webp|psd|dds|ktx2?)$", re.IGNORECASE)
INVALID_RE = re.compile(r"[^A-Za-z0-9_]")
_NON_ALNUM_RE = re.compile(r"[^A-Za-z0-9]+")
_CAMEL_SPLIT_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")

BODY_RE = {
    'PASCAL': re.compile(r"^[A-Z0-9][A-Za-z0-9]*(?:_[A-Z0-9][A-Za-z0-9]*)*$"),
    'CAMEL': re.compile(r"^[a-z][A-Za-z0-9]*(?:_[A-Z0-9][A-Za-z0-9]*)*$"),
    'SNAKE': re.compile(r"^[a-z0-9]+(?:_[a-z0-9]+)*$"),
    'UPPER_SNAKE': re.compile(r"^[A-Z0-9]+(?:_[A-Z0-9]+)*$"),
}


@dataclass
class Rule:
    prefix: str = ""
    suffix: str = ""
    case: str = 'ANY'
    pattern: str = ""
    suffix_label: str = ""


@dataclass
class General:
    max_length: int = 64
    ascii_only: bool = True
    forbid_numbered: bool = True


def body_of(name, rule):
    body = name
    if rule.prefix and body.startswith(rule.prefix):
        body = body[len(rule.prefix):]
    if rule.suffix and body.endswith(rule.suffix):
        body = body[:-len(rule.suffix)]
    return body


def check(name, rule, general, strip_extension=False):
    """Return a list of (severity, message) for every convention violation."""
    if not name:
        return [(ERROR, "Empty name")]

    issues = []
    core = name
    if NUMBERED_RE.search(core):
        if general.forbid_numbered:
            issues.append((WARNING, "Duplicate numbering ('.001')"))
        core = NUMBERED_RE.sub("", core)
    if strip_extension and EXTENSION_RE.search(core):
        issues.append((WARNING, "File extension in name"))
        core = EXTENSION_RE.sub("", core)

    if general.ascii_only and not core.isascii():
        issues.append((ERROR, "Non-ASCII characters"))
    if any(c.isspace() for c in core):
        issues.append((ERROR, "Contains spaces"))
    bad = sorted({c for c in INVALID_RE.findall(core) if c.isascii() and not c.isspace()})
    if bad:
        issues.append((ERROR, "Invalid characters: " + " ".join(bad)))

    if rule.prefix and not core.startswith(rule.prefix):
        issues.append((ERROR, f"Missing prefix '{rule.prefix}'"))
    if rule.suffix and not core.endswith(rule.suffix):
        label = f" ({rule.suffix_label})" if rule.suffix_label else ""
        issues.append((WARNING, f"Missing suffix '{rule.suffix}'{label}"))

    body = body_of(core, rule)
    if not body:
        issues.append((ERROR, "Nothing between prefix and suffix"))
    elif rule.case != 'ANY' and not BODY_RE[rule.case].match(body):
        issues.append((WARNING, f"Should be {CASE_LABELS[rule.case]}"))

    if general.max_length and len(name) > general.max_length:
        issues.append((WARNING, f"Longer than {general.max_length} characters"))

    if rule.pattern:
        try:
            if not re.fullmatch(rule.pattern, name):
                issues.append((ERROR, "Does not match custom pattern"))
        except re.error:
            issues.append((ERROR, "Custom pattern is not a valid regex"))

    return issues


class Evaluation(NamedTuple):
    status: str
    issues: list  # [(severity, message)]
    suggestion: str  # what the row's fix does, "" when there is nothing to apply


def status_of(issues):
    severities = {severity for severity, _ in issues}
    if ERROR in severities:
        return ERROR
    if WARNING in severities:
        return WARNING
    return OK


def tokenize(text, split_camel=True):
    tokens = []
    for chunk in _NON_ALNUM_RE.split(text):
        if not chunk:
            continue
        if split_camel:
            tokens.extend(t for t in _CAMEL_SPLIT_RE.split(chunk) if t)
        else:
            tokens.append(chunk)
    return tokens


def _capitalize(token):
    # Keep short acronyms such as LOD or UV intact.
    if token.isdigit() or (token.isupper() and len(token) <= 3):
        return token
    return token[:1].upper() + token[1:].lower()


def _join_words(words):
    """Concatenate words, but keep numbers as their own '_'-separated segment."""
    segments = []
    current = ""
    for word in words:
        if word.isdigit():
            if current:
                segments.append(current)
                current = ""
            segments.append(word)
        else:
            current += word
    if current:
        segments.append(current)
    return "_".join(segments)


def make_body(tokens, case):
    if not tokens:
        return ""
    if case == 'PASCAL':
        return _join_words([_capitalize(t) for t in tokens])
    if case == 'CAMEL':
        return _join_words([tokens[0].lower()] + [_capitalize(t) for t in tokens[1:]])
    if case == 'SNAKE':
        return "_".join(t.lower() for t in tokens)
    if case == 'UPPER_SNAKE':
        return "_".join(t.upper() for t in tokens)
    return "_".join(tokens)


def _clean(text):
    return EXTENSION_RE.sub("", NUMBERED_RE.sub("", text))


def suggest(name, rule, *, strip_prefixes=(), strip_suffixes=(), drop_words=(),
            fallback="Asset", is_taken=lambda candidate: False):
    """Build a convention-conforming name from an existing one."""
    base = _clean(name)

    for prefix in sorted({p for p in strip_prefixes if p}, key=len, reverse=True):
        if base.lower().startswith(prefix.lower()):
            base = base[len(prefix):]
            break
    for suffix in sorted({s for s in strip_suffixes if s}, key=len, reverse=True):
        if len(base) > len(suffix) and base.lower().endswith(suffix.lower()):
            base = base[:-len(suffix)]
            break

    split_camel = rule.case != 'ANY'
    tokens = tokenize(base, split_camel)
    drop = {w.lower() for w in drop_words}
    while len(tokens) > 1 and tokens[-1].lower() in drop:
        tokens.pop()
    while len(tokens) > 1 and tokens[0].lower() in drop:
        tokens.pop(0)

    body = (make_body(tokens, rule.case)
            or make_body(tokenize(_clean(fallback), split_camel), rule.case)
            or make_body(["Asset"], rule.case))

    candidate = f"{rule.prefix}{body}{rule.suffix}"
    number = 1
    while is_taken(candidate):
        candidate = f"{rule.prefix}{body}_{number:02d}{rule.suffix}"
        number += 1
    return candidate
