"""Verdandi: a strict YAML reader, because the Python standard library has none.

It understands what workflow files are written with: nested lists and tables, strings of every kind, brackets, anchors. For what
it does not understand (tags, "? ", "<<", a second document, a repeated key, a tab in the indent) it raises Odd, and for the bot
that is "not checked". To read a file unlike GitHub and say nothing is worse than not to read it. Numbers and true/false
stay strings.
"""
from __future__ import annotations

import re

DEEP = 50  # nesting; real files go up to ten
FOREIGN = re.compile(r"[^\t\n -~\u00a0-\u2027\u202a-\ud7ff\ue000-\ufefe\uff00-\ufffd\U00010000-\U0010ffff]")  # forbidden by YAML
QUOTED = re.compile(r""""((?:[^"\\]|\\.)*)"|'((?:[^']|'')*)'""", re.S)
BORDER = re.compile(r"(?:---|\.\.\.)(?=[ \t]|$)")  # the border between documents: a file has one
AFTER_KEY = re.compile(r"[ \t]*:(?=[ \t]|$)")
HEADER = re.compile(r"[|>]([+-]?)([1-9]?)([+-]?)[ \t]*(?:[ \t]#.*)?")
ANCHOR = re.compile(r"[&*]([\w.\-]{1,100})(?=[ \t]|$)")
ESCAPES = {"0": "\0", "a": "\a", "b": "\b", "t": "\t", "\t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r", "e": "\x1b",
           " ": " ", '"': '"', "/": "/", "\\": "\\", "N": "\x85", "_": "\xa0", "L": "\u2028", "P": "\u2029"}
UNESCAPE = re.compile(r"\\(?:x([0-9A-Fa-f]{2})|u([0-9A-Fa-f]{4})|U([0-9A-Fa-f]{8})|(.))", re.S)
STOPS = "-?:,[]{}#&*!|>'\"%@`"  # a plain string does not start with these


class Odd(ValueError):
    """The reader does not understand this notation."""


class Word(str):
    """A string from the file. note is the comment that follows it in the same line."""
    note = ""


def unescape(found):
    code = found[1] or found[2] or found[3]
    if code:
        return chr(int(code, 16))  # over 0x10ffff is a ValueError, and so is Odd
    if found[4] not in ESCAPES:
        raise Odd("escape")
    return ESCAPES[found[4]]


def note_at(text, start=0):
    """Where a comment starts: # at the start or after a space. If there is none, the length of the string."""
    at = text.find("#", start)
    while at > 0 and text[at - 1] not in " \t":
        at = text.find("#", at + 1)
    return len(text) if at < 0 else at


def bare(text):
    """A plain string inside a block: it cannot contain "a: b"."""
    text = text.strip(" \t")
    if re.search(r":(?=[ \t]|$)", text):
        raise Odd("colon")
    return text


class Reader:
    def __init__(self, text):
        self.lines = re.sub(r"\r\n", "\n", text).split("\n")
        if FOREIGN.search("\n".join(self.lines)):  # a lone \r too: some take it for the end of a line, some do not
            raise Odd("character")
        self.at, self.names, self.depth, self.fresh = 0, {}, 0, []

    def read(self):
        self.skip()
        if self.at < len(self.lines) and re.fullmatch(r"---([ \t]+(#.*)?)?", self.lines[self.at]):
            self.at += 1
            self.skip()
        if any(map(BORDER.match, self.lines[self.at:])):
            raise Odd("border")
        value = self.block(self.indent(), -1) if self.at < len(self.lines) else None
        self.skip()
        if self.at < len(self.lines):
            raise Odd("tail")
        return value

    # ------------------------------------------------ lines

    def skip(self):
        """Skip what is empty and the comments."""
        while self.at < len(self.lines) and (not (text := self.lines[self.at].lstrip(" \t")) or text[0] == "#"):
            self.at += 1

    def indent(self):
        line = self.lines[self.at]
        found = len(line) - len(line.lstrip(" "))
        if line[found] == "\t":
            raise Odd("tab")
        return found

    # ------------------------------------------------ blocks

    def block(self, n, parent):
        """Everything that starts in this line with indent n; parent is the indent of what it lies in."""
        self.depth += 1
        if self.depth > DEEP:
            raise Odd("depth")
        rest = self.lines[self.at][n:]
        if re.match(r"-(?=[ \t]|$)", rest):
            value = self.sequence(n)
        elif self.key(rest):
            value = self.mapping(n)
        else:
            value = self.inline(n, parent, False)
        self.depth -= 1
        return value

    def sequence(self, n):
        found = []
        while self.at < len(self.lines) and self.indent() == n and re.match(r"-(?=[ \t]|$)", self.lines[self.at][n:]):
            line = self.lines[self.at]
            rest = line[n + 1:]
            start = n + 1 + len(rest) - len(rest.lstrip(" "))
            if self.key(line[start:]) or re.match(r"-(?=[ \t]|$)", line[start:]):  # "- uses: x": a table right after the dash
                self.lines[self.at] = " " * start + line[start:]
                found.append(self.block(start, n))
            else:
                found.append(self.inline(start, n, False))
            self.skip()
        if self.at < len(self.lines) and self.indent() > n:
            raise Odd("indent")
        return found

    def mapping(self, n):
        found = {}
        while self.at < len(self.lines) and (here := self.indent()) >= n:
            taken = self.key(self.lines[self.at][n:]) if here == n else None
            if not taken:
                raise Odd("key")
            key, start = taken
            if key in found or key == "<<":
                raise Odd("key")
            found[key] = self.inline(n + start, n, True)
            self.skip()
        return found

    @staticmethod
    def key(rest):
        """"name:" at the start → (name, where the colon ended)."""
        if quoted := QUOTED.match(rest):
            after = AFTER_KEY.match(rest, quoted.end())
            return (unquote(quoted), after.end()) if after else None
        if not rest or (rest[0] in STOPS and not (rest[0] in "-?:" and rest[1:2].strip(" \t"))):
            return None
        found = re.search(r":(?=[ \t]|$)", rest)
        if not found or note_at(rest) < found.start():
            return None
        return rest[:found.start()].rstrip(" \t"), found.end()

    def inline(self, start, parent, in_mapping):
        """The value that starts in this line at start; parent is the indent of its owner."""
        line = self.lines[self.at]
        start += len(line[start:]) - len(line[start:].lstrip(" \t"))
        rest = line[start:]
        if not rest or rest[0] == "#":
            self.at += 1
            self.skip()
            if self.at == len(self.lines) or (n := self.indent()) < parent:
                return None
            if n > parent:
                return self.block(n, parent)
            return self.sequence(n) if in_mapping and re.match(r"-(?=[ \t]|$)", self.lines[self.at][n:]) else None
        if rest[0] in "&*":
            if not (found := ANCHOR.match(rest)):
                raise Odd("anchor")
            if rest[0] == "&":
                value = self.inline(start + found.end(), parent, in_mapping)
                if found[1] in self.names:
                    raise Odd("anchor")
                self.names[found[1]] = value
                return value
            if found[1] not in self.names:
                raise Odd("alias")
            self.ending(rest[found.end():])
            return self.names[found[1]]
        if rest[0] in "|>":
            return self.literal(rest, parent)
        if rest[0] in "\"'[{":
            self.fresh, first = [], self.at
            value, end = self.word(start) if rest[0] in "\"'" else self.flow(start)
            note = self.ending(self.lines[self.at][end:])
            for word in self.fresh if self.at == first + 1 else ():  # - {uses: a/b@… } # v1: the comment is about what is inside
                word.note = note
            return value
        if rest[0] in STOPS and not (rest[0] in "-?:" and rest[1:2].strip(" \t")):
            raise Odd("start")
        return self.simple(rest, parent)

    def ending(self, rest):
        """After a value there is nothing or a comment; → the comment. Moves on to the next line."""
        if rest.strip(" \t") and not re.match(r"[ \t]+#", rest):
            raise Odd("tail")
        self.at += 1
        return rest.partition("#")[2].strip(" \t")

    def simple(self, rest, parent):
        """A string without quotes; it may go on below with a bigger indent."""
        end = note_at(rest)
        parts, note = [bare(rest[:end])], rest[end + 1:]
        self.at += 1
        while end == len(rest):
            mark, blank = self.at, 0
            while self.at < len(self.lines) and not self.lines[self.at].strip(" \t"):
                self.at, blank = self.at + 1, blank + 1
            if self.at == len(self.lines) or self.indent() <= parent or self.lines[self.at].lstrip(" ")[0] == "#":
                self.at = mark
                break
            rest = self.lines[self.at]
            end = note_at(rest)
            parts += ["\n" * blank or " ", bare(rest[:end])]
            note = rest[end + 1:]
            self.at += 1
        word = Word("".join(parts))
        word.note = note.strip(" \t")
        return word

    def literal(self, header, parent):
        """| and >: text as it is. What is inside is not keys, even if it looks like them."""
        found = HEADER.fullmatch(header)
        if not found or (found[1] and found[3]):
            raise Odd("literal")
        self.at, parent = self.at + 1, max(parent, 0)
        body, n = [], parent + int(found[2]) if found[2] else None
        while self.at < len(self.lines):
            line = self.lines[self.at]
            here = len(line) - len(line.lstrip(" "))
            if here < len(line):
                if n is None:
                    if here <= parent:
                        break
                    n = here
                    if any(len(blank) > n for blank in body):
                        raise Odd("literal")
                if here < n:
                    if here > parent and line[here] != "#":
                        raise Odd("literal")
                    break
            body.append(line)
            self.at += 1
        texts = [line[n or 0:] for line in body]
        word = Word("\n".join(texts) if header[0] == "|" else re.sub(r"(?<=\S)\n(?=\S)", " ", "\n".join(texts)))
        word.note = header.partition("#")[2].strip(" \t")
        return word

    # ------------------------------------------------ quotes and brackets

    def word(self, start):
        """A string in quotes → (word, where it ended). It may take several lines."""
        first, text = self.at, self.lines[self.at][start:]
        while not (found := QUOTED.match(text)):
            if self.at + 1 == len(self.lines) or self.at - first > 200:
                raise Odd("quote")
            self.at += 1
            text += "\n" + self.lines[self.at]
        word = Word(unquote(found))
        self.fresh.append(word)
        last = found.end() - (text.rfind("\n") + 1) if self.at > first else start + found.end()
        return word, last

    def peek(self, at):
        """The next character inside brackets: spaces, line ends and comments are skipped."""
        while True:
            line = self.lines[self.at]
            while at < len(line) and line[at] in " \t":
                at += 1
            if at < len(line) and not (line[at] == "#" and (not at or line[at - 1] in " \t")):
                return line[at], at
            if self.at + 1 == len(self.lines):
                raise Odd("bracket")
            self.at, at = self.at + 1, 0

    def flow(self, at):
        """[…] or {…} → (value, where it ended)."""
        self.depth += 1
        if self.depth > DEEP:
            raise Odd("depth")
        opened, at = self.lines[self.at][at], at + 1
        found = [] if opened == "[" else {}
        while True:
            sign, at = self.peek(at)
            if sign == ("]" if opened == "[" else "}"):
                self.depth -= 1
                return found, at + 1
            value, at = self.item(sign, at)
            sign, at = self.peek(at)
            if opened == "{":
                if not isinstance(value, str) or value in found or value == "<<":
                    raise Odd("key")
                key, value = value, None
                if sign == ":":
                    sign, at = self.peek(at + 1)
                    if sign not in ",}":
                        value, at = self.item(sign, at)
                        sign, at = self.peek(at)
                found[key] = value
            else:
                found.append(value)
            if sign == ",":
                at += 1
            elif sign not in "]}":
                raise Odd("bracket")

    def item(self, sign, at):
        if sign in "[{":
            return self.flow(at)
        if sign in "\"'":
            return self.word(at)
        line = self.lines[self.at]
        if sign == "*":
            found = re.match(r"\*([\w.\-]{1,100})(?=[ \t,\]}]|$)", line[at:])
            if not found or found[1] not in self.names:
                raise Odd("alias")
            return self.names[found[1]], at + found.end()
        if sign in STOPS and not (sign == "-" and line[at + 1:at + 2].strip(" \t,[]{}")):
            raise Odd("start")
        end = at
        while end < len(line) and line[end] not in ",[]{}" and not (
                line[end] == ":" and (end + 1 == len(line) or line[end + 1] in " \t,[]{}")) and not (
                line[end] == "#" and line[end - 1] in " \t"):
            end += 1
        word = Word(line[at:end].rstrip(" \t"))
        self.fresh.append(word)
        return word, end


def unquote(found):
    """The text without quotes. A line break is a space, an empty line is a break, a backslash at the end joins two lines."""
    double = found[1] is not None
    parts = (found[1] if double else found[2]).split("\n")
    text, blank, glue = "", 0, ""
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        part = part.lstrip(" \t") if i else part
        held = double and not last and (len(part) - len(part.rstrip("\\"))) % 2
        if held:
            part = part[:-1]
        elif not last:
            part = part.rstrip(" \t")
            if double and (len(part) - len(part.rstrip("\\"))) % 2:  # "\ " at the end of a line
                raise Odd("escape")
        if i and not last and not part and not held:
            blank += 1
            continue
        text, blank, glue = text + ("\n" * blank or glue) + part, 0, "" if held else " "
    return UNESCAPE.sub(unescape, text) if double else text.replace("''", "'")


def load(text):
    """Text → lists, tables and words. Odd if it did not understand."""
    return Reader(text).read()
