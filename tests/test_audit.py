import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from lu_tva_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Luxembourg TVA', 'Luxembourgian TVA', 'Luxembourg VAT', 'lu.tva'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate TVA', 'We check VAT number', 'We verify French TVA'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```python\nvalidate Luxembourg TVA\n```\n~~~\ncheck lu.tva\n~~~')), (False, False))

    def test_evidence(self):
        for func in ('validate', 'is_valid'):
            for source in (f'import stdnum.lu.tva\nstdnum.lu.tva.{func}(x)', f'import stdnum.lu.tva as c\nc.{func}(x)', f'from stdnum.lu import tva as c\nc.{func}(x)', f'from stdnum.lu.tva import {func} as v\nv(x)'):
                self.assertTrue(evidence(source), source)
        for source in ('validate_luxembourg_tva(x)', 'is_valid_lu_tva(x)', 'check_luxembourg_vat(x)', 'verify_luxembourgian_tva(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.lu.tva import validate as v\nv = other\nv(x)', 'from stdnum.lu import tva as c\nc = other\nc.validate(x)', 'validate_lu_tva = other\nvalidate_lu_tva(x)', 'broken !', 'from stdnum.lu import tva\ntva.compact(x)', 'from stdnum.lu import tva\ntva.calc_check_digits(x)'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.fr.tva', 'stdnum.lt.pvm', 'stdnum.luhn', 'stdnum.vatin'):
            package, name = module.rsplit('.', 1)
            for source in (f'import {module}\n{module}.validate(x)', f'import {module} as c\nc.is_valid(x)', f'from {module} import validate as validate_luxembourg_tva\nvalidate_luxembourg_tva(x)', f'from {package} import {name} as c\nc.validate(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Luxembourg TVA.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.lu.tva import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'lu_tva_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-lu-tva-validation-claim-false'
            self.assertEqual(run().returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Luxembourg TVA.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.lu.tva import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-lu-tva-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check VAT number.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 2)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 2)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'lu_tva_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'lu_tva_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.lu import tva
        for name in ('compact', 'calc_check_digits', 'validate', 'is_valid'):
            self.assertTrue(callable(getattr(tva, name)))
        for name in ('format', 'checksum', 'calc_check_digit', 'info', 'split', 'mask', 'get_type', 'convert', 'to_vat'):
            self.assertFalse(hasattr(tva, name), name)

    def test_compact_and_calc(self):
        from stdnum.lu import tva
        for value, expected in (('15027442', '15027442'), ('LU 150 274 42', '15027442'), ('lu15027442', '15027442'), ('LU-150.274:42', '15027442'), ('LULU15027442', 'LU15027442'), ('LU', ''), ('', ''), ('150_274_42', '150_274_42'), ('+15027442', '+15027442'), ('150/27442', '150/27442'), ('150\t27442', '150\t27442'), ('15027442LU', '15027442LU'), ('\uff2c\uff35' + '15027442', '\uff2c\uff35' + '15027442'), ('\uff11\uff15\uff10\uff12\uff17\uff14\uff14\uff12', '15027442')):
            self.assertEqual(tva.compact(value), expected)
        for value, expected in (('0', '00'), ('150274', '42'), ('000001', '01'), ('999999', '84')):
            self.assertEqual(tva.calc_check_digits(value), expected)
        for value in ('', 'abc', '12a'):
            with self.assertRaises(ValueError):
                tva.calc_check_digits(value)

    def test_valid_and_errors(self):
        from stdnum.lu import tva
        from stdnum.exceptions import InvalidChecksum, InvalidFormat, InvalidLength
        for value, expected in (('15027442', '15027442'), ('LU 150 274 42', '15027442'), ('lu15027442', '15027442'), ('LU-150.274:42', '15027442'), ('00000000', '00000000'), ('00000101', '00000101'), ('\t15027442\t', '15027442'), ('15027442\n', '15027442'), ('\uff11\uff15\uff10\uff12\uff17\uff14\uff14\uff12', '15027442')):
            self.assertEqual(tva.validate(value), expected)
            self.assertTrue(tva.is_valid(value))
        for error, values in ((InvalidFormat, ('', 'LU', '12a', '1502744a', '150_274_42', '+15027442', '150/27442', '150\t27442', 'LULU15027442', '15027442LU', '\uff2c\uff35' + '15027442')), (InvalidLength, ('1502744', '150274422', 'LU1502744')), (InvalidChecksum, ('15027443', '00000089'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        tva.validate(value)
                    self.assertFalse(tva.is_valid(value))
