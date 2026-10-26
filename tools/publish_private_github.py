"""Publish a complete working snapshot to a verified private personal GitHub repo.
Credentials stay in memory. Local nested repositories and uncommitted edits are retained.
"""
from pathlib import Path
import argparse,base64,hashlib,json,os,re,shutil,subprocess,sys,tempfile,urllib.request,urllib.error
ROOT=Path(__file__).resolve().parents[1]
OWNER='simon21-21'
REPO='15_node_mesh'
PRUNE={'.git','.venv','.foundation_venv','.pio','__pycache__','node_modules','.sites-runtime','.sites-checkout','.aws','.ssh'}
CACHES={'research/artifacts/wheels','research/artifacts/foundation/models','research/artifacts/foundation/pip-cache','research/artifacts/matplotlib','research/artifacts/mpl-cache'}
PATTERNS=[re.compile(r'(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})'),re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),re.compile(r'AKIA[0-9A-Z]{16}')]

def run(args,**kwargs):
    return subprocess.run(args,check=True,**kwargs)

def prepare():
    base=Path(os.environ.get('USERPROFILE',str(Path.home())))/'AppData/Local/Temp' if os.name=='nt' else Path(tempfile.gettempdir())
    base.mkdir(parents=True,exist_ok=True)
    target=Path(tempfile.mkdtemp(prefix='heltec-github-upload-',dir=base))
    entries=[]
    for folder,dirs,names in os.walk(ROOT):
        rel=Path(folder).relative_to(ROOT)
        dirs[:]=[d for d in dirs if d not in PRUNE and (rel/d).as_posix() not in CACHES]
        for name in names:
            source=Path(folder)/name
            if source.is_symlink() or name.endswith(('.pyc','.log')) or name.startswith('.env') or name in {'.DS_Store','Thumbs.db'}:continue
            path=source.relative_to(ROOT).as_posix();size=source.stat().st_size
            if size>=100*1024**2:raise RuntimeError('GitHub file exceeds 100 MiB; use LFS first: '+path)
            content=source.read_bytes()
            if len(content)<3_000_000:
                try:text=content.decode('utf8')
                except UnicodeError:text=''
                if any(pattern.search(text) for pattern in PATTERNS):raise RuntimeError('Potential secret detected; upload stopped: '+path)
            output=target/path;output.parent.mkdir(parents=True,exist_ok=True);output.write_bytes(content)
            entries.append({'path':path,'bytes':size,'sha256':hashlib.sha256(content).hexdigest()})
    manifest=target.parent/(target.name+'-manifest.json')
    manifest.write_text(json.dumps({'source':str(ROOT),'snapshot':str(target),'files':entries,'excluded_caches':sorted(CACHES),'excluded_directories':sorted(PRUNE)},indent=2),encoding='utf8')
    print(f'SNAPSHOT READY: {target}',flush=True)
    print(f'FILES: {len(entries)}; SIZE: {sum(e["bytes"] for e in entries)/1048576:.1f} MiB',flush=True)
    print(f'MANIFEST: {manifest}',flush=True)
    return target,entries

def credential(device_login=False):
    git=shutil.which('git')
    if not git:raise RuntimeError('Git is not on PATH')
    candidates=[Path(git).resolve().parent.parent/'mingw64/bin/git-credential-manager.exe',Path(os.environ.get('ProgramFiles','C:/Program Files'))/'Git/mingw64/bin/git-credential-manager.exe']
    helper=next((str(p) for p in candidates if p.is_file()),shutil.which('git-credential-manager'))
    if not helper:raise RuntimeError('Git Credential Manager is not available; sign in to GitHub on this computer first.')
    env=os.environ.copy();env['GCM_INTERACTIVE']='Never';env['GIT_TERMINAL_PROMPT']='0'
    result=subprocess.run([helper,'get'],input=f'protocol=https\nhost=github.com\nusername={OWNER}\n\n'.encode(),capture_output=True,env=env,timeout=30)
    fields=dict(line.split('=',1) for line in result.stdout.decode('utf8',errors='replace').splitlines() if '=' in line)
    token=fields.get('password')
    if not token and device_login:
        print('AUTHORIZATION REQUIRED: open the GitHub device URL and enter the code below.',flush=True)
        # A fresh device grant stays in this process; no existing credential vault is read.
        env.update(GCM_INTERACTIVE='Always',GIT_TERMINAL_PROMPT='1',GCM_GUI_PROMPT='0',GCM_GITHUB_AUTHMODES='device',GCM_CREDENTIAL_STORE='none')
        result=subprocess.run([helper,'get'],input=f'protocol=https\nhost=github.com\nusername={OWNER}\n\n'.encode(),stdout=subprocess.PIPE,env=env,timeout=900)
        fields=dict(line.split('=',1) for line in result.stdout.decode('utf8',errors='replace').splitlines() if '=' in line)
        token=fields.get('password')
    if not token:
        raise RuntimeError('GitHub credential access failed. Run this launcher directly in your Windows session. If needed, sign in with Git Credential Manager first. No upload has started.')
    return token

def api(token,method,path,data=None):
    body=None if data is None else json.dumps(data).encode()
    req=urllib.request.Request('https://api.github.com'+path,data=body,method=method,headers={'Accept':'application/vnd.github+json','Authorization':'Bearer '+token,'User-Agent':'Heltec-Private-Upload','X-GitHub-Api-Version':'2022-11-28','Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=30) as response:return json.load(response)

def publish(target,entries,device_login=False):
    token=credential(device_login)
    identity=api(token,'GET','/user')
    if identity['login'].lower()!=OWNER.lower():raise RuntimeError('Signed-in GitHub account does not match '+OWNER)
    endpoint=f'/repos/{OWNER}/{REPO}'
    try:repo=api(token,'GET',endpoint)
    except urllib.error.HTTPError as error:
        if error.code!=404:raise
        repo=api(token,'POST','/user/repos',{'name':REPO,'private':True,'description':'Heltec sensor mesh, cave risk monitoring and air-ground inspection demos','auto_init':False})
    if not repo.get('private'):repo=api(token,'PATCH',endpoint,{'private':True})
    if repo.get('private') is not True or repo.get('visibility')!='private':raise RuntimeError('Private visibility could not be verified; upload stopped.')
    for page in range(1,101):
        collaborators=api(token,'GET',endpoint+f'/collaborators?affiliation=all&per_page=100&page={page}')
        others=[u['login'] for u in collaborators if u['login'].lower()!=OWNER.lower()]
        if others:raise RuntimeError('Repository has existing collaborators. Specify the allowed users before uploading: '+', '.join(others))
        if len(collaborators)<100:break
    else:raise RuntimeError('Could not verify the full collaborator list; upload stopped.')
    print('PRIVATE REPOSITORY VERIFIED: '+repo['html_url'],flush=True)
    branch=repo.get('default_branch') or 'main'
    git=shutil.which('git');env=os.environ.copy()
    # HTTP authorization is passed through the process environment, never argv or files.
    auth=base64.b64encode(('x-access-token:'+token).encode()).decode()
    env.update(GIT_TERMINAL_PROMPT='0',GCM_INTERACTIVE='Never',GIT_CONFIG_COUNT='2',GIT_CONFIG_KEY_0='http.https://github.com/.extraheader',GIT_CONFIG_VALUE_0='AUTHORIZATION: basic '+auth,GIT_CONFIG_KEY_1='credential.helper',GIT_CONFIG_VALUE_1='')
    run([git,'init','-b',branch,str(target)])
    run([git,'-C',str(target),'config','user.name',OWNER])
    run([git,'-C',str(target),'config','user.email',str(identity['id'])+'+'+OWNER+'@users.noreply.github.com'])
    run([git,'-C',str(target),'remote','add','origin',repo['clone_url']])
    branches=api(token,'GET',endpoint+'/branches?per_page=100')
    if branches:
        run([git,'-C',str(target),'fetch','--depth=1','origin',branch],env=env)
        run([git,'-C',str(target),'update-ref','refs/heads/'+branch,'FETCH_HEAD'])
        run([git,'-C',str(target),'read-tree','HEAD'])
        # Replace an old nested-repository pointer with real frontend files.
        result=run([git,'-C',str(target),'ls-files','--stage','--','cave_monitor'],capture_output=True)
        if result.stdout.startswith(b'160000 '):run([git,'-C',str(target),'update-index','--force-remove','cave_monitor'])
    paths=target.parent/(target.name+'-paths.bin');paths.write_bytes(b''.join(e['path'].encode()+b'\0' for e in entries))
    run([git,'-C',str(target),'add','--force','--pathspec-from-file='+str(paths),'--pathspec-file-nul'])
    changes=subprocess.run([git,'-C',str(target),'diff','--cached','--quiet'])
    if changes.returncode==0:print('NO CHANGES: repository already contains this snapshot.',flush=True);return
    run([git,'-C',str(target),'commit','-m','Upload complete sensor mesh and cave monitoring project'])
    print('STARTING PUSH: '+repo['html_url']+' ['+branch+']',flush=True)
    run([git,'-C',str(target),'push','--progress','origin','HEAD:refs/heads/'+branch],env=env)
    print('UPLOAD COMPLETE: '+repo['html_url'],flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--prepare-only',action='store_true');parser.add_argument('--device-login',action='store_true',help='Request GitHub device authorization when saved credentials are unavailable');args=parser.parse_args()
    try:
        snapshot,entries=prepare()
        if not args.prepare_only:publish(snapshot,entries,args.device_login)
    except Exception as error:
        print('ERROR: '+str(error),file=sys.stderr,flush=True);sys.exit(1)
