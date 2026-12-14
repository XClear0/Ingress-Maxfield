# Ingress Maxfield

[English](README.md) | [简体中文](README.zh-CN.md)

An [Ingress](https://ingress.com/) linking and fielding strategy generator
focused on **maximum AP and real-world executability**.

## What Maxfield does

Given a list of portals and the number of participating agents, Maxfield
generates a complete operation plan:

- field geometry and directed links;
- portal ownership and key preparation;
- a legal link order under the implemented Ingress rules;
- per-agent movement and link assignments;
- interactive geometry and directed Link-step playback in the Web UI;
- Draw Tools JSON for quick IITC import;
- optional machine-readable CSV output.

Plans are selected in this order:

1. maximize generated Fields and total AP;
2. maximize use of the chosen Portal's keys when `--prefer_key_portal` is set;
3. minimize walking distance for one agent, or actual completion time for a
   multi-agent operation.

Field generation is partly randomized. Repeated runs can produce different
link geometries or routes with the same AP.

## Highlights

- **Maximum-AP field search** with bounded beam search, parallel independent
  basin-hopping restarts, and independently seeded randomized candidates.
- **Mathematical AP ceiling** reporting the current score, a safe planar upper
  bound, and the maximum possible remaining AP gap.
- **Optional Portal-key preference** that increases one Portal's key usage
  among equal-AP executable candidates, subject to outbound and field rules.
- **Root-anchor trials** that expose non-reversible jet-link constraints before
  committing to a field tree.
- **Implemented link-under-field handling**: an outbound link strictly shorter than
  2,000 meters may be made after its containing Control Field is active; longer
  links retain the pre-field dependency.
- **Executable schedule validation** by replaying the final link order against
  the active field state.
- **Multi-agent route selection** based on the earliest actual operation finish
  time among maximum-AP candidates.
- **Quick IITC import** using a copyable Draw Tools JSON array in original
  WGS-84 coordinates, with no external map service required.

## Quick start

With Python 3.9 or newer installed (3.12 recommended), use the cross-platform
launcher from a checkout:

```bash
git clone https://github.com/XClear0/maxfield.git
cd maxfield
python3 start.py
```

On Windows, use `python start.py` or `py start.py`. The launcher creates and
installs into a virtual environment on first use, then reuses it. It opens the
browser at `http://127.0.0.1:8765/` once the server is listening. Press Ctrl+C
in the terminal to stop it. After installation, the CLI is also available
from the virtual environment:

```bash
maxfield-plan example/example_portals.txt --num_agents 3 --output_csv --verbose
```

Results are written under `output/` in the current working directory. See
[Local installation](#local-installation) for virtual environment setup.

## Web planning workspace

The Chinese-language Web UI includes Portal upload/paste, planning settings,
live logs, cancellation, persistent job history, zoomable geometry, and directed
Link-step playback. Copy planned Links for IITC, download Draw Tools JSON and
CSV, or export all result files in a ZIP. The frontend is bundled and needs
neither Node.js nor an external CDN.

Run `python3 start.py` (`python start.py` on Windows) from the checkout.
Launcher options:

| Option | Purpose |
| --- | --- |
| `--port 9000` | Select a port; use `--port 0` for an automatically assigned free port. |
| `--no-browser` | Print the URL without launching a browser, useful on headless Linux. |
| `--outdir PATH` | Override the result root; defaults to the project's `output/`. |
| `--venv PATH` | Override the environment location. Defaults are `.venv` on Windows, `.venv-linux` on Linux and `.venv-darwin` on macOS. |
| `--reinstall` | Refresh the installation and dependencies. |

On WSL, the launcher attempts to open the Windows host's default browser.
If Python's `venv` module is missing on Linux, install the distribution's
Python venv package. First-time installation needs internet access.

After installing Maxfield, you can also start the service directly:

```bash
maxfield-web
```

From a source checkout, `python -m maxfield.web` also works.
Open `http://127.0.0.1:8765` and use the sample button to run a real plan.

The service binds to `127.0.0.1` by default; change the port with `--port`.
It is intended for local/trusted-network use and has no account authentication.
The default output root is `./output`. Each Web submission creates a
`<plan-name>-<job-id>/` directory to avoid overwriting prior work. CLI output
directories use `output/<plan-name>/`. Use `--outdir PATH` to override the Web root.

One Web job runs at a time, with the existing multiprocessing search available
inside each job. Cancellation stops the process tree, and completed history is
readable after restarting. Text, CSV and JSON are generated locally.

The interactive geometry view uses WGS-84 and supports pan, zoom, and directed
step inspection without a background map. AP gaps
retain the existing theoretical-upper-bound interpretation and all plans use
the existing execution validation.

## Local installation

Python 3.9 or newer is required. Python 3.12 in an isolated virtual environment
is recommended. Planning and exports need no external map or image software.

Create and activate a virtual environment:

```bash
python -m venv .venv
```

Linux or macOS:

```bash
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install .
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install .
```

Then verify the command is available:

```bash
maxfield-plan --help
```

## Basic usage

```bash
maxfield-plan PORTALS_FILE [options]
```

Example:

```bash
maxfield-plan example/example_portals.txt \
  --num_agents 3 \
  --output_csv \
  --verbose
```

Run `maxfield-plan --help` for the authoritative full option list.

### Important options

| Option | Default | Purpose |
| --- | ---: | --- |
| `-n`, `--num_agents` | `1` | Number of cooperating agents. |
| `--prefer_key_portal ID` | off | Prefer using this zero-based Portal ID's keys among executable equal-AP candidates. |
| `--num_field_iterations` | auto | Candidate count selected from interior-portal count and effective workers. Explicitly increase it for a longer final-quality search. |
| `-c`, `--num_cpus` | auto | Workers for independently seeded field candidates and basin-hopping restarts, selected from CPU availability and available physical memory. Values below `1` force all visible CPUs. |
| `--splitter_beam_width` | auto | Wide beam for small inputs, narrower beam for medium inputs, and randomized splitting for very large interiors. |
| `--route_candidate_plans` | auto | `1` for one agent; bounded by input size for multi-agent route comparison. |
| `--max_field_attempts` | auto | Per-candidate retry budget. It prevents one impossible field tree from keeping a worker busy indefinitely. |
| `--topology_search_runtime` | auto | Seconds for dense existing-Link AP topology search. Auto scales from `2` to `1650` seconds; `0` keeps only greedy positive flips. |
| `--max_route_solutions` | `1000` | Approximate total route-solution budget. |
| `--max_route_runtime` | `60` | Approximate total routing runtime budget in seconds. |
| `-o`, `--outdir` | `output/<plan name>/` | Output directory relative to the current working directory. The plan name is the input filename without its final extension. An explicit path is used exactly as supplied. |
| `-r`, `--res_colors` | off | Export blue Draw Tools links instead of green. |
| `--output_csv` | off | Write supported outputs in CSV as well as text. |
| `-v`, `--verbose` | off | Print progress and timing information. |

### Prefer using one Portal's keys

Add `--prefer_key_portal 12` to prefer consuming Portal `#12`'s keys. IDs start
at `0` and match the Web UI and key-preparation list. A Link `A -> #12` consumes
one `#12` key. Maxfield optimizes reversible directions, validates the resulting
schedule, and ranks equal-AP executable candidates by this key usage before
comparing routes. Existing Links stay fixed and consume no additional keys.

The preference applies to searched candidates and does not prove globally
maximum key usage. Inventory quantities remain reporting inputs, not usage
limits. The final console output and `key_preparation.txt` report the preferred
Portal's usage. Reaching the AP ceiling no longer stops this optional search
early, so it can compare key usage within the configured search budget.

### Automatic runtime tuning

When search options are omitted, Maxfield recalculates them for every input:

- Portal count and convex-hull size determine the number of interior portals,
  which controls splitter beam width and the number of independent candidates.
- CPU affinity is respected where supported, and automatic multiprocessing is
  capped by both visible CPUs and an estimated per-worker memory cost.
- Candidate counts are expressed as a bounded number of parallel worker waves,
  so a 16-core machine searches more candidates than a 4-core machine without
  multiplying expected wall-clock time by four.
- Each candidate also has an input-sized retry/work budget. Completed
  multiprocessing results are consumed out of order, so one slow early task no
  longer hides progress made by other workers.
- Dense existing-Link plans use a wall-clock topology budget selected from
  Portal count: 2 seconds for very small inputs, then progressively up to 1650
  seconds for inputs above 110 Portals. The largest tier reserves 150 seconds
  of the 30-minute target for routing and output.
- During that budget the continuation planner measures actual search speed,
  adjusts the next wave size, explores multiple deterministic seeds, and
  revisits the strongest archived frontiers. A faster CPU therefore evaluates
  more neighborhoods without changing the deadline.
- Verbose runs report field-generation progress in roughly 10% increments.

Every explicit option overrides the automatic value. For example, this forces
a larger search:

```bash
maxfield-plan portals.txt \
  --num_field_iterations 500 \
  --num_cpus 0 \
  --splitter_beam_width 4
```

## Portal file format

The input is a UTF-8 text file with one portal per line. Fields are separated
by semicolons:

```text
Portal name; Intel URL; optional keys in hand; optional SBUL
```

Example:

```text
Portal Alpha; https://intel.ingress.com/intel?ll=39.900000,116.390000&z=18&pll=39.900000,116.390000
Portal Bravo; https://intel.ingress.com/intel?ll=39.910000,116.400000&z=18&pll=39.910000,116.400000; 3
Portal Charlie; https://intel.ingress.com/intel?ll=39.920000,116.410000&z=18&pll=39.920000,116.410000; SBUL; 5
```

Rules:

- The Intel URL must contain the portal coordinates in `pll=latitude,longitude`.
- The key count and `SBUL` marker are optional and may appear in either order.
- `SBUL` tells Maxfield to treat the portal as fully deployed with two SoftBank
  Ultra Links, raising its modeled outbound-link limit from 8 to 24.
- Blank lines and lines starting with `#` are ignored. Inline `#` starts a
  comment.
- Portal names must not contain `;` or `#`.
- Duplicate portal coordinates are skipped.

### Continue from links already in Intel

Retained friendly links can be declared anywhere in the same file after (or
before) their Portal rows:

```text
EXISTING_LINK; 0; 1
```

This records the directed link `Portal 0 → Portal 1`. Portal IDs are zero-based
indices assigned to valid Portal rows in file order, matching the `#` shown on
the Web UI and in result files. Comments, blank lines, and
`EXISTING_LINK` rows do not consume an ID; skipped duplicate coordinates do
not receive an ID. Both endpoint IDs must exist in the planning Portal list,
otherwise Maxfield reports the input line and valid ID range. Existing links
are treated as current Intel state:

- they remain fixed, cannot be reversed, and consume outbound-link capacity;
- a Portal already above its current outbound limit is accepted, but cannot
  originate another planned link;
- new links may reuse them as field edges but cannot duplicate or cross them;
- they require no new key, link action, walking step, or link AP;
- triangles made entirely from existing links are active from the start, so
  later outbound links from their interiors must obey the 2,000 m rule;
- existing fields and linked Portal capture/deploy AP are not counted as new
  AP; and
- the Web UI draws existing state as dashed gray links.

When those links already form a dense closed mesh, Maxfield detects that the
legacy stacked-field tree is no longer a suitable representation. It then uses
an AP-first constrained continuation planner: retain the Intel graph, build a
maximum planar completion, climb to a greedy local maximum, and then use
deadline-driven multi-seed basin hopping that may cross neutral or negative
intermediate flips to reach a topology with more triangle Fields. The best
frontiers are archived and reused between adaptive search waves. Every accepted
topology must still admit an order in which one Link completes at most two Fields. After
exact direction optimization, a feasibility-lookahead scheduler groups actions
at the same Portal and otherwise chooses the nearest legal origin. The complete
schedule is replayed against dependencies and the 2,000 m link-under-field
rule. Sparse existing-link inputs still compare this executable baseline with
bounded stacked-field candidates and keep the higher-AP result.

Only use this directive for friendly links which will remain during the
operation. Both endpoints are planning candidates and must be present in the
Portal list; external endpoints are intentionally rejected. Include every
retained link between listed Portals that could constrain or cross the planned
area; omitted Intel state cannot be validated by Maxfield.

See [`example/example_existing_links.txt`](example/example_existing_links.txt)
for a complete continuation-planning example.

See [`example/example_portals.txt`](example/example_portals.txt) for a complete
input file.

To generate this file directly from IITC Draw Tools or Portal Bookmarks, use
[Maxfield Portal Exporter](https://github.com/XClear0/Maxfield-Portal-Exporter),
which can also include Key counts from C.O.R.E. Inventory.

## Troubleshooting

- If the input file cannot be opened, verify its path and filename.
- For slow searches, enable `--verbose` and adjust the search budget or retry limits.

## How plan selection works

1. Maxfield seeds retained Intel links and rejects crossing candidates. Dense
   closed Intel meshes use constrained incremental continuation. Positive
   flips first reach a local AP maximum; independently seeded basin-hopping
   restarts are then distributed across the configured worker processes and
   may make temporary neutral/negative flips to search higher-Field topologies
   without changing retained links or total Link count. Other inputs distribute
   independently seeded exterior/interior field candidates across the same
   worker pool.
2. A bounded beam/retry search keeps promising splitters based on portal degree,
   execution pressure, and child-triangle balance. Randomized construction
   remains a fallback; Portal-key inventory is not an optimization input.
3. Legal root anchors are trial-built so fixed jet-link direction and outbound
   pressure are known before choosing a tree.
4. Reversible links are oriented with an exact network-flow feasibility solve;
   an optional Portal preference maximizes its key usage while preserving
   executable AP. Inventory quantities do not affect the selected direction.
5. Continuation schedules use feasibility lookahead to minimize travel between
   legal Link origins without changing AP, Field count, or dependencies.
6. Candidates are ranked by AP/Field count first, optional preferred-key usage
   second, then walking distance as a shortlist prefilter.
7. For multi-agent operations, retained equal-AP plans are routed
   within the configured shared budget and compared by actual finish time.
8. The final schedule is replayed to validate dependencies, fields, and the
   implemented link-under-field rule.

### AP upper bound and reported gap

For `N` Portals, `H` convex-hull Portals, `E0` existing Links, and `F0`
existing Fields, Maxfield computes these necessary ceilings:

```text
maximum total Links      = 3N - H - 3
maximum new Links        = min(3N - H - 3 - E0,
                               remaining outbound capacity)
maximum total triangles  = 3N - 8
maximum new Fields       = min(3N - 8 - F0, 2 * maximum new Links)
AP upper bound           = 1750 * new Portals
                         + 313  * maximum new Links
                         + 1250 * maximum new Fields
```

The reported AP gap is `upper bound - current AP`, so it is the **largest possible**
distance to the true optimum, not a claim that the ceiling is attainable.
A zero gap proves maximum AP under the modeled rules; a nonzero gap leaves the
true optimum somewhere between the current result and the upper bound.

This search is bounded rather than exhaustive and does not claim global
optimality unless the reported upper-bound gap is zero. Increasing
`--topology_search_runtime` for dense continuation, or
increasing `--num_field_iterations`, `--max_field_attempts`,
`--splitter_beam_width`, route budgets, or the number of route candidates for
other plans can improve results at the cost of runtime.

## Output files

By default, `input/shu.txt` writes to `output/shu/` relative to your working
directory. Parent directories are created automatically. Use `--outdir PATH`
to choose a different complete directory.

| Output | Description |
| --- | --- |
| `key_preparation.txt` / `.csv` | Total, held, and missing keys for each portal. |
| `agent_key_preparation.txt` / `.csv` | Keys required by each agent. |
| `ownership_preparation.txt` | Portals that must be fully deployed before the operation. |
| `agent_assignments.txt` / `.csv` | Master chronological assignment list for all agents. |
| `agent_N_assignment.txt` | Link instructions for agent N. |
| `drawtools.json` | New planned Links in IITC Draw Tools import format, always generated. |
| `plan.json` (Web UI) | Structured execution order, Portal coordinates, Agent assignments and AP statistics. |

### Import the plan into IITC Draw Tools

Enable [Maxfield Portal Exporter](https://github.com/XClear0/Maxfield-Portal-Exporter) v2.4.0 or later in the same browser for Intel and the local workbench. In IITC, **发送到 Maxfield** (Send to Maxfield) fills the Portal list in a new workbench tab. Review the inputs before starting the plan. The workbench address defaults to `http://127.0.0.1:8765/` and can be changed in the exporter.

After planning, **一键导入 IITC** (Import into IITC) opens Intel near the planning area and appends new links to Draw Tools. Sign in to Intel and enable IITC and Draw Tools first.
For manual import, use **复制 IITC 连线** (Copy IITC links) or download `drawtools.json` and import it in Draw Tools. Its merge option preserves existing drawings. If clipboard access is unavailable, the workbench provides selectable JSON text.

The JSON contains one polyline per new Link in final execution order, with original
WGS-84 latitude/longitude. Existing Intel Links are excluded. Draw Tools
displays the geometry; use the Web UI step controls or `agent_assignments.txt`
or `.csv` for directed, numbered execution instructions.

The format follows the [IITC-CE Draw Tools importer](https://github.com/IITC-CE/ingress-intel-total-conversion/blob/master/plugins/draw-tools.js).

The [`example/`](example/) directory contains sample inputs and text outputs.

## Testing

```bash
python -m unittest discover -s tests -v
```

## Contributing

Bug reports and pull requests are welcome through
[GitHub Issues](https://github.com/XClear0/maxfield/issues). When changing
planning or routing behavior, include a regression test that demonstrates the
rule or objective being preserved.

## Credits

Maxfield v4 is a Python 3 rewrite by Trey Wenger, based on the original concept
and work by J. Peter Baker. This fork continues the algorithm and execution-rule
work with an emphasis on maximum AP and executable schedules.

The following projects were reviewed as comparative algorithmic references
during the analysis and optimization of this fork:

- [Konano/Ingress-Field-Design](https://github.com/Konano/Ingress-Field-Design)
  for its BAF, HCF, and multi-field strategy implementations and operational
  fielding perspective.
- [Nuullll/multi-field](https://github.com/Nuullll/multi-field) for its
  mathematical treatment of perfect multi-fields, recursive subdivision,
  key balancing, jet-link feasibility, and multi-agent planning.

Their work informed the terminology, comparison criteria, and design analysis.
The current Maxfield changes were implemented independently for this codebase;
no source code was copied directly from either project.

## Codex usage disclosure

This fork has been developed with assistance from
[OpenAI Codex](https://developers.openai.com/codex/). Codex has been used for
repository analysis, algorithm research and comparison, implementation,
regression testing, documentation, and Git workflows.

AI-assisted changes are reviewed and validated before acceptance. The project
maintainers remain responsible for all design decisions, correctness, security,
and releases. This project is independent and is not affiliated with or endorsed
by OpenAI.

## License

Licensed under the [GNU General Public License v3 or later](LICENSE.md). This
software is provided without warranty; see the license for details.
