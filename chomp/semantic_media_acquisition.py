'''Opt-in semantic search acquisition. No production selector dependency.

Current contract: from-zero, origin-zero, 8-bit H264 16:9 source; 2s grid.
No claim of continuous visual/audio observation or exact ASR word timing.
'''
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import zlib

from .artifacts import digest_file, write_json
from .evidence_clock import native_sample
from .semantic_retrieval import Witness, WitnessIndex, canonical

FRAME_BYTES=640*360*3
FLOOR=8*1024**3
GRID_MS=2000
MAX_SCOPE_MS=4*60*60*1000

@dataclass(frozen=True)
class AcquisitionSpec:
    end_ms:int
    backend:str='cpu'
    audio_stream:int=0
    allow_cpu_fallback:bool=False
    timeout_seconds:int=1200
    max_artifact_bytes:int=250*1024**2
    max_frames:int=7200

    def __post_init__(self):
        if type(self.end_ms) is not int or not 1<=self.end_ms<=MAX_SCOPE_MS:
            raise ValueError('Invalid from-zero scope')
        if self.backend not in ('cpu','nvdec','nvdec_native') or type(self.allow_cpu_fallback) is not bool:
            raise ValueError('Explicit backend required')
        if self.allow_cpu_fallback and self.backend not in ('nvdec','nvdec_native'):
            raise ValueError('Fallback only applies to explicitly requested NVDEC')
        if type(self.audio_stream) is not int or self.audio_stream<0:
            raise ValueError('Invalid selected audio ordinal')
        if type(self.timeout_seconds) is not int or not 1<=self.timeout_seconds<=7200:
            raise ValueError('Invalid deadline')
        if type(self.max_artifact_bytes) is not int or not 1024**2<=self.max_artifact_bytes<=1024**3:
            raise ValueError('Invalid storage cap')
        if type(self.max_frames) is not int or not 1<=self.max_frames<=7200 or len(self.targets)>self.max_frames:
            raise ValueError('Frame budget exceeded')

    @property
    def targets(self):
        return tuple(range(0,self.end_ms,GRID_MS))

    def as_dict(self):
        return {'scope_ms':[0,self.end_ms],'step_ms':GRID_MS,'backend_requested':self.backend,'audio_stream_ordinal':self.audio_stream,
                'allow_cpu_fallback':self.allow_cpu_fallback,'timeout_seconds':self.timeout_seconds,
                'max_artifact_bytes':self.max_artifact_bytes,'max_frames':self.max_frames}


def check_budget(root,spec,deadline,cancel=None):
    if cancel is not None and cancel():raise InterruptedError('Acquisition cancelled')
    if time.monotonic()>=deadline:raise TimeoutError('Acquisition deadline')
    if shutil.disk_usage(root).free<FLOOR:raise OSError('Disk reserve reached')
    if sum(p.stat().st_size for p in root.rglob('*') if p.is_file())>=spec.max_artifact_bytes:
        raise OSError('Acquisition artifact limit')


def content_identity(source,check):
    before=source.stat()
    h=sha256()
    with source.open('rb') as f:
        while chunk:=f.read(8*1024**2):
            h.update(chunk)
            check()
    after=source.stat()
    if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):
        raise ValueError('Source changed during hash')
    return 'sha256:'+h.hexdigest()


def probe_contract(source,spec):
    import av
    with av.open(str(source)) as c:
        if c.start_time!=0 or c.duration is None or spec.end_ms>c.duration//1000:
            raise ValueError('Only known origin-zero, fully contained source scope supported')
        if not c.streams.video or spec.audio_stream>=len(c.streams.audio):
            raise ValueError('Missing selected streams')
        st=c.streams.video[0];at=c.streams.audio[spec.audio_stream]
        cc=st.codec_context;fmt=cc.format.name if cc.format else None
        if cc.name!='h264' or fmt not in ('yuv420p','nv12') or st.width*9!=st.height*16 or not st.time_base:
            raise ValueError('Only confirmed 8-bit H264 16:9 source contract supported')
        if st.index!=0:
            raise ValueError('Validated video container stream index 0 required')
        return {'origin_us':0,'duration_ms':c.duration//1000,'video_stream_index':st.index,
                'video_time_base':[st.time_base.numerator,st.time_base.denominator],'width':st.width,'height':st.height,
                'codec':cc.name,'pixel_format':fmt,'audio_stream_ordinal':spec.audio_stream,'audio_stream_index':at.index,
                'audio_time_base':str(at.time_base)}


def checked_frame(source_id,meta,spec,ordinal,pts,tb,previous=None):
    if type(ordinal) is not int or not 0<=ordinal<len(spec.targets) or type(pts) is not int or tb!=Fraction(*meta['video_time_base']):
        raise ValueError('Invalid frame ordinal or source timebase')
    obs=native_sample(source_id,meta['video_stream_index'],meta['origin_us'],pts,tb,[spec.targets[ordinal]])
    at=Fraction(*obs['canonical_ms']);target=spec.targets[ordinal]
    if not target<=at<min(target+100,spec.end_ms) or (previous is not None and at<=previous):
        raise ValueError('Missing/regressed/out-of-scope grid PTS')
    return obs,at


def append_journal(path,value):
    # A line is usable only when fully written; never promote a partial journal.
    with path.open('a',encoding='utf8') as f:
        f.write(canonical(value).decode()+'\n')
        f.flush();os.fsync(f.fileno())


def save_frame(folder,ordinal,im,obs):
    import cv2
    file=folder/f'F{ordinal+1:05}.jpg'
    if file.exists() or im.shape!=(360,640,3) or im.dtype.name!='uint8':
        raise ValueError('Unexpected frame payload')
    if not cv2.imwrite(str(file),im,[cv2.IMWRITE_JPEG_QUALITY,90]):
        raise OSError('JPEG write failed')
    return {'id':file.stem,**obs,'image_file':str(file),'image_sha256':digest_file(file),
            'raw_bgr_sha256':sha256(im.tobytes()).hexdigest(),'dimensions':[640,360]}


class ShowInfoClock:
    '''Parse only completed selected-frame showinfo lines, with strict ordinal continuity.'''
    pattern=re.compile(r'\bn:\s*(\d+)\s+pts:\s*(-?\d+)\s+pts_time:')
    timebase=re.compile(r'config in time_base:\s*(\d+/\d+)')
    def __init__(self):
        self.tb=None;self.rows=[];self.pending='';self.frame_lines={};self.color_lines={}
    def feed(self,text):
        self.pending+=text
        lines=self.pending.split('\n');self.pending=lines.pop()
        for line in lines:
            if 'Parsed_showinfo' not in line:continue
            m=self.timebase.search(line)
            if m:
                val=Fraction(m.group(1))
                if self.tb is not None and self.tb!=val:raise ValueError('Showinfo clock changed')
                self.tb=val
            m=self.pattern.search(line)
            if m:
                if self.tb is None or int(m.group(1))!=len(self.rows):raise ValueError('Showinfo ordinal drift')
                ordinal=int(m.group(1));self.rows.append((int(m.group(2)),self.tb));self.frame_lines[ordinal]=line
            if 'color_range:' in line and self.rows:self.color_lines[len(self.rows)-1]=line
    def get(self,ordinal):
        return self.rows[ordinal] if ordinal<len(self.rows) else None


def nvdec_command(exe,source,spec):
    if spec.backend not in ('nvdec','nvdec_native'):raise ValueError('Explicit NVDEC required')
    vf="select='isnan(prev_selected_t)+gte(t,2*(floor(prev_selected_t/2)+1))',scale_cuda=w=640:h=360:format=nv12:interp_algo=bilinear,hwdownload,format=nv12,showinfo,format=bgr24"
    pixfmt='bgr24'
    if spec.backend=='nvdec_native':
        vf="select='isnan(prev_selected_t)+gte(t,2*(floor(prev_selected_t/2)+1))',hwdownload,format=nv12,showinfo"
        pixfmt='nv12'
    return [str(exe),'-hide_banner','-loglevel','verbose','-nostdin','-copyts','-hwaccel','cuda','-hwaccel_output_format','cuda',
            '-c:v','h264_cuvid','-threads','4','-t',f'{spec.end_ms/1000:.3f}','-i',str(source),'-map','0:v:0',
            '-an','-sn','-dn','-vf',vf,'-frames:v',str(len(spec.targets)),'-fps_mode','passthrough','-pix_fmt',pixfmt,
            '-c:v','rawvideo','-f','rawvideo','pipe:1']


def cpu_frames(source,source_id,meta,spec,folder,check):
    import av
    rows=[];previous=None;decoded=0
    with av.open(str(source)) as c:
        st=c.streams.video[0];st.thread_type='AUTO';st.codec_context.thread_count=4
        for f in c.decode(st):
            decoded+=1
            if decoded%32==0:check()
            if f.pts is None or f.time_base is None or (previous is not None and Fraction(f.pts)*f.time_base*1000<=previous):
                raise ValueError('Native PTS missing or regressed')
            pt=Fraction(f.pts)*f.time_base*1000;previous=pt
            if pt<spec.targets[len(rows)]:continue
            obs,_=checked_frame(source_id,meta,spec,len(rows),int(f.pts),Fraction(f.time_base),Fraction(*rows[-1]['canonical_ms']) if rows else None)
            if f.format.name not in ('yuv420p','nv12') or f.width!=meta['width'] or f.height!=meta['height']:
                raise ValueError('Decoded source format changed')
            im=f.reformat(width=640,height=360,format='bgr24').to_ndarray()
            row=save_frame(folder,len(rows),im,obs);append_journal(folder/'frames.jsonl',row);rows.append(row);check()
            if len(rows)==len(spec.targets):break
    if len(rows)!=len(spec.targets):raise ValueError('Incomplete CPU grid')
    return rows,{'backend_actual':'cpu','decoded_frames':decoded,'frame_count':len(rows)}


def _pipe_reader(pipe,out,stop,frame_bytes=FRAME_BYTES,ack=None):
    def put(v):
        while not stop.is_set():
            try:out.put(v,timeout=.1);return
            except queue.Full:pass
    try:
        while not stop.is_set():
            block=bytearray()
            while len(block)<frame_bytes:
                part=pipe.read(frame_bytes-len(block))
                if not part:break
                block.extend(part)
            if not block:put(None);return
            if len(block)!=frame_bytes:put(ValueError('Truncated raw frame'));return
            put(block)
            if ack is not None:
                while not stop.is_set() and not ack.wait(timeout=.1):pass
                ack.clear()
    except Exception as exc:put(exc)


def native_frame_checksum(clock,ordinal,data,meta):
    # R77 exact tested native contract only; no chroma-location reconstruction claim.
    w,h=meta['width'],meta['height']
    if (w,h)!=(3840,2160) or len(data)!=w*h*3//2:raise ValueError('Native NVDEC restricted to tested 3840x2160 layout')
    line=clock.frame_lines.get(ordinal,'');color=clock.color_lines.get(ordinal,'')
    if not all(tag in line for tag in ('fmt:nv12','cl:left','sar:1/1','s:3840x2160','i:P')):
        raise ValueError('Native selected layout metadata mismatch')
    if not all(tag in color for tag in ('color_range:tv','color_space:bt709','color_primaries:bt709','color_trc:bt709')):
        raise ValueError('Native selected color metadata mismatch')
    m=re.search(r'\bchecksum:([A-Fa-f0-9]+)',line)
    checksum=zlib.adler32(data,0)&0xffffffff
    if not m or int(m.group(1),16)!=checksum:raise ValueError('Native NV12 frame checksum mismatch')
    return f'{checksum:08X}'


def native_bgr(data,meta):
    # Same tested R77 deinterleave and CPU reformat. PyAV does not expose chroma-location setter.
    import av,numpy as np
    w,h=meta['width'],meta['height'];y=w*h
    raw=np.frombuffer(data,dtype=np.uint8);planar=np.empty(y*3//2,dtype=np.uint8)
    planar[:y]=raw[:y];planar[y:y+y//4]=raw[y::2];planar[y+y//4:]=raw[y+1::2]
    frame=av.VideoFrame.from_ndarray(planar.reshape(h*3//2,w),format='yuv420p')
    frame.colorspace=1;frame.color_range=1;frame.color_trc=1;frame.color_primaries=1
    return frame.reformat(width=640,height=360,format='bgr24').to_ndarray()


def gpu_frames(source,source_id,meta,spec,folder,check,ffmpeg):
    import numpy as np
    exe=Path(ffmpeg).resolve(strict=True);args=nvdec_command(exe,source,spec)
    log=folder/'ffmpeg-stderr.log';q=queue.Queue(maxsize=1);stop=threading.Event()
    native=spec.backend=='nvdec_native'
    if native and (meta['width'],meta['height'])!=(3840,2160):raise ValueError('Native NVDEC restricted to R77-tested 3840x2160 layout')
    frame_bytes=meta['width']*meta['height']*3//2 if native else FRAME_BYTES
    ack=threading.Event() if native else None
    rows=[];clock=ShowInfoClock();previous=None
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)|getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)
    with log.open('xb') as err:
        proc=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=err,stdin=subprocess.DEVNULL,creationflags=flags)
        thread=threading.Thread(target=_pipe_reader,args=(proc.stdout,q,stop,frame_bytes,ack),daemon=True);thread.start()
        try:
            with log.open('rb') as reader:
                def drain():clock.feed(reader.read().decode('utf8','replace'))
                while True:
                    check()
                    try:data=q.get(timeout=.1)
                    except queue.Empty:
                        drain();continue
                    if data is None:break
                    if isinstance(data,Exception):raise data
                    if len(rows)>=len(spec.targets):raise ValueError('Extra raw frame')
                    # showinfo is upstream of the raw output; wait only within the same deadline.
                    while clock.get(len(rows)) is None or (native and len(rows) not in clock.color_lines):
                        check();drain()
                        if proc.poll() is not None and (clock.get(len(rows)) is None or (native and len(rows) not in clock.color_lines)):
                            raise ValueError('Raw frame missing timestamp')
                        if clock.get(len(rows)) is None or (native and len(rows) not in clock.color_lines):time.sleep(.02)
                    pts,tb=clock.get(len(rows));obs,previous=checked_frame(source_id,meta,spec,len(rows),pts,tb,previous)
                    if native:
                        checksum=native_frame_checksum(clock,len(rows),data,meta);im=native_bgr(data,meta)
                    else:im=np.frombuffer(data,dtype=np.uint8).reshape(360,640,3)
                    row=save_frame(folder,len(rows),im,obs)
                    if native:row.update(native_nv12_adler32=checksum,transform='native_nv12_deinterleave_cpu_reformat_R77')
                    append_journal(folder/'frames.jsonl',row);rows.append(row)
                    if native:
                        del data,im
                        ack.set()
                while proc.poll() is None:check();time.sleep(.02)
                drain()
            if proc.returncode!=0:raise RuntimeError('Explicit NVDEC graph failed; see stderr')
            text=log.read_text(encoding='utf8',errors='replace')
            if len(rows)!=len(spec.targets) or len(clock.rows)!=len(rows) or 'h264_cuvid' not in text or 'pixfmt:cuda' not in text:
                raise ValueError('Unverified NVDEC hardware/PTS completion')
        finally:
            stop.set()
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
            thread.join(timeout=2)
            proc.stdout.close()
    return rows,{'backend_actual':spec.backend,'frame_count':len(rows),'decoded_frames':None,'raw_transfer_bytes':len(rows)*frame_bytes,
                 'ffmpeg_sha256':digest_file(exe),'command':args,'cuda_surface_log_verified':True,'device_utilization_not_measured':True,'semantic_equivalence':'not_verified_R77_R78_native_gate_failed' if native else 'not_verified_R75_scaled_gate_failed'}


def capture_asr(source,source_id,meta,spec,folder,check,decode,transcribe,identity):
    '''Caller provides actual selected-track PCM decoder/ASR; chunk receipts immutable.'''
    chunks=[];speech=[]
    for lo in range(0,spec.end_ms,300000):
        hi=min(lo+300000,spec.end_ms);check()
        pcm=decode(source,lo,hi,audio_stream=spec.audio_stream)
        if not isinstance(pcm,bytes) or len(pcm)!=(hi-lo)*32:raise ValueError('PCM length')
        emitted=transcribe(pcm,start_ms=lo,words=True);rows=[];unknown=[]
        for s in emitted:
            a,b=s['start_ms'],s['end_ms']
            if type(a) is not int or type(b) is not int or not lo<=a<b<=hi or not isinstance(s.get('text'),str) or not s['text'].strip():
                unknown.append({'start_ms':a,'end_ms':b,'reason':'invalid_or_uncontained_estimate'});continue
            row={'id':f'T{len(speech)+len(rows)+1:05}','start_ms':a,'end_ms':b,'text':s['text'],'words':s.get('words',[])}
            rows.append(row)
        chunk={'schema':'chomp-semantic-asr-chunk/1','source_id':source_id,'scope_ms':[lo,hi],'audio_stream_ordinal':spec.audio_stream,
               'audio_stream_index':meta['audio_stream_index'],'pcm_samples':len(pcm)//2,'pcm_sha256':sha256(pcm).hexdigest(),
               'encoder_identity':identity,'timing':'estimated; native PCM/word alignment unverified',
               'rows':rows,'unknown':unknown,'between_segments':'unknown_not_silence'}
        file=folder/f'asr-{lo:09}.json';write_json(file,chunk,exclusive=True)
        chunks.append({'file':str(file),'sha256':digest_file(file),'scope_ms':[lo,hi]});speech.extend(rows);check()
    return chunks


def acquire(source,output,spec,*,cancel=None,ffmpeg=None,asr=None):
    '''Explicit operation. Failed/cancelled attempts keep journals, never complete artifacts.'''
    source=Path(source).resolve(strict=True);root=Path(output).resolve()
    if root.exists():raise FileExistsError(root)
    root.mkdir(parents=True)
    deadline=time.monotonic()+spec.timeout_seconds
    check=lambda:check_budget(root,spec,deadline,cancel)
    source_id=None;attempts=[];result=None;rows=[];chunks=[]
    try:
        source_id=content_identity(source,check);meta=probe_contract(source,spec)
        write_json(root/'predeclared.json',{'schema':'chomp-semantic-media/1','source_path':str(source),'source_id':source_id,
                                            'metadata':meta,'spec':spec.as_dict()},exclusive=True)
        for backend in ([spec.backend,'cpu'] if spec.allow_cpu_fallback else [spec.backend]):
            check();folder=root/backend;folder.mkdir()
            try:
                if backend in ('nvdec','nvdec_native'):
                    exe=ffmpeg or shutil.which('ffmpeg')
                    if not exe:raise FileNotFoundError('FFmpeg unavailable')
                    rows,result=gpu_frames(source,source_id,meta,spec,folder,check,exe)
                else:rows,result=cpu_frames(source,source_id,meta,spec,folder,check)
                attempts.append({'backend':backend,'status':'complete'});break
            except InterruptedError:raise
            except (OSError,ValueError,RuntimeError) as exc:
                attempts.append({'backend':backend,'status':'failed','error':str(exc)})
                write_json(folder/'failed.json',attempts[-1],exclusive=True)
                if backend=='cpu' or not spec.allow_cpu_fallback or isinstance(exc,TimeoutError):raise
        if result is None:raise ValueError('No complete visual acquisition')
        if asr is not None:
            chunks=capture_asr(source,source_id,meta,spec,root,check,*asr)
        if content_identity(source,check)!=source_id:raise ValueError('Source changed')
        manifest={'schema':'chomp-semantic-media-complete/1','source_id':source_id,'source_path':str(source),'scope_ms':[0,spec.end_ms],
                  'metadata':meta,'spec':spec.as_dict(),'attempts':attempts,'visual':result,'frames':rows,
                  'asr_chunks':chunks,'asr_status':'complete_estimated' if asr is not None else 'not_requested',
                  'source_unchanged':True,'coverage':'sampled_points_only'}
        write_json(root/'complete.json',manifest,exclusive=True);return manifest
    except BaseException as exc:
        write_json(root/'terminal-partial.json',{'status':'partial','source_id':source_id,'attempts':attempts,
              'error_type':type(exc).__name__,'error':str(exc),'complete':False},exclusive=True)
        raise


def witness_index_from_acquisition(output,*,require_asr=True,research_allow_unverified_nvdec=False):
    root=Path(output).resolve()
    path=root/'complete.json'
    if not path.is_file() or (root/'terminal-partial.json').exists():raise ValueError('Incomplete acquisition')
    m=json.loads(path.read_text(encoding='utf8'));spec=m['spec'];meta=m['metadata'];source_id=m['source_id'];scope=tuple(m['scope_ms'])
    if m['schema']!='chomp-semantic-media-complete/1' or not m['source_unchanged'] or (require_asr and m['asr_status']!='complete_estimated'):
        raise ValueError('Unverified acquisition')
    if m.get('visual',{}).get('backend_actual') in ('nvdec','nvdec_native') and not research_allow_unverified_nvdec:
        raise ValueError('NVDEC semantic equivalence unverified; explicit research-only opt-in required')
    check_spec=AcquisitionSpec(scope[1],max_frames=spec['max_frames'])
    if len(m['frames'])!=len(check_spec.targets):raise ValueError('Incomplete frames')
    rows=[];prev=None
    for i,f in enumerate(m['frames']):
        obs,at=checked_frame(source_id,meta,check_spec,i,f['pts'],Fraction(*f['time_base']),prev);prev=at
        if any(f[k]!=v for k,v in obs.items()):raise ValueError('Frame identity mismatch')
        image=Path(f['image_file']).resolve()
        if not image.is_relative_to(root) or digest_file(image)!=f['image_sha256']:raise ValueError('Image hash/path mismatch')
        rows.append(Witness(f['id'],'visual',at,at,canonical({'image_sha256':f['image_sha256'],'file':str(image),
            'pts':f['pts'],'time_base':f['time_base'],'origin_us':meta['origin_us'],'stream_index':meta['video_stream_index'],
            'provenance':'acquisition_jpeg','acquisition_backend':m.get('visual',{}).get('backend_actual'),'semantic_equivalence':m.get('visual',{}).get('semantic_equivalence'),'observation_id':f['observation_id']}).decode()))
    expected=0
    for link in m['asr_chunks']:
        file=Path(link['file']).resolve()
        if not file.is_relative_to(root) or digest_file(file)!=link['sha256']:raise ValueError('ASR file drift')
        c=json.loads(file.read_text(encoding='utf8'));a,b=c['scope_ms']
        if a!=expected or b!=min(a+300000,scope[1]) or c['source_id']!=source_id or c['audio_stream_index']!=meta['audio_stream_index'] or c['audio_stream_ordinal']!=meta['audio_stream_ordinal'] or c['pcm_samples']!=(b-a)*16:
            raise ValueError('ASR coverage/source mismatch')
        expected=b
        for s in c['rows']:
            if not a<=s['start_ms']<s['end_ms']<=b:raise ValueError('Invalid ASR span')
            rows.append(Witness(s['id'],'speech',Fraction(s['start_ms']),Fraction(s['end_ms']),canonical({'text':s['text'],
                  'provenance':'estimated_asr','chunk_sha256':link['sha256'],'audio_stream_index':c['audio_stream_index']}).decode()))
    if require_asr and expected!=scope[1]:raise ValueError('Incomplete speech acquisition')
    return WitnessIndex(source_id,scope,tuple(sorted(rows,key=lambda r:(r.start,r.end,r.id))))
