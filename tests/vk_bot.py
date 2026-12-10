"""Run with python tests/vk_bot.py on Linux (with pyzipper for the ZIP test)."""

import importlib.util
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pyengine'))
import turnable_control as local
import turnable_vk as bot


class BotTests(unittest.TestCase):
    def test_only_the_owner_can_run_a_command_in_a_direct_dialog(self):
        event = {'type': 'message_new', 'group_id': 9, 'object': {'message': {
            'from_id': 7, 'peer_id': 7, 'conversation_message_id': 3, 'text': 'start'}}}
        message = event['object']['message']
        item = bot.incoming(event, 9, 7)
        self.assertEqual(item[2], 'start')
        self.assertEqual(bot.incoming(event, 9, 7), item)
        self.assertIsNone(bot.incoming(event, 8, 7))
        self.assertIsNone(bot.incoming(event, 9, 8))
        message['peer_id'] = 2000000001
        self.assertIsNone(bot.incoming(event, 9, 7))
        message['peer_id'] = 7
        message['text'] = 'https://vk.com/call/join/test-call?source=chat'
        self.assertEqual(bot.incoming(event, 9, 7)[2], 'call:test-call')
        for text in ('https://evil.example/call/join/test-call',
                     'https://vk.com.evil.example/call/join/test-call', 'abcd'):
            message['text'] = text
            self.assertIsNone(bot.incoming(event, 9, 7))

    def test_chat_replies_and_delivery_retry(self):
        vk = Mock()
        vk.upload.return_value = 'doc-99_1'
        vk.method.side_effect = [OSError(), 1, 2, 3]
        settings = {'user_id': 7, 'zip_password': 'secret'}
        responses = [{'config': {'client': 'fixture'}}, {'ok': True}, {'error': True}]
        with patch.object(bot, 'control', side_effect=responses) as control, \
             patch.object(bot, 'make_zip', return_value=b'zip'), patch.object(bot.time, 'sleep'):
            bot.handle(vk, settings, 102, 'call:test-call')
            bot.handle(vk, settings, 103, 'stop')
            bot.handle(vk, settings, 104, 'start')
        self.assertEqual(control.call_args_list, [call('call:test-call'), call('stop'), call('start')])
        vk.upload.assert_called_once_with(7, b'zip')
        attached = call('messages.send', peer_id=7, random_id=102, attachment='doc-99_1')
        self.assertEqual(vk.method.call_args_list, [attached, attached,
            call('messages.send', peer_id=7, random_id=103, message='✓'),
            call('messages.send', peer_id=7, random_id=104, message='×')])

    def test_long_poll_refreshes_expired_key_and_deduplicates(self):
        vk = Mock()
        vk.method.side_effect = [
            {'server': 'https://lp.vk.com/test', 'key': 'first', 'ts': '10'},
            {'server': 'https://lp.vk.com/test', 'key': 'second', 'ts': '20'},
        ]
        event = {'type': 'message_new', 'group_id': 9, 'object': {'message': {
            'from_id': 7, 'peer_id': 7, 'conversation_message_id': 3, 'text': 'stop'}}}
        vk.request.side_effect = [{'failed': 1, 'ts': '11'}, {'failed': 2},
                                  {'updates': [event, event], 'ts': '21'}, KeyboardInterrupt]
        settings = {'token': 'fixture', 'group_id': 9, 'user_id': 7}
        with patch.object(bot, 'Vk', return_value=vk), patch.object(bot.time, 'sleep'), \
             patch.object(bot, 'handle') as handler, self.assertRaises(KeyboardInterrupt):
            bot.listen(settings)
        self.assertEqual(vk.method.call_count, 2)
        self.assertIn('key=first&ts=11', vk.request.call_args_list[1][0][0])
        self.assertIn('key=second&ts=11', vk.request.call_args_list[2][0][0])
        self.assertIn('key=second&ts=21', vk.request.call_args_list[-1][0][0])
        handler.assert_called_once_with(vk, settings, bot.incoming(event, 9, 7)[1], 'stop')

    @unittest.skipUnless(importlib.util.find_spec('pyzipper'), 'optional ZIP dependency')
    def test_zip_contains_one_encrypted_client_file(self):
        import pyzipper

        config = {'client': '192.0.2.10'}
        data = bot.make_zip(config, 'test password')
        self.assertNotIn(b'192.0.2.10', data)
        self.assertEqual(bot.ARCHIVE, 'config.zip')
        with pyzipper.AESZipFile(BytesIO(data)) as archive:
            self.assertEqual(archive.namelist(), ['config.json'])
            self.assertEqual(archive.getinfo('config.json').wz_aes_strength, 3)
            with self.assertRaises(RuntimeError):
                archive.read('config.json', pwd=b'incorrect')
            self.assertEqual(json.loads(archive.read('config.json', pwd=b'test password')), config)


class ControllerTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        for field in ('CONFIG', 'CALL', 'STOPPED', 'OWNER'):
            patcher = patch.object(local, field, self.path / field)
            patcher.start()
            self.addCleanup(patcher.stop)
        local.OWNER.touch()
        self.config = {'servers': {'xvei': {'call_id': 'old-call', 'priv_key': 'fixture'}},
                       'providers': {'xvei': {'users': [{'uuid': 'test-uuid'}]}}}
        local.CONFIG.write_text(json.dumps(self.config), encoding='utf-8')

    def test_stop_survives_rotation_and_next_apply(self):
        with patch.object(local, 'systemctl') as ctl, patch.object(local, 'check_started'), \
             patch.object(local, 'client_config', return_value={'client': 'fixture'}):
            self.assertEqual(local.manage('stop'), {'ok': True})
            self.assertTrue(local.STOPPED.exists())
            self.assertEqual(local.manage('call:new-call'), {'config': {'client': 'fixture'}})
            self.assertEqual(local.manage('call:new-call'), {'ok': True})
            self.assertEqual(ctl.call_args_list, [call('disable', '--now')])
            stage = self.path / 'staged.json'
            stage.write_text(json.dumps(self.config), encoding='utf-8')
            local.with_saved_call(stage)
            server, uuid = local.parts(local.read_json(stage))
            self.assertEqual(server, {'call_id': 'new-call', 'priv_key': 'fixture'})
            self.assertEqual(uuid, 'test-uuid')
            self.assertEqual(local.manage('start'), {'ok': True})
            self.assertFalse(local.STOPPED.exists())
            ctl.assert_called_with('enable', '--now')

    def test_failed_restart_restores_live_and_saved_configuration(self):
        with patch.object(local, 'is_running', return_value=True), \
             patch.object(local, 'systemctl') as ctl, \
             patch.object(local, 'check_started', side_effect=[RuntimeError(), None]), \
             patch.object(local, 'client_config'):
            with self.assertRaises(RuntimeError):
                local.manage('call:new-call')
        self.assertEqual(local.read_json(local.CONFIG), self.config)
        self.assertFalse(local.CALL.exists())
        self.assertEqual(ctl.call_args_list, [call('restart'), call('restart')])


if __name__ == '__main__':
    unittest.main()
