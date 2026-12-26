"""Self-contained, script-free reports. No remote assets or telemetry."""

import json
from html import escape
from pathlib import Path

from .common import Stop


def html(record):
    def render(i, e):
        label = "CHECK" if e["check"] else "EDIT" if e.get("kind") == "edit" else "SHELL"
        badge = "ok" if e["returncode"] == 0 else "error"
        return f"""<details {"open" if e["check"] else ""}><summary>
        <span class="step">{i:02} &nbsp; {label}</span>
        <span class="{badge}">exit {int(e["returncode"])}</span> &nbsp; {e["seconds"]:.2f}s
        <code>{escape(e["command"])}</code></summary><pre>{escape(e["output"] or "(no output)")}</pre></details>"""

    events = "".join(render(i, e) for i, e in enumerate(record["events"], 1))
    checks = []
    for i, batch in enumerate(record.get("verification", []), 1):
        items = "".join(
            f"<tr><td>{j}</td><td>{escape(s['status'])}</td><td>{escape(s['command'])}</td></tr>"
            for j, s in enumerate(batch["stages"], 1)
        )
        review = escape(batch.get("review", ""))
        reason = escape(batch.get("finding", ""))
        checks.append(
            f"<details open><summary>{i:02} &nbsp; {escape(batch['phase']).upper()}</summary><div class='scroll'><table><thead><tr><th>#</th><th>Outcome</th><th>Command</th></tr></thead><tbody>{items}</tbody></table>"
            + (f"<p>Review · {review}</p><small>{reason}</small>" if review else "")
            + "</div></details>"
        )
    verification = "<h2>Verification</h2>" + "".join(checks) if checks else ""
    reqs = record.get("requests", [])
    rows = "".join(
        f"<tr><td>{i}</td><td>{escape(r['kind'])}</td><td>{r['input_bytes']:,}</td><td>{r['output_bytes']:,}</td><td>{r['seconds']:.2f}s</td><td>{escape(r['outcome'])}</td></tr>"
        for i, r in enumerate(reqs, 1)
    )
    mode = "Single file · " + escape(record["focus"]) if record.get("focus") else "General · Bash"
    return (
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>LFRX · Run report</title><style>
*{box-sizing:border-box}body{margin:auto;padding:6vw 5vw;max-width:1050px;background:#101216;color:#f5f6f8;
font:16px/1.6 system-ui}header{font-weight:800;letter-spacing:.08em;font-size:20px}
header b,.error{color:#ff865e}.ok{color:#a6eead}small,.step,footer{color:#adb3bf}
h1{font-size:clamp(30px,5vw,60px);letter-spacing:-.045em;margin:.65em 0 .2em;line-height:1.1}
p,pre,code{white-space:pre-wrap;overflow-wrap:anywhere}p{font-size:18px}
section{margin:2rem auto;display:flex;flex-wrap:wrap;gap:2em;border-block:1px solid #393c42;padding:1.5em 0}
strong{display:block;font: bold 24px monospace}details{background:#191c22;border-radius:9px;margin:10px 0}
summary{cursor:pointer;padding:16px 20px;font:14px monospace}summary:hover{background:#20242c}
.step{margin-right:24px}code{display:block;margin-top:12px;line-height:1.6}
pre{background:#0c0f13;padding:18px;font-size:14px}footer{margin:3em 0;font-size:13px}
table{width:100%;font:14px/1.7 monospace;text-align:left}td,th{white-space:nowrap;padding:.5rem;border-top:1px solid #373942}th{color:#a6eead}.scroll{overflow:auto;padding:.75rem}
</style><body>"""
        + f"""
<header><b>▰▰</b> LFRX &nbsp; <small>/ &nbsp; RUN REPORT</small></header>
<h1>{escape(record["status"])}</h1><p>{escape(record["task"])}</p><p>{escape(record["detail"])}</p>
<small>{mode}{" · ECC review enabled" if record.get("ecc") else ""}</small><section><div><small>Model calls</small><strong>{record["calls"]} / {record["limit"]}</strong></div>
<div><small>Actions and checks</small><strong>{len(record["events"])}</strong></div>
<div><small>Prompt bytes</small><strong>{record.get("input_bytes", 0):,}</strong></div>
<div><small>Failed checks</small><strong>{record["failed_checks"]}</strong></div>
<div><small>Elapsed</small><strong>{record["seconds"]:.1f}s</strong></div></section>
<details><summary>Model calls · {len(reqs)} requests · {record.get("format_errors", 0)} format errors</summary>
<div class="scroll"><table><thead><tr><th>#</th><th>Type</th><th>Input bytes</th><th>Output bytes</th><th>Elapsed</th><th>Parse result</th></tr></thead><tbody>{rows}</tbody></table>
<small>UTF-8 text sizes exclude transport overhead. Accepted means the reply was parsed. Review the verification results below.</small></div></details>
{verification}<h2>Activity</h2>{events}<footer>LFRX {record["lfrx"]} · mini-SWE-agent {record["mini_swe_agent"]} · {escape(record["model"].get("providerID", "unknown"))} ·
{escape(record["model"]["id"])}{" · max requested" if record["model"].get("variant") == "max" else ""}<br>Review this report for private data before sharing.</footer>
</body></html>"""
    )


def validate(path: Path):
    if path.suffix.lower() not in (".html", ".json") or not path.parent.is_dir():
        raise Stop("Choose a new .html or .json report in an existing directory.")
    if path.exists() or path.is_symlink():
        raise Stop("Report file already exists. Choose a new filename.")


def write(path: Path, record):
    data = (
        html(record)
        if path.suffix.lower() == ".html"
        else json.dumps(record, indent=2, ensure_ascii=False)
    )
    with path.open("x", encoding="utf-8") as file:
        file.write(data)
