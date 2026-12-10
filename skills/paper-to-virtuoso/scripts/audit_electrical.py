"""Compare complete supplied electrical snapshots; geometry is deliberately separate."""
import argparse
import json
from pathlib import Path

PORT_MASTERS = {('basic', 'ipin'), ('basic', 'opin'), ('basic', 'iopin')}


def name_field(record, field, context):
    value = record.get(field) if isinstance(record, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{context} needs a nonempty {field} name')
    return value


def entries(record, field, context):
    values = record.get(field)
    if not isinstance(values, list):
        raise ValueError(f'{context} needs a {field} list')
    return values


def properties(instance, context):
    supplied = instance.get('props')
    if isinstance(supplied, dict):
        return supplied
    props = {}
    for prop in entries(instance, 'props', context):
        if (not isinstance(prop, (list, tuple)) or len(prop) != 3
                or any(not isinstance(v, str) or not v.strip() for v in prop[:2])):
            raise ValueError(f'{context} needs typed [name, type, value] properties')
        name, value_type, value = prop
        if name in props:
            raise ValueError(f'Duplicate property {context}.{name}')
        props[name] = [value_type, value]
    return props


def canonical(data, mapping=None):
    if not isinstance(data, dict):
        raise ValueError('The electrical snapshot must be an object')
    mapping = mapping if mapping is not None else {}
    if not isinstance(mapping, dict):
        raise ValueError('The cell and library map must be an object')
    cell_map = mapping.get('cells', mapping if 'libraries' not in mapping else {})
    library_map = mapping.get('libraries', {})
    for names in (cell_map, library_map):
        if not isinstance(names, dict) or any(not isinstance(value, str) or not value.strip()
                                               for value in names.values()):
            raise ValueError('Cell and library mappings require nonempty names')
    cells = data.get('cells', [data])
    if isinstance(cells, dict):
        cells = list(cells.values())
    if not isinstance(cells, list) or not cells:
        raise ValueError('Supply at least one cell in the electrical snapshot')
    result = {}
    for cell in cells:
        original_name = name_field(cell, 'cell', 'Each snapshot cell')
        cell_name = cell_map.get(original_name, original_name)
        if cell_name in result:
            raise ValueError(f'Duplicate mapped cell {cell_name}')
        ports = {}
        for port in entries(cell, 'ports', cell_name):
            port_name = name_field(port, 'name', f'Port in {cell_name}')
            context = f'{cell_name}.{port_name}'
            if port_name in ports:
                raise ValueError(f'Duplicate port {context}')
            net = name_field(port, 'net', f'Port {context}')
            direction = port.get('direction')
            if direction not in ('input', 'output', 'inputOutput'):
                raise ValueError(f'Invalid port direction {direction!r} for {context}')
            ports[port_name] = [direction, net]

        instances = {}
        instance_names = set()
        for instance in entries(cell, 'instances', cell_name):
            instance_name = name_field(instance, 'name', f'Instance in {cell_name}')
            context = f'{cell_name}.{instance_name}'
            if instance_name in instance_names:
                raise ValueError(f'Duplicate instance {context}')
            instance_names.add(instance_name)
            lib = name_field(instance, 'lib', context)
            master = name_field(instance, 'cell', context)
            if (lib, master) in PORT_MASTERS:
                continue
            terms = {}
            for term in entries(instance, 'terms', context):
                term_name = name_field(term, 'name', f'Terminal in {context}')
                if term_name in terms:
                    raise ValueError(f'Duplicate terminal {context}.{term_name}')
                if 'net' not in term:
                    raise ValueError(f'Missing terminal net for {context}.{term_name}')
                net = term['net']
                if net is not None and (not isinstance(net, str) or not net.strip()):
                    raise ValueError(f'Invalid terminal net for {context}.{term_name}')
                terms[term_name] = net
            instances[instance_name] = dict(lib=library_map.get(lib, lib), cell=cell_map.get(master, master),
                                            props=properties(instance, context), terms=terms)
        result[cell_name] = dict(ports=ports, instances=instances)
    return result
def compare(before,after,mapping=None):
 a,b=canonical(before,mapping),canonical(after);errors=[]
 for cell in sorted(set(a)|set(b)):
  if cell not in a or cell not in b:errors.append([cell,'cell_added_or_removed']);continue
  if a[cell]['ports']!=b[cell]['ports']:errors.append([cell,'ports_direction_or_net_changed'])
  aa,bb=a[cell]['instances'],b[cell]['instances']
  for n in sorted(set(aa)|set(bb)):
   if n not in aa or n not in bb:errors.append([cell,n,'instance_added_or_removed']);continue
   for k in ['lib','cell','props','terms']:
    if aa[n][k]!=bb[n][k]:errors.append([cell,n,k+'_changed'])
 return dict(supplied_electrical_data_equal=not errors,cells=len(a),differences=errors,scope='Provided masters, properties, terminal nets and port direction/nets only; not a completeness/CDF/GUI/simulation proof')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', type=Path, required=True)
    parser.add_argument('--after', type=Path, required=True)
    parser.add_argument('--cell-map', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    try:
        before = json.loads(args.before.read_text(encoding='utf-8'))
        after = json.loads(args.after.read_text(encoding='utf-8'))
        mapping = json.loads(args.cell_map.read_text(encoding='utf-8')) if args.cell_map else None
        result = compare(before, after, mapping)
    except (OSError, ValueError) as exc:
        raise SystemExit(f'Incomplete or invalid snapshot: {exc}')
    report = json.dumps(result, indent=2) + '\n'
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(report, encoding='utf-8')
    print(report)
    raise SystemExit(0 if result['supplied_electrical_data_equal'] else 1)


if __name__ == '__main__':
    main()
