"""Where the cycles of one build of a program go beside another's, by the processor's own account.

    topdown.py BASE OURS [--stdin FILE] [--cwd DIR] [-- ARGUMENT...]

BASE and OURS are two builds of one program. Printed for each, and as the difference in hundredths of
BASE's cycles: useful work, waiting for results (process), waiting for instructions (deliver), and work
thrown away after a mispredicted branch (discard).

Uses Xcode's CPU Counters, which need no root. There is one set of counters, so nothing else may be
recording. A program is counted by the millisecond: one that runs for less than some 20 ms cannot be.
"""
import argparse, re, shutil, subprocess, sys, tempfile
from pathlib import Path

KINDS = ('useful', 'process', 'deliver', 'discard')
TABLE = '/trace-toc/run[@number="1"]/data/table[@schema="CounterMetricAggregatedForProcess"]'


def shares(xml):
    """The four shares summed over whole milliseconds, and how many there were."""
    # A value met before is given by reference to where it was first.
    spans = dict(re.findall(r'<duration id="(\d+)" fmt="[^"]*">(\d+)<', xml))
    arrays = dict(re.findall(r'<uint64-array id="(\d+)" fmt="[^"]*">([\d ]+)<', xml))
    total, count = [0] * 4, 0
    for row in xml.split('<row>')[1:]:
        span = re.search(r'<duration (?:id|ref)="(\d+)"', row)
        array = re.search(r'<uint64-array (?:id|ref)="(\d+)"', row)
        if not span or not array or spans.get(span[1]) != '1000000': continue
        values = [int(v) for v in arrays[array[1]].split()]
        if len(values) == 4 and sum(values) > 5000:
            total = [a + b for a, b in zip(total, values)]
            count += 1
    return total, count


def cycles(program, arguments, stdin, cwd):
    """The fewest cycles of three runs, as /usr/bin/time counts them."""
    least = None
    for _ in range(3):
        with open(stdin) as given:
            r = subprocess.run(['/usr/bin/time', '-l', program, *arguments], stdin=given, stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, text=True, errors='replace', cwd=cwd)
        found = re.search(r'(\d+)\s+cycles elapsed', r.stderr)
        if not found: sys.exit(f'{program}: no cycles counted: {r.stderr[-300:]}')
        least = min(least or int(found[1]), int(found[1]))
    return least


def account(program, arguments, stdin, cwd):
    where = tempfile.mkdtemp()
    try:
        trace = f'{where}/a.trace'
        r = subprocess.run(['xcrun', 'xctrace', 'record', '--template', 'CPU Counters', '--output', trace, '--time-limit', '4s',
                            '--target-stdin', stdin, '--target-stdout', '/dev/null', '--launch', '--', program, *arguments],
                           cwd=cwd, capture_output=True, text=True, timeout=90)
        x = subprocess.run(['xcrun', 'xctrace', 'export', '--input', trace, '--xpath', TABLE], capture_output=True, text=True)
        total, count = shares(x.stdout)
        if count < 15: sys.exit(f'{program}: only {count} ms counted\n{(r.stderr + x.stderr)[-400:]}')
    finally:
        shutil.rmtree(where, ignore_errors=True)
    n = cycles(program, arguments, stdin, cwd)
    return n, [n * t / sum(total) for t in total]


def main():
    argv = sys.argv[1:]
    rest = argv[argv.index('--') + 1:] if '--' in argv else []
    if '--' in argv: argv = argv[:argv.index('--')]
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('base'); p.add_argument('ours')
    p.add_argument('--stdin', default='/dev/null'); p.add_argument('--cwd', default='.')
    o = p.parse_args(argv)
    stdin = str(Path(o.stdin).resolve())
    base, ours = (account(str(Path(b).resolve()), rest, stdin, o.cwd) for b in (o.base, o.ours))
    print(f'{"":8}{"cycles":>10}' + ''.join(f'{k:>10}' for k in KINDS))
    for name, (n, by) in (('base', base), ('ours', ours)):
        print(f'{name:8}{n / 1e6:9.0f}M' + ''.join(f'{v / 1e6:9.0f}M' for v in by))
    print(f'{"more":8}{100 * (ours[0] / base[0] - 1):+9.1f}%' + ''.join(f'{100 * (b - a) / base[0]:+9.1f}%' for a, b in zip(base[1], ours[1])))


if __name__ == '__main__': main()
