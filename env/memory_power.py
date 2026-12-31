"""Power of the memories: their reads and writes in the simulation, times the energy of an access by CACTI 7.0.

memory.lib keeps the memories ideal (no area, no power), so that the power of the logic is as before; this adds
the memories apart. CACTI models each memory of memory.json (written by synthesize_rtl.py) as a RAM of the
technology of <cacti_technology_nm> and <cacti_cell_type> in <pdk_info>: one read-write port if it has a single
index, else a read port and a write port. Its results are kept in <output>/cacti/<memory>.cfg.log.

Reads and writes are counted from the activity of the pins of each memory instance, as the analysis tool reads
it from the simulation:
  clock period while the clock runs = 4 x duty(clk) / density(clk)     (a gated clock stays low)
  reads  = duty(renable) x duration / clock period
  writes = duty(wenable) x duration / clock period
"""

import math
import re
import subprocess
import sys
from pathlib import Path

# a memory below 64 bytes, which CACTI rejects, is flip-flops (synthesize_rtl.py); CACTI may still find no organization
# for a small one: such a memory is modeled deeper, up to this many times, and the report says so
MAX_DEPTH_SCALE = 64
CACTI_TECHNOLOGY_RANGE_NM = (22, 180)
CACTI_CELL_TYPE_LIST = ('itrs-hp', 'itrs-lstp', 'itrs-lop')

CONFIG_TEMPLATE = '''-size (bytes) {size}
-block size (bytes) {word_bytes}
-associativity 1
-read-write port {num_rw_port}
-exclusive read port {num_read_port}
-exclusive write port {num_write_port}
-single ended read ports 0
-UCA bank count 1
-technology (u) {technology_um:.5f}
-page size (bits) 8192
-burst length 8
-internal prefetch width 8
-Data array cell type - "{cell_type}"
-Data array peripheral type - "{cell_type}"
-Tag array cell type - "{cell_type}"
-Tag array peripheral type - "{cell_type}"
-output/input bus width {bus_width}
-operating temperature (K) 300
-cache type "ram"
-tag size (b) "default"
-access mode (normal, sequential, fast) - "normal"
-design objective (weight delay, dynamic power, leakage power, cycle time, area) 0:0:0:100:0
-deviate (delay, dynamic power, leakage power, cycle time, area) 20:100000:100000:100000:100000
-NUCAdesign objective (weight delay, dynamic power, leakage power, cycle time, area) 100:100:0:0:100
-NUCAdeviate (delay, dynamic power, leakage power, cycle time, area) 10:10000:10000:10000:10000
-Optimize ED or ED^2 (ED, ED^2, NONE): "ED^2"
-Cache model (NUCA, UCA)  - "UCA"
-NUCA bank count 0
-Wire signaling (fullswing, lowswing, default) - "Global_30"
-Wire inside mat - "semi-global"
-Wire outside mat - "semi-global"
-Interconnect projection - "conservative"
-Core count 8
-Cache level (L2/L3) - "L3"
-Add ECC - "false"
-Print level (DETAILED, CONCISE) - "DETAILED"
-Print input parameters - "false"
-Force cache config - "false"
-Ndwl 1
-Ndbl 1
-Nspd 0
-Ndcm 1
-Ndsam1 0
-Ndsam2 0
-Array Power Gating - "false"
-WL Power Gating - "false"
-CL Power Gating - "false"
-Bitline floating - "false"
-Interconnect Power Gating - "false"
-Power Gating Performance Loss 0.01
-dram_type "DDR3"
-io state "WRITE"
-addr_timing 1.0
-mem_density 4 Gb
-bus_freq 800 MHz
-duty_cycle 1.0
-activity_dq 1.0
-activity_ca 0.5
-num_dq 72
-num_dqs 18
-num_ca 25
-num_clk  2
-num_mem_dq 2
-mem_data_width 8
-rtt_value 10000
-ron_value 34
-tflight_value
-num_bobs 1
-capacity 80
-num_channels_per_bob 1
-first metric "Cost"
-second metric "Bandwidth"
-third metric "Energy"
-DIMM model "ALL"
-mirror_in_bob "F"
'''

RESULT_PATTERN = {'read_nj': r'Total dynamic read energy per access \(nJ\): (\S+)',
                  'write_nj': r'Total dynamic write energy per access \(nJ\): (\S+)',
                  'leakage_mw': r'Total leakage power of a bank \(mW\): (\S+)',
                  'area_mm2': r'Cache height x width \(mm\): (\S+) x (\S+)'}


def check_pdk(pdk) -> tuple:
  technology = float(pdk.cacti_technology_nm)
  low, high = CACTI_TECHNOLOGY_RANGE_NM
  assert low <= technology <= high, f'<cacti_technology_nm> of {pdk.name} is {technology}: CACTI 7.0 takes {low} to {high} nm'
  assert pdk.cacti_cell_type in CACTI_CELL_TYPE_LIST, f'<cacti_cell_type> of {pdk.name} is {pdk.cacti_cell_type}, NOT one of {" ".join(CACTI_CELL_TYPE_LIST)}'
  return technology, pdk.cacti_cell_type


def cacti_config(depth: int, width: int, is_single_port: bool, technology: float, cell_type: str) -> str:
  word_bytes = math.ceil(width / 8)
  return CONFIG_TEMPLATE.format(size=depth * word_bytes, word_bytes=word_bytes, bus_width=word_bytes * 8,
                                num_rw_port=int(is_single_port), num_read_port=int(not is_single_port), num_write_port=int(not is_single_port),
                                technology_um=technology / 1000, cell_type=cell_type)


# None if CACTI finds no organization; a result of the same configuration is used again
def run_cacti(cacti: str, config: str, config_file: Path):
  # what CACTI prints: it writes <config>.out itself, in another format
  log_file = Path(f'{config_file}.log')
  if not (config_file.is_file() and config_file.read_text() == config and log_file.is_file()):
    config_file.write_text(config)
    log_file.unlink(missing_ok=True)
    try:
      result = subprocess.run([cacti, '-infile', str(config_file)], capture_output=True, text=True, timeout=600)
    except FileNotFoundError:
      sys.exit(f'[FAIL] {cacti} is NOT found: run "make install_cacti" in chip-gauge')
    log_file.write_text(result.stdout + result.stderr)
  text = log_file.read_text()
  if 'Access time' not in text:
    return None
  value = {}
  for key, pattern in RESULT_PATTERN.items():
    m = re.search(pattern, text)
    assert m, f'{log_file}: "{pattern}" is NOT found'
    value[key] = float(m.group(1)) * float(m.group(2)) if key == 'area_mm2' else float(m.group(1))
  return value


# memory -> energy of a read and a write (J), leakage (W), and the depth that CACTI modeled
def memory_energy(cacti: str, memory_dict: dict, pdk, cache_dir: Path) -> dict:
  technology, cell_type = check_pdk(pdk)
  cache_dir.mkdir(parents=True, exist_ok=True)
  energy_dict = {}
  for name, x in memory_dict.items():
    depth = x['depth']
    value = None
    while value is None and depth <= x['depth'] * MAX_DEPTH_SCALE:
      if depth * math.ceil(x['width'] / 8) >= 64:
        value = run_cacti(cacti, cacti_config(depth, x['width'], x['single_port'], technology, cell_type), cache_dir / f'{name}.cfg')
      if value is None:
        depth *= 2
    assert value, f'CACTI models no RAM of {x["width"]} bits up to {depth // 2} words for {name}: see {cache_dir / name}.cfg.log'
    energy_dict[name] = {'depth': x['depth'], 'read': value['read_nj'] * 1e-9, 'write': value['write_nj'] * 1e-9, 'leakage': value['leakage_mw'] * 1e-3,
                         'area_mm2': value['area_mm2'], 'cacti_depth': depth}
  return energy_dict


# a SAIF or VCD file -> its duration in s
def read_duration(activity: Path) -> float:
  unit = {'s': 1, 'ms': 1e-3, 'us': 1e-6, 'ns': 1e-9, 'ps': 1e-12, 'fs': 1e-15}
  if activity.suffix == '.saif':
    head = activity.open(errors='replace').read(1 << 16)
    timescale = re.search(r'\(TIMESCALE\s+(\d+)\s*(\w+)\s*\)', head)
    duration = re.search(r'\(DURATION\s+([\d.eE+-]+)\s*\)', head)
    assert timescale and duration, f'{activity} has no TIMESCALE or DURATION'
    return float(duration.group(1)) * int(timescale.group(1)) * unit[timescale.group(2)]
  # VCD: the first and the last time
  assert activity.suffix == '.vcd', f'{activity}: the duration of a compressed VCD is NOT read, give the VCD itself'
  with activity.open('rb') as f:
    head = f.read(1 << 20).decode(errors='replace')
    f.seek(max(0, activity.stat().st_size - (1 << 20)))
    tail = f.read().decode(errors='replace')
  timescale = re.search(r'\$timescale\s+(\d+)\s*(\w+)\s+\$end', head)
  assert timescale, f'{activity} has no $timescale'
  time_list = re.findall(r'^#(\d+)', head[head.find('$enddefinitions'):], re.M) or ['0']
  end = re.findall(r'^#(\d+)', tail, re.M)
  assert end, f'{activity}: no time at its end'
  return (int(end[-1]) - int(time_list[0])) * int(timescale.group(1)) * unit[timescale.group(2)]


# activity_list: (instance, memory, (density, duty) of clk, renable, wenable), density per second
def memory_power(activity_list: list, energy_dict: dict, duration: float) -> list:
  row_list = []
  for instance, memory, clk, renable, wenable in activity_list:
    energy = energy_dict[memory]
    period = 4 * clk[1] / clk[0] if clk[0] > 0 else None
    access_per_s = [(x[1] / period if period else 0) for x in (renable, wenable)]
    dynamic = access_per_s[0] * energy['read'] + access_per_s[1] * energy['write']
    row_list.append({'instance': instance, 'memory': memory, 'reads': access_per_s[0] * duration, 'writes': access_per_s[1] * duration,
                     'dynamic': dynamic, 'leakage': energy['leakage'], 'total': dynamic + energy['leakage']})
  return row_list


def report(row_list: list, energy_dict: dict, pdk, logic_total: float, title: str) -> str:
  technology, cell_type = check_pdk(pdk)
  line_list = [f'Memories by CACTI 7.0 ({technology:g} nm, {cell_type}): NOT in the power above, which has them as ideal macros', '',
               f'{"memory":<40}{"depth":>8}{"modeled":>9}{"E_read(pJ)":>12}{"E_write(pJ)":>12}{"leakage(W)":>12}{"area(mm2)":>11}']
  for name, x in energy_dict.items():
    modeled = str(x['cacti_depth']) if x['cacti_depth'] != x.get('depth') else ''
    line_list.append(f'{name:<40}{x["depth"]:>8}{modeled:>9}{x["read"]*1e12:>12.3f}{x["write"]*1e12:>12.3f}{x["leakage"]:>12.3e}{x["area_mm2"]:>11.4f}')
  if any(x['cacti_depth'] != x['depth'] for x in energy_dict.values()):
    line_list.append('(modeled: the depth CACTI modeled, as it models no smaller one)')
  line_list += ['', f'{"reads":>12}{"writes":>12}{"Dynamic":>11}{"Leakage":>11}{"Total":>11} (Watts)  instance']
  for x in sorted(row_list, key=lambda x: -x['total']):
    line_list.append(f'{x["reads"]:>12.0f}{x["writes"]:>12.0f}{x["dynamic"]:>11.3e}{x["leakage"]:>11.3e}{x["total"]:>11.3e}  {x["instance"]} ({x["memory"]})')
  memory_total = sum(x['total'] for x in row_list)
  line_list += [f'{sum(x["reads"] for x in row_list):>12.0f}{sum(x["writes"] for x in row_list):>12.0f}'
                f'{sum(x["dynamic"] for x in row_list):>11.3e}{sum(x["leakage"] for x in row_list):>11.3e}{memory_total:>11.3e}  all {len(row_list)} memories',
                '', f'{title}: logic {logic_total:.4e} + memories {memory_total:.4e} = {logic_total + memory_total:.4e} Watts']
  return '\n'.join(line_list) + '\n'
