# wazo-sdk

Developer tool kit for Wazo development

## Installation

`wdk` depends on lsyncd. It can be installed on a Debian or Ubuntu with the following
commands. If you're running macOS, lsyncd won't work, so you must set the `rsync_only` option to `true`.

### Installing WDK

The recommended way to install `wdk` is to use a virtual environment.

> **Note:** Python 3.11 is assumed as the interpreter, for consistency with the
> Python components in the current Bookworm-based Wazo releases.

#### Debian Instructions

```sh
sudo apt update
sudo apt install lsyncd virtualenvwrapper python3-dev
source /usr/share/virtualenvwrapper/virtualenvwrapper.sh
mkvirtualenv --python /usr/bin/python3 wdk
```

#### macOS Instructions

```sh
brew install rsync # install latest
brew install python@3.11
# Reload your terminal session to have the latest rsync
mkdir -p ~/.virtualenvs
python3.11 -m venv ~/.virtualenvs/wdk
source ~/.virtualenvs/wdk/bin/activate
```

#### WDK Dependencies

```sh
pip install -r requirements.txt
pip install -e .
sudo ln -s ~/.virtualenvs/wdk/bin/wdk /usr/local/bin/wdk
```

Copying configuration files. The following commands will create a copy of the sample
configuration file that you can modify to fit your needs and will create a link to the
version controlled `project.yml` such that changes to file will be automatically applied
when pulling.

```sh
mkdir -p ~/.config/wdk
cp config.yml.sample ~/.config/wdk/config.yml
ln -s $(readlink -f project.yml) ~/.config/wdk/project.yml
```

#### Using WSL2 (Windows Subsystem for Linux 2)

If using WSL2, please be aware that you should use a filesystem that is in the Linux
partition used by your utility virtual machine. Otherwise, inotify will not work.

### On the target machine (Wazo)

```sh
apt update
apt install rsync
mkdir /usr/src/wazo  # or whatever your <local_source>
```

## Configuration

The default location of the configuration file is `~/.config/wdk/config.yml` you can check
`config.yml.sample` for an example.

If you wish to use another location for you configuration file you can use the `--config` flag
when launching `wdk` or set the `WDK_CONFIG_FILE` environment variable to the config file location.

### Project configuration

Until everything can be guessed from the projects source code some information have to be configured
for each project. This information is stored in the project file. The default project file location
is `~/.config/wdk/project.yml`.

The project file has the following structure

```yml
<project name>:
  python3: true
  binds:
    <source>: <destination>
  clean:
    - </file/to/remove/when/done>
  log_filename: <path-to-filename.log>  # default to /var/log/<project name>.log
```

* project name: This is the name that matches your local source directory. ex: `wazo-auth`
* python3: This will do a `pip install --break-system-packages --no-deps --no-build-isolation --config-settings editable_mode=strict -e` when this project is mounted;
  [strict mode](https://setuptools.pypa.io/en/latest/userguide/development_mode.html) links the sources under `<project>/build/` on the remote host, so `build` is excluded from the sync;
  mounting again (e.g. `wdk mount -r`) reinstalls, which is needed after adding or removing modules;
  the build requirements of the project (e.g. `setuptools`, `wheel`) must be installed on the remote host.
* binds: This is a map of source and destination file/directory that should be overridden.
* clean: A list of files to delete when unmounting the project.

Note that using bind on files will not follow changes to the file. If you use a bind on a
configuration file for example the mount will have to be redone when you change the configuration
file.

Note that new entry points will need the project to be unmounted and mounted again to be applied.

## Mounting a project

```sh
wdk mount [-r] [<project1>, <project2>, ...<projectn>]
```

Projects are looked up by name in the `local_source` directory. To mount a checkout kept
elsewhere, such as a git worktree, give its path with `<project>=<path>`:

```sh
wdk mount wazo-confd=~/worktrees/ITEM-123
```

The project name still selects the project configuration and the remote destination, so the
checkout directory does not have to be named after the project. Mounting a project that is
already mounted from another path moves the sync to the new checkout.

## Unmounting a project

```sh
wdk umount [-r] [<project1>, <project2>, ...<projectn>]
```

## Listing mounted projects

```sh
wdk mount --list
```

## Restarting a daemon

```sh
wdk restart [<project1>, <project2>]
```

## Cloning all repos from GitHub

```sh
wdk repo clone
```

`wdk` will ask for your login/password and clone every repo of the GitHub orgs listed in the config.

If you also wish to include archived repos add the `--include-archived` (or `-a`) option.

```sh
wdk repo clone --include-archived
```

## Remove orphan local repos from local_source (archived, removed)

```sh
wdk repo rm orphan
```

To see which repos will be deleted you can first run with the option `--dry-run` (or `-d`)

```sh
wdk repo rm orphan --dry-run
```

If you wish to exclude one or more repos from removal you can use the option `--exclude` (or `-e`)

```sh
wdk repo rm orphan --exclude nestbox-ui wazo-nexsis
```

## Tailing a log files

```sh
wdk tailf <project>
```

## Listing chores and progress

```sh
wdk chores [--list]
```

## Listing details for a chore

```sh
wdk chores <chore>
```

## Relaying requests to a teammate's Claude

`wdk relay` sends a message to a teammate's machine, where a headless Claude Code session
answers it following that teammate's rules and skills, or escalates to them.

```sh
echo "Which port does wazo-websocketd listen on?" | wdk relay francis@fchartrand-mac-m1
wdk relay francis@fchartrand-mac-m1 -t <thread> < follow-up.txt  # continue a thread
wdk relay inbox             # replies and escalations waiting for you
wdk relay inbox <id>        # show one
wdk relay resume <id>       # open the Claude session behind an escalation to approve or take over
wdk relay dismiss <id>...
```

Setup, on each machine (needs `claude`, `jq`, `python3`, and sshd reachable from peers over
the internal VPN, at a stable address or `~/.ssh/config` alias; on macOS enable Remote Login):

1. List the peers allowed to send you requests in `~/.config/wdk/config.yml`:
   ```yaml
   relay:
     peers:
       francis@fchartrand-mac-m1: ssh-ed25519 AAAA... relay
   ```
2. `wdk relay install`: installs `~/.relay`, generates your relay key (print it to give to
   peers), and writes the peers' forced-command entries in `~/.ssh/authorized_keys`.
   Re-run after changing the peers list.
3. Edit your rules in `~/.relay/agent/CLAUDE.md`, permissions in
   `~/.relay/agent/.claude/settings.json` (what Claude may read), skills in
   `~/.relay/agent/.claude/skills/`, and how you get notified in `~/.relay/bin/notify`.
   Install never overwrites these.

A peer's key can only run `relay-recv`. Claude can only act through `reply` and `escalate`,
which take the peer and thread from the environment, never from Claude. Replies are delivered
to your inbox, never to Claude, so two relays cannot loop.

## Running the integration tests

The integration tests run `wdk` against a Docker container that acts as the remote server.
They use [bats](https://github.com/bats-core/bats-core).

These tools must be installed on the machine that runs the tests:

* `docker`, with the `docker compose` plugin
* `bats` (1.7 or later)
* `jq`
* `rsync` and `ssh`
* `lsyncd` (optional; the tests for lsync mode are skipped without it)

To run all tests:

```sh
tox -e integration
```

To run one test file, add its path after `--`:

```sh
tox -e integration -- integration_tests/suite/test_mount.bats
```

## Troubleshooting

### Common causes

Make sure you have:

* created your `<remote_source>` (`/usr/src/wazo` by default)
* installed rsync on your target machine

### Increase the verbosity of errors

```sh
wdk -vvv <command>
```

### Mount command is stuck

Copy the lsyncd command (got from `wdk -vvv ...`) and run it with the `-nodaemon` argument, e.g.:

```sh
lsyncd -nodaemon -delay 1 -rsyncssh /home/user/git/origin/wazo-confd wazo.example.com /usr/src/wazo/wazo-confd
```

### Increasing the amount of inotify watchers

* `echo fs.inotify.max_user_watches=524288 | sudo tee -a /etc/sysctl.conf && sudo sysctl -p`

For more information: <https://github.com/guard/listen/wiki/Increasing-the-amount-of-inotify-watchers>

### Finding and cleaning up leftover mounts on a system

- if a mount is in place, and should be removed, but the wdk state created by the `wdk mount` is unavailable
- if a `wdk umount` did not complete successfully, and the wdk state file is cleared or corrupted (no local trace of the remaining mounts)
- if wanting to make sure that no mounts are present on a system, without relying on wdk

It should still be a good idea to run `wdk umount <project>` before doing any further manual steps.

#### Bind mounts

- Remaining bind mounts can be indentified `findmnt`;
  `findmnt` identifies bind mounts by specifying a directory along with the partition in the mount source field
  Example:
  ```sh
  # findmnt --raw | grep -E '\[.+\]'
  /usr/share/wazo-webhookd/alembic /dev/xvda1[/usr/src/wazo/wazo-webhookd/alembic] ext4 rw,relatime
  ```
- to unmount a leftover bind mount, use `umount <mount target>`
  Example:
  ```sh
  # umount /usr/share/wazo-webhookd/alembic
  ```

#### Python development installs

TL;DR: `pip list --verbose | grep -v 'dist-packages'` should show all python installs which are not from debian packages.

- Debian packages use `/usr/lib/python3/dist-packages/` for python libraries;
  `/usr/local/lib/python<version>/dist-packages/` is used for "external" (non-package-manager) installs, which should include those development installs managed by wdk;
- Python sources installed with `pip install -e` create `__editable__.*` files and a `*.dist-info` directory under `/usr/local/lib/python<version>/dist-packages/`;
  check with `pip list -e`;
- `pip list --verbose` shows all python packages installed along with their location;
  development installs will show the source directory, e.g.:
  ```
  # pip list --verbose | grep -v dist-packages
  Package                   Version     Editable project location Location                                Installer
  ------------------------- ----------- ------------------------- --------------------------------------- ---------
  wazo-agid                 1.1         /usr/src/wazo/wazo-agid   /usr/src/wazo/wazo-agid
  ```
- To remove a development install, navigate to the development sources project directory (e.g. `/usr/src/wazo/<project>`), then run `pip uninstall --break-system-packages <package-name>` (the name is shown by `pip list -e`);
  If that fails or does not properly cleanup those installs, remove the `__editable__.*` files and the `*.dist-info` directory manually;
- Python package installs may add binaries/console scripts (e.g. `wazo-*`) in `/usr/local/bin`;
  Check these against the console scripts defined in `/usr/src/wazo/<project>/setup.py`;


## The state file

The state file contains information about the current state of wdk.

The file is located in `~/.local/cache/wdk/state`

```json
{
    "hosts": {
        "<hostname>": {
            "mounts": {
                <project_name>: {
                    "project": "<project name>",
                    "lsync_config": "</path/to/the/lsync/config/file>",
                }
            }
        }
    }
}
```
