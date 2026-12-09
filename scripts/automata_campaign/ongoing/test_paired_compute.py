import io
import sys
import unittest

import paired_compute
import release_handoff


class PairedComputeTest(unittest.TestCase):
    def test_every_request_reaches_ledger_writer_once(self):
        command = [sys.executable, "-u", "-c", "import sys; [print(line.strip()) for line in sys.stdin]"]
        jobs = [(index, {"seed": index + 10}) for index in range(12)]
        receipts = {}

        def record(index, request, receipt):
            self.assertNotIn(index, receipts)
            self.assertEqual(request, receipt)
            receipts[index] = receipt

        paired_compute.run_pairs(command, jobs, 3, {"remote_workers": 0}, io.BytesIO(),
                                 lambda receipt, request: receipt == request, record)

        self.assertEqual(receipts, dict(jobs))

    def test_live_confirmation_uses_exact_revision(self):
        live = {"revision": "b" * 40, "status": "live", "deployment": "dep-verified"}
        self.assertFalse(release_handoff.verified_deploy(live, "a" * 40))
        self.assertTrue(release_handoff.verified_deploy(live, "b" * 40))


if __name__ == "__main__":
    unittest.main()
