# chip-gauge

**chip-gauge** measures the PPA (power, performance, area) of **RISC-V eXpress (RVX)** platforms with open-source tools: Yosys for synthesis and OpenSTA for timing and power, on open process libraries. Synopsys Design Compiler may synthesize instead of Yosys, and PrimeTime analyze instead of OpenSTA.

[https://riscvexpress.github.io](https://riscvexpress.github.io)

## Install

Installed automatically with RVX. The commands below are for a tool or a library to add or check.

`make setup_path TOOL_DIR=<dir> PDK_DIR=<dir>` writes `rvx_config_path.mh` to put the tools and libraries somewhere else (default `./tool` and `./pdk`); the imp directories read it too. `make setup_tool` and `make setup_pdk` instead let xarvis (`../..`, or `XARVIS_DIR` that `make setup_path XARVIS_DIR=<dir>` keeps) share its own: they run its `share_tool` or `share_pdk`, which calls `setup_path` here, and do nothing if it has no such target. `make install` runs both first, so the tools go to the directory xarvis shares; it installs only the tools that `check_<tool>` does not find there (`install_missing_tool`), so the next project uses those of the first as they are, while `make install_tool` installs all of them again.

### Tools

Each open-source tool has its own `install_<tool>` and `check_<tool>`. `make install_tool` and `make check_tool` do every tool in `TOOL_LIST` (default `yosys opensta cacti`).

```sh
make install_yosys                            # one tool
make check_tool                               # print their versions
make tool_config                              # which tools the imp directories use
make check_dc                                 # Design Compiler, installed separately
make check_pt                                 # PrimeTime, installed separately
```

| tool | kind | `install_<tool>` |
|---|---|---|
| `yosys` | synthesis | installs the conda-forge package into `tool/env` |
| `cacti` | SRAM and cache models | builds [CACTI 7.0](https://github.com/HewlettPackard/cacti) `CACTI_VERSION` (default `master`) into `tool/env/bin/cacti` |
| `opensta` | timing and power | builds CUDD `CUDD_VERSION` (default `3.0.0`) and [OpenSTA](https://github.com/parallaxsw/OpenSTA) `OPENSTA_VERSION` (default `master`) into `tool/env` |

- The tools need no `sudo`: they share one conda-forge environment in `tool/env`, made by [micromamba](https://mamba.readthedocs.io) (`install_micromamba`, Linux x86-64).
- OpenSTA is not packaged on conda-forge, so it is built from source, using the conda-forge toolchain (cmake, swig, bison, flex, Tcl 8.6 from the `tk` package, Eigen, gcc) instead of the distribution's, which may be too old (RHEL 8 has bison 3.0.4 and gcc 8.5). One line is patched: the `activity` property of a pin gives its duty with 7 digits instead of 3, as the reads and writes of the memories are counted from it.
- CACTI takes a node of 22 to 180 nm (its source has `16nm.dat` but does not use it). It reads its technology files (`tech_params/*.dat`) from where it runs, so `install_cacti` builds it to read them from `tool/src/cacti`: `cacti -infile <cfg>` runs anywhere, and writes `<cfg>.out` beside the configuration. The source has examples, e.g. `tool/src/cacti/cache.cfg`.
- Synopsys Design Compiler and PrimeTime are installed separately, with their licenses. `make check_dc` and `make check_pt` print the versions of `dc_path` and `pt_path` of the tool config (below).

#### Tool config

The tools of the imp directories are in `.chip_gauge_tool_config` of this directory, as `.rvx_tool_config` of RVX. It is written with the default values when it is missing (`make tool_config` shows it). `dc_path` and `pt_path` are written when `PATH` finds `dc_shell` and `pt_shell`, and left empty when not: an empty one is looked for again each time, and a path is checked only when its tool is chosen. Edit it to change a tool: the tools are chosen there only, not by a variable given to make.

```xml
<?xml version="1.0" ?>
<chip_gauge_tool_config>
  <syn_tool>yosys</syn_tool>     <!-- or dc: Design Compiler maps -->
  <sta_tool>opensta</sta_tool>   <!-- or pt: PrimeTime and PrimePower -->
  <dc_path>/tools/synopsys/syn/U-2022.12/bin/dc_shell</dc_path>     <!-- for dc -->
  <pt_path></pt_path>            <!-- for pt: empty, as PATH has no pt_shell -->
</chip_gauge_tool_config>
```

### Process libraries

`pdk_download.py` downloads each library as a platform directory of [OpenROAD-flow-scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts) (Liberty, LEF, GDS, ...). Only the asked directories are fetched, by a shallow sparse git checkout into `<pdk>/.orfs`, and `<pdk>/<name>` links to them (a copy where symbolic links are not allowed).

```sh
python3 pdk_download.py -pdk ./pdk -i nangate45 sky130hd   # PDK directory and names, or -i all
python3 pdk_download.py -pdk ./pdk -i all -rev <commit>    # OpenROAD-flow-scripts revision (default master)
python3 pdk_download.py -list                              # nangate45 sky130hd sky130hs gf180 asap7
```

The Makefile runs it with `PDK_DIR`:

```sh
make install_pdk                              # PDK_LIST, default nangate45 sky130hd asap7
make install_pdk PDK_LIST="gf180 sky130hs" PDK_REV=<commit>
make sky130hs.install_pdk                     # one library
make pdk_info                                 # the libraries of install_pdk and copy_pdk
make pdk_list                                 # every library of imp_class: installed or not, and how to install it
```

Running it again adds libraries; with another revision it moves every downloaded library to it.

### Private process libraries

A PDK under an NDA (`<access>private</access>`) cannot be downloaded: `pdk_copy.py` copies it from where it is kept. Where that is is not recorded: the files of `<liberty>` and `<techmap>` in its `<pdk_info>` are searched by name, as they are or gzipped, anywhere in the directory given, e.g. a backup or a chip project. A PDK none of whose files are there is skipped, so one directory may have only some of the PDKs.

A Liberty file is copied with its NLDM tables only: its CCS, CCS noise and LVF groups are left out, as this flow does not use them (a library may get ten times smaller). A file that is copied already is skipped.

```sh
python3 pdk_copy.py -pdk ./pdk -src <dir that has the original PDKs> -i <pdk> <pdk>   # or -i all
python3 pdk_copy.py -list                     # the private PDKs of imp_class
make copy_pdk PDK_SOURCE_DIR=<dir>            # PDK_COPY_LIST, default all of them
make <pdk>.copy_pdk PDK_SOURCE_DIR=<dir>      # one library
```

`pdk/` is not in git, so the copies are never committed.

## Usage

### From an RVX platform

`make <pdk>` in a platform makes `imp_<pdk>_<date>`, whose Makefile runs the scripts below. The PDKs of `make pdk_list` have a `<pdk_info>`; another PDK needs one in `imp_class/<pdk>`, and its technology cells in `hwlib_pdk/<pdk>`.

```sh
cd <platform>
make syn                                      # the RTL
make nangate45
cd imp_nangate45_<date>
make copy_rtl                                 # RTL that the platform uses -> imp_result/syn/rtl, and its testbench -> imp_result/sim
make syn_gate                                 # netlist, area (logic + memories), buffers of large fanouts, timing -> imp_result/syn
make <app> BUILD_MODE=release                 # gate-level simulation
make <app>.power BUILD_MODE=release           # gate-level simulation and power -> power_result/app.<app>
make <app>.power_init BUILD_MODE=release      # the same, but from the reset -> power_result/app.<app>.init
make <app>.analyze_power                      # only the analysis again, with the recorded activity
```

`make gui` has buttons for all of these.

#### PrimeTime

`<sta_tool>pt</sta_tool>` in the [tool config](#tool-config) analyzes the timing and the power with PrimeTime and PrimePower instead of OpenSTA, with `pt_path`: `make syn_gate`, `make timing` and `make power` alike. The reports are the same, in the same files.

- The conditions are those of OpenSTA: no wire. PrimeTime would otherwise put a wire load model of the library on every net (on nangate45 the setup slack of a test design went from 2.98 to 2.08 ns), so the nets get no wire capacitance and no resistance.
- PrimeTime reads the Liberty files as they are, and the SAIF file as the simulator writes it.
- On the same netlist and activity (nangate45, 4937 cells, a VCD of VCS), the setup slack and the leakage were the same, and the dynamic power of OpenSTA was 14% higher (internal +14%, switching +16%). Numbers of the two tools are not to be mixed in one comparison.

#### Design Compiler

`<syn_tool>dc</syn_tool>` in the [tool config](#tool-config) maps the design with Design Compiler (`compile_ultra`) instead of Yosys, with `dc_path`. Yosys still reads the RTL before and writes the netlist after, so the two tools get the same design (memories as macros, the hierarchy, `flatten`, nets kept for the testbench) and give the same files: only the mapping differs.

- DC reads the libraries compiled: `<pdk>/<name>/db/<liberty>.db` is made by the first synthesis (`read_lib` and `write_lib` of `dc_shell`), and again when the Liberty file is newer.
- The hierarchy that Yosys leaves is kept as it is (`-no_autoungroup -no_boundary_optimization`), so that the power is reported per module as with Yosys. Modules that DC adds (DesignWare) go into their parents.
- The tie cells are inserted by Yosys after DC, as in the Yosys flow. The area of `area.rpt` is that of Yosys over the same netlist, so the two tools are compared on the same terms; DC's own reports are in `imp_result/syn/dc` (`qor.rpt`, `area.rpt`, `timing.rpt`, `dc.log`).

`make syn_gate` reads only the copy in `imp_result/syn/rtl` (`source_list.txt` says where each file is from), so later changes of the RTL do not get into it: run `make copy_rtl` again for them, which replaces the whole copy and the clock definition (`*.sdc`). Without a copy, `make syn_gate` makes one first. The testbench is made anew with it (`sim_rtl` of the platform is not needed). The applications are not copied.

#### PPA settings by a JSON file

A JSON file says how to synthesize, which application to measure and how to report it: one file for `make syn_gate` and `make power`, so that a power is that of the netlist it asks for. There may be many of them in the imp directory, e.g. one per application or period. `make ppa_config` opens a window that writes them (PySide6: `make install_gui` of RVX); they can be written by hand too.

```sh
make ppa_config JSON=boot.json      # write or change boot.json (default: ppa_config.json)
make syn_gate JSON=boot.json        # needed again only if "flatten", "period_percent", "max_fanout" or "buffer_cell" changes, or "top" of a flattened netlist
make power JSON=boot.json           # simulation and power -> power_result/boot
make analyze_power JSON=boot.json   # only the analysis again
make clean_power JSON=boot.json     # remove power_result/boot
make all JSON=boot.json             # clean_power, syn_gate and power
```

`JSON` may be left out of `make power`, `make analyze_power`, `make clean_power` and `make all` if the imp directory has only one JSON file.

| item | default | meaning |
|---|---|---|
| `app` | (required) | application |
| `flatten` | `false` | synthesize without the hierarchy: closer to a real chip, but only `top` can be measured apart |
| `period_percent` | 100 | clock period to synthesize for, in % of the real one: below 100 leaves room for the wires (the chips made before used 60). The timing is still judged at the real period |
| `max_fanout` | 16 | a net of more inputs gets a balanced tree of buffers (`fanout.rpt`); 0: none. See [What the numbers mean](#what-the-numbers-mean) |
| `buffer_cell` | `""` | buffer of those trees; empty: the smallest buffer of the PDK that drives `max_fanout` inputs of the typical capacitance |
| `build_mode` | `release` | `release` or `debug` |
| `start` | `app_start` | `app_start`, `time_0` (including the reset), or a signal that becomes 1, e.g. `TOP.i_dut.start` |
| `start_delay_ns` | 0 | time to skip after the start |
| `end` | `app_end` | `app_end`, or a signal that becomes 1 |
| `duration_ns` | `null` | time to record at most; `null`: no limit |
| `top` | `""` | RTL module to measure, e.g. `RVC_ORCA_PLUS`; all its instances are reported; `<PLATFORM>_RTL` or empty: the whole netlist |
| `depth` | 1 | levels of the hierarchy to report: 0 (only the total), 1, 2, ... or `"all"` |
| `min_percent` | 0 | modules below this percentage of the total are hidden |
| `sta_command` | `[]` | commands of the analysis tool (OpenSTA, or PrimeTime with `sta_tool` pt) to run before the analysis, e.g. `["set_load 0.05 [all_outputs]"]` |

`make syn_gate` without `JSON` keeps the hierarchy. There is one netlist in the imp directory, so `make power` stops if it is not the one its JSON file asks for. If the hierarchy is flattened, the module of `top` keeps its boundary: it is not optimized together with its surroundings. So does the block with `app_finished` (`platform_controller`), which the testbench looks into.

The items from `app` to `duration_ns` need a new simulation: `make analyze_power` stops if one of them changed. `make clean` keeps the JSON files and the results.

| `power_result/<name of the JSON file>/` | contents |
|---|---|
| `saif/` | recorded activity (`activity.saif`) and log of the simulation |
| `report/` | `power.rpt`, `activity.rpt` (pins, or nets with PrimeTime, that got an activity), and log and script of the analysis tool |
| `config.json` | the JSON file that was used |

`<app>.power` and the other targets with an application in their names do not read a JSON file. They take variables instead, as `make power` does to replace an item: `POWER_START_SIGNAL` (empty: time 0), `POWER_START_DELAY`, `POWER_END_SIGNAL`, `POWER_DURATION`, `POWER_TOP`, `POWER_DEPTH`, `POWER_MIN_PERCENT`, `POWER_STA_TCL` (a Tcl file), e.g. `make <app>.analyze_power POWER_DEPTH=3`.

### PDKs

RVX finds the PDKs in `imp_class`.

| file | contents |
|---|---|
| `imp_class/<pdk>/*.xml` | name and type of the PDK, `<access>`, and `<pdk_info>`: its Liberty files, tie cells, cells not to use, the node and transistors of its memories in CACTI, ... (paths in `pdk/<pdk>`) |
| `hwlib_pdk/<pdk>/rtl/src/*.v` | RVX modules made of cells of the PDK, e.g. `CLOCK_GATE`; they replace the RTL ones in synthesis |

Whatever differs between PDKs (file names, the corner, cell names) is in `<pdk_info>`, not in the scripts: its comments say why each was chosen.

`<access>` is `public` if the PDK is open, or `private` if it is under an NDA. A `private` PDK, and its `imp_class/<pdk>` and `hwlib_pdk/<pdk>`, must not be released. A PDK without `<access>` is to be taken as `private`.

### Scripts

They are in `env`.

| file | work |
|---|---|
| `Makefile.imp_pdk.template` | Makefile of `imp_<pdk>_<date>` |
| `generate_sdc.py` | clocks of the platform (`arch/xml/imp_dependent.xml`) to SDC, with their uncertainty (3% of the period) and transition (0.15 ns), and the resets fixed at their inactive values |
| `power_sim.tcl` | records the switching activity in Xcelium, and the pins of the SDRAM models (`sdram.vcd`) |
| `synthesize_rtl.py` | RTL to a netlist with Yosys or Design Compiler (`-tool dc`), and the simulation models of its cells |
| `analyze_power.py` | timing (`-op timing`) and power with the activity of a simulation (`-op power`) with OpenSTA or PrimeTime (`-tool pt`) |
| `run_ppa_config_gui.py` | window of `make ppa_config` |
| `ppa_config.py` | runs `make syn_gate` (its options) and `make power` as the JSON file says |
| `generate_cell_model.py` | Verilog models of standard cells from Liberty |
| `generate_memory_model.py` | Liberty (ideal: no area, power or delay) and Verilog model of each memory macro |
| `memory_power.py` | area and power of the memories by CACTI: the power is their reads and writes in the simulation, times the energy of an access |
| `sdram_power.py` | power of the SDRAM chips of the board: their commands in the simulation, times their energy by the IDD of the datasheet |
| `pdk_config.py` | reader of `<pdk_info>` |
| `tool_config.py` | reader of `.chip_gauge_tool_config`, which it writes when missing |

`python3 env/<script> -h` prints the options.

### What the numbers mean

- Only `<PLATFORM>_RTL` is measured. The system RAM, the PLLs and the pads are outside of it, so they are **not** in the area or the power.
- There is no layout: no wire load, no clock tree, no sizing of the drivers. Neither Yosys nor ABC buffers a net of a large fanout (ABC sees a net into flip-flops as one output, so a reset or an enable of a FIFO may drive thousands of them from one gate, and its delay is that of the extrapolated tables of the cell): after the mapping, a net of more than `max_fanout` inputs (default 16, also in `make syn_gate` without `JSON`) gets a balanced tree of buffers, counted as if the hierarchy were flattened. The clock nets and the tie cells are left as they are. `fanout.rpt` lists the nets, and the buffers are in the area and the power. The power to drive the clock pins is missing too (only the power inside the flip-flops is counted). The timing is the setup check with ideal clocks, less an uncertainty of 3% of the period. Resets are not timed (`set_case_analysis` in the `*.sdc`), and the ports have no input or output delay, so the paths from and to them are not checked.
- Memories (caches, `SYN_MEMORY_MODULE_LIST`) are macros with no area, no power and no delay to the synthesis and the analysis tool, so its numbers are those of the logic only. `memory.rpt` lists them. A memory below 64 bytes is no macro: it is synthesized into flip-flops, as a register file, and is in the area and the power of the logic (`memory.rpt` lists it apart). The area of the macros, by CACTI, is added in `memory.rpt` (printed by `make syn_gate` and `make report`): per memory, times its instances, and logic + memories. Their power is added after, in its own table of `power.rpt`:
  - Reads and writes of each memory instance are counted from the activity of its `clk`, `renable` and `wenable` pins: the clock period is 4 x duty / density of `clk` (a gated clock stays low), and the reads are the duty of `renable` x the duration / that period, the writes likewise. On a test design they were exactly those counted in the simulation, with OpenSTA and PrimeTime, from a VCD and a SAIF.
  - The energy of a read and of a write, and the leakage, are those of CACTI 7.0 for a RAM of the depth and width of the memory (one read-write port if it has a single index, else a read port and a write port), at `<cacti_technology_nm>` and `<cacti_cell_type>` of `<pdk_info>`. A node below 22 nm is taken as 22 nm. A memory for which CACTI finds no organization is modeled deeper, and the table says how deep. CACTI runs once per memory, kept in `imp_result/syn/cacti`.
  - They are numbers of CACTI, not of the memory compiler of the PDK. Its area is that of the bank with its periphery (decoders, sense amplifiers), not that of a compiled macro either.
- The SDRAM chips of the board (`POWER_SDRAM_LIST`: the models of a platform with `simulate_sdram_behavior`) are off-chip. Their power is added after the chip, in its own table of `power.rpt`, if no `POWER_TOP` is given:
  - Their commands are decoded at each rising edge of their clock: ACT, READ and WRITE with their data beats (the burst length of the mode register, cut by the next command of a burst), PRECHARGE (also by auto precharge), AUTO REFRESH, and the cycles with a bank open.
  - Every board has the same chip, ISSI IS42VM16160K-6 (1.8 V), whose datasheet gives the currents in `sdram_power.py`. The energy is that of Micron TN-46-03: an ACT by IDD1 (there is no IDD0) over tRC, a beat by IDD4 over tCK, a refresh by IDD5 over tRFC, each less the active standby current, and the standby power by IDD3N with a bank open, else IDD2N.
  - They are maximum currents with the outputs open: the power of the I/O on the board is not in it. The testbench keeps CKE high, so there is no power-down.
- The power is an average: the energy of the counted accesses over the duration, plus what is spent all the time (leakage, standby).
- The corner is the one of `<pdk_info>`: typical where the PDK has one; a PDK with only slow and fast corners gives numbers at one of them, not at a typical corner.
- Cells are simulated without combinational delay, so glitch power is not included.
