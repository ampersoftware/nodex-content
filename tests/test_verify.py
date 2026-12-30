import hashlib
import io
import sys
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

import verify

def zipped(*names: str) -> bytes:
    contents = io.BytesIO()
    with zipfile.ZipFile(contents, 'w') as archive:
        for name in names:
            archive.writestr(name, 'x')
    return contents.getvalue()


class VerifyTest(unittest.TestCase):
    def release(self, contents: bytes, **file) -> dict:
        return {'version': '1', 'files': [{'url': 'https://example.com/a.zip', 'sha256': hashlib.sha256(contents).hexdigest(), **file}]}

    def test_accepts_a_download_with_what_the_entry_provides(self):
        contents = zipped('addons/sourcemod/extensions/tf2items.ext.2.ep2v.so', 'gamedata/old.txt')

        with patch('verify.fetch', return_value=contents):
            problems = verify.verify_release({'provides': ['sm-ext:tf2items']}, self.release(contents, skip=['gamedata/old.txt']))

        self.assertEqual(problems, [])

    def test_refuses_a_download_that_changed(self):
        with patch('verify.fetch', return_value=zipped('plugins/b.smx')):
            problems = verify.verify_release({'provides': []}, self.release(b'before'))

        self.assertEqual(problems, ['1: https://example.com/a.zip does not match its sha256'])

    def test_refuses_a_capability_without_a_file(self):
        contents = zipped('plugins/disabled/a.smx')

        with patch('verify.fetch', return_value=contents):
            problems = verify.verify_release({'provides': ['sm-lib:a']}, self.release(contents))

        self.assertEqual(problems, ['1: provides sm-lib:a, but has no such file'])

    def test_refuses_a_file_that_would_be_placed_twice(self):
        contents = zipped('gamedata/a.txt')
        release = self.release(contents)
        release['files'].append({**release['files'][0], 'path': 'gamedata/a.txt'})

        with patch('verify.fetch', return_value=contents):
            problems = verify.verify_release({'provides': []}, release)

        self.assertEqual(problems, ['1: gamedata/a.txt is in two files of the release'])

    def test_refuses_an_asset_that_matches_several_files(self):
        release = b'[{"draft": false, "prerelease": false, "tag_name": "v1", "assets": [{"name": "a-1.zip"}, {"name": "a-2.zip"}]}]'

        with patch('verify.fetch', return_value=release):
            problems = verify.verify_overlay('owner/repo', {'asset': 'a-*.zip', 'provides': []})

        self.assertEqual(problems, ['v1: 2 files match a-*.zip, not one'])

    def test_refuses_an_entry_in_the_wrong_place(self):
        problems = verify.verify_entry('github:Owner/Repo', {'github:Owner/Repo': {'provides': []}})

        self.assertIn('in lowercase', problems[0])

    def test_refuses_an_unknown_requirement(self):
        problems = verify.verify_requirements({'requires': ['registry:missing', 'sm-lib:a']}, {'github:a/a': {'provides': ['sm-lib:a']}})

        self.assertEqual(problems, ['requires registry:missing, which no entry is or provides'])


if __name__ == '__main__':
    unittest.main()
