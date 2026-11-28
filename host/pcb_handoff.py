"""Export a fail-closed PCB engineering handoff from a portable qualification run."""
import argparse
import hashlib
import json
from pathlib import Path
from host import board, portable
from host.physical_explore import validate_execution

SCHEMA = 'aether-pcb-handoff/1'
PROFILES = {
    'tang_nano_9k_usb': {
        'module': 'Sipeed Tang Nano 9K',
        'uart_bridge': 'BL702 onboard',
        'signals': [
            ('clk',52,'input','LVCMOS33','onboard oscillator'),
            ('reset_n',4,'input','LVCMOS18','onboard active-low button'),
            ('uart_rx_pin',18,'input','LVCMOS33','onboard USB UART'),
            ('uart_tx_pin',17,'output','LVCMOS33','onboard USB UART')],
    },
    'icebreaker_usb': {
        'module': 'iCEBreaker iCE40UP5K SG48',
        'uart_bridge': 'FTDI onboard',
        'signals': [
            ('clk',35,'input','SB_LVCMOS','onboard oscillator'),
            ('reset_n',10,'input','SB_LVCMOS','onboard active-low button'),
            ('uart_rx_pin',6,'input','SB_LVTTL','onboard USB UART'),
            ('uart_tx_pin',9,'output','SB_LVTTL','onboard USB UART')],
    }
}
BLOCKERS = (
    'exact_module_revision_and_mechanical_drawing',
    'verified_connector_pinout_and_footprint',
    'power_input_and_current_budget',
    'external_interface_voltage_and_direction_review',
    'independent_schematic_erc_and_pcb_drc',
    'physical_board_acceptance',
    'human_manufacturing_approval',
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def checked_file(folder, name):
    p=folder/name
    if not p.is_file() or p.is_symlink():
        raise ValueError(f'missing or unsafe evidence file: {name}')
    return p.read_bytes()


def collect(root, board_id, seed, config=None):
    if board_id not in PROFILES:
        raise ValueError('unsupported PCB module profile')
    if type(seed) is not int or not 0<=seed<2**31:
        raise ValueError('invalid seed')
    root=Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError('invalid evidence root')
    portable_report=checked_file(root,'report.json')
    report=json.loads(portable_report)
    if report.get('schema')!=1 or report.get('all_requested_qualified') is not True:
        raise ValueError('portable qualification incomplete')
    seeds=validate_execution(report['seeds'],600,1)
    if seed not in seeds:
        raise ValueError('seed not qualified')
    target=report['target']
    base,tb,kind=portable.design(target,config)
    shared={n:digest(d) for n,d in base.items() if n.endswith('.sv') and n!='top.sv'}
    if shared!=report['common_rtl_sha256']:
        raise ValueError('computational RTL mismatch')
    rows=report['boards']
    ids=[r['board'] for r in rows]
    if not ids or len(ids)!=len(set(ids)) or any(b not in PROFILES for b in ids) or board_id not in ids:
        raise ValueError('invalid qualified board set')
    if report.get('cross_family_qualified') is not (set(ids)==set(PROFILES)):
        raise ValueError('cross-family status mismatch')
    selected=None
    # Revalidate every reported seed and board before exporting a single image.
    for row in rows:
        bid=row['board']; src=board.retarget(base,bid)
        top,device,family,freq,pins,image=board.board_parameters(bid)
        body,divisor=portable.board_fixture(tb,bid)
        directory=root/bid
        if directory.is_symlink() or (directory/'verify').is_symlink():
            raise ValueError('unsafe evidence directory')
        if (row['device'],row['family'],row['clock_mhz'],row['image_name'],row['uart_divisor'],row['fixture_sha256'])!=(device,family,freq,image,divisor,digest(body)):
            raise ValueError('board profile mismatch')
        if row.get('qualified') is not True or set(row['stages'])!={'compile','simulate'} or any(s['status']!='pass' for s in row['stages'].values()):
            raise ValueError('board functional qualification incomplete')
        for n,d in {**src,'tb_board_uart.sv':body}.items():
            if checked_file(directory/'verify',n)!=d:
                raise ValueError('verification source mismatch')
        if [t['seed'] for t in row['trials']]!=list(seeds):
            raise ValueError('incomplete seed evidence')
        for t in row['trials']:
            folder=directory/str(t['seed'])
            if folder.is_symlink():
                raise ValueError('unsafe trial directory')
            names=[*src,'report.json','mapped.json','routed.json','timing.json',image]
            if bid==board.ICE_BOARD:
                names.append('routed.asc')
            files={n:checked_file(folder,n) for n in names}
            if json.loads(files['report.json'])!=t:
                raise ValueError('trial report mismatch')
            m=portable.validate_trial(t,folder,bid,kind,t['seed'],src)
            if m is None:
                raise ValueError('unqualified trial')
            if bid==board_id and t['seed']==seed:
                files['portable-report.json']=portable_report
                files['tb_board_uart.sv']=body
                selected=(t,files,m)
    if selected is None:
        raise ValueError('selected trial missing')
    return target,shared,selected


def export(root,out,board_id,seed,*,config=None):
    target,shared,(trial,files,measurement)=collect(root,board_id,seed,config)
    top,device,family,freq,pins,image=board.board_parameters(board_id)
    profile=PROFILES[board_id]
    signals=[{'signal':n,'fpga_package_pin':p,'direction_at_fpga':d,
              'logic_standard':standard,'existing_board_connection':connection,
              'external_connection_allowed':False}
             for n,p,d,standard,connection in profile['signals']]
    manifest={
        'schema':SCHEMA,'scope':'existing_module_carrier_requirements',
        'target':target,'board':board_id,'module':profile['module'],
        'device':device,'family':family,'clock_mhz':freq,'baud':115200,
        'reset_active_low':True,'uart_bridge':profile['uart_bridge'],
        'signals':signals,'seed':seed,'constraints':pins,'firmware':image,
        'common_rtl_sha256':shared,'digital_measurement':measurement,
        'artifact_sha256':{n:digest(d) for n,d in sorted(files.items())},
        'evidence_level':'digital_artifact_consistency_only',
        'physical_validation':'not_run','pcb_status':'requirements_only',
        'manufacturing_authorized':False,'blockers':list(BLOCKERS),
        'prohibited':['direct_external_drive_of_onboard_uart',
                      'treat_fpga_package_pins_as_module_header_pins',
                      'infer_supply_voltage_from_io_standard',
                      'automatic_programming_or_manufacture'],
    }
    out=Path(out)
    out.mkdir(parents=True,exist_ok=False)
    payload=out/'evidence'; payload.mkdir()
    for n,d in files.items():
        (payload/n).write_bytes(d)
    (out/'handoff.json').write_bytes((json.dumps(manifest,indent=2,sort_keys=True,allow_nan=False)+'\n').encode())
    verify_package(out)
    return manifest


def verify_package(root):
    """Check a standalone export's local integrity and mandatory release blockers.

    This is not a signature check, a reconstruction of omitted trials, or ERC/DRC.
    """
    root=Path(root)
    if not root.is_dir() or root.is_symlink() or (root/'evidence').is_symlink():
        raise ValueError('unsafe package directory')
    m=json.loads(checked_file(root,'handoff.json'))
    bid=m.get('board')
    if bid not in PROFILES:
        raise ValueError('unknown module profile')
    _,device,family,freq,pins,image=board.board_parameters(bid)
    profile=PROFILES[bid]
    expected_signals=[{'signal':n,'fpga_package_pin':p,'direction_at_fpga':d,
                       'logic_standard':standard,'existing_board_connection':connection,
                       'external_connection_allowed':False}
                      for n,p,d,standard,connection in profile['signals']]
    expected={'schema':SCHEMA,'scope':'existing_module_carrier_requirements',
              'module':profile['module'],'device':device,'family':family,
              'clock_mhz':freq,'baud':115200,'reset_active_low':True,
              'uart_bridge':profile['uart_bridge'],'signals':expected_signals,
              'constraints':pins,'firmware':image,
              'evidence_level':'digital_artifact_consistency_only',
              'physical_validation':'not_run','pcb_status':'requirements_only',
              'manufacturing_authorized':False,'blockers':list(BLOCKERS),
              'prohibited':['direct_external_drive_of_onboard_uart',
                            'treat_fpga_package_pins_as_module_header_pins',
                            'infer_supply_voltage_from_io_standard',
                            'automatic_programming_or_manufacture']}
    if set(m)!=set(expected)|{'board','target','seed','common_rtl_sha256','digital_measurement','artifact_sha256'} or type(m.get('seed')) is not int or not 0<=m['seed']<2**31 or m.get('target') not in portable.TARGETS or any(m.get(k)!=v for k,v in expected.items()) or m.get('manufacturing_authorized') is not False:
        raise ValueError('unsafe or inconsistent handoff contract')
    folder=root/'evidence'
    hashes=m['artifact_sha256']
    required={'report.json','portable-report.json','tb_board_uart.sv',
              'mapped.json','routed.json','timing.json','top.sv',pins,image}
    if bid==board.ICE_BOARD: required.add('routed.asc')
    if not isinstance(hashes,dict) or not required<=set(hashes):
        raise ValueError('incomplete package evidence')
    if not folder.is_dir() or {p.name for p in folder.iterdir()}!=set(hashes):
        raise ValueError('unexpected evidence directory contents')
    for n,h in hashes.items():
        if not isinstance(n,str) or Path(n).name!=n or n in ('.','..') or not n.isascii() or not all(c.isalnum() or c in '._-' for c in n) or digest(checked_file(folder,n))!=h:
            raise ValueError('package artifact mismatch')
    trial=json.loads(checked_file(folder,'report.json'))
    if (trial['board'],trial['device'],trial['family'],trial['clock_mhz'],trial['seed'])!=(bid,device,family,freq,m['seed']) or trial.get('qualified') is not True:
        raise ValueError('package trial identity mismatch')
    if hashes[image]!=trial['bitstream_sha256'] or hashes['mapped.json']!=trial['mapped_sha256']:
        raise ValueError('package image or map mismatch')
    if bid==board.ICE_BOARD and hashes['routed.asc']!=trial['asc_sha256']:
        raise ValueError('package ASC mismatch')
    if any(hashes.get(n)!=h for n,h in trial['source_sha256'].items()):
        raise ValueError('package source mismatch')
    timing=board.timing_metrics(folder/'timing.json',board_id=bid)
    if timing!=trial['timing']:
        raise ValueError('package timing mismatch')
    portable_report=json.loads(checked_file(folder,'portable-report.json'))
    rows=[row for row in portable_report['boards'] if row['board']==bid]
    if (len(rows)!=1 or portable_report.get('all_requested_qualified') is not True
            or rows[0].get('qualified') is not True
            or trial not in rows[0]['trials']
            or rows[0]['fixture_sha256']!=hashes['tb_board_uart.sv']):
        raise ValueError('package portable report mismatch')
    if m['target']!=portable_report['target'] or m['common_rtl_sha256']!=portable_report['common_rtl_sha256']:
        raise ValueError('package design mismatch')
    common={n:h for n,h in trial['source_sha256'].items() if n.endswith('.sv') and n!='top.sv'}
    if common!=m['common_rtl_sha256']:
        raise ValueError('package computational RTL mismatch')
    keys=board.ICE_RESOURCES if bid==board.ICE_BOARD else portable.GOWIN_RESOURCES
    measured={'native_resources':{k:timing['utilization'][k] for k in keys},
              'fmax_mhz':min(c['achieved'] for c in timing['fmax'].values())}
    if m['digital_measurement']!=measured:
        raise ValueError('package measurement mismatch')
    return m


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--check',type=Path,help='verify an existing handoff package')
    p.add_argument('--run',type=Path)
    p.add_argument('--board',choices=board.BOARD_IDS)
    p.add_argument('--seed',type=int,default=42)
    p.add_argument('--config',type=Path)
    p.add_argument('--out',type=Path)
    a=p.parse_args(argv)
    if a.check is not None:
        if any(x is not None for x in (a.run,a.board,a.config,a.out)):
            p.error('--check cannot be combined with export arguments')
        r=verify_package(a.check)
    else:
        if a.run is None or a.board is None or a.out is None:
            p.error('export requires --run, --board and --out')
        config=read_json(a.config) if a.config else None
        r=export(a.run,a.out,a.board,a.seed,config=config)
    print(json.dumps(r,indent=2,sort_keys=True,allow_nan=False))
    return 0


if __name__=='__main__': raise SystemExit(main())
