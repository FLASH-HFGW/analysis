import unittest
from unittest.mock import patch

import validate_one as driver


REQUIREMENTS = (
    '/Expr(TARGET.t1_allow_sam isnt true && (NumJobStarts == 0) && '
    '( !StringListMember(split(AcctGroup ?: "none",".")[0],t1_OverPledgeGroups ?: "",":")) && '
    'TARGET.AuthenticatedIdentity is "condor@psge_csn2" && (TARGET.Arch == "X86_64") && '
    '(TARGET.OpSys == "LINUX") && (TARGET.Disk >= RequestDisk) && '
    '(TARGET.Memory >= RequestMemory) && (TARGET.HasFileTransfer))/'
)


class TransferHoldTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {"Requirements": REQUIREMENTS}
        self.job = dict(
            ClusterId=8765, ProcId=0, JobStatus=5, FlashV32Attempt=driver.old_attempt,
            HoldReasonCode=33, HoldReasonSubCode=0, HoldReason="max total download bytes exceeded",
            ExitCode=0, NumJobStarts=1, NumVacates=1, NumJobCompletions=0,
            Requirements=REQUIREMENTS,
        )

    @patch.object(driver.s, "ads")
    def test_native_false_with_raw_expression(self, ads):
        ads.return_value = [self.job]
        self.assertEqual(driver.verified_transfer_hold(self.snapshot), self.job)
        ads.assert_called_once_with(
            "condor_q", 'ClusterId == 8765 && ProcId == 0 && '
            f'FlashV32Attempt == "{driver.old_attempt}" && Requirements =?= false',
            driver.fields,
        )

    @patch.object(driver.s, "ads", return_value=[])
    def test_no_native_false_match(self, ads):
        with self.assertRaises(RuntimeError):
            driver.verified_transfer_hold(self.snapshot)

    @patch.object(driver.s, "ads")
    def test_reject_changed_expression_or_hold(self, ads):
        changes = (
            dict(Requirements=False),
            dict(Requirements=REQUIREMENTS.replace("&& (NumJobStarts == 0) &&", "|| (NumJobStarts == 0) &&")),
            dict(Requirements=REQUIREMENTS.replace("TARGET.Memory >= RequestMemory", "true")),
            dict(Requirements=None),
            dict(RemoteHost="slot1@worker"),
            dict(NumJobStarts=0),
            dict(NumJobCompletions=1),
            dict(FlashV32Attempt="different"),
            dict(ProcId=1),
        )
        for change in changes:
            with self.subTest(change=change):
                ads.return_value = [dict(self.job, **change)]
                with self.assertRaises(RuntimeError):
                    driver.verified_transfer_hold(self.snapshot)
