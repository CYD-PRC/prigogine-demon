from pathlib import Path
import sys
import zipfile

path = Path(sys.argv[1])
filtered = path.with_name(path.name + '.filtered')
aux_prefixes = ('followers/tests/', 'followers/real_apply/', 'followers/proof_window/', 'followers/bench/')
audit_bench_files = {
    'audit_chain/bench.py', 'audit_chain/bench_fingerprint.py',
    'audit_chain/bench_mmr.py', 'audit_chain/bench_resume.py', 'audit_chain/gen_chain.py',
}
removed = []
with zipfile.ZipFile(path, 'r') as source, zipfile.ZipFile(filtered, 'w') as target:
    for info in source.infolist():
        basename = Path(info.filename).name
        if basename.startswith('test_') or info.filename.startswith(aux_prefixes) or info.filename in audit_bench_files:
            removed.append(info.filename)
            continue
        data = source.read(info.filename)
        if info.filename.endswith('.dist-info/RECORD'):
            lines = data.decode('utf-8').splitlines(keepends=True)
            data = ''.join(
                line for line in lines
                if not Path(line.split(',', 1)[0]).name.startswith('test_')
                and not line.split(',', 1)[0].startswith(aux_prefixes)
                and line.split(',', 1)[0] not in audit_bench_files
            ).encode('utf-8')
        target.writestr(info, data)
if filtered.exists():
    filtered.replace(path)
print({'wheel': str(path), 'removed_test_modules': removed, 'removed_count': len(removed)})
