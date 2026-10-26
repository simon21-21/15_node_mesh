import sys,subprocess,json
from pathlib import Path
sys.path.insert(0,'C:/Users/13308/AppData/Local/Temp/cave-monitor-packages')
import imageio_ffmpeg
p=Path('C:/Users/13308/Desktop/heltec_e290_hf_15node_mesh/cave_monitor/recordings')
ff=imageio_ffmpeg.get_ffmpeg_exe()
subprocess.run([ff,'-hide_banner','-loglevel','error','-y','-i',str(p/'cave-inspection-demo.webm'),'-c:v','libx264','-preset','fast','-crf','24','-pix_fmt','yuv420p','-movflags','+faststart',str(p/'cave_inspection_demo.mp4')],check=True)
for t in [3,11,23,44]:
 subprocess.run([ff,'-hide_banner','-loglevel','error','-y','-ss',str(t),'-i',str(p/'cave_inspection_demo.mp4'),'-frames:v','1',str(p/f'demo-frame-{t}.jpg')],check=True)
print(json.dumps({f.name:f.stat().st_size for f in p.iterdir() if f.is_file()}))
