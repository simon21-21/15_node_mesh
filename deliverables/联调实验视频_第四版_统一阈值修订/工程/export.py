"""一键渲染。默认复用剪好的实拍和现场声，修改原片剪辑点时使用 --renew。"""
from base import *
def run(file,*args,editable=False):
 env=dict(os.environ,EDIT_CHAPTERS='1' if editable else '0',PYTHONIOENCODING='utf-8')
 sp.run([sys.executable,'-B','-u',Path(__file__).parent/(file+'.py'),*args],cwd=BASE,env=env,check=True)
if __name__=='__main__':
 for folder in [QA,CH,SHOTS,FIG,SND]:folder.mkdir(parents=True,exist_ok=True)
 run('samples')
 run('select_demo')
 run('records')
 run('verify_feedback')
 if '--check-only' in sys.argv:
  run('check');sys.exit(0)
 renew='--renew' in sys.argv
 if renew or not all(shot(i).exists() for i in range(len(CUTS))):run('base',*(['--renew'] if renew else []))
 if renew or not (SND/'现场声_全长.wav').exists():run('finish','audio')
 run('render')
 run('finish','join')
 run('render',editable=True)
 run('check')
 run('highlights')
 print('已完成导出及全片核验。',flush=True)

