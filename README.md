# Ingress Maxfield

[English](README.md) | [简体中文](README.zh-CN.md)

An [Ingress](https://ingress.com/) linking and fielding strategy generator
focused on **maximum AP and real-world executability**.

![Example Maxfield link plan](example/link_map.png)

[View the generated step-by-step operation animation](example/plan_movie.gif).

## What Maxfield does

Given a list of portals and the number of participating agents, Maxfield
generates a complete operation plan:

- field geometry and directed links;
- portal ownership and key preparation;
- a legal link order under the implemented Ingress rules;
- per-agent movement and link assignments;
- portal, link, and step-by-step maps;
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
- **China map alignment** through an independent GCJ-02 display layer and AMap
  background, without changing the WGS-84 coordinates used for planning.

## Quick start with Docker

Docker is the most reproducible way to run the current dependency set. Its
Python packages are pinned in `constraints.txt`, while `pyproject.toml` keeps
the broader compatibility ranges used by normal package installation.

```bash
git clone https://github.com/XClear0/maxfield.git
cd maxfield
docker build -t maxfield .
```

Linux or macOS:

```bash
docker run --rm \
  -v "$PWD:/workspace" \
  maxfield /workspace/example/example_portals.txt \
  --num_agents 3 \
  --output_csv \
  --verbose
```

PowerShell:

```powershell
docker run --rm `
  -v "${PWD}:/workspace" `
  maxfield /workspace/example/example_portals.txt `
  --num_agents 3 `
  --output_csv `
  --verbose
```

Results are written to `/workspace/output/example_portals/` in the container,
which is the local `output/example_portals/` directory with this mount.

The image contains a copy of the source code from build time. After pulling or
editing Maxfield, rebuild it before running again:

```bash
docker build -t maxfield .
```

To use your own portal file, place it inside the directory being mounted and
use the exact same filename inside the container. For example, if
`maxfield-portals.txt` is in the repository root:

```powershell
Test-Path .\maxfield-portals.txt

docker run --rm `
  -v "${PWD}:/workspace" `
  maxfield /workspace/maxfield-portals.txt `
  --num_agents 1 `
  --output_csv `
  --verbose
```

`Test-Path` must print `True`. Host files outside the mounted directory are not
visible in the container.

## Local installation

Python 3.9 or newer is required. Python 3.12 in an isolated virtual environment
is recommended because it matches the Docker image. Step-by-step GIF generation
also requires the [`gifsicle`](https://www.lcdf.org/gifsicle/) executable.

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

If `gifsicle` is not installed, use `--skip_step_plots` or install it before
generating `plan_movie.gif`.

## Basic usage

```bash
maxfield-plan PORTALS_FILE [options]
```

Example:

```bash
maxfield-plan example/example_portals.txt \
  --num_agents 3 \
  --outdir output \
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
| `-c`, `--num_cpus` | auto | Workers for independently seeded field candidates and basin-hopping restarts, selected from CPU affinity and available/cgroup memory. Values below `1` force all visible CPUs. |
| `--splitter_beam_width` | auto | Wide beam for small inputs, narrower beam for medium inputs, and randomized splitting for very large interiors. |
| `--route_candidate_plans` | auto | `1` for one agent; bounded by input size for multi-agent route comparison. |
| `--max_field_attempts` | auto | Per-candidate retry budget. It prevents one impossible field tree from keeping a worker busy indefinitely. |
| `--topology_search_runtime` | auto | Seconds for dense existing-Link AP topology search. Auto scales from `2` to `1650` seconds; `0` keeps only greedy positive flips. |
| `--max_route_solutions` | `1000` | Approximate total route-solution budget. |
| `--max_route_runtime` | `60` | Approximate total routing runtime budget in seconds. |
| `-o`, `--outdir` | `/workspace/output/<plan name>/` | Output directory. The plan name is the input filename without its final extension. An explicit path is used exactly as supplied. |
| `--skip_plots` | off | Skip all map and animation output. |
| `--skip_step_plots` | auto | Keep static maps but skip frames and GIF generation explicitly. Large GIFs are skipped automatically. |
| `--step_plots` | off | Force frames and GIF generation even when automatic memory protection would skip them. |
| `-r`, `--res_colors` | off | Use the Resistance color scheme instead of Enlightened. |
| `--output_csv` | off | Write supported outputs in CSV as well as text. |
| `-v`, `--verbose` | off | Print progress and timing information. |

### Prefer using one Portal's keys

Add `--prefer_key_portal 12` to prefer consuming Portal `#12`'s keys. IDs start
at `0` and match the map and key-preparation list. A Link `A -> #12` consumes
one `#12` key. Maxfield optimizes reversible directions, validates the resulting
schedule, and ranks equal-AP executable candidates by this key usage before
comparing routes. Existing Links stay fixed and consume no additional keys.

The preference applies to searched candidates and does not prove globally
maximum key usage. Inventory quantities remain reporting inputs, not usage
limits. The final console output and `key_preparation.txt` report the preferred
Portal's usage. Reaching the AP ceiling no longer stops this optional search
early, so it can compare key usage within the configured search budget.
Docker users must rebuild the image to use the new option.

### Automatic runtime tuning

When search options are omitted, Maxfield recalculates them for every input:

- Portal count and convex-hull size determine the number of interior portals,
  which controls splitter beam width and the number of independent candidates.
- CPU affinity is respected inside Docker, and automatic multiprocessing is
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
- After routing, the actual schedule is used to estimate animation frame count
  and GIF working memory. Static maps are still produced when an unsafe GIF is
  skipped.

Every explicit option overrides the automatic value. For example, this forces
a larger search and GIF generation:

```bash
maxfield-plan portals.txt \
  --num_field_iterations 500 \
  --num_cpus 0 \
  --splitter_beam_width 4 \
  --step_plots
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
Maxfield maps and in result files. Comments, blank lines, and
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
- static and animated link maps draw existing state as dashed gray links.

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

## Map backgrounds and mainland China coordinates

Maxfield supports no background, Google Maps, and AMap:

| Provider | Required options | Coordinates used for display |
| --- | --- | --- |
| `none` | `--map_provider none` | Original WGS-84 coordinates. |
| `google` | `--map_provider google --google_api_key KEY` | Original WGS-84 coordinates. `--google_api_secret` is optional. |
| `amap` | `--map_provider amap --amap_api_key KEY` | WGS-84 is converted to GCJ-02 in the display layer. |
| `auto` | Default | Prefer AMap when its key is present, then Google, then no background. |

For portals in mainland China, use an AMap **Web Service API key**:

```bash
maxfield-plan portals.txt \
  --map_provider amap \
  --amap_api_key YOUR_AMAP_KEY \
  --outdir output
```

Docker with AMap on Linux or macOS:

```bash
export AMAP_API_KEY="your-web-service-key"

docker run --rm \
  -v "$PWD:/workspace" \
  maxfield /workspace/maxfield-portals.txt \
  --num_agents 1 \
  --map_provider amap \
  --amap_api_key "$AMAP_API_KEY" \
  --output_csv \
  --verbose
```

Docker with AMap on PowerShell:

```powershell
$env:AMAP_API_KEY = "your-web-service-key"

docker run --rm `
  -v "${PWD}:/workspace" `
  maxfield /workspace/maxfield-portals.txt `
  --num_agents 1 `
  --map_provider amap `
  --amap_api_key $env:AMAP_API_KEY `
  --output_csv `
  --verbose
```

Do not commit the API key or write it into the portal file.

The conversion is deliberately display-only:

```text
WGS-84 portal coordinates
├── planning layer: geometry, distances, link legality, routing
└── display layer: WGS-84 → GCJ-02 → AMap pixel projection → static map
```

All overlays—including portal markers, links, fields, and animation frames—use
the independent display layer. AMap uses its own 512-pixel Web Mercator world
scale, while Google-style maps use 256 pixels. Keeping that provider-specific
pixel scale separate prevents overlays from being compressed toward the center
of an AMap static image. Neither conversion nor display projection changes AP,
keys, distances, link legality, or routing.

If coordinate conversion or map loading fails, Maxfield falls back to no
background instead of drawing a shifted map. See the official AMap
[coordinate conversion](https://lbs.amap.com/api/webservice/guide/api/convert)
and [static map](https://lbs.amap.com/api/webservice/guide/api/staticmaps/)
documentation for API setup and quotas.

### Map and Docker troubleshooting

| Symptom | What to check |
| --- | --- |
| `FileNotFoundError: /workspace/...` | Confirm the host file exists, is inside the mounted directory, and uses exactly the same spelling, hyphens, and extension as the container path. |
| `Unable to load amap map` or no background | Use an AMap **Web Service** key, check its quota and network access, and rerun with `--verbose`. Maxfield deliberately continues without a background when the provider request fails. |
| Portals are displaced by several hundred meters in one direction | Intel URLs are expected to contain original WGS-84 portal coordinates. Do not pre-convert the input to GCJ-02; doing so would apply the China offset twice. |
| Portals are compressed toward the image center | Rebuild the Docker image so it contains the current AMap 512-pixel projection fix: `docker build -t maxfield .`. Merely mounting the repository does not replace the package installed in an old image. |
| A portal differs slightly from an AMap POI label | The portal coordinate comes from the Intel URL, while the label is AMap's separate POI data. Compare against the exact portal location rather than a nearby label or building centroid. |
| Field generation runs for a long time | Rebuild the image to include bounded candidate search and deadline-driven dense-mesh continuation. Use `--verbose` to see the selected budget and progress. For dense existing-Link plans, lower `--topology_search_runtime` (or use `0` for greedy-only search); for other plans, lower `--max_field_attempts`. |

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

By default, `input/shu.txt` writes to `/workspace/output/shu/`. Parent directories
are created automatically. Use `--outdir PATH` to choose a different complete
directory. Local installations use the same default path and may also override it.

| Output | Description |
| --- | --- |
| `key_preparation.txt` / `.csv` | Total, held, and missing keys for each portal. |
| `agent_key_preparation.txt` / `.csv` | Keys required by each agent. |
| `ownership_preparation.txt` | Portals that must be fully deployed before the operation. |
| `agent_assignments.txt` / `.csv` | Master chronological assignment list for all agents. |
| `agent_N_assignment.txt` | Link instructions for agent N. |
| `drawtools.json` | New planned Links in IITC Draw Tools import format, always generated. |
| `portal_map.png` | Numbered portal map. |
| `link_map.png` | Final links and fields. |
| `frames/` | One image per operation step. |
| `plan_movie.gif` | Animated operation plan. |

### Import the plan into IITC Draw Tools

Open the Draw Tools plugin's options in IITC and import `drawtools.json` as a
file, or paste its complete JSON contents into the import dialog. It contains
one polyline per new Link, with the origin first and destination second. Items
follow the final Link order. Existing Intel Links are excluded.

Exported coordinates are the original WGS-84 latitude/longitude in degrees,
independent of the AMap display layer. The JSON is generated even with
`--skip_plots` and without `--output_csv`. Draw Tools displays the geometry;
use `agent_assignments.txt` or `.csv` for numbered execution instructions.

The format follows the [IITC-CE Draw Tools importer](https://github.com/IITC-CE/ingress-intel-total-conversion/blob/master/plugins/draw-tools.js).

The [`example/`](example/) directory contains a complete sample input and its
generated outputs.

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
