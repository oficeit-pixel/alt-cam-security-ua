import contextlib
import io
import os
import unittest
from unittest.mock import patch
import check_setup


class SetupChecks(unittest.TestCase):
    def test_disabled_platforms_never_contact_apis(self):
        env = {name: 'test-value' for name in (
            'FACEBOOK_PAGE_ID', 'FACEBOOK_PAGE_ACCESS_TOKEN', 'INSTAGRAM_USER_ID',
            'INSTAGRAM_ACCESS_TOKEN', 'THREADS_USER_ID', 'THREADS_ACCESS_TOKEN',
            'TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID', 'TIKTOK_ACCESS_TOKEN')}
        env['DISABLED_PLATFORMS'] = 'facebook,facebook_story,instagram,instagram_story,threads,telegram,tiktok'
        with patch.dict(os.environ, env, clear=True), patch.object(check_setup, 'load_env_file'), \
             patch.object(check_setup.requests, 'get') as get, patch.object(check_setup.requests, 'post') as post, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check_setup.main(), 0)
        get.assert_not_called()
        post.assert_not_called()

    def test_enabled_instagram_is_still_checked(self):
        env = {'INSTAGRAM_USER_ID': 'test-id', 'INSTAGRAM_ACCESS_TOKEN': 'IG-test',
               'DISABLED_PLATFORMS': 'facebook,facebook_story,instagram_story,threads,telegram,tiktok'}
        with patch.dict(os.environ, env, clear=True), patch.object(check_setup, 'load_env_file'), \
             patch.object(check_setup, 'graph_get', return_value={}) as get, \
             contextlib.redirect_stdout(io.StringIO()):
            check_setup.main()
        get.assert_called_once()


if __name__ == '__main__':
    unittest.main()
