"""Проверки командной строки на временной базе SQLite."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        database = Path(folder.name) / "test.sqlite3"
        script = Path(__file__).with_name("crm.py")
        self.cli = [sys.executable, str(script), "--db", str(database)]

    def run_command(self, *args, exit_code=0):
        result = subprocess.run(
            [*self.cli, *args],
            capture_output=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            check=False,
        )
        self.assertEqual(result.returncode, exit_code, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def move_to_agreement(self, client_id):
        self.run_command("log", client_id, "call", "Первый звонок", "--date", "2026-11-01")
        self.assertIn("Переговоры", self.run_command("advance", client_id))
        self.assertIn("Согласование договора", self.run_command("advance", client_id))

    def test_full_workflow_persists(self):
        self.assertIn("Клиентов пока нет", self.run_command("list"))
        self.assertIn("№1", self.run_command("add", "Компания Пример", "sales@example.test"))
        self.move_to_agreement("1")
        self.run_command("log", "1", "email", "Отправили условия", "--date", "2026-11-02")
        self.run_command("sign", "1", "D-001", "2026-11-03")
        self.assertIn("Договор подписан", self.run_command("list"))
        card = self.run_command("show", "1")
        self.assertIn("2026-11-01 | Звонок | Первый звонок", card)
        self.assertIn("2026-11-02 | Письмо | Отправили условия", card)
        self.assertIn("Договор №D-001 подписан 2026-11-03", card)

    def test_stage_rules_and_invalid_date(self):
        self.run_command("add", "Компания Пример", "sales@example.test")
        self.assertIn("первое взаимодействие", self.run_command("advance", "1", exit_code=1))
        self.assertIn("Согласование договора", self.run_command("sign", "1", "D-001", "2026-11-03", exit_code=1))
        self.move_to_agreement("1")
        self.assertIn("существующую дату", self.run_command("sign", "1", "D-001", "2026-11-31", exit_code=2))
        self.assertIn("командой sign", self.run_command("advance", "1", exit_code=1))
        card = self.run_command("show", "1")
        self.assertIn("Согласование договора", card)
        self.assertNotIn("Договор №", card)

    def test_contract_number_must_be_unique(self):
        self.run_command("add", "Компания Один", "one@example.test")
        self.run_command("add", "Компания Два", "two@example.test")
        self.move_to_agreement("1")
        self.move_to_agreement("2")
        self.run_command("sign", "1", "D-001", "2026-11-03")
        self.assertIn("уже используется", self.run_command("sign", "2", "D-001", "2026-11-03", exit_code=1))
        card = self.run_command("show", "2")
        self.assertIn("Согласование договора", card)
        self.assertNotIn("Договор №", card)


if __name__ == "__main__":
    unittest.main()
