"""Local control endpoint for the optional VK bot. Runs without network access."""

import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time


CONFIG = Path('/etc/turnable/config.json')
CALL = CONFIG.with_name('.vk-call.json')
STOPPED = CONFIG.with_name('.vk-stopped')
LOCK = '/run/xvei-turnable.lock'
OWNER = Path('/var/lib/xvei/managed/turnable')
CALL_ID = re.compile(r'[A-Za-z0-9_-]{4,256}')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_atomic(path, data, group=None):
    fd, name = tempfile.mkstemp(dir=str(path.parent))
    try:
        with os.fdopen(fd, 'wb') as stream:
            if group is not None:
                os.fchown(stream.fileno(), -1, group)
                os.fchmod(stream.fileno(), 0o640)
            stream.write(data)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def parts(config):
    return config['servers']['xvei'], config['providers']['xvei']['users'][0]['uuid']


def with_saved_call(stage):
    config = read_json(stage)
    server, uuid = parts(config)
    saved = read_json(CALL)
    if saved['uuid'] == uuid:
        server['call_id'] = saved['call_id']
        write_atomic(stage, json.dumps(config, indent=2).encode() + b'\n')


def systemctl(*args, check=True):
    return subprocess.run(['systemctl', *args, 'turnable.service'], check=check,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)


def is_running():
    return systemctl('is-active', '--quiet', check=False).returncode == 0


def check_started():
    # Type=simple can report success before the server has read its config.
    time.sleep(1)
    if not is_running():
        raise RuntimeError('service did not start')


def client_config(path, uuid):
    output = subprocess.run(
        ['/usr/local/bin/turnable', 'config', 'generate', 'xvei', uuid, 'xray',
         '-c', str(path), '-j'], check=True, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, timeout=10).stdout
    config = json.loads(output)
    if not isinstance(config, dict) or not config:
        raise ValueError('invalid client config')
    return config


def change_call(call):
    previous = CONFIG.read_bytes()
    config = json.loads(previous)
    server, uuid = parts(config)
    if server['call_id'] == call:
        return {'ok': True}

    server['call_id'] = call
    rendered = json.dumps(config, indent=2).encode() + b'\n'
    with tempfile.TemporaryDirectory(dir=str(CONFIG.parent)) as work:
        staged = Path(work) / 'config.json'
        staged.write_bytes(rendered)
        client = client_config(staged, uuid)

    running = not STOPPED.exists() and is_running()
    group = CONFIG.stat().st_gid
    write_atomic(CONFIG, rendered, group)
    try:
        if running:
            systemctl('restart')
            check_started()
        write_atomic(CALL, json.dumps({'uuid': uuid, 'call_id': call}).encode())
    except (OSError, RuntimeError, subprocess.SubprocessError):
        write_atomic(CONFIG, previous, group)
        if running:
            systemctl('restart')
            check_started()
        raise
    return {'config': client}


def manage(command):
    if not OWNER.is_file() or not CONFIG.is_file():
        raise RuntimeError('managed service is absent')
    if command == 'stop':
        write_atomic(STOPPED, b'')
        systemctl('disable', '--now')
    elif command == 'start':
        paused = STOPPED.exists()
        try:
            systemctl('enable', '--now')
            check_started()
            if paused:
                STOPPED.unlink()
        except (OSError, RuntimeError, subprocess.SubprocessError):
            if paused:
                systemctl('disable', '--now')
            raise
    elif command.startswith('call:') and CALL_ID.fullmatch(command[5:]):
        return change_call(command[5:])
    else:
        raise ValueError('unknown command')
    return {'ok': True}


def vk_turn_manage(binary, command):
    mode, _, action = command.partition(' ')
    if mode not in ('vless', 'wireguard'):
        raise ValueError('unknown mode')
    if action.startswith('call:') and CALL_ID.fullmatch(action[5:]):
        args = ['call', mode, 'https://vk.com/call/join/' + action[5:], '--json']
    elif action == 'profile':
        args = [action, mode, '--json']
    elif action in ('start', 'stop'):
        args = [action, mode]
    else:
        raise ValueError('unknown command')
    output = subprocess.run(['/bin/bash', binary, 'vk-turn-proxy', *args], check=True,
                            capture_output=True, timeout=60).stdout
    return {'files': json.loads(output)} if args[-1] == '--json' else {'ok': True}


def serve(binary=None):
    try:
        command = json.loads(sys.stdin.buffer.readline(1024))
        if not isinstance(command, str):
            raise ValueError('command must be a string')
        if binary:
            result = vk_turn_manage(binary, command)
        else:
            with os.fdopen(os.open(LOCK, os.O_CREAT | os.O_WRONLY, 0o600), 'wb') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                result = manage(command)
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, subprocess.SubprocessError):
        # The request, server config and command output can contain credentials.
        print('Local operation failed', file=sys.stderr)
        result = {'error': True}
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'merge-call':
        with_saved_call(Path(sys.argv[2]))
    elif len(sys.argv) <= 2:
        serve(sys.argv[1] if len(sys.argv) == 2 else None)
    else:
        sys.exit(2)
