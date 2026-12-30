"""Ф7: триаж дефектов e2e и вердикт go/no-go.

Классификация каждого упавшего теста:
- flaky — тот же тест прошёл в этом же прогоне (повторная попытка);
- блокер — smoke (критичные пути) или раздел в карте влияния релиза;
- неблокер — раздел вне карты влияния релиза.

Вердикт: no-go при любом блокере (волна останавливается до записей в прод),
иначе go с предупреждениями по flaky/неблокерам. Обоснование — у каждого дефекта.
Политика flaky (Q15) минимальная: явный список/flaky-шарды — отдельно.
"""

BLOCKER = "блокер"
NEBLOCKER = "неблокер"
FLAKY = "flaky"


def classify_defect(defect: dict, plan_sections: list[str], passed_names: set) -> tuple:
    key = (defect.get("classname", ""), defect.get("name", ""))
    if key in passed_names:
        return FLAKY, "прошёл с повторной попытки в этом же прогоне"
    section = defect.get("section", "")
    if section == "smoke":
        return BLOCKER, "smoke — критичные пользовательские пути"
    if section in plan_sections:
        return BLOCKER, "раздел в карте влияния релиза — возможна регрессия"
    return NEBLOCKER, "раздел вне карты влияния релиза"


def triage(defects: list[dict], plan_sections: list[str], passed_names: set) -> dict:
    classified = []
    for d in defects:
        cls, reason = classify_defect(d, plan_sections, passed_names)
        classified.append({**d, "class": cls, "reason": reason})
    blockers = [d for d in classified if d["class"] == BLOCKER]
    flaky = [d for d in classified if d["class"] == FLAKY]
    neblockers = [d for d in classified if d["class"] == NEBLOCKER]
    verdict = "no-go" if blockers else "go"
    return {
        "verdict": verdict,
        "defects": classified,
        "blockers": len(blockers),
        "flaky": len(flaky),
        "neblockers": len(neblockers),
    }


def render_triage(report: dict) -> list[str]:
    if not report or not report.get("defects"):
        return []
    lines = [(f"Триаж Ф7: вердикт {report['verdict']} "
              f"(блокеров {report['blockers']}, flaky {report['flaky']}, "
              f"неблокеров {report['neblockers']})")]
    for d in report["defects"]:
        lines.append(f"  [{d['class']}] {d['section']}: {d['name']} — {d['reason']}")
    return lines
