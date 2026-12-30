from fractions import Fraction as F
import pytest
from chomp.semantic_media_acquisition import AcquisitionSpec,ShowInfoClock,checked_frame,nvdec_command,witness_index_from_acquisition
SRC='sha256:'+'a'*64
META={'video_stream_index':0,'origin_us':0,'video_time_base':[1,24000]}

def test_spec():
    assert AcquisitionSpec(6001).targets==(0,2000,4000,6000)
    for kwargs in ({'end_ms':0},{'end_ms':4000,'backend':'auto'},{'end_ms':4000,'max_frames':1},{'end_ms':5000,'allow_cpu_fallback':True}):
        with pytest.raises(ValueError):AcquisitionSpec(**kwargs)

def test_exact_pts_grid():
    s=AcquisitionSpec(6000)
    a,pt=checked_frame(SRC,META,s,1,48048,F(1,24000),F(0))
    assert pt==F(2002) and a['canonical_ms']==[2002,1]
    with pytest.raises(ValueError):checked_frame(SRC,META,s,1,47999,F(1,24000))
    with pytest.raises(ValueError):checked_frame(SRC,META,s,1,48000,F(1,1000))
    with pytest.raises(ValueError):checked_frame(SRC,META,s,1,48000,F(1,24000),F(2000))

def test_showinfo_strict():
    p=ShowInfoClock();p.feed('[Parsed_showinfo_4] config in time_base: 1/24000, frame_rate: 24000/1001\n')
    p.feed('[Parsed_showinfo_4] n: 0 pts: 0 pts_');assert p.get(0) is None
    p.feed('time:0 fmt:nv12\n');assert p.get(0)==(0,F(1,24000))
    with pytest.raises(ValueError):p.feed('[Parsed_showinfo_4] n: 2 pts: 48048 pts_time:2.002\n')

def test_nvdec_graph():
    cmd=nvdec_command('ffmpeg','source.mp4',AcquisitionSpec(120000,backend='nvdec'))
    vf=cmd[cmd.index('-vf')+1]
    assert vf.index('select=')<vf.index('scale_cuda')<vf.index('hwdownload')<vf.index('showinfo')
    assert cmd[cmd.index('-frames:v')+1]=='60' and cmd[cmd.index('-fps_mode')+1]=='passthrough'
    assert '-copyts' in cmd and 'h264_cuvid' in cmd and '-r' not in cmd
    with pytest.raises(ValueError):nvdec_command('ffmpeg','source.mp4',AcquisitionSpec(2000))

def test_partial_never_index(tmp_path):
    with pytest.raises(ValueError):witness_index_from_acquisition(tmp_path)


def test_asr_chunk_partial_receipt(tmp_path):
    from chomp.semantic_media_acquisition import capture_asr
    spec=AcquisitionSpec(300001)
    meta={**META,'audio_stream_index':1,'audio_stream_ordinal':0}
    def decode(source,a,b,**kw):
        if a:raise InterruptedError('deliberate second chunk cancellation')
        return bytes((b-a)*32)
    def transcribe(pcm,**kw):return [{'start_ms':0,'end_ms':100,'text':'test'}]
    with pytest.raises(InterruptedError):
        capture_asr('dummy',SRC,meta,spec,tmp_path,lambda:None,decode,transcribe,{'test':True})
    import json
    row=json.loads((tmp_path/'asr-000000000.json').read_text(encoding='utf8'))
    assert row['scope_ms']==[0,300000] and row['rows'][0]['text']=='test'
    assert not (tmp_path/'asr-000300000.json').exists()
    with pytest.raises(ValueError):witness_index_from_acquisition(tmp_path)

def test_complete_gate_verified_frame_and_chunk(tmp_path):
    import json
    from chomp.artifacts import digest_file,write_json
    spec=AcquisitionSpec(1000)
    meta={**META,'audio_stream_index':1,'audio_stream_ordinal':0}
    obs,_=checked_frame(SRC,meta,spec,0,0,F(1,24000))
    im=tmp_path/'F00001.jpg';im.write_bytes(b'test bytes only not media')
    chunk=tmp_path/'asr.json'
    write_json(chunk,{'scope_ms':[0,1000],'source_id':SRC,'audio_stream_index':1,'audio_stream_ordinal':0,
                     'pcm_samples':16000,'rows':[{'id':'T00001','start_ms':1,'end_ms':200,'text':'test'}]})
    manifest={'schema':'chomp-semantic-media-complete/1','source_id':SRC,'scope_ms':[0,1000],'metadata':meta,'spec':spec.as_dict(),
       'source_unchanged':True,'asr_status':'complete_estimated','frames':[{'id':'F00001',**obs,'image_file':str(im),'image_sha256':digest_file(im)}],
       'asr_chunks':[{'file':str(chunk),'sha256':digest_file(chunk),'scope_ms':[0,1000]}]}
    write_json(tmp_path/'complete.json',manifest)
    idx=witness_index_from_acquisition(tmp_path);assert len(idx.rows)==2
    manifest['visual']={'backend_actual':'nvdec','semantic_equivalence':'not_verified'}
    write_json(tmp_path/'complete.json',manifest)
    with pytest.raises(ValueError):witness_index_from_acquisition(tmp_path)
    assert len(witness_index_from_acquisition(tmp_path,research_allow_unverified_nvdec=True).rows)==2
    im.write_bytes(b'changed')
    with pytest.raises(ValueError):witness_index_from_acquisition(tmp_path,research_allow_unverified_nvdec=True)


def test_native_distinct_graph_and_checksum():
    import zlib
    from chomp.semantic_media_acquisition import native_frame_checksum
    s=AcquisitionSpec(120000,backend='nvdec_native')
    cmd=nvdec_command('ffmpeg','source.mp4',s);vf=cmd[cmd.index('-vf')+1]
    assert 'scale_cuda' not in vf and vf.index('select=')<vf.index('hwdownload')<vf.index('showinfo')
    assert cmd[cmd.index('-pix_fmt')+1]=='nv12'
    native=bytes(3840*2160*3//2);sum_hex=f'{zlib.adler32(native,0)&0xffffffff:08X}'
    parser=ShowInfoClock();parser.feed('[Parsed_showinfo_3] config in time_base: 1/24000, frame_rate: 24000/1001\n')
    parser.feed(f'[Parsed_showinfo_3] n: 0 pts: 0 pts_time:0 fmt:nv12 cl:left sar:1/1 s:3840x2160 i:P checksum:{sum_hex}\n')
    parser.feed('[Parsed_showinfo_3] color_range:tv color_space:bt709 color_primaries:bt709 color_trc:bt709\n')
    assert native_frame_checksum(parser,0,native,{'width':3840,'height':2160})==sum_hex
    with pytest.raises(ValueError):native_frame_checksum(parser,0,native,{'width':1280,'height':720})
    changed=bytearray(native);changed[-1]=1
    with pytest.raises(ValueError):native_frame_checksum(parser,0,changed,{'width':3840,'height':2160})
