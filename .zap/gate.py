import json
import os
import sys
from pathlib import Path

RISKS = {0: "Informational", 1: "Low", 2: "Medium", 3: "High"}
FAIL_AT = 2


def load_accepted(path: Path) -> dict[str, str]:
    accepted = {}
    if path.exists():
        for line in path.read_text().splitlines():
            parts = line.split("\t")
            if parts[0].strip():
                accepted[parts[0].strip()] = parts[1].strip() if len(parts) > 1 else ""
    return accepted


def load_findings(paths: list[str]) -> dict[str, dict]:
    findings: dict[str, dict] = {}
    for p in paths:
        scan = Path(p).stem
        report = json.loads(Path(p).read_text())
        for site in report.get("site", []):
            for alert in site.get("alerts", []):
                found = findings.setdefault(
                    alert["pluginid"],
                    {"name": alert["alert"], "risk": int(alert["riskcode"]), "count": 0, "scans": set()},
                )
                found["count"] += int(alert.get("count") or len(alert.get("instances", [])))
                found["scans"].add(scan)
    return findings


def main(paths: list[str]) -> int:
    accepted = load_accepted(Path(__file__).with_name("accepted.tsv"))
    findings = load_findings(paths)
    rows = []
    blocking = []
    for pid, f in sorted(findings.items(), key=lambda kv: (-kv[1]["risk"], kv[0])):
        if pid in accepted:
            status = f"accepted: {accepted[pid]}"
        elif f["risk"] >= FAIL_AT:
            status = "blocking"
            blocking.append(pid)
        else:
            status = "reported"
        rows.append(
            f"| {RISKS[f['risk']]} | {pid} | {f['name']} | {', '.join(sorted(f['scans']))} | {f['count']} | {status} |"
        )

    lines = ["## ZAP security scan", ""]
    if rows:
        lines += ["| Risk | Rule | Finding | Scan | Count | Status |", "|---|---|---|---|---|---|", *rows]
    else:
        lines.append("No findings.")
    lines += [
        "",
        f"{len(blocking)} blocking finding(s). Medium and High findings block unless listed in .zap/accepted.tsv.",
    ]
    text = "\n".join(lines)
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as out:
            out.write(text + "\n")
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
