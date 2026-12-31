"""Power of the SDRAM chips on the board, by counting their commands in the gate-level simulation.

The SDRAM is off-chip: it is not in the netlist, and its power is NOT in that of the chip.
power_sim.tcl records the pins of each SDRAM model of the testbench (POWER_SDRAM_LIST) into sdram.vcd,
over the same time as the SAIF. The commands are decoded at each rising edge of the clock:
  ACT, READ, WRITE (with their data beats: the burst length of the mode register, cut by the next
  READ, WRITE, BURST STOP or PRECHARGE), PRECHARGE, AUTO REFRESH, MODE REGISTER SET,
and the cycles with a bank open (active standby) or none (precharge standby) are counted.

Energy, as in the power calculation of Micron TN-46-03, with the IDD of the datasheet (CHIP):
  ACT (with its PRECHARGE): (IDD1 - (IDD3N*tRAS + IDD2N*(tRC-tRAS))/tRC) * VDD * tRC
                            (IDD1 is with a read of one beat; the datasheet gives no IDD0)
  a beat of a READ or a WRITE: (IDD4 - IDD3N) * VDD * tCK, tCK of the IDD4 test
  AUTO REFRESH: (IDD5 - IDD3N) * VDD * tRFC
  background: IDD3N * VDD while a bank is open, else IDD2N * VDD
They are maximum currents, with the outputs open: the power of driving the board (I/O) is NOT in it.
CKE is high in the testbench (no power-down or self refresh).

Usage (analyze_power.py runs it after the power of the chip):
  python3 sdram_power.py -vcd <sdram.vcd> [-duration <s>]
"""

import argparse
import re
from pathlib import Path

# every board has the same SDRAM: ISSI IS42VM16160K-6 (256Mb, 4M x 16 x 4 banks, 1.8 V), two of them for 32 bits
# datasheet IS42/45SM/RM/VM16160K Rev. B1 (Mar. 2015), Table11C (1.8V DC characteristic) and Table12 (AC, -6)
CHIP = {
  'name': 'IS42VM16160K-6',
  'vdd': 1.8,                 # V
  'idd1': 60e-3,              # A, burst length 1, one bank active, tRC = tRC(min)
  'idd2n': 10e-3,             # A, precharge standby, CKE high, tCK = 10 ns
  'idd3n': 25e-3,             # A, active standby, CKE high, tCK = 10 ns
  'idd4': 120e-3,             # A, page burst, all banks active, tCK = tCK(min)
  'idd5': 110e-3,             # A, auto refresh, tRC >= tRFC(min)
  'tck_idd4': 6e-9,           # s, tCK(min) of -6 at CL 3
  'trc': 60e-9,
  'tras': 42e-9,
  'trfc': 80e-9,
  'num_col': 512,             # a full-page burst
}

PIN_LIST = ('clk', 'csb', 'rasb', 'casb', 'web', 'addr', 'ba', 'Mode_reg')
BURST_LENGTH = {0: 1, 1: 2, 2: 4, 3: 8, 7: CHIP['num_col']}


def energy_per_operation(chip: dict = CHIP) -> dict:
  background_in_rc = (chip['idd3n'] * chip['tras'] + chip['idd2n'] * (chip['trc'] - chip['tras'])) / chip['trc']
  return {'act': (chip['idd1'] - background_in_rc) * chip['vdd'] * chip['trc'],
          'beat': (chip['idd4'] - chip['idd3n']) * chip['vdd'] * chip['tck_idd4'],
          'refresh': (chip['idd5'] - chip['idd3n']) * chip['vdd'] * chip['trfc']}


class Sdram:
  def __init__(self, name: str):
    self.name = name
    self.value = {}
    self.bit_dict = {}  # pin -> {bit: value}, for a bus recorded bit by bit
    self.count = {x: 0 for x in ('act', 'pre', 'read', 'write', 'read_beat', 'write_beat', 'refresh', 'mrs', 'cycle', 'active_cycle')}
    self.is_open = [False] * 4
    self.close_cycle = [None] * 4  # auto precharge
    self.burst = None              # (kind, start cycle, length, bank, auto precharge)

  def end_burst(self, cycle: int):
    if self.burst is None:
      return
    kind, start, length, bank, auto_precharge = self.burst
    beat = min(length, cycle - start)
    self.count[f'{kind}_beat'] += beat
    if auto_precharge:
      self.close_cycle[bank] = start + beat
    self.burst = None

  # value: the pins just before the rising edge
  def edge(self, time: int, value: dict):
    cycle = self.count['cycle']
    for bank in range(4):
      if self.close_cycle[bank] is not None and cycle >= self.close_cycle[bank]:
        self.is_open[bank], self.close_cycle[bank] = False, None
    self.count['cycle'] += 1
    self.count['active_cycle'] += any(self.is_open)
    pin = {x: (int(value[x], 2) if re.fullmatch(r'[01]+', value.get(x, 'x')) else None) for x in PIN_LIST}
    if pin['csb'] != 0 or None in (pin['rasb'], pin['casb'], pin['web']):
      return
    command = (pin['rasb'], pin['casb'], pin['web'])
    bank = pin['ba'] or 0
    addr = pin['addr'] or 0
    mode = pin['Mode_reg'] or 0
    if command == (0, 1, 1):                     # ACT
      self.count['act'] += 1
      self.is_open[bank] = True
      self.close_cycle[bank] = None
    elif command in ((1, 0, 1), (1, 0, 0)):      # READ, WRITE
      self.end_burst(cycle)
      kind = 'read' if command[2] else 'write'
      self.count[kind] += 1
      length = 1 if kind == 'write' and (mode >> 9) & 1 else BURST_LENGTH.get(mode & 7, 1)
      self.burst = (kind, cycle, length, bank, bool((addr >> 10) & 1))
    elif command == (1, 1, 0):                   # BURST STOP
      self.end_burst(cycle)
    elif command == (0, 1, 0):                   # PRECHARGE
      self.end_burst(cycle)
      self.count['pre'] += 1
      for x in (range(4) if (addr >> 10) & 1 else [bank]):
        self.is_open[x], self.close_cycle[x] = False, None
    elif command == (0, 0, 1):                   # AUTO REFRESH
      self.count['refresh'] += 1
    elif command == (0, 0, 0):                   # MODE REGISTER SET
      self.count['mrs'] += 1


# sdram.vcd -> {instance: Sdram}, and the time from its start to its end in s
def read_vcd(vcd: Path) -> tuple:
  unit = {'s': 1, 'ms': 1e-3, 'us': 1e-6, 'ns': 1e-9, 'ps': 1e-12, 'fs': 1e-15}
  code_dict = {}  # VCD code -> [(sdram, pin)]
  sdram_dict = {}
  scope_list = []
  timescale = None
  with open(vcd, errors='replace') as f:
    for line in f:
      word = line.split()
      if not word:
        continue
      if word[0] == '$timescale':
        text = line
        while '$end' not in text:
          text += next(f)
        number, name = re.search(r'(\d+)\s*(\w+)', text.replace('$timescale', '').replace('$end', ' ')).groups()
        timescale = int(number) * unit[name]
      elif word[0] == '$scope':
        scope_list.append(word[2])
      elif word[0] == '$upscope':
        scope_list.pop()
      elif word[0] == '$var' and word[4] in PIN_LIST:
        instance = '.'.join(scope_list)
        sdram = sdram_dict.setdefault(instance, Sdram(instance))
        # a bus may be recorded bit by bit: <name> [<bit>]
        bit = re.fullmatch(r'\[(\d+)\]', word[5]) if len(word) > 6 else None
        code_dict.setdefault(word[3], []).append((sdram, word[4], int(bit.group(1)) if bit else None))
      elif word[0] == '$enddefinitions':
        break
    assert timescale, f'{vcd} has no $timescale'
    pin_dict = {}
    for target_list in code_dict.values():
      for sdram, pin, bit in target_list:
        pin_dict.setdefault(sdram, set()).add(pin)
        if bit is not None:
          sdram.bit_dict.setdefault(pin, {})[bit] = 'x'
    for sdram, pin_set in pin_dict.items():
      missing = set(PIN_LIST) - pin_set
      assert not missing, f'{vcd}: {sdram.name} has no {" ".join(sorted(missing))}'

    clk_code = {sdram: code for code, target_list in code_dict.items() for sdram, pin, _ in target_list if pin == 'clk'}

    def flush(time, change_dict):
      # a rising edge sees the pins before the changes at the same time (zero-delay RTL)
      for sdram, code in clk_code.items():
        if change_dict.get(code) == '1' and sdram.value.get('clk') == '0':
          sdram.edge(time, sdram.value)
      changed = set()
      for code, value in change_dict.items():
        for sdram, pin, bit in code_dict.get(code, ()):
          if bit is None:
            sdram.value[pin] = value
          else:
            sdram.bit_dict[pin][bit] = value
            changed.add((sdram, pin))
      for sdram, pin in changed:
        bits = sdram.bit_dict[pin]
        sdram.value[pin] = ''.join(bits[x] for x in sorted(bits, reverse=True))

    first = time = None
    change_dict = {}
    for line in f:
      c = line[:1]
      if c == '#':
        flush(time, change_dict)
        change_dict = {}
        time = int(line[1:])
        first = time if first is None else first
      elif c in ('0', '1', 'x', 'X', 'z', 'Z'):
        change_dict[line[1:].strip()] = c.lower()
      elif c in ('b', 'B'):
        value, code = line[1:].split()
        change_dict[code] = value.lower()
    flush(time, change_dict)
  for sdram in sdram_dict.values():
    sdram.end_burst(sdram.count['cycle'])
  return sdram_dict, ((time or 0) - (first or 0)) * timescale


def sdram_power(vcd: Path, duration: float = None) -> dict:
  sdram_dict, vcd_duration = read_vcd(vcd)
  duration = duration or vcd_duration
  energy = energy_per_operation()
  result = {'duration': duration, 'energy': energy, 'sdram': []}
  for name, sdram in sorted(sdram_dict.items()):
    x = sdram.count
    part = {'act': x['act'] * energy['act'],
            'read': x['read_beat'] * energy['beat'],
            'write': x['write_beat'] * energy['beat'],
            'refresh': x['refresh'] * energy['refresh']}
    # background over the whole time, by the share of cycles with a bank open
    active_ratio = x['active_cycle'] / x['cycle'] if x['cycle'] else 0
    part['background'] = CHIP['vdd'] * (CHIP['idd3n'] * active_ratio + CHIP['idd2n'] * (1 - active_ratio)) * duration
    result['sdram'].append({'instance': name, 'count': dict(x), 'active_ratio': active_ratio,
                            'clock_hz': x['cycle'] / vcd_duration if vcd_duration else 0,
                            'power': {k: v / duration for k, v in part.items()} if duration else {}})
  return result


def report(result: dict, chip_total: float = None, title: str = '') -> str:
  e = result['energy']
  line_list = [f'SDRAM ({CHIP["name"]}, {CHIP["vdd"]:g} V, by its commands and the IDD of its datasheet): off-chip, NOT in the power above',
               f'  energy: ACT+PRE {e["act"]*1e9:.3f} nJ, a beat of READ or WRITE {e["beat"]*1e9:.3f} nJ, AUTO REFRESH {e["refresh"]*1e9:.3f} nJ;'
               f' background {CHIP["idd3n"]*CHIP["vdd"]*1e3:.1f} mW with a bank open, else {CHIP["idd2n"]*CHIP["vdd"]*1e3:.1f} mW',
               '',
               f'{"ACT":>9}{"READ":>9}{"beats":>10}{"WRITE":>9}{"beats":>10}{"REF":>7}{"open":>6}'
               f'{"ACT":>11}{"READ":>11}{"WRITE":>11}{"REF":>11}{"backgr.":>11}{"Total":>11} (Watts)  instance']
  total = 0
  for x in result['sdram']:
    c, p = x['count'], x['power']
    sdram_total = sum(p.values())
    total += sdram_total
    line_list.append(f'{c["act"]:>9}{c["read"]:>9}{c["read_beat"]:>10}{c["write"]:>9}{c["write_beat"]:>10}{c["refresh"]:>7}{x["active_ratio"]*100:>5.0f}%'
                     f'{p["act"]:>11.3e}{p["read"]:>11.3e}{p["write"]:>11.3e}{p["refresh"]:>11.3e}{p["background"]:>11.3e}{sdram_total:>11.3e}  {x["instance"]}')
  line_list.append(f'{"":>63}{"":>44}{total:>11.3e}  all {len(result["sdram"])} SDRAMs')
  if chip_total is not None:
    line_list += ['', f'{title}: chip {chip_total:.4e} + SDRAM {total:.4e} = {chip_total + total:.4e} Watts']
  return '\n'.join(line_list) + '\n'


def main():
  parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  parser.add_argument('-vcd', required=True, help='sdram.vcd of power_sim.tcl')
  parser.add_argument('-duration', type=float, help='s (default: that of the VCD)')
  args = parser.parse_args()
  print(report(sdram_power(Path(args.vcd), args.duration)))


if __name__ == '__main__':
  main()
