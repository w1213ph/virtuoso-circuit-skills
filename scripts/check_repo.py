"""Check public content, local links and complete reference data; no network/Cadence."""
from pathlib import Path
import argparse, hashlib, json, os, re, sys, tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'skills/paper-to-virtuoso/scripts'))
from symbol_data import load
def files():
 return [p for p in ROOT.rglob('*') if p.is_file() and not any(x in ['.git','build','work','__pycache__','.venv'] for x in p.relative_to(ROOT).parts)]


def unindexed_examples(root):
    root = root.resolve()
    index = root / 'skills/paper-to-virtuoso/references/case-index.md'
    examples = root / 'examples'
    catalog = re.search(
        r'^## 按电路找工程[ \t]*\n(.*?)(?=^#{1,2}[ \t]|\Z)',
        index.read_text(encoding='utf-8'), flags=re.M | re.S,
    )
    referenced = set()
    for link in re.findall(r'\[[^\]]*\]\(([^)]+)\)', catalog[1] if catalog else ''):
        relative = link.strip('<>').split('#', 1)[0]
        if not relative or re.match(r'\w+://|mailto:', relative):
            continue
        target = (index.parent / relative).resolve()
        if target.name == 'README.md' and target.parent.parent == examples and target.is_file():
            referenced.add(target.parent.name)
    return sorted(case.name for case in examples.iterdir()
                  if case.is_dir() and not case.name.startswith(('.', '_')) and case.name not in referenced)


MANIFEST = "MANIFEST.sha256"


def manifest_issues(text, actual):
    # Only compare against the known tree. Never open a path from the manifest.
    problems = []
    seen = set()
    for index, line in enumerate(text.splitlines(), 1):
        entry = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not entry:
            problems.append([MANIFEST, "Malformed entry", index])
            continue
        digest, name = entry.groups()
        if name in seen:
            problems.append([name, "Repeated manifest path"])
        elif name not in actual:
            problems.append([name, "Unexpected manifest path"])
        elif actual[name] != digest:
            problems.append([name, "Release hash mismatch"])
        seen.add(name)
    problems.extend([name, "Missing from manifest"] for name in sorted(actual.keys() - seen))
    return problems


def check_manifest(root, paths, refresh=False):
    path = root / MANIFEST
    actual = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in paths if p != path}
    if refresh:
        content = "".join(f"{actual[name]}  {name}\n" for name in sorted(actual))
        issues = manifest_issues(content, actual)
        if issues:
            return issues
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as stream:
            stream.write(content.encode("utf-8"))
        os.replace(stream.name, path)
    if not path.is_file():
        return [[MANIFEST, "Missing manifest"]]
    return manifest_issues(path.read_text(encoding="utf-8"), actual)


def main():
 parser = argparse.ArgumentParser(description=__doc__)
 parser.add_argument("--refresh-manifest", action="store_true",
                     help="Replace the manifest after checking a reviewed release tree")
 args = parser.parse_args()
 bad=[];n=0
 paths=files()
 patterns=[r'\b192\.168\.\d{1,3}\.\d{1,3}\b',r'/home/(?!USER/|user/|example/|YOUR_USER/)[A-Za-z0-9_.-]+/',r'[A-Z]:[\\/](?:Users|zotero|desktop)[\\/]',r'\b(?:github_pat_|ghp_)[A-Za-z0-9_]{25,}', '-----BEGIN '+'(?:OPENSSH |RSA |EC )?PRIVATE KEY-----']
 for p in paths:
  rel=str(p.relative_to(ROOT));n+=1
  if p.is_symlink() or ROOT not in p.resolve().parents:
   bad.append([rel,'Expected a regular file inside the release tree'])
   continue
  if p.suffix.lower() in ['.oa','.sdb','.psf','.scs','.pdf','.zip','.pem','.key'] or '.cdslck' in p.name:bad.append([rel,'Forbidden raw/private artifact type'])
  if p.suffix in ('.png','.gif','.mp4'):
   with p.open('rb') as f:header=f.read(12)
   if not {'.png':header.startswith(b'\x89PNG\r\n\x1a\n'),
           '.gif':header[:6] in (b'GIF87a',b'GIF89a'),
           '.mp4':header[4:8]==b'ftyp'}[p.suffix]:
    bad.append([rel,'Unexpected media header'])
   continue
  s=p.read_text(encoding='utf8')
  for r in patterns:
   if re.search(r,s):bad.append([rel,'Sensitive path/credential pattern'])
  if p.suffix=='.md':
   for target in re.findall(r'\[[^\]]*\]\(([^)]+)\)',s):
    target=target.strip('<>').split('#')[0]
    if not target or re.match(r'\w+://',target) or target.startswith('mailto:'):continue
    if not (p.parent/target).exists():bad.append([rel,'Missing link',target])
 d=load()
 if len(d['symbols'])!=18:bad.append(['classic-symbols.json','Expected 18 reference symbols'])
 for case in unindexed_examples(ROOT):
  bad.append([f'examples/{case}/README.md', 'Missing case homepage in case-index.md (按电路找工程)'])
 for p in [ROOT/'skills/paper-to-virtuoso/assets/ctdsm18-layouts.json',ROOT/'examples/ctdsm18/validation.json']:json.loads(p.read_text())
 if not bad:
  bad.extend(check_manifest(ROOT, paths, refresh=args.refresh_manifest))
 print(json.dumps(dict(files_checked=n,reference_symbols=len(d['symbols']),issues=bad),ensure_ascii=False,indent=2));raise SystemExit(1 if bad else 0)
if __name__=='__main__':main()
