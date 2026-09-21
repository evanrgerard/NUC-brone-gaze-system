#!/usr/bin/env python3
"""
code_map.py - summarise the structure of a ROS 2 Python node so two versions
can be compared with a plain `diff`.

Usage:
    python3 code_map.py brone_gaze_node.py > nuc_code.txt
    python3 code_map.py main.py            > laptop_code.txt
    diff -u nuc_code.txt laptop_code.txt

Output is sorted and has no line numbers, so a diff shows only real changes.
Needs nothing but Python 3.9+ (no ROS, no libraries).
"""
import ast
import sys


def src(node):
    return ast.unparse(node)


def literal(node):
    """Return a printable value if node is a plain constant (incl. negatives)."""
    if isinstance(node, ast.Constant):
        return repr(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) \
            and isinstance(node.operand, ast.Constant):
        return repr(-node.operand.value)
    return None


def call_name(call):
    f = call.func
    if isinstance(f, ast.Attribute):
        return f.attr
    if isinstance(f, ast.Name):
        return f.id
    return ''


def main(path):
    tree = ast.parse(open(path, encoding='utf-8').read(), filename=path)

    imports, methods, params, pubs, subs, clients = set(), [], [], [], [], []
    constants, fis_vars, fis_terms, fis_rules, calls_kw = set(), [], [], [], set()

    for node in ast.walk(tree):
        # --- imports ---
        if isinstance(node, ast.Import):
            for a in node.names:
                imports.add(a.name)
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                imports.add(f'{node.module}.{a.name}')

        # --- classes and their methods (signature only) ---
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef):
                    args = [a.arg for a in item.args.args if a.arg != 'self']
                    methods.append(f'{node.name}.{item.name}({", ".join(args)})')

        # --- self.x = <constant>  (tuning values) ---
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) \
                        and t.value.id == 'self':
                    val = literal(node.value)
                    if val is not None:
                        constants.add(f'self.{t.attr} = {val}')
                # FIS membership functions: var['Term'] = fuzz.trimf(u, [a, b, c])
                if isinstance(t, ast.Subscript) and isinstance(node.value, ast.Call) \
                        and call_name(node.value).endswith('mf') and node.value.args:
                    fis_terms.append(f'{src(t)} = {call_name(node.value)}({src(node.value.args[-1])})')

        # --- ROS API calls and FIS objects ---
        if isinstance(node, ast.Call):
            name = call_name(node)
            a = node.args
            if name == 'declare_parameter' and a:
                default = literal(a[1]) if len(a) > 1 else None
                params.append(f'{src(a[0])} default={default if default is not None else src(a[1]) if len(a) > 1 else "-"}')
            elif name == 'create_publisher' and len(a) >= 2:
                pubs.append(f'{src(a[1])}  [{src(a[0])}]')
            elif name == 'create_subscription' and len(a) >= 3:
                subs.append(f'{src(a[1])}  [{src(a[0])}] -> {src(a[2])}')
            elif name == 'create_client' and len(a) >= 2:
                clients.append(f'{src(a[1])}  [{src(a[0])}]')
            elif name in ('Antecedent', 'Consequent') and len(a) >= 2:
                fis_vars.append(f'{name}: {src(a[1])} universe={src(a[0])}')
            elif name == 'Rule' and a:
                fis_rules.append(' -> '.join(src(x) for x in a))
            # keyword constants passed to calls, e.g. track(conf=0.5)
            for kw in node.keywords:
                val = literal(kw.value)
                if kw.arg and val is not None and name not in ('info', 'warn', 'error'):
                    calls_kw.add(f'{name}({kw.arg}={val})')

    def section(title, items, keep_order=False):
        print(f'## {title} ({len(items)})')
        for i in (items if keep_order else sorted(set(items))):
            print(f'  {i}')
        print()

    print(f'# code map: {path.split("/")[-1]}\n')
    section('Imports', imports)
    section('Classes / methods', methods)
    section('ROS parameters', params)
    section('Publishers', pubs)
    section('Subscriptions', subs)
    section('Service clients', clients)
    section('Tuning constants (self.x = value)', constants)
    section('Keyword constants in calls', calls_kw)
    section('FIS variables', fis_vars)
    section('FIS membership functions', fis_terms)
    section('FIS rules (in order)', fis_rules, keep_order=True)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('usage: python3 code_map.py <node_file.py>')
    main(sys.argv[1])
