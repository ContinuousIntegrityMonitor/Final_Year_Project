"""What a shell command shows about itself (T-24, ADR-014).

A command can hide anything: `python tool.py` says nothing about the files it opens. So this
module never claims that a command is safe because nothing was found. It answers three
questions, and each doubt goes the careful way:

- which files does the text name? (`paths`)
- which parts can do something the text does not show? (`Part.plain` is False)
- which websites does it contact? (`Part.places`; empty means not known)
"""

from __future__ import annotations

import glob
import os
import re
import shlex
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from cim.hook import git

# Programs that read and print, and cannot start another program or send anything.
_PLAIN = frozenset(
    "[ basename cat cd cmp comm cut diff dirname du echo egrep false fgrep file fold grep head "
    "ls md5sum mkdir nl od paste printf pwd readlink realpath rev rmdir sha1sum sha256sum sleep "
    "stat tac tail test touch tr tree true uniq wc whoami "
    # they change files, but only the ones they name
    "chmod cp ln mv rm tee".split()
)
_PLAIN_GIT = frozenset("add branch log rev-parse show status".split())
_PLAIN_GH = frozenset("api auth browse gist issue pr release repo run search status".split())
# Programs that are only for contact with another computer.
_SENDERS = frozenset(
    "curl wget ssh scp sftp rsync nc ncat netcat telnet ftp gh http https aws gcloud".split()
)
_COPIES = frozenset("cp ln mv tee".split())
# They use a folder's name, not what is in it.
_NAME_ONLY = frozenset(
    "[ basename cd dirname du echo ls mkdir printf pwd realpath rmdir stat test touch".split()
)
_SEPARATORS = frozenset({";", "&", "&&", "|", "||", "|&", "(", ")", "\n", ";;"})
_WRITES = frozenset({">", ">>", ">|", "&>", "&>>", "<>"})
_HIDDEN = re.compile(r"\$\(|`|<\(|>\(|\$\{[^}]*[^A-Za-z0-9_}]")
_SOCKET = re.compile(r"/dev/(?:tcp|udp)/([^/\s]+)")
_WORDS = re.compile(r"[^\s'\"`;|&<>()=,]+")
_ASSIGNED = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*", re.DOTALL)
# curl options that cannot change where the data goes. Any other option: place not known.
_CURL_FLAGS = frozenset("sSfLiIvkgG#")
_CURL_VALUES = frozenset("XHdFoTumAb")
_CURL_LONG = frozenset(
    "--silent --show-error --fail --location --include --head --verbose --compressed "
    "--request --header --data --data-raw --data-binary --data-urlencode --form --json "
    "--output --upload-file --user --max-time --url --get".split()
)
_CURL_LONG_ALONE = frozenset(
    "--silent --show-error --fail --location --include --head --verbose --compressed --get".split()
)
_CURL_SETTINGS = ((".curlrc",), ("_curlrc",), (".config", "curlrc"))
MOST_MATCHES = 200  # files one `*` is followed to


@dataclass(frozen=True)
class Part:
    """One program in the command line."""

    program: str
    plain: bool
    places: tuple[str, ...] = ()
    changes_git: bool = False  # which programs git starts, or where it sends code
    # What a known program does by itself, when it starts no other: work on this computer only,
    # or contact with the place it is set up for.
    own: Literal["local", "network"] | None = None
    local_git: bool = False  # git without the internet, but it may start other programs

    @property
    def sends(self) -> bool:
        """Sending is all it is for."""
        return self.program in _SENDERS or self.own == "network" or "/dev/tcp" in self.program

    @property
    def saves(self) -> bool:
        return self.program == "git" and not self.plain


@dataclass(frozen=True)
class Command:
    parts: tuple[Part, ...]
    paths: tuple[str, ...]  # every file the text names, made absolute
    written: tuple[str, ...]  # the ones it certainly writes
    opened: tuple[tuple[str, str], ...] = ()  # program and path, where contents can be read


def read_command(text: str, cwd: str) -> Command:
    """Never raises. A command that cannot be split counts as one part that hides something."""
    text = re.sub(r"\\\r?\n", "", text)  # an escaped line break joins two lines
    paths = dict.fromkeys(_loose_paths(text, cwd))
    try:
        words = _split(text)
    except ValueError:  # quotes that do not close, or a form shlex does not know
        return Command((Part("?", False),), tuple(paths), ())
    parts: list[Part] = []
    written: dict[str, None] = {}
    opened: dict[tuple[str, str], None] = {}
    folder = cwd
    for words_of_part, inputs, targets in _simple_commands(words):
        for target in targets:
            written.update(dict.fromkeys(_expand(target, folder)))
        if not words_of_part:
            continue
        part = _part(words_of_part, [*inputs, *targets], folder)
        parts.append(part)
        for word in [*words_of_part, *inputs]:
            # Git names a file in an older version as "HEAD:.env". The ":" of a web address is not
            # split: what is left would look like the path of another computer on Windows.
            between = r"[=@,]|:(?!//[^/])" if part.program == "git" else r"[=@,]"
            for piece in {word, *re.split(between, word)}:
                named = dict.fromkeys(_expand(piece, folder))
                paths.update(named)
                if part.program not in _NAME_ONLY and word is not words_of_part[0]:
                    opened.update(dict.fromkeys((part.program, path) for path in named))
        if part.program in _COPIES:
            names = [word for word in words_of_part[1:] if not word.startswith("-")]
            for name in names if part.program == "tee" else names[-1:]:
                written.update(dict.fromkeys(_expand(name, folder)))
        if part.program == "cd" and len(words_of_part) > 1:
            folder = next(_expand(words_of_part[1], folder), folder)
    if _HIDDEN.search(text):
        parts.append(Part("$(...)", False))
    paths.update(written)
    return Command(tuple(parts), tuple(paths), tuple(written), tuple(opened))


def _split(text: str) -> list[str]:
    lexer = shlex.shlex(text, posix=True, punctuation_chars="();<>|&\n")
    lexer.whitespace = " \t\r"
    lexer.commenters = ""  # a "#" inside a word is not a comment, and hiding text is worse
    lexer.whitespace_split = True
    words: list[str] = []
    for word in lexer:
        # Neighbouring signs come as one piece, such as ">\n" or ");".
        if word and set(word) <= set("();<>|&\n"):
            words += re.findall(r"&>>|&>|>>|>\||<>|<<<|<<|&&|\|\||\|&|;;|[();<>|&\n]", word)
        else:
            words.append(word)
    return words


def _simple_commands(words: list[str]) -> Iterator[tuple[list[str], list[str], list[str]]]:
    """Each program with its words, the files it is fed, and the files its output goes to."""
    current: list[str] = []
    inputs: list[str] = []
    targets: list[str] = []
    after = ""
    for word in words:
        if word in _SEPARATORS:
            # ">& 2" and "2>&1" arrive as ">" and "&": that is not a new command.
            if after in _WRITES and word == "&":
                after = ""
                continue
            if current or inputs or targets:
                yield current, inputs, targets
            current, inputs, targets, after = [], [], [], ""
        elif word in _WRITES or word in ("<", "<<", "<<<"):
            after = word
        elif after in _WRITES:
            targets.append(word)
            after = ""
        elif after:
            inputs.append(word)
            after = ""
        else:
            current.append(word)
    if current or inputs or targets:
        yield current, inputs, targets


def _part(words: list[str], files: list[str], folder: str) -> Part:
    text = " ".join([*words, *files])
    sockets = tuple(_SOCKET.findall(text))
    if sockets:
        return Part("/dev/tcp", False, sockets)
    rest = list(words)
    while rest and _ASSIGNED.fullmatch(rest[0]):
        # LD_PRELOAD=x or PATH=x can turn any program into another one.
        if len(rest) > 1:
            return Part(rest[-1], False)
        return Part("=", True)
    program = rest[0]
    name = program.rsplit("/", 1)[-1]
    if name == "curl":
        return Part(name, False, _curl_places(rest[1:]))
    if "/" in program and not program.startswith(("/bin/", "/usr/bin/")):
        return Part(program, False)  # a file called ./cat is not cat
    if "\\\\" in text or text.startswith("//"):
        return Part(name, False)  # a Windows network share
    if name == "git":
        sub = rest[1] if len(rest) > 1 else ""
        reads = sub in _PLAIN_GIT and not any("--ext-diff" in word for word in rest)
        return Part(
            name,
            reads and not git.starts_programs(folder),
            changes_git=git.changes_settings(rest[1:]),
            own=git.own_work(rest[1:], folder),
            local_git=git.is_local(rest[1:]),
        )
    if name == "gh":
        # It needs its own key. `gh alias` and `gh extension` can start other programs.
        known = len(rest) > 1 and rest[1] in _PLAIN_GH
        return Part(name, False, own="network" if known else None)
    if name in ("ssh", "scp", "sftp"):
        risky = any(re.match(r"-[A-Za-z0-9]*[oFSJP]", word) for word in rest[1:])
        return Part(name, False, own=None if risky else "network")
    return Part(name, name in _PLAIN)


def _curl_places(words: list[str]) -> tuple[str, ...]:
    """The websites curl contacts, or nothing when an option could send it elsewhere."""
    home = os.path.expanduser("~")
    if any(os.path.exists(os.path.join(home, *name)) for name in _CURL_SETTINGS):
        return ()  # curl also takes options from there
    addresses: list[str] = []
    position = 0
    while position < len(words):
        word = words[position]
        position += 1
        if word.startswith("--"):
            option, equals, value = word.partition("=")
            if option not in _CURL_LONG:
                return ()
            if option in _CURL_LONG_ALONE or equals:
                continue
            if position >= len(words):
                return ()
            if option == "--url":
                addresses.append(words[position])
            position += 1
        elif word.startswith("-") and len(word) > 1:
            for index, letter in enumerate(word[1:], start=1):
                if letter in _CURL_VALUES:
                    position += index == len(word) - 1  # its value is the next word
                    break
                if letter not in _CURL_FLAGS:
                    return ()
        else:
            addresses.append(word)
    hosts = [host_of(address) for address in addresses]
    known = tuple(host for host in hosts if host)
    return known if known and len(known) == len(hosts) else ()


def host_of(address: str) -> str:
    """The host an address goes to, or "" when it is not certain."""
    if any(sign in address for sign in "{}[]$\\ \t") or not address.isascii():
        return ""  # curl builds several addresses from {} and [], and a \ is read two ways
    try:
        parts = urlsplit(address if "://" in address else f"http://{address}")
        return (parts.hostname or "").rstrip(".")
    except ValueError:
        return ""


def is_network_path(path: str) -> bool:
    """On Windows, only looking at such a path already contacts the host it names."""
    return os.name == "nt" and path.replace("\\", "/").startswith("//")


def _loose_paths(text: str, cwd: str) -> Iterator[str]:
    """Paths anywhere in the text, also inside a script given as one quoted word."""
    for spelled in {text, text.replace("\\", "/")}:
        for word in _WORDS.findall(spelled):
            if "/" in word or "." in word or word.startswith(("~", "id_")):
                yield from _expand(word, cwd)


def _expand(word: str, folder: str) -> Iterator[str]:
    """The files a word stands for. A name that does not exist is still a name."""
    if not word or "\0" in word or "://" in word or len(word) > 4096:
        return
    full = os.path.join(folder, os.path.expanduser(os.path.expandvars(word)))
    yield full
    if any(sign in full for sign in "*?[") and not is_network_path(full):
        try:
            for number, match in enumerate(glob.iglob(full, include_hidden=True)):
                if number >= MOST_MATCHES:
                    return
                yield match
        except (OSError, re.error):
            return
