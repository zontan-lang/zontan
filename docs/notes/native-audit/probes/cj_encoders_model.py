import base64, sys
B64=set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/-_")
SP=set(" \t\n\r")
def from_hex(t):
    kept=[]
    for c in t:
        if c in SP: continue
        if c not in "0123456789abcdefABCDEF": return None
        kept.append(c)
    if len(kept)%2: return None
    return bytes.fromhex("".join(kept))
def from_b64(t):
    ch=list(t)
    at=len(ch); pad=[]
    while at>0 and (ch[at-1] in SP or ch[at-1]=="="):
        if ch[at-1]=="=" and len(pad)<2: pad.append(at-1)
        at-=1
    kept=[]
    for i,c in enumerate(ch):
        if c in SP or i in pad: continue
        if c=="=": return None
        if c not in B64: return None
        kept.append(c)
    if len(kept)%4==1: return None
    s="".join(kept).replace("-","+").replace("_","/")
    s+="="*(-len(s)%4)
    return base64.b64decode(s)
def counted(r): return 0 if r is None else 1+len(r)
def data(n): return bytes((i*37+11)%256 for i in range(n))
junk=["*","="," ","\n","é","€","😀","-","_","+","/","g","G","0","z","Z","x"]
out=[]
for n in [0,1,2,3,5,8,9,15,16,17,31,32,33,48,49,50,61,62,63,64,65,90]:
    d=data(n)
    for text in [d.hex(), base64.b64encode(d).decode(), base64.urlsafe_b64encode(d).decode().rstrip("="), base64.b64encode(d).decode().replace("=","")]:
        ch=list(text)
        oh=ob=th=tb=0
        def acc(piece):
            global oh,ob,th,tb
            r1=from_hex(piece); r2=from_b64(piece)
            oh+=1 if counted(r1)>0 else 0
            ob+=1 if counted(r2)>0 else 0
            th+=counted(r1); tb+=counted(r2)
        for k in range(len(ch)+1):
            for piece in ["".join(ch[:k]),"".join(ch[k:])]: acc(piece)
        for k in range(len(ch)):
            for j in junk:
                for piece in ["".join(ch[:k])+j+"".join(ch[k+1:]), "".join(ch[:k])+j+"".join(ch[k:])]: acc(piece)
        out.append(f"n={n} len={len(ch)} ok_hex={oh} ok_b64={ob} total_hex={th} total_b64={tb}")
got=[l.rstrip("\n") for l in open(sys.argv[1]) if l.startswith("n=")]
print(len(out),len(got), out==got)
for a,b in zip(out,got):
    if a!=b: print("MODEL",a); print("GOT  ",b); break
