from pathlib import Path
import hashlib
import json
import zipfile

repo = Path(__file__).resolve().parents[1]
package_path = repo.parent / 'prigogine-handover-review' / 'PRIGOGINE-CUMULATIVE-THIRD-PARTY-REVIEW-20261212.zip'
EXPECTED_PACKAGE = '2218386f6eecb222a188d997493029b779cc8f13f10a941bca61a4c6e3217a1d'
EXPECTED = {
    'ATTESTATION-DSH-R1-20261211.md': '1ab18412e66069a2d107bec482954de82ce300d2bd6279d2e5d9b169786f498b',
    'ATTESTATION-DSH-R2-20261211.md': 'f992cfd0b05d83eda7a8e726b4facaef10c1e59ec25e9e22f215f784d6669496',
    'ATTESTATION-DSH-R3-20261212.md': '12ed657e3f059b05b6f3c361fe43cd9fa3ee48abff2035043ab39e8c67195d39',
    'ATTESTATION-DSH-R4-20261212.md': 'cb3a7e63ecf6cc898444ab180e4e86063ac5f7f124dc6d41b3e528fee81c959f',
    'ATTESTATION-DSH-R5-20261212.md': 'b133485dd71b60e1057e0812d4bdcc3b42cb9522e6665134a98cded4ef690566',
    'ATTESTATION-DSH-R6-20261212.md': 'dd8ef843b3fbd20a828971c2047ba4f792d3c006e419cb531064d2a709e66455',
    'ATTESTATION-DSH-R7R2-20261212.md': 'ce45e88c04ee7d3032f4837ccd026c383557aa00f36f28a2305a36e7c65be447',
    'DSH-R1-REVIEW-20261211.md': '199690d3e3e6990539cac1fba2bbbfd2a7f2e3e56e65c74c196a815b72ae483d',
    'DSH-R2-REVIEW-20261211.md': '2c067177a3a8f339664b9a1242a4760b42ce08b7bd0858b841fb524dcbce14bd',
    'DSH-R3-REVIEW-20261212.md': 'd05635195467db1fd264bc80ee3aa49255a55d56b11c367b1306bc61bebacf1e',
    'DSH-R4-REVIEW-20261212.md': '96cc5928862dada67dee4eda5942bfcb7f1619a803c601266c0fb02faa13a5df',
    'DSH-R5-REVIEW-20261212.md': '8185310e459c3fabe0b54808805ebc3c64de1b0761327dd4748927bb24ef8409',
    'DSH-R6-REVIEW-20261212.md': '671660189209987e7e7f81ce1d96b932c72657264d95bae87d36a1552ccf5545',
    'DSH-R7R2-REVIEW-20261212.md': 'bf9fb05c524f3aaf01d92e64844ba034676b976bca72bc51fb0d0a8f8d5837cd',
}
INDEX_FILES = ['HANDOVER-CURRENT-20261212.md', 'SIGNED-CHAIN-VERIFY.json', 'CUMULATIVE-REVIEW-INDEX.json']


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


assert sha(package_path) == EXPECTED_PACKAGE
results = []
with zipfile.ZipFile(package_path) as zf:
    assert zf.testzip() is None
    for name, expected_hash in EXPECTED.items():
        source = 'review/' + name
        data = zf.read(source)
        assert sha_bytes(data) == expected_hash, source
        target = repo / 'review' / name
        if target.exists():
            existing_hash = sha(target)
            if name.startswith('DSH-R7-') and existing_hash != expected_hash:
                results.append({'path': source, 'sha256': existing_hash, 'status': 'kept_existing_r7_unsigned', 'package_sha256': expected_hash})
                continue
            assert existing_hash == expected_hash, (source, existing_hash, expected_hash)
            status = 'already_exact'
        else:
            target.write_bytes(data)
            status = 'copied_exact'
        assert sha(target) == expected_hash
        results.append({'path': source, 'sha256': expected_hash, 'status': status})
    for name in INDEX_FILES:
        data = zf.read(name)
        target = repo / name
        if target.exists():
            assert target.read_bytes() == data, name
            status = 'already_exact'
        else:
            target.write_bytes(data)
            status = 'copied_exact'
        assert target.read_bytes() == data
        results.append({'path': name, 'sha256': sha_bytes(data), 'status': status})
assert sha(package_path) == EXPECTED_PACKAGE
result = {
    'schema': 'prigogine.r8-signature-copy.v1',
    'result': 'PASS',
    'package_sha256': EXPECTED_PACKAGE,
    'signed_files_verified': len(EXPECTED),
    'index_files_verified': len(INDEX_FILES),
    'files': results,
}
(repo / 'SIGNATURE-COPY-RESULT.json').write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8', newline='\n')
print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
