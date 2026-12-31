"""List every PDK that can be used, whether its files are in the PDK directory or not.

A PDK can be used if it has a directory in imp_class (its RVX imp class, with <pdk_info>).
An open PDK is installed by pdk_download.py, and a private one (under an NDA) by pdk_copy.py.
Installed: every file of <liberty> and <techmap> in <pdk_info> of imp_class/<pdk> is in the PDK directory.

Usage:
  python3 pdk_list.py -pdk ./pdk
"""

import argparse
import xml.etree.ElementTree as ET
from pathlib import Path

from pdk_copy import file_list
from pdk_download import PDK_INFO
from pdk_config import IMP_CLASS_PATH, read_access, read_pdk_info  # path added by pdk_copy


def has_pdk_info(name: str) -> bool:
  if not list((IMP_CLASS_PATH / name).glob('*.xml')):
    return False
  try:
    read_pdk_info(name)
  except AssertionError:
    return False
  return True


def display_name(name: str) -> str:
  for path in sorted((IMP_CLASS_PATH / name).glob('*.xml')):
    for imp_class in ET.parse(str(path)).getroot().iter('imp_class'):
      if imp_class.findtext('name') == name:
        return imp_class.findtext('display_name') or ''
  return ''


def main():
  parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  parser.add_argument('-pdk', required=True, help='PDK directory, e.g. ./pdk')
  args = parser.parse_args()
  pdk_dir = Path(args.pdk)

  row_list = [('PDK', 'ACCESS', 'INSTALLED', 'TO INSTALL', 'DESCRIPTION')]
  for name in sorted(x.name for x in IMP_CLASS_PATH.iterdir() if x.is_dir() and list(x.glob('*.xml'))):
    if not has_pdk_info(name):
      row_list.append((name, '-', '-', f'(imp_class/{name} has no <pdk_info>)', PDK_INFO.get(name, '')))
      continue
    access = read_access(name)
    is_installed = all((pdk_dir / name / x).is_file() for x in file_list(name))
    if access == 'public':
      to_install = f'make {name}.install_pdk'
    else:
      to_install = f'make {name}.copy_pdk PDK_SOURCE_DIR=<dir>'
    row_list.append((name, access, 'yes' if is_installed else 'no', to_install,
                     display_name(name) or PDK_INFO.get(name, '')))
  width_list = [max(len(row[i]) for row in row_list) for i in range(len(row_list[0]))]
  for row in row_list:
    print('  '.join(x.ljust(w) for x, w in zip(row, width_list)).rstrip())


if __name__ == '__main__':
  main()
