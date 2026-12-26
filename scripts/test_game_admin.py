"""Date-filtered private game log downloads."""
import importlib.util
import io
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse


spec = importlib.util.spec_from_file_location("game_admin", Path(__file__).with_name("game-admin.py"))
game_admin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(game_admin)


class ExportTest(unittest.TestCase):
    @patch("sys.stdout", new=io.StringIO())
    def export(self, *options):
        args = ["game-admin.py", "--url", "https://example.org", "export", "--output", "logs.json"]
        with patch("sys.argv", args + list(options)), patch.dict("os.environ", AOR_ADMIN_TOKEN="test"):
            game_admin.main()

    def setUp(self):
        http = patch.object(game_admin, "http")
        write = patch.object(game_admin, "write_private")
        self.http = http.start()
        self.write = write.start()
        self.addCleanup(http.stop)
        self.addCleanup(write.stop)

    def test_same_day_filter_follows_the_cursor_and_includes_matching_archives(self):
        self.http.side_effect = [
            {"games": [{"id": "one", "archives": []}], "nextCursor": "one"},
            {"games": [{"id": "two", "archives": ["old.json"]}], "nextCursor": None},
            {"id": "two", "revision": 1},
        ]
        self.export("--created-from", "2026-12-26", "--created-through", "2026-12-26",
                    "--include-archives")

        first, second, archive = [urlparse(request.args[0]) for request in self.http.call_args_list]
        query = {"limit": ["20"], "createdFrom": ["2026-12-26"], "createdThrough": ["2026-12-26"]}
        self.assertEqual(parse_qs(first.query), query)
        self.assertEqual(parse_qs(second.query), dict(query, after=["one"]))
        self.assertEqual(archive.path, "/api/admin/games/two/log")
        self.assertEqual(parse_qs(archive.query), {"archive": ["old.json"]})
        games = self.write.call_args.args[1]["games"]
        self.assertEqual(games[1]["archivedLogs"], [{"id": "two", "revision": 1}])

    def test_unspecified_bounds_are_omitted(self):
        self.http.return_value = {"games": [], "nextCursor": None}
        for options, expected in [
            ([], {}),
            (["--created-from", "2024-02-29"], {"createdFrom": ["2024-02-29"]}),
            (["--created-through", "2026-01-01"], {"createdThrough": ["2026-01-01"]}),
        ]:
            with self.subTest(options=options):
                self.export(*options)
                query = urlparse(self.http.call_args.args[0]).query
                self.assertEqual(parse_qs(query), dict(expected, limit=["20"]))

    def test_invalid_dates_fail_before_download(self):
        for options, diagnostic in [
            (["--created-from", "2026-02-29"], "YYYY-MM-DD"),
            (["--created-through", "20261226"], "YYYY-MM-DD"),
            (["--created-from", "2026-12-26", "--created-through", "2026-12-25"], "on or before"),
        ]:
            with self.subTest(options=options), patch("sys.stderr", new_callable=io.StringIO) as err:
                with self.assertRaises(SystemExit):
                    self.export(*options)
                self.assertIn(diagnostic, err.getvalue())
                self.http.assert_not_called()
                self.write.assert_not_called()
