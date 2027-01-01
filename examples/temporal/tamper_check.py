"""Negative controls against copies of the actual proof, no writes to canonical artifacts."""
from pathlib import Path
import json,subprocess,sys,tempfile,shutil
src=Path(sys.argv[1]).resolve()
verifier=Path(__file__).resolve().parent/'verify_artifacts.py'
with tempfile.TemporaryDirectory(dir=src.parent) as tmp:
    dst=Path(tmp)
    for n in ('overview.html','overview.json','receipts.json','approved-history.json','declined-history.json'):
        shutil.copyfile(src/n,dst/n)
    html=(dst/'overview.html').read_text()
    mutated=html.replace("href='#approved-event-5'","href='#approved-event-999'",1)
    assert mutated!=html
    (dst/'overview.html').write_text(mutated)
    r=subprocess.run([sys.executable,str(verifier),str(dst)],capture_output=True)
    assert r.returncode!=0 and b'AssertionError' in r.stderr
    print('PASS static mutant: fabricated event link rejected')
    (dst/'overview.html').write_text(html)
    rows=json.loads((dst/'overview.json').read_text()); rows[0]['eventDigest']='0'*64
    (dst/'overview.json').write_text(json.dumps(rows))
    r=subprocess.run([sys.executable,str(verifier),str(dst)],capture_output=True)
    assert r.returncode!=0 and b'AssertionError' in r.stderr
    print('PASS static mutant: changed native event digest rejected')
