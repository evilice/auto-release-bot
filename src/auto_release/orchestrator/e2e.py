"""Ф6: прогон e2e в CI fe/qa-e2e по разделам карты влияния.

Один пайплайн на раздел (E2E_TEST_SECTION + RUN_E2E=true через API — так же
гоняет разделы QA). Креды стенда — в CI Variables GitLab, стенд develop уже
задеплоен; локальный прогон не нужен. Джобы allow_failure: статус пайплайна
не сигнал, итог читается из test_report_summary (JUnit). Красный раздел →
стоп волны до любых записей в прод.
"""

import logging
import time

log = logging.getLogger("e2e")

E2E_REPO = "fe/qa-e2e"
E2E_REF = "development"
E2E_STEP = "прогон e2e по карте влияния (qa-e2e CI)"
TERMINAL = {"success", "failed", "canceled", "skipped"}


class E2eError(Exception):
    """Прогон e2e не подтвердил готовность релиза."""


class E2eRunner:
    def __init__(self, client, dry_run: bool = True, poll_seconds: int = 60,
                 budget_seconds: int = 5400, heartbeat=None) -> None:
        self.client = client
        self.dry_run = dry_run
        self.poll_seconds = poll_seconds
        self.budget_seconds = budget_seconds
        self.heartbeat = heartbeat
        self.pipelines: dict[str, int] = {}
        self.results: dict[str, dict] = {}
        self.defects: list[dict] = []
        self.passed_names: set[tuple] = set()

    def run(self, sections: list[str]) -> None:
        """Прогон и сбор итогов. Красные тесты не валят прогон — их разбирает
        триаж Ф7; E2eError только при инфраструктурном сбое (таймаут, ноль тестов)."""
        self.trigger(sections)
        self.wait()

    def trigger(self, sections: list[str]) -> None:
        if not sections:
            return
        if self.dry_run:
            log.info("[dry-run] e2e: %d пайплайнов %s (разделы: %s)",
                     len(sections), E2E_REPO, ", ".join(sections))
            return
        for section in sections:
            p = self.client.create_pipeline(E2E_REPO, E2E_REF, {
                "RUN_E2E": "true",
                "E2E_PRODUCTS": "tudocs",
                "E2E_TEST_SECTION": section,
                "E2E_ENVIRONMENT": "develop",
            })
            self.pipelines[section] = p["id"]
            log.info("e2e: раздел %s → pipeline %s", section, p["id"])

    def wait(self) -> None:
        if self.dry_run or not self.pipelines:
            return
        deadline = time.monotonic() + self.budget_seconds
        pending = dict(self.pipelines)
        while pending:
            if time.monotonic() > deadline:
                raise E2eError(f"e2e не завершились за бюджет: {', '.join(pending)}")
            for section, pid in list(pending.items()):
                status = self.client.pipeline(E2E_REPO, pid)["status"]
                if status in TERMINAL:
                    del pending[section]
                    self.results[section] = self._verdict(section, pid)
            if self.heartbeat:
                self.heartbeat()
            if pending:
                time.sleep(self.poll_seconds)

    def _verdict(self, section: str, pid: int) -> dict:
        s = self.client.test_report_summary(E2E_REPO, pid)
        # GitLab отдаёт counts во вложенном total; фейки/старый формат — плоско.
        counts = s.get("total") if isinstance(s.get("total"), dict) else s
        total = counts.get("count", counts.get("total", 0))
        failed = counts.get("failed", 0) + counts.get("error", 0)
        skipped = counts.get("skipped", 0)
        if total == 0:
            raise E2eError(
                f"e2e раздел {section}: ноль тестов — стенд/логин недоступен или сборка упала")
        self._collect_cases(section, pid)
        res = {"pipeline_id": pid, "total": total, "failed": failed,
               "skipped": skipped, "verdict": "passed" if failed == 0 else "failed"}
        log.info("e2e: раздел %s — %s (%d тестов, %d красных, %d skipped)",
                 section, res["verdict"], total, failed, skipped)
        return res

    def _collect_cases(self, section: str, pid: int) -> None:
        report = self.client.test_report(E2E_REPO, pid)
        for suite in report.get("test_suites", []):
            for case in suite.get("test_cases", []):
                key = (case.get("classname", ""), case.get("name", ""))
                status = case.get("status")
                if status == "success":
                    self.passed_names.add(key)
                elif status in ("failed", "error"):
                    self.defects.append({
                        "section": section,
                        "classname": key[0],
                        "name": key[1],
                        "message": str(case.get("system_output") or "")[:300],
                    })
