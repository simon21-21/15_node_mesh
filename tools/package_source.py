"""Create a source-only delivery; keep web runtime assets, never cache/build outputs."""
from __future__ import annotations
import argparse,datetime,hashlib,json,pathlib,re,zipfile

CODE={'.py','.c','.cpp','.cc','.cxx','.h','.hpp','.ino','.js','.mjs','.html','.css','.sh','.cmd','.ps1','.msg','.xml','.mmd'}
SKIP={'.git','.pio','.vscode','__pycache__','node_modules','runtime','recordings','pip-cache','packages','build','devel','install','results','results_v2','models','checkpoints','figures','figures_v2','figures_static','deliverables','outputs','logs','archive'}
ROOT_DOCS={
 'README.md','README_CN.md','CHANGELOG.md','DASHBOARD_CN.md','VISUAL_INSPECTION_CONTROL_CN.md',
 'SENSOR_ADAPTIVE_ACQUISITION_CN.md','LONG_TERM_MODEL_CN.md','NODE_LEARNING_CN.md',
 'HWT_BANDWIDTH_CONTROL_CN.md','UAV_LORA_RECEIVER_CN.md','SNIFFER_NODE_V10.md',
 'VIBRATION_UNITS_V4_CN.md','SENSOR_RATE_PROTOCOL_AUDIT_CN.md','RADIO_PROFILE_V6.md',
 'RF_COMPLIANCE_CN.md','DISPLAY_RS485_V4_NOTES.md','RS485_AUTO_DIRECTION_V5.md',
 'ENVIRONMENT_NODES_V8.md','SGF_DEBUG_V7.md',
}

def select(project):
    chosen={}
    for p in project.rglob('*'):
        if not p.is_file():continue
        rel=p.relative_to(project);parts=rel.parts;name=rel.as_posix();suffix=p.suffix.lower()
        if any(x.startswith('.') or x in SKIP for x in parts):
            if name!='.gitignore':continue
        include=False
        if len(parts)==1:
            include=p.name in ROOT_DOCS or p.name in {'platformio.ini','NODE_MAP.csv','requirements-dashboard.txt','requirements-training.txt','.gitignore'}
        elif parts[0] in {'src','include','tests','tools'}:
            include=suffix in CODE or suffix in {'.json','.md'} or p.name=='CMakeLists.txt' or p.name.lower().startswith(('requirements','license'))
        elif parts[0]=='training':include=p.name.endswith('.example.json')
        elif parts[0]=='research':
            include=suffix in CODE or suffix=='.md' or p.name.lower().startswith(('requirements','license'))
        elif parts[0]=='docs':
            include=(suffix in CODE and suffix!='.html') or p.name.lower().startswith('requirements') or '.template.' in p.name
        elif parts[0]=='cave_monitor':
            if len(parts)==2:include=p.name in {'server.py','start.cmd','README_CN.md','PRESENTATION_CN.md'}
            elif parts[1]=='dist':
                # These are handwritten application modules and final runtime assets.
                include=suffix in {'.js','.mjs','.html','.css','.json','.bin','.jpg','.png','.svg','.txt'} and p.name!='validation.json'
            elif parts[1] in {'scripts','tests'}:
                include=suffix in CODE or (parts[1]=='tests' and suffix=='.json')
            elif name=='cave_monitor/data/Dataset0/README_CN.md':include=True
        if include:chosen[name]=p
    # A final architecture diagram is documentation, not an experiment trace.
    for name in ['docs/deep_model_comparison/figures/01_deep_network.svg']:
        if (project/name).exists():chosen[name]=project/name
    # Preserve embedded images actually used in the selected current guides.
    for name,p in list(chosen.items()):
        if p.suffix.lower()!='.md':continue
        for link in re.findall(r'!\[[^\]]*\]\(([^)]+)\)',p.read_text(encoding='utf-8-sig')):
            link=link.split(' "')[0].strip('<>');candidate=(p.parent/link).resolve()
            if candidate.is_relative_to(project) and candidate.is_file() and candidate.suffix.lower() in {'.svg','.png','.jpg','.webp'}:
                chosen[candidate.relative_to(project).as_posix()]=candidate
    return chosen

GUIDE='''# 15节点项目源码包

本包包含当前磁盘上的最新代码，包括深度时序模型、唯一正常基准与权重保存、无人机病害触发最近节点临时加强监测。

## 目录与内容

| 路径 | 内容 |
|---|---|
| `platformio.ini`、`src/`、`include/` | ESP32节点、网关、N16/N17监听固件；当前参数头文件完整保留 |
| `tools/` | 网页看板、数据集管理、离线训练、视觉联动、ROS/Jetson接收代码 |
| `training/manifest.example.json` | 录制会话训练配置示例，不包含实测或训练数据 |
| `tests/` | 固件宿主测试及Python/前端回归源码 |
| `cave_monitor/` | 三维监控服务、网页、地图资源、脚本及测试 |
| `research/`、`docs/`中的程序 | 研究、绘图与比较实验的源码；运行相关实验需自行提供输入数据 |
| 根目录中文MD | 硬件、采集模型、运行方式与无人机联动说明 |
| `SOURCE_PACKAGE_CONTENTS.json` | 包中文件清单和SHA256 |

`cave_monitor/dist` 是运行网页所需的手写JS/HTML/CSS、Three.js及静态地图文件，虽然名为dist，仍必须保留。其 `assets/Dataset0` 中仅保留默认网页回放必需的轻量JSON，属于随网页分发的静态示例，不是训练数据或现场观测。少量BIN为点云/轨迹资源，不是固件二进制。

## 快速运行

使用Python 3.10或更新版本，先解压整个目录，不要只复制单个Python文件。

```powershell
python -m pip install -r requirements-dashboard.txt
python tools/gateway_dashboard.py --demo
```

浏览器地址 `http://127.0.0.1:8765`。演示模式禁止向硬件发送视觉联动请求。

真实网关和视觉联动：

```powershell
python tools/gateway_dashboard.py --serial-port COM7 --uav-url http://无人机IP:8090
```

将串口和无人机IP替换为实际值。默认固定节点坐标为 `tools/inspection_nodes.json`；应与无人机位姿使用同一坐标系。

洞穴网页：

```powershell
python cave_monitor/server.py --open-browser
```

地址 `http://127.0.0.1:8790`；默认回放数据为合成示例。真实联动的参数、确认和固件更新要求见 [无人机病害联动说明](VISUAL_INSPECTION_CONTROL_CN.md)。

## 固件与训练

在本目录用VS Code/PlatformIO打开 `platformio.ini`，或运行：

```powershell
pio run -e node_distance_1
pio run -e gateway
pio run -e node_uav_sniffer
```

构建工具会在新电脑上重新下载Arduino平台和库；包内没有`.pio`、预编译固件或安装环境。本包不执行自动烧录。

离线训练依赖：

```powershell
python -m pip install -r requirements-training.txt
python tools/train_monitor.py --help
```

按 `training/manifest.example.json` 配置自己的可信录制数据，方法见 [长期模型说明](LONG_TERM_MODEL_CN.md)。保留当前 `include/TrainedMonitor.h`；当前版本返回未部署离线权重的工程回退入口。实验目录下导出的模型权重没有打入本包，NVS中的现场在线权重需由实际设备持有。

## 可执行检查

```powershell
python -m unittest discover -s tests -p "test_*.py"
python -m unittest discover -s cave_monitor/tests -p "test_server*.py"
```

主项目训练测试需安装训练依赖。原生C++与一致性测试还需宿主C++编译器（可通过`CXX`指定）；没有编译器时部分测试会跳过。

洞穴完整Dataset0原始数据校验、历史哈希校验以及研究报告复现实验依赖本包明确排除的大型数据，不能直接据此声称全部离线实验可复现。相关源码保留，输入需另行提供；网页的默认轻量回放仍可运行。

## 已排除的内容与外部依赖

- `.git`、`.vscode`、`.pio`、缓存、备份、旧同事代码副本、虚拟环境。
- 真实录制`data/`、大型Dataset0源数据、历史实验模型权重、CSV轨迹、结果统计、日志、验证输出和中间图表。
- PDF/DOCX报告、视频录制、交付归档、已有ZIP、编译文件与机器安装产物。
- Jetson视觉模型工程原本就未在当前项目中完整提供：`infer.py`、`model_manager.py`、TensorRT引擎及配置仍需补齐；ROS、相机和飞控也需对应设备环境。详见 [无人机接收说明](UAV_LORA_RECEIVER_CN.md)。

现有MD中指向历史报告、完整录制、验证日志或实验结果的链接在源码包里可能不可用，这些材料没有随包分发；以本文件列出的启动入口为准。主项目原文件没有因打包而被改写。
'''

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--project',type=pathlib.Path,default=pathlib.Path(__file__).resolve().parents[1]);parser.add_argument('--output',type=pathlib.Path)
    args=parser.parse_args();project=args.project.resolve()
    stamp=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime('%Y%m%d_%H%M%S')
    output=args.output or project/'packages'/f'heltec_e290_hf_15node_mesh_source_{stamp}.zip'
    output=output.resolve();output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists():raise FileExistsError(output)
    files=select(project);top='heltec_e290_hf_15node_mesh_source'
    payload={name:p.read_bytes() for name,p in files.items()}
    payload['CODE_PACKAGE_README_CN.md']=GUIDE.encode('utf-8')
    payload['tools/package_source.py']=pathlib.Path(__file__).read_bytes()
    records=[]
    with zipfile.ZipFile(output,'x',zipfile.ZIP_DEFLATED,compresslevel=7) as archive:
        for name,data in sorted(payload.items()):
            archive.writestr(top+'/'+name,data)
            records.append({'file':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
        archive.writestr(top+'/SOURCE_PACKAGE_CONTENTS.json',json.dumps({'created_at':stamp,'files':records},ensure_ascii=False,indent=2))
    with zipfile.ZipFile(output) as archive:
        assert archive.testzip() is None
        for name in archive.namelist():
            parts=pathlib.PurePosixPath(name).parts
            assert not any(p in {'.pio','.git','__pycache__','.vscode','node_modules','runtime','recordings'} or 'backup_' in p for p in parts),name
            assert pathlib.PurePosixPath(name).suffix.lower() not in {'.log','.pyc','.elf','.o','.a','.zip','.pdf','.docx','.pt','.pth','.engine','.mp4','.gz'},name
    info={'archive':str(output),'root':top,'entries':len(records)+1,'source_file_count':len(files),'uncompressed_bytes':sum(r['bytes'] for r in records),'archive_bytes':output.stat().st_size,'sha256':hashlib.sha256(output.read_bytes()).hexdigest()}
    print(json.dumps(info,ensure_ascii=False,indent=2))
    return info

if __name__=='__main__':main()
