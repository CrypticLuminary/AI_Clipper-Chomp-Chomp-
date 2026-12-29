"""Constrained fit of two tied vocabulary rows, only for the pinned Qwen3-VL 4B GGUF.

Run with python -m tools.tune_story EXAMPLES.json OUTDIR LLAMA_SERVER. Inputs are
{"train":[[complete,alternative,...],...],"test":[...]} grouped by event.
The original model is never opened for writing. Each output is experimental.
"""
from contextlib import contextmanager
import ctypes as ct
from hashlib import sha256
import json
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
import time

import numpy as np
from chomp.local_runtime import PAIRS, ROOT, verify
from chomp.story_provider import LocalDirector

DIM = 2560
ROW = 210 * (DIM // 256)
PROMPT = ("<|im_start|>user\nDoes this stream excerpt tell a standalone story with a clear setup, "
          "change, and payoff? Answer Yes or No.\n{}\n<|im_end|>\n<|im_start|>assistant\n")


@contextmanager
def encoder(server, model, out):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    client = LocalDirector(port)
    with (out/"fit.log").open("wb") as log:
        args = [str(server), "-m", str(model), "--host", "127.0.0.1", "--port", str(port),
                "--embedding", "--pooling", "last", "-c", "4096", "-b", "2048", "-ub", "2048",
                "-t", "4", "-np", "1", "--no-webui", "--no-warmup"]
        p = subprocess.Popen(args, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                             creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        try:
            for _ in range(180):
                if p.poll() is not None:
                    raise RuntimeError("Embedding runtime exited. See fit.log")
                try:
                    if client.request("/health", 2)["status"] == "ok":
                        break
                except OSError:
                    time.sleep(.5)
            else:
                raise TimeoutError("Embedding runtime did not load")
            yield client
        finally:
            if p.poll() is None:
                p.terminate()
            p.wait(timeout=10)


def tensor_offset(model):
    # Only used after a byte-for-byte SHA match. Validate shape, type, offsets and array count.
    with model.open("rb") as f:
        head = f.read(6500000)
    n, = struct.unpack_from("<Q", head, 8)
    at = head.index(struct.pack("<Q",18)+b"output_norm.weight")
    offset = None
    for _ in range(n):
        length, = struct.unpack_from("<Q",head,at)
        name = head[at+8:at+8+length]
        at += 8+length
        ndim, = struct.unpack_from("<I",head,at)
        dims = struct.unpack_from("<"+"Q"*ndim,head,at+4)
        dtype, idx = struct.unpack_from("<IQ",head,at+4+ndim*8)
        if name == b"token_embd.weight" and dims == (DIM,151936) and dtype == 14:
            offset = idx
        at += 16+8*ndim
    if offset is None:
        raise ValueError("Unexpected GGUF")
    return (at+31)//32*32 + offset


class Codec:
    def __init__(self, server):
        self.lib = ct.CDLL(str(server.resolve().with_name("ggml-base.dll")))
        self.lib.dequantize_row_q6_K.argtypes = [ct.c_void_p,ct.c_void_p,ct.c_int64]
        self.lib.dequantize_row_q6_K.restype = None
        self.lib.ggml_quantize_chunk.argtypes = [ct.c_int,ct.c_void_p,ct.c_void_p,
                                                ct.c_int64,ct.c_int64,ct.c_int64,ct.c_void_p]
        self.lib.ggml_quantize_chunk.restype = ct.c_size_t

    def unpack(self, data):
        if len(data) != ROW:
            raise ValueError("Wrong row size")
        x = np.empty(DIM,dtype=np.float32)
        self.lib.dequantize_row_q6_K(data,x.ctypes.data,DIM)
        return x.astype(float)

    def pack(self, row):
        row = np.ascontiguousarray(row,dtype=np.float32)
        if row.shape != (DIM,) or not np.isfinite(row).all():
            raise ValueError("Invalid output projection")
        packed = ct.create_string_buffer(ROW)
        if self.lib.ggml_quantize_chunk(14,row.ctypes.data,packed,0,1,DIM,None) != ROW:
            raise ValueError("Q6_K encode failed")
        return packed.raw


def fit(train, weights):
    # Solve a regularized pairwise least squares objective around the original projection.
    d = np.concatenate([group[:1]-group[1:] for group in train])
    scale = np.linalg.norm(d,axis=1,keepdims=True).clip(min=1e-9)
    d = d/scale
    residual = np.maximum(0, .08-d@(weights[0]-weights[1]))
    delta = d.T@np.linalg.solve(d@d.T + .15*np.eye(len(d)),residual)
    delta *= min(1.,.4/max(1e-9,np.linalg.norm(delta)))
    return weights + np.stack((delta,-delta))/2


def score(groups,w):
    results = [g@(w[0]-w[1]) for g in groups]
    return {"wins":sum(int((s[0]>s[1:]).sum()) for s in results),
            "pairs":sum(len(s)-1 for s in results),
            "best":sum(int(s[0]>max(s[1:])) for s in results),"events":len(results)}


def run(data,out,server):
    name,expected = next(iter(PAIRS["4b"].items()))
    base = ROOT/"models"/"story"/name
    verify(base,expected)
    out.mkdir(exist_ok=True, parents=True)
    if (out/"experimental.gguf").exists():
        raise ValueError("Select a fresh output folder")
    offset = tensor_offset(base)
    codec = Codec(server)
    sets = [data[k] for k in ("train","test")]
    if any(not groups or any(len(g)<2 or not all(isinstance(s,str) and s.strip() for s in g)
                             for g in groups) for groups in sets):
        raise ValueError("Each example needs a preferred and alternative cut")
    if set(sum(sets[0],[])).intersection(sum(sets[1],[])):
        raise ValueError("Repeated train/test example")
    with encoder(server,base,out) as client:
        ids = []
        for answer in ("Yes","No"):
            token, = client.request("/tokenize",5,{"content":answer,"add_special":False})["tokens"]
            ids.append(token)
        if len(set(ids)) != 2 or not all(0 <= i < 151936 for i in ids):
            raise ValueError("Unexpected vocabulary")
        print("Vocabulary rows",ids,flush=True)
        def encode(text):
            prompt = PROMPT.format(text)
            key = sha256((expected+prompt).encode()).hexdigest()
            file = out/(key+".npy")
            if not file.exists():
                tokens = client.request("/tokenize",10,{"content":prompt,"parse_special":True})["tokens"]
                if len(tokens)>2000 or set(ids).intersection(tokens):
                    raise ValueError("Avoid target tokens in inputs and limit excerpt to 2000 tokens")
                raw = client.request("/v1/embeddings",180,{"input":tokens})["data"][0]["embedding"]
                x = np.asarray(raw,dtype=float)
                if x.shape != (DIM,) or not np.isfinite(x).all() or np.linalg.norm(x)<1e-6:
                    raise ValueError("Invalid Qwen activation")
                np.save(file,x/np.linalg.norm(x))
            return np.load(file,allow_pickle=False)
        train,test = [],[]
        for split,groups in zip((train,test),sets):
            for group in groups:
                split.append(np.stack([encode(text) for text in group]))
                print("Encoded event",len(train)+len(test),flush=True)
    positions = [offset+ROW*t for t in ids]
    with base.open("rb") as f:
        original = []
        for pos in positions:
            f.seek(pos)
            original.append(codec.unpack(f.read(ROW)))
    before = np.stack(original)
    packed = [codec.pack(row) for row in fit(train,before)]
    after = np.stack([codec.unpack(row) for row in packed])
    report = {"base":expected, "token_ids":ids, "tensor":"token_embd.weight",
              "train":[score(train,w) for w in (before,after)],
              "test":[score(test,w) for w in (before,after)],
              "changed_elements":int(np.count_nonzero(before-after))}
    print(report,flush=True)
    (out/"metrics.json").write_text(json.dumps(report,indent=2))
    if shutil.disk_usage(out).free < base.stat().st_size + 2*1024**3:
        raise ValueError("Require 2 GiB of headroom after writing the experimental copy")
    dest = out/"experimental.gguf"
    with base.open("rb") as src, dest.open("xb") as dst:
        shutil.copyfileobj(src,dst,1024**2)
        for pos,row in zip(positions,packed):
            dst.seek(pos)
            dst.write(row)
    with dest.open("rb") as f:
        for pos,row in zip(positions,packed):
            f.seek(pos)
            if f.read(ROW)!=row:
                raise ValueError("Weight copy verification failed")


if __name__ == "__main__":
    data,out,server = map(Path,sys.argv[1:])
    run(json.loads(data.read_text(encoding="utf-8-sig")),out,server)

