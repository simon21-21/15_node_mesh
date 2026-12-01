"""Rebuild all synthetic trajectories in a separate directory and compare exact fields."""
from common import *
import subprocess,sys,hashlib,shutil

def main():
 dst=(OUT/'runtime/reproduction_check').resolve();allowed=(OUT/'runtime').resolve();assert dst.is_relative_to(allowed) and dst!=allowed
 dst.mkdir(exist_ok=True)
 with (OUT/'runtime/regeneration.log').open('w',encoding='utf-8') as log:
  for args in [[],['--confirmatory']]:subprocess.run([sys.executable,str(ROOT/'research/data0_extension/generate.py'),'--output-root',str(dst)]+args,stdout=log,stderr=log,check=True)
 rows=[]
 for row in MANIFEST['scenes']:
  rebuilt=dst/'data'/row['file'];old=DATA/row['file'];samehash=hashlib.sha256(rebuilt.read_bytes()).hexdigest()==hashlib.sha256(old.read_bytes()).hexdigest()
  with np.load(rebuilt) as a,np.load(old) as b:
   assert set(a.files)==set(b.files)
   for field in a.files:assert np.array_equal(a[field],b[field],equal_nan=True),(row['scene_id'],field)
  rows.append(dict(scene_id=row['scene_id'],all_fields_exact=True,byte_hash_equal=samehash))
 write(OUT/'audit/regeneration_check.json',dict(passed=True,trajectories=len(rows),rows=rows,method='fresh output directory, fixed seeds, original source geometry, exact equality including NaN patterns'))
 # The resolved deletion target was checked above and only contains this run's copies.
 shutil.rmtree(dst);print('DATA REGENERATION PASSED',len(rows),flush=True)

if __name__=='__main__':sys.stdout.reconfigure(encoding='utf-8');main()
