"""Read the Compose command that keepmounts will hand on unchanged."""
import argparse
import os
from dataclasses import dataclass, field

from storage import identifier, portable_digest, require

VERSION = "0.2.5"
NAME = ("-p", "--project-name")
FILE = ("-f", "--file")
# Options that take a value, then options that take none.
COMPOSE = ({*NAME, *FILE, "--project-directory", "--env-file", "--profile", "--ansi", "--parallel", "--progress"},
           {"--all-resources", "--compatibility", "--dry-run"})
UP = ({"--pull", "--scale", "-t", "--timeout", "--wait-timeout", "--attach", "--no-attach", "--exit-code-from"},
      {"-d", "--detach", "--wait", "--no-build", "--force-recreate", "--no-recreate", "--always-recreate-deps",
       "--no-deps", "--no-start", "--remove-orphans", "-V", "--renew-anon-volumes", "--quiet-pull", "--quiet-build",
       "--abort-on-container-exit", "--abort-on-container-failure", "--attach-dependencies", "--menu",
       "--no-color", "--no-log-prefix", "--timestamps", "--dry-run"})
REFUSED = {
    "--build": "run docker compose build first, then up without --build",
    "-y": "leave out -y, it also answers yes when Compose asks to delete a volume",
    "--yes": "leave out --yes, it also answers yes when Compose asks to delete a volume",
    "-w": "up --watch is not supported",
    "--watch": "up --watch is not supported",
}


@dataclass
class Command:
    """compose starts Compose. flags stand before up. tail is all from up on, as given."""
    words: list
    compose: list
    tail: list = field(default_factory=list)
    flags: list = field(default_factory=list)
    up: list = field(default_factory=list)
    services: list = field(default_factory=list)

    def values(self, *names):
        return [value for name, value in self.flags + self.up if name in names]

    def has(self, *names):
        return bool(self.values(*names))

    def config(self, *args):
        """A command that prints the project that up would use."""
        return [*self.compose, *self.spelled("--dry-run"), *args]

    def renamed(self, project):
        """The same command under another project name."""
        return [*self.compose, "-p", project, *self.spelled(*NAME), *self.tail]

    def spelled(self, *without):
        return [word for name, value in self.flags if name not in without
                for word in ([name] if value is True else [name, value])]


def take(words, options):
    """Split leading options from words. Stops at the first word that is none."""
    valued, bare = options
    taken = []
    while words and words[0].startswith("-"):
        word = words.pop(0)
        name, sep, value = word.partition("=")
        if not word.startswith("--") and word[:2] in valued and len(word) > 2:
            name, value = word[:2], word[2:].removeprefix("=")
            sep = "="
        require(name not in REFUSED, REFUSED.get(name))
        if name in bare and not sep:
            taken.append((name, True))
            continue
        require(name in valued, f"cannot check with the option {word}, see the command guide")
        if not sep:
            require(words, f"{name} needs a value")
            value = words.pop(0)
        require(value != "-", "standard input cannot be read twice, use a file on disk")
        taken.append((name, value))
    return taken


def parse_command(words, project_only=False):
    program = os.path.basename(words[0]) if words else ""
    if program == "docker" and words[1:2] == ["compose"]:
        command = Command(words, words[:2])
    else:
        require(program == "docker-compose", "expected docker compose [options] up, or docker-compose")
        command = Command(words, words[:1])
    rest = words[len(command.compose):]
    command.flags = take(rest, COMPOSE)
    if project_only:
        require(not rest, "use --save with docker compose and project options only, without up or down")
        return command
    require(rest and rest[0] == "up", "only up is checked. Run other Compose commands without keepmounts")
    command.tail = rest.copy()
    rest.pop(0)
    while rest:
        command.up += take(rest, UP)
        if rest:
            command.services.append(identifier(rest.pop(0)))
    return command


def assignments(values):
    pairs = {}
    for value in values:
        key, sep, item = value.partition("=")
        require(sep and item and key not in pairs, "expected distinct SERVICE=VALUE options")
        pairs[identifier(key)] = item
    return pairs


def settings(argv, description):
    parser = argparse.ArgumentParser(prog="keepmounts", description=description, allow_abbrev=False,
                                     usage="%(prog)s [options] docker compose [options] up [options] [SERVICE...]\n"
                                           "       %(prog)s --save FILE docker compose [options]\n"
                                           "       %(prog)s --volumes [--sizes] (--project PROJECT | NAME...)",
                                     epilog="Status 78: the update was stopped or could not be checked. "
                                            "After a good check it is that of docker compose, or 0 if nothing was started.")
    version = VERSION
    if portable_digest() is not None:
        version += " Unproved means this build lacks Rattle's compiler proof."
    parser.add_argument("--version", action="version", version=version)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="check only, never start services")
    mode.add_argument("--override", action="store_true", help="run even after a storage warning")
    mode.add_argument("--after-down", action="store_true",
                      help="check only, as if docker compose down had run before")
    mode.add_argument("--saved", metavar="FILE", help="check up against a saved project after down, never start it")
    mode.add_argument("--save", metavar="FILE", help="save project mounts before down, without running Compose up or down")
    mode.add_argument("--volumes", action="store_true", help="show volume clues only, always exit 78")
    parser.add_argument("--project", help="with --volumes, list volumes labelled for this project")
    parser.add_argument("--sizes", action="store_true", help="with --volumes, ask Docker for daemon-wide disk usage")
    mode.add_argument("--demo", action="store_true", help="show a stop, without Docker, and exit 0")
    parser.add_argument("--from", dest="old", action="append", default=[], metavar="SERVICE=CONTAINER",
                        help="compare with this container")
    parser.add_argument("--root", action="append", default=[], metavar="SERVICE=/OLD[,/NEW]",
                        help="only compare this directory and its children for this service")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    opts = parser.parse_args(argv)
    opts.old = assignments(opts.old)
    opts.root = assignments(opts.root)
    if opts.volumes:
        require(not (opts.root or opts.old) and (bool(opts.command) != (opts.project is not None)),
                "use --volumes with volume names or --project PROJECT")
        if opts.project is not None:
            identifier(opts.project)
        opts.command = [identifier(name) for name in opts.command]
        return opts
    require(opts.project is None and not opts.sizes, "use --project and --sizes only with --volumes")
    if opts.demo:
        require(not (opts.command or opts.old or opts.root), "use --demo alone")
        return opts
    if opts.save is not None:
        require(opts.save and not (opts.old or opts.root), "save the whole project to a new file")
    opts.command = parse_command(opts.command, project_only=opts.save is not None)
    if opts.saved is not None:
        require(opts.saved and not opts.old, "compare with a saved project or --from, not both")
        opts.after_down = True
    opts.only_check = opts.check or opts.after_down
    return opts
