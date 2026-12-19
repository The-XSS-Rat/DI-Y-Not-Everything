#!/usr/bin/env python3
"""DI-Y-Not-Everything: describe a system once, promise what must survive, check it.

An early start. It parses a .diy file, checks the promises against a simple
placement model, and draws text wireframes. See README.md for the model.
"""

import re
import sys
from dataclasses import dataclass, field


class CompileError(Exception):
    pass


@dataclass
class Service:
    name: str
    outside: bool = False
    instances: int = 0
    needs: list = field(default_factory=list)
    rules: list = field(default_factory=list)  # (from, to, dependency, "down"|"back")


@dataclass
class Screen:
    name: str
    shows: list = field(default_factory=list)
    buttons: list = field(default_factory=list)  # (label, service)
    messages: dict = field(default_factory=dict)  # (service, state) -> text


@dataclass
class Promise:
    screen: str
    target: str  # "any rack", "any site", or a name
    within: str = ""

    @property
    def text(self):
        return f"{self.screen} works when {self.target} down"


@dataclass
class System:
    sites: dict = field(default_factory=dict)  # name -> rack count
    hardware: dict = field(default_factory=dict)  # site -> [(kind, count, model)]
    databases: dict = field(default_factory=dict)  # name -> [site]
    services: dict = field(default_factory=dict)
    screens: dict = field(default_factory=dict)
    promises: list = field(default_factory=list)


@dataclass
class Failure:
    promise: str
    reason: str
    fix: str


# --- parsing ---------------------------------------------------------------

TOKEN = re.compile(r'(?P<skip>[ \t\r]+|#[^\n]*)|(?P<newline>\n)|(?P<string>"[^"\n]*")'
                   r'|(?P<word>[A-Za-z0-9_]+)|(?P<punct>[{}=,:])|(?P<bad>.)')


class Parser:
    def __init__(self, source):
        self.tokens = []
        line = 1
        for match in TOKEN.finditer(source):
            kind = match.lastgroup
            if kind == "newline":
                line += 1
            elif kind == "bad":
                raise CompileError(f"line {line}: unexpected character {match.group()!r}")
            elif kind != "skip":
                self.tokens.append((match.group(), line))
        self.pos = 0
        self.system = System()
        self.references = []  # (line, check) run once everything is declared

    @property
    def line(self):
        if not self.tokens:
            return 1
        return self.tokens[min(self.pos, len(self.tokens) - 1)][1]

    def fail(self, message, line=None):
        raise CompileError(f"line {line or self.line}: {message}")

    def peek(self):
        return self.tokens[self.pos][0] if self.pos < len(self.tokens) else None

    def next(self):
        token = self.peek()
        if token is None:
            self.fail("unexpected end of file")
        self.pos += 1
        return token

    def accept(self, word):
        if self.peek() == word:
            self.pos += 1
            return True
        return False

    def expect(self, *words):
        for word in words:
            if not self.accept(word):
                self.fail(f"expected {word!r}, found {self.peek() or 'end of file'!r}")

    def name(self):
        token = self.peek()
        if token is None or not re.fullmatch(r"[A-Za-z_]\w*", token):
            self.fail(f"expected a name, found {token or 'end of file'!r}")
        return self.next()

    def new_name(self):
        line = self.line
        name = self.name()
        s = self.system
        if any(name in group for group in (s.sites, s.databases, s.services, s.screens)):
            self.fail(f"{name} is already defined", line)
        return name

    def count(self):
        token = self.next()
        if not re.fullmatch(r"x[1-9]\d*", token):
            self.fail(f"expected a count like x4, found {token!r}")
        return int(token[1:])

    def string(self):
        token = self.next()
        if not token.startswith('"'):
            self.fail(f"expected a quoted string, found {token!r}")
        return token[1:-1]

    def names(self):
        found = [self.name()]
        while self.accept(","):
            found.append(self.name())
        return found

    def parse(self):
        statements = {"site": self.site, "database": self.database, "service": self.service,
                      "screen": self.screen, "promise": self.promise}
        while self.peek() is not None:
            handler = statements.get(self.peek())
            if handler is None:
                self.fail(f"unknown statement {self.peek()!r}")
            self.next()
            handler()
        for line, check in self.references:
            problem = check()
            if problem:
                self.fail(problem, line)
        return self.system

    def site(self):
        name = self.new_name()
        s = self.system
        if self.accept("="):
            self.expect("copy", "of")
            original = self.name()
            if original not in s.sites:
                self.fail(f"unknown site {original}")
            s.sites[name] = s.sites[original]
            s.hardware[name] = list(s.hardware[original])
            return
        self.expect("{", "rack")
        racks = self.count()
        hardware = []
        self.expect("{")
        while not self.accept("}"):
            kind = self.name()
            count = self.count()
            model = ""
            # A word followed by a count starts the next item; anything else is a model.
            following = self.tokens[self.pos + 1][0] if self.pos + 1 < len(self.tokens) else ""
            if self.peek() not in (",", "}") and not re.fullmatch(r"x\d+", following):
                model = self.name()
            hardware.append((kind, count, model))
            self.accept(",")
        self.expect("}")
        s.sites[name] = racks
        s.hardware[name] = hardware

    def database(self):
        name = self.new_name()
        line = self.line
        self.expect("in")
        sites = self.names()
        self.system.databases[name] = sites
        for site in sites:
            self.references.append(
                (line, lambda site=site: None if site in self.system.sites else f"unknown site {site}"))

    def service(self):
        line = self.line
        service = Service(self.new_name())
        self.system.services[service.name] = service
        if self.accept("outside"):
            service.outside = True
            return
        service.instances = self.count()
        self.expect("across", "racks", "{")
        while not self.accept("}"):
            if self.accept("needs"):
                service.needs += self.names()
                continue
            before = self.name()
            self.expect("becomes")
            after = self.name()
            self.expect("when")
            dependency = self.name()
            event = self.next()
            if event not in ("down", "back"):
                self.fail(f"expected 'down' or 'back', found {event!r}")
            service.rules.append((before, after, dependency, event))

        def check():
            s = self.system
            if not s.sites:
                return f"{service.name} runs across racks, but no site is defined"
            for need in service.needs:
                if need not in s.services and need not in s.databases:
                    return f"{service.name} needs unknown {need}"
            for rule in service.rules:
                if rule[2] not in service.needs:
                    return f"{service.name} reacts to {rule[2]} but does not need it"
            if has_loop(s, service.name, set()):
                return f"{service.name} is part of a needs loop"
        self.references.append((line, check))

    def screen(self):
        screen = Screen(self.new_name())
        self.system.screens[screen.name] = screen
        self.expect("{")
        while not self.accept("}"):
            line = self.line
            if self.accept("shows"):
                screen.shows += self.names()
            elif self.accept("button"):
                label = self.name()
                self.expect("calls")
                target = self.name()
                screen.buttons.append((label, target))
                self.references.append(
                    (line, lambda t=target: None if t in self.system.services else f"unknown service {t}"))
            elif self.accept("when"):
                target, state = self.name(), self.name()
                self.expect(":")
                screen.messages[(target, state)] = self.string()

                def check(t=target, state=state):
                    service = self.system.services.get(t)
                    if service is None:
                        return f"unknown service {t}"
                    if state not in [rule[1] for rule in service.rules]:
                        return f"{t} never becomes {state}"
                self.references.append((line, check))
            else:
                self.fail(f"unknown screen line {self.peek()!r}")

    def promise(self):
        line = self.line
        screen = self.name()
        self.expect("works", "when")
        if self.accept("any"):
            kind = self.next()
            if kind not in ("rack", "site"):
                self.fail(f"expected 'any rack' or 'any site', found 'any {kind}'")
            target = f"any {kind}"
        else:
            target = self.name()
        self.expect("down")
        promise = Promise(screen, target)
        if self.accept(","):
            self.expect("within")
            promise.within = self.next()
            if not re.fullmatch(r"\d+(ms|s|m)", promise.within):
                self.fail(f"expected a time like 60s, found {promise.within!r}")
        self.system.promises.append(promise)

        def check():
            s = self.system
            if screen not in s.screens:
                return f"unknown screen {screen}"
            known = (s.sites, s.databases, s.services)
            if not target.startswith("any ") and not any(target in group for group in known):
                return f"unknown {target}"
        self.references.append((line, check))


def has_loop(system, name, seen):
    if name in seen:
        return True
    service = system.services.get(name)
    return bool(service) and any(has_loop(system, n, seen | {name}) for n in service.needs)


def parse(source):
    return Parser(source).parse()


# --- checking --------------------------------------------------------------

def all_racks(system):
    """Every rack, alternating between sites so instances spread over sites first."""
    deepest = max(system.sites.values(), default=0)
    return [(site, n) for n in range(deepest)
            for site, count in system.sites.items() if n < count]


def racks_of(system, name):
    if name in system.databases:
        return {r for r in all_racks(system) if r[0] in system.databases[name]}
    racks = all_racks(system)
    return {racks[i % len(racks)] for i in range(system.services[name].instances)}


def blocked(system, name, down_racks, down_names, consumer=None):
    """What stops `name` from answering, as (culprit, who needed it). Empty means it works."""
    if name in down_names:
        return [(name, consumer)]
    service = system.services.get(name)
    if service and service.outside:
        return []
    if racks_of(system, name) <= down_racks:
        return [(name, consumer)]
    if service is None:
        return []
    handled = {rule[2] for rule in service.rules if rule[0] == "ok" and rule[3] == "down"}
    problems = []
    for need in service.needs:
        if need not in handled:
            problems += blocked(system, need, down_racks, down_names, name)
    return problems


def scenarios(system, target):
    """The failures a promise covers, as (racks down, names down)."""
    racks = all_racks(system)
    if target == "any rack":
        return [({rack}, set()) for rack in racks]
    if target == "any site":
        return [({r for r in racks if r[0] == site}, set()) for site in system.sites]
    if target in system.sites:
        return [({r for r in racks if r[0] == target}, set())]
    return [(set(), {target})]


def explain(system, culprit, consumer, down_racks, down_names):
    if culprit in down_names:
        if consumer is None:
            return (f"The screen calls {culprit} directly, so nothing can stand in for it.",
                    "put a service with a fallback in front of it, or drop the promise.")
        return (f"{consumer} has no fallback when {culprit} is down.",
                f"add `ok becomes ... when {culprit} down` to {consumer}, or drop the promise.")
    if culprit in system.databases:
        sites = system.databases[culprit]
        spare = [s for s in system.sites if s not in sites]
        place = " and ".join(sites)
        if len(racks_of(system, culprit)) == 1:
            place = f"one rack in {place}"
        add = f"add a copy in {spare[0]}" if spare else "add a site with a copy"
        return f"{culprit} only lives in {place}.", f"{add}, or drop the promise."
    lost = ", ".join(f"{site} rack {n + 1}" for site, n in sorted(down_racks))
    return (f"{culprit} has no instance left when {lost} goes down.",
            f"run more instances of {culprit} or add racks, or drop the promise.")


def check(system):
    """Return one Failure for each promise that cannot be kept."""
    failures = []
    for promise in system.promises:
        called = [service for _, service in system.screens[promise.screen].buttons]
        for down_racks, down_names in scenarios(system, promise.target):
            problems = [p for name in called
                        for p in blocked(system, name, down_racks, down_names)]
            if problems:
                reason, fix = explain(system, *problems[0], down_racks, down_names)
                failures.append(Failure(promise.text, reason, fix))
                break
    return failures


# --- wireframes ------------------------------------------------------------

def dependencies(system, names):
    found = []
    for name in names:
        service = system.services.get(name)
        for item in [name] + dependencies(system, service.needs if service else []):
            if item not in found:
                found.append(item)
    return found


def frame(title, lines):
    width = max(len(line) for line in [title] + lines) + 2
    edge = "+" + "-" * width + "+"
    body = [f"| {line.ljust(width - 2)} |" for line in lines]
    return "\n".join([title, edge] + body + [edge])


def wireframes(system):
    """One text wireframe per screen and per single thing that can be down."""
    frames = []
    for screen in system.screens.values():
        called = [service for _, service in screen.buttons]
        page = [f"[ {item} ]" for item in screen.shows]
        page += [f"( {label} )" for label, _ in screen.buttons]
        frames.append(frame(f"{screen.name}: everything up", page))
        for down in dependencies(system, called):
            title = f"{screen.name}: {down} down"
            if any(blocked(system, name, set(), {down}) for name in called):
                frames.append(frame(title, page + ["!! NOT HANDLED: this screen stops working"]))
                continue
            messages = []
            for name, service in system.services.items():
                for before, state, dependency, event in service.rules:
                    if (before, dependency, event) == ("ok", down, "down"):
                        if (name, state) in screen.messages:
                            messages.append(screen.messages[(name, state)])
            frames.append(frame(title, page + (messages or ["(no message written for this)"])))
    return "\n\n".join(frames)


# --- command line ----------------------------------------------------------

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: diy_not_everything.py FILE.diy", file=sys.stderr)
        return 2
    try:
        with open(argv[0], encoding="utf-8") as handle:
            system = parse(handle.read())
    except (OSError, UnicodeDecodeError, CompileError) as error:
        print(f"{argv[0]}: {error}", file=sys.stderr)
        return 2

    failures = check(system)
    for failure in failures:
        print(f"Broken promise: {failure.promise}\n  {failure.reason}\n  Fix: {failure.fix}\n")
    if failures:
        return 1

    print(f"All {len(system.promises)} promises hold.")
    for promise in system.promises:
        if promise.within:
            print(f"Note: the time limit in '{promise.text}, within {promise.within}' "
                  f"- {promise.within} is not checked yet.")
    print()
    print(wireframes(system))
    return 0


if __name__ == "__main__":
    sys.exit(main())
