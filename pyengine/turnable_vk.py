"""Optional VK community bot for an installed Turnable service."""

from collections import OrderedDict
import hashlib
from http.client import HTTPException
from io import BytesIO
import json
from pathlib import Path
import re
import socket
import sys
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4


API = 'https://api.vk.com/method/'
API_VERSION = '5.199'
CONTROL = '/run/xvei-turnable-vk.sock'
VK_TURN = '--vk-turn' in sys.argv[2:]
ARCHIVE = 'config.zip'
CALL_LINK = re.compile(r'https://(?:vk\.com|vk\.ru)/call/join/'
                       r'([A-Za-z0-9_-]{4,256})/?(?:\?[^\s#]*)?(?:#[^\s]*)?')


def load_settings(path):
    settings = json.loads(Path(path).read_text(encoding='utf-8'))
    for key in ('group_id', 'user_id'):
        value = settings[key]
        if type(value) is not int or value <= 0:
            raise ValueError(f'{key} must be a positive numeric ID')
    for key in ('token', 'zip_password'):
        value = settings[key]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'{key} is required')
    return settings


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class VkError(Exception):
    pass


REQUEST_ERRORS = (OSError, HTTPException, VkError, ValueError, KeyError, TypeError)


class Vk:
    def __init__(self, token):
        self.token = token
        self.opener = build_opener(NoRedirect())

    def request(self, url, data=None, headers=None, timeout=15):
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username is not None:
            raise VkError('invalid endpoint')
        with self.opener.open(Request(url, data, headers or {}), timeout=timeout) as response:
            return json.loads(response.read(2_000_000))

    def method(self, name, **params):
        result = self.request(API + name, urlencode(dict(params, v=API_VERSION)).encode(),
                              {'Authorization': f'Bearer {self.token}'})
        if 'error' in result:
            raise VkError(f'{name} error {int(result["error"]["error_code"])}')
        return result['response']

    def upload(self, peer, archive):
        url = self.method('docs.getMessagesUploadServer', peer_id=peer, type='doc')['upload_url']
        boundary = uuid4().hex
        prefix = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                  f'filename="{ARCHIVE}"\r\nContent-Type: application/zip\r\n\r\n').encode()
        suffix = f'\r\n--{boundary}--\r\n'.encode()
        upload = self.request(url, prefix + archive + suffix,
                              {'Content-Type': f'multipart/form-data; boundary={boundary}'})
        doc = self.method('docs.save', file=upload['file'], title=ARCHIVE)['doc']
        attachment = f'doc{int(doc["owner_id"])}_{int(doc["id"])}'
        if doc.get('access_key'):
            attachment += '_' + doc['access_key']
        return attachment


def control(command):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(70)
        connection.connect('/run/xvei-vk-turn-vk.sock' if VK_TURN else CONTROL)
        connection.sendall(json.dumps(command).encode() + b'\n')
        with connection.makefile('rb') as reply:
            return json.loads(reply.readline(1_000_000))


def make_zip(config, password, *, files=None):
    import pyzipper

    data = BytesIO()
    with pyzipper.AESZipFile(data, 'w', compression=pyzipper.ZIP_DEFLATED) as archive:
        archive.setpassword(password.encode('utf-8'))
        archive.setencryption(pyzipper.WZ_AES, nbits=256)
        for name, text in (files or {'config.json': json.dumps(config, indent=2) + '\n'}).items():
            archive.writestr(name, text)
    return data.getvalue()


def incoming(event, group, owner):
    if event.get('type') != 'message_new' or event.get('group_id') != group:
        return None
    message = event['object']['message']
    if message.get('from_id') != owner or message.get('peer_id') != owner:
        return None
    value = message.get('text', '').strip()
    mode = ''
    if VK_TURN:
        mode, _, value = value.partition(' ')
        if mode not in ('vless', 'wireguard'):
            return None
        value = value.strip()
    if value not in (('start', 'stop', 'profile') if mode else ('start', 'stop')):
        match = CALL_LINK.fullmatch(value)
        if not match:
            return None
        value = 'call:' + match[1]
    event_id = str(message.get('conversation_message_id') or message.get('id') or event['event_id'])
    digest = hashlib.sha256(f'{group}:{owner}:{event_id}'.encode()).digest()
    random_id = int.from_bytes(digest[:4], 'big') % (2**31 - 1) + 1
    return event_id, random_id, f'{mode} {value}' if mode else value


def deliver(vk, peer, random_id, archive=None, message=None):
    attachment = None
    for attempt in range(3):
        try:
            if archive is not None and attachment is None:
                attachment = vk.upload(peer, archive)
            params = {'attachment': attachment} if attachment else {'message': message}
            vk.method('messages.send', peer_id=peer, random_id=random_id, **params)
            return
        except REQUEST_ERRORS:
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def handle(vk, settings, random_id, command):
    peer = settings['user_id']
    try:
        result = control(command)
        if 'files' in result:
            archive = make_zip(None, settings['zip_password'], files=result['files'])
            deliver(vk, peer, random_id, archive=archive)
            return
        if 'config' in result:
            archive = make_zip(result['config'], settings['zip_password'])
            deliver(vk, peer, random_id, archive=archive)
            return
    except REQUEST_ERRORS:
        print('Operation or attachment delivery failed', file=sys.stderr, flush=True)
        result = {'error': True}
    deliver(vk, peer, random_id, message='✓' if result.get('ok') else '×')


def listen(settings):
    vk = Vk(settings['token'])
    group, owner = settings['group_id'], settings['user_id']
    session = None
    cursor = None
    delay = 1
    handled = OrderedDict()
    while True:
        try:
            if session is None:
                session = vk.method('groups.getLongPollServer', group_id=group)
                if cursor is None:
                    cursor = session['ts']
            query = urlencode(dict(act='a_check', key=session['key'], ts=cursor, wait=25))
            feed = vk.request(session['server'] + '?' + query, timeout=35)
            if feed.get('failed') == 1:
                cursor = feed['ts']
                continue
            if 'failed' in feed:
                session = None
                if feed['failed'] != 2:
                    cursor = None
                time.sleep(1)
                continue
            for event in feed['updates']:
                try:
                    item = incoming(event, group, owner)
                    if not item or item[0] in handled:
                        continue
                    event_id, random_id, command = item
                    handled[event_id] = None
                    if len(handled) > 256:
                        handled.popitem(last=False)
                    handle(vk, settings, random_id, command)
                except REQUEST_ERRORS:
                    print('Could not process update', file=sys.stderr, flush=True)
            cursor = feed['ts']
            delay = 1
        except REQUEST_ERRORS:
            print('Long Poll unavailable, retrying', file=sys.stderr, flush=True)
            time.sleep(delay)
            delay = min(delay * 2, 60)


if __name__ == '__main__':
    try:
        settings = load_settings(sys.argv[1])
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        sys.exit('Invalid bot configuration. Check group_id, user_id, token and zip_password.')
    if sys.argv[2:] != ['--check']:
        listen(settings)
