# TolStack - Windows tolerance stack-up application

STEP measurement (OpenCascade) -> ISO 286 / ISO 2768 tolerance lookup -> worst case, RSS, Cp/Cpk and
Monte Carlo -> Pareto of the drivers -> HTML / Excel / PDF report.  Length unit is selectable
(**mm or inch**) at any time from the toolbar; everything is stored in mm internally.

## 0. Standalone Windows app - no Python, no other software

**To RUN the app** (any Windows 10/11, 64-bit): unzip `TolStack-windows.zip`, keep the folder together and double-click
**`TolStack.exe`** - or run `TolStack-Setup.exe` for a normal installer (Start-menu entry, optional desktop icon, `.tsproj`
file association, uninstaller, no administrator rights needed).  Python, Qt, OpenCascade, NumPy ... are all *inside* the folder.
* First start takes 5-15 seconds (large libraries); later starts are faster.
* Works fully offline.  Settings / tolerance cache: `%APPDATA%\TolStack`; sessions are your own `.tsproj` files.
* The exe is **unsigned**, so Windows SmartScreen may say "Windows protected your PC": choose *More info -> Run anyway*.
  For company-wide distribution sign it with a code-signing certificate (`signtool sign ...`) to remove the warning and
  reduce antivirus false positives.
* Health check on any PC:  `TolStack.exe --selftest --out %TEMP%\ts_check`  then read `%TEMP%\ts_check\selftest.log`
  (it tests STEP reading, measurement, tolerance lookup + cache, the stack-up engine, HTML/Excel/PDF reports and the window;
  exit code 0 = all good).
* Size: roughly 0.5 - 1 GB unpacked (~250 - 300 MB zipped) - the OpenCascade kernel and the VTK libraries it links to dominate.

**To MAKE the exe** (done once by whoever builds it; the PCs that *use* the exe need nothing).  PyInstaller can only build
for the operating system it runs on, so the `.exe` has to be built on Windows - three ways, pick one:

1. **No Python on your PC - build in the cloud (GitHub Actions).**  Put this folder in a GitHub repository, open
   *Actions -> Build Windows app -> Run workflow*.  ~10 minutes later download the artifact `TolStack-windows`
   (`TolStack-windows.zip` + `TolStack-Setup.exe`).  The workflow runs the tests and the exe's self-test before publishing.
2. **On one Windows PC that has Python 3.10-3.12 (64-bit):** double-click **`build_exe.bat`** (`build_exe.bat onefile` for a
   single `TolStack.exe`, slower to start because it unpacks to `%TEMP%` on every launch).  It creates a venv, installs
   everything, builds, runs the self-test on the finished exe and writes `dist\TolStack-windows.zip`.
3. **Installer:** install Inno Setup 6 once (https://jrsoftware.org/isinfo.php); `build_exe.bat` then also produces
   `dist\TolStack-Setup.exe` from `installer\TolStack.iss`.

Build notes: build on a PC that has the *Microsoft Visual C++ 2015-2022 x64 runtime* (any normal Windows does) - PyInstaller
copies the runtime DLLs it needs into the bundle.  UPX compression is switched off on purpose (it breaks Qt and triggers
antivirus warnings).  `tolstack.spec` is the single build definition; the Linux build of the same spec was verified in
development with the same `--selftest`.

## 1. Why PySide6 (and not a local web UI)

| | PySide6 desktop UI | Local web UI (Flask/FastAPI + browser) |
|---|---|---|
| Install | one `pip install`, no server | needs a server process, a port, a browser |
| Offline / locked-down PCs | works | firewall / proxy / port issues |
| STEP / file access | native file dialogs, direct OCP calls | upload/download dance or a second process |
| Editable table, selection, shortcuts | native `QTableView` | needs a JS grid library |
| Packaging to an .exe | PyInstaller, one folder | server + front-end bundle |

PySide6 is the LGPL Qt binding with wheels for Windows - nothing else to install.  The engine, tolerance and
geometry code has **no Qt imports**, so a web or CLI front end could be added later without touching it.

## 2. Folder structure

```
tolstack/
  pyproject.toml  requirements.txt  setup_windows.bat  run_tolstack.bat
  src/tolstack/
    units.py                  mm <-> inch conversion and formatting (single place)
    geometry/                 SLICE 1  occ_compat.py  step_loader.py  measure.py
    tolerances/               SLICE 2  builtin_data.py iso286.py iso2768.py cache.py sources.py lookup.py models.py
    engine/                   SLICE 3  models.py (Contributor, settings, results)  calc.py (WC / RSS / Cpk / Monte Carlo)
    state/                    SLICE 3  project.py (state + session JSON)  controller.py (glue, no Qt)
    report/                   SLICE 4  data.py charts.py html_report.py excel_report.py pdf_report.py export.py
    ui/                       SLICE 3  main_window.py contributor_model.py geometry_panel.py results_panel.py
                                       dialogs.py delegates.py preview3d.py
    app.py                    entry point (python -m tolstack)
  scripts/  make_sample_step.py  demo_measure.py  demo_end_to_end.py
  tests/    test_geometry.py test_tolerance_lookup.py test_engine.py test_state.py test_report.py test_ui.py
```
State lives in `ProjectState`; the table model, results panel and reports only read/write it through
`StackupController`, so widgets never hold their own copy of the data.

## 3. Developer setup on Windows (only needed to run from source / change the code)

1. Install **64-bit Python 3.11 or 3.12** from python.org (tick *Add python.exe to PATH*).
   Python 3.13 is not supported by the OCP wheel yet.
2. Open **PowerShell** in the project folder and run:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1          # cmd.exe: .venv\Scripts\activate.bat
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   pip install -e .
   ```
   (or just double-click `setup_windows.bat`)
3. Launch the app:  `python -m tolstack`   (or `run_tolstack.bat`).  Optional arguments: a `.step` or `.tsproj` file.
4. Check the install without the GUI:
   ```powershell
   python scripts\demo_measure.py            # builds a sample STEP, prints 60 mm pitch, 2.5 mm clearance, 100 mm length
   python scripts\demo_measure.py --unit in  # same in inches
   python scripts\demo_end_to_end.py         # STEP -> measure -> stack-up -> HTML/XLSX/PDF reports
   python -m pytest                          # full test-suite (UI tests run offscreen)
   ```
**conda alternative:** `conda create -n tolstack python=3.11` then `conda activate tolstack`,
`conda install -c conda-forge pythonocc-core` is *not* needed (we use the `cadquery-ocp` pip wheel), so simply
`pip install -r requirements.txt` inside the conda env.

### Common gotchas
* `ModuleNotFoundError: OCP` -> wrong Python version (need 3.10-3.12, 64-bit) or the venv is not activated.
* `This app failed to start because no Qt platform plugin could be initialized` -> reinstall PySide6
  (`pip install --force-reinstall PySide6`), make sure no second Qt install is first on `PATH`.
* `DLL load failed` -> install the *Microsoft Visual C++ 2015-2022 Redistributable (x64)*.
* PowerShell refuses to run `Activate.ps1` -> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.
* STEP file in a path with non-ASCII characters or on a slow network drive -> copy it to `C:\temp` first.
* STEP files in inches are converted to mm by OpenCascade; the app always shows the unit you choose in the toolbar.
* Very large assemblies (>20 000 faces) load slowly (each sub-shape gets a bounding box) - load a single part.
* Cache / settings live in `%APPDATA%\TolStack\tolerance_cache.sqlite` (delete it to reset the tolerance cache).
* OneDrive-synced folders can lock the SQLite cache file; set `TOLSTACK_HOME=C:\TolStackData` to move it.

## 4. Using the app

1. **File > Open STEP**.  The left dock lists solids / faces / edges (filter box on top) and the *3-D preview* tab shows a
   wire-frame with the selection highlighted.
2. Ctrl-click two items and press **Measure selected pair**: parallel planes give the perpendicular spacing, parallel
   cylinders the axis-to-axis pitch, anything else the minimum distance (also reported as `min gap`).
   **Add to stack-up** creates a row whose nominal comes from the STEP file (`step_refs` remembers where).
3. Edit the table directly:
   * **Dir** + / - : does a bigger dimension open (+) or close (-) the closing gap.
   * **Tolerance mode**: *standard lookup* (type a callout in **Callout**: `H7`, `g6`, `JS9`, `m`, `2768-f`, `2768-m-R`,
     `2PL` ...), *symmetric +/-*, *unilateral upper/lower*, *bilateral* (asymmetric).  Editing Tol+/Tol- of a standard row
     turns it into a **manual override** (the original callout is kept in the *Tolerance source* column and the report).
   * **Distribution**: normal (tol = +/- k sigma, k set in the settings), uniform, triangular.
   * **Coef**: sensitivity multiplier (0.5 for half-width / centre-line effects).  **Nom** unticked = deviation-only row
     (hole float, position error): adds variation but no nominal.
   * **On** include/exclude, **Flag** highlight; Move up/down, Duplicate, Remove buttons or `Alt+Up/Down`, `Del`, `Ctrl+N`.
4. Right dock: spec limits (LSL/USL), target Cpk, sigma levels (4 / 6 for more capable processes), Monte Carlo runs / seed,
   live **Worst case / RSS / Cp,Cpk / Monte Carlo** with PASS/FAIL badges, the distribution chart and the contributor Pareto.
5. **File > Save session** writes a `.tsproj` JSON (contributors, settings, unit, STEP path + SHA-256).  Re-opening it
   re-loads the STEP file and warns if the file is missing or has changed.
6. **File > Export report** -> `.html` (self-contained), `.xlsx` (Summary, Dimensions with live limit formulas,
   Monte Carlo + native charts, Pareto, Settings) or `.pdf`.

## 5. Tolerance data, cache and the web option

Lookup order: **SQLite cache -> remote JSON (optional) -> built-in tables** (which are then written to the cache, so repeat
lookups are instant and offline).  Built-in: ISO 286-1 IT1-IT16 and the fundamental deviations d e f g h js k m n p up to
500 mm; ISO 2768-1 linear and radius classes f/m/c/v; an editable drawing block (1PL/2PL/3PL).
**r, s, t, u and a-c letters are not built in** (their size ranges are sub-divided) - supply them with a table in the schema below.
**Verify any critical value against the standard.**

To use a web source, host JSON in this schema and set (PowerShell) `$env:TOLSTACK_URL_ISO286="https://.../iso286.json"`
(also `TOLSTACK_URL_ISO2768`, `TOLSTACK_URL_DRAWING_GENERAL`).  Fetched tables are validated, cached for 30 days and reused
offline; on failure the app falls back to the cached/built-in copy and records a note in the result metadata.
```json
{ "schema": "tolstack.iso286.v1",
  "ranges":   [[0,3],[3,6],...],                       // (lo, hi] in mm
  "IT":       {"6":[6,8,9,...], "7":[10,12,15,...]},    // micrometres, one value per range
  "shaft_es": {"d":[-20,...], "f":[...], "h":[0,...]},  // upper deviation of the shaft letter (um)
  "shaft_ei": {"k":[0,1,...], "m":[...], "r":[...]} }   // lower deviation of the shaft letter (um)
```
Every result carries `upper`, `lower`, `band`, the standard, the table origin (`builtin` / `cache (stored from remote)` /
`remote` / `user` / `manual override`), cache-hit flag, fetch time and notes.

## 6. Calculation conventions
* Closing dimension = sum(direction x coefficient x dimension).  Worst case = mean +/- sum(|coef| x half-range).
* Asymmetric tolerances shift the mean by (upper+lower)/2 *before* RSS.
* Normal: sigma = half-range / k (k = `sigma_level`); uniform: half/sqrt(3); triangular: half/sqrt(6).
  RSS limits = mean +/- `rss_k` x sigma_total.  Cp = (USL-LSL)/6 sigma, Cpk = min(Z)/3, DPMO from the normal tail (no 1.5-sigma shift).
* Monte Carlo: seeded NumPy generator, configurable runs (default 50 000), yield against the spec limits,
  percentage of variance per contributor by the covariance method.
* Not modelled: angular tolerances of bent features, hole *position* tolerances, correlation between dimensions.

## 7. Building a single-folder .exe (optional)
```powershell
pip install pyinstaller
pyinstaller --noconfirm --windowed --name TolStack --collect-all OCP --collect-all PySide6 src\tolstack\app.py
```
The result is in `dist\TolStack\`.  Test it on a clean PC before distributing.

## 8. Troubleshooting checklist
`python -c "import OCP, PySide6, numpy, scipy, matplotlib, openpyxl, reportlab; print('ok')"` should print `ok`.
If the GUI opens but the 3-D tab is empty, the file has no edges (sheet bodies) - measurement still works.
