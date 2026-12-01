# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+
"""Claude-augmented peer relay.

Owner-facing commands only. The hot path (sshd forced command, the Claude turn, and
the `reply`/`escalate` commands Claude may run) is the shell scripts in wazo_sdk/relay/bin,
installed to ~/.relay/bin by `wdk relay install`.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import uuid
from argparse import ArgumentParser, Namespace
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import Any

from cliff.command import Command

from wazo_sdk.config import Config

HOME = Path('~/.relay').expanduser()
AGENT = HOME / 'agent'
INBOX = HOME / 'inbox'
AUTHORIZED_KEYS = Path('~/.ssh/authorized_keys').expanduser()
BLOCK_BEGIN = '# >>> wdk relay (managed by `wdk relay install`) >>>'
BLOCK_END = '# <<< wdk relay <<<'
PEER_RE = re.compile(r'^[A-Za-z0-9._-]+@[A-Za-z0-9._-]+$')


def ssh(peer: str, payload: str) -> str:
    result = subprocess.run(
        ['ssh', '-i', str(HOME / 'id_ed25519'), '-o', 'IdentitiesOnly=yes']
        + ['-o', 'BatchMode=yes', peer],
        input=payload,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f'ssh {peer} failed: {result.stderr.strip()}')
    return result.stdout.strip()


def read_entry(entry_id: str) -> dict[str, Any]:
    path = INBOX / f'{entry_id}.json'
    if Path(entry_id).name != entry_id or not path.exists():
        raise RuntimeError(f'no inbox entry {entry_id}')
    entry: dict[str, Any] = json.loads(path.read_text())
    return entry


class RelaySend(Command):
    """send a request read from stdin to a peer's relay: wdk relay user@host"""

    def get_parser(self, *args: Any, **kwargs: Any) -> ArgumentParser:
        parser = super().get_parser(*args, **kwargs)
        parser.add_argument('peer', help='peer ssh address, user@host')
        parser.add_argument('-t', '--thread', help='continue an existing thread')
        return parser

    def take_action(self, parsed_args: Namespace) -> None:
        if sys.stdin.isatty():
            print('message (end with Ctrl-D):', file=sys.stderr)
        thread = parsed_args.thread or uuid.uuid4().hex[:12]
        envelope = {'kind': 'request', 'thread': thread, 'body': sys.stdin.read()}
        status = ssh(parsed_args.peer, json.dumps(envelope))
        print(f'{status} (thread {thread})')


class RelayInstall(Command):
    """install or update ~/.relay and the authorized_keys entries of configured peers"""

    config: Config

    def take_action(self, parsed_args: Namespace) -> None:
        for d in ('bin', 'log', 'inbox', 'done', 'locks', 'agent/.claude'):
            (HOME / d).mkdir(parents=True, exist_ok=True)

        package = resources.files('wazo_sdk.relay')
        templates = package / 'templates'
        for script in (package / 'bin').iterdir():
            self._copy(script, HOME / 'bin' / script.name, overwrite=True)
        # Owner-editable files: created once, never overwritten.
        self._copy(templates / 'notify', HOME / 'bin' / 'notify')
        self._copy(templates / 'CLAUDE.md', AGENT / 'CLAUDE.md')
        self._copy(templates / 'settings.json', AGENT / '.claude' / 'settings.json')
        for skill in (templates / 'skills').iterdir():
            target = AGENT / '.claude' / 'skills' / skill.name / 'SKILL.md'
            target.parent.mkdir(parents=True, exist_ok=True)
            self._copy(skill / 'SKILL.md', target)

        self._write_env()
        key = HOME / 'id_ed25519'
        if not key.exists():
            subprocess.run(
                [
                    'ssh-keygen',
                    '-q',
                    '-t',
                    'ed25519',
                    '-N',
                    '',
                    '-C',
                    'relay',
                    '-f',
                    str(key),
                ],
                check=True,
            )
        self._write_authorized_keys()
        print(
            f'relay public key (give it to your peers):\n{key.with_suffix(".pub").read_text()}'
        )

    def _copy(self, src: Traversable, dst: Path, overwrite: bool = False) -> None:
        if dst.exists() and not overwrite:
            return
        dst.write_bytes(src.read_bytes())
        dst.chmod(0o755 if dst.parent.name == 'bin' else 0o644)

    def _write_env(self) -> None:
        # sshd forced commands get a minimal PATH: pin the tools the scripts need.
        dirs = [str(HOME / 'bin')]
        for tool in ('claude', 'jq', 'python3', 'ssh'):
            found = shutil.which(tool)
            if not found:
                self.app.LOG.warning('%s not found in PATH; the relay needs it', tool)
            elif (d := os.path.dirname(found)) not in dirs:
                dirs.append(d)
        dirs += ['/opt/homebrew/bin', '/usr/local/bin', '/usr/bin', '/bin']
        path = ':'.join(dict.fromkeys(dirs))
        (HOME / 'env').write_text(f'export PATH={shlex.quote(path)}\n')

    def _write_authorized_keys(self) -> None:
        lines = [BLOCK_BEGIN]
        for peer, key in self.config.relay_peers.items():
            key = key.strip()
            if not PEER_RE.match(peer) or not key.startswith('ssh-') or '\n' in key:
                raise RuntimeError(f'invalid relay peer entry: {peer}: {key}')
            command = f'{HOME}/bin/relay-recv {peer}'
            lines.append(f'command="{command}",restrict {key}')
        lines.append(BLOCK_END)

        current = AUTHORIZED_KEYS.read_text() if AUTHORIZED_KEYS.exists() else ''
        pattern = re.compile(
            rf'^{re.escape(BLOCK_BEGIN)}$.*?^{re.escape(BLOCK_END)}$\n?', re.M | re.S
        )
        kept = pattern.sub('', current)
        if kept and not kept.endswith('\n'):
            kept += '\n'
        AUTHORIZED_KEYS.parent.mkdir(mode=0o700, exist_ok=True)
        AUTHORIZED_KEYS.write_text(kept + '\n'.join(lines) + '\n')
        AUTHORIZED_KEYS.chmod(0o600)
        print(f'{len(lines) - 2} peer(s) authorized in {AUTHORIZED_KEYS}')


class RelayInbox(Command):
    """list escalations and replies waiting for you, or show one"""

    def get_parser(self, *args: Any, **kwargs: Any) -> ArgumentParser:
        parser = super().get_parser(*args, **kwargs)
        parser.add_argument('id', nargs='?', help='entry to show in full')
        return parser

    def take_action(self, parsed_args: Namespace) -> None:
        if parsed_args.id:
            entry = read_entry(parsed_args.id)
            print(
                f"{entry.get('level', 'reply')} from {entry['peer']} (thread {entry['thread']})"
            )
            print(entry['body'])
            if entry['type'] == 'escalation':
                print(f"\ntake over: wdk relay resume {entry['id']}")
            return
        for path in sorted(INBOX.glob('*.json')):
            entry = json.loads(path.read_text())
            summary = (entry['body'].strip().splitlines() or [''])[0][:60]
            print(
                f"{entry['id']}  {entry.get('level', 'reply'):8} {entry['peer']}  {summary}"
            )


class RelayResume(Command):
    """open the Claude session behind an escalation to approve, edit or take over"""

    def get_parser(self, *args: Any, **kwargs: Any) -> ArgumentParser:
        parser = super().get_parser(*args, **kwargs)
        parser.add_argument('id', help='inbox entry id')
        return parser

    def take_action(self, parsed_args: Namespace) -> None:
        entry = read_entry(parsed_args.id)
        if entry['type'] != 'escalation':
            raise RuntimeError(f'{parsed_args.id} is a reply, not an escalation')
        env = os.environ | {
            'RELAY_PEER': entry['peer'],
            'RELAY_THREAD': entry['thread'],
            'RELAY_ID': entry['id'],
            'RELAY_SID': entry['session'],
            'PATH': f"{HOME / 'bin'}:{os.environ.get('PATH', '')}",
        }
        os.chdir(AGENT)
        os.execvpe('claude', ['claude', '--resume', entry['session']], env)


class RelayDismiss(Command):
    """remove handled entries from the inbox (kept in ~/.relay/log)"""

    def get_parser(self, *args: Any, **kwargs: Any) -> ArgumentParser:
        parser = super().get_parser(*args, **kwargs)
        parser.add_argument('ids', nargs='+', help='inbox entry ids')
        return parser

    def take_action(self, parsed_args: Namespace) -> None:
        for entry_id in parsed_args.ids:
            read_entry(entry_id)
            (INBOX / f'{entry_id}.json').rename(
                HOME / 'log' / f'{entry_id}.dismissed.json'
            )
