---
target: campaigns page, top header
total_score: 26
max_score: 40
na_heuristics: 
p0_count: 0
p1_count: 3
target_identity: "file:C:\\Users\\Jack.Lightner\\Documents\\jack-dashboard\\web\\campaigns.js"
target_fingerprint: "sha256:33f4b1e1d05a41b79f64c260f5170adbe756c6611e57264c55dd52956a4347b3"
target_path: "C:\\Users\\Jack.Lightner\\Documents\\jack-dashboard\\web\\campaigns.js"
timestamp: 2026-10-15T18-19-44Z
slug: web-campaigns-js
---
Method: dual-agent. Target: Campaigns page, focus on the top header. Score 26/40 (Acceptable, 65%).

Heuristics: 1=3, 2=3, 3=3, 4=2, 5=3, 6=2, 7=2, 8=2, 9=3, 10=3.

Specificity: body authored (Overview hero), header generic (stock detail-page stack). Detector: 0 findings in campaigns.js/css; 2 pre-existing cramped-padding warnings on Today t3wrap/t3h, ignored.

Priority issues
- [P1] Name appears three times under two competing serif titles. Fix: delete the second name row; the dropdown is the one visible name. (layout)
- [P1] Rare action (Close campaign) is the loudest control; status reads as grey text. Fix: status pill in toolbar; Open campaign is the accent while Planning; Close becomes a quiet ghost once Open. (layout)
- [P1] Rename undiscoverable; no real heading for the campaign. Fix: rename lives in Details as a Name row. (clarify)
- [P2] Spacing differs from Projects/Calendar (22/14/26/18 vs 22/18); divider and hero top rule read as extra boxes. Fix: 22/18/24, drop both. (polish)
- [P2] Tabs take their own band and use aria-pressed with no panel link or arrow keys. Fix: move onto toolbar row, wire as a real tab list. (harden)

Personas: Alex (7 tab stops before content, no arrow keys on tabs), Sam (aria-pressed not selected, name is a text box not a heading, border-swap focus on fields; contrast fine at 6.4:1+), Jack/ADHD (name x3, Close button before any task, no accent on the daily action).

Minor: long Overview scroll (~1860px), empty workstream 0 of 0 row, loud mm/dd/yyyy placeholders, native select for task filter.

Reviewer disagreements resolved: picker styling matches Projects; contrast measured 6.4-14.7:1; "Try the Campaigns page" is demo data.
