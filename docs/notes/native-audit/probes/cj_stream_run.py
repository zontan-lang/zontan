import subprocess, hashlib, sys, os
here=os.path.dirname(os.path.abspath(__file__))
bins=sys.argv[1]
def data(n): return bytes((i*37+11)%256 for i in range(n))
patterns = [
 [0,5], [1], [63,1], [64], [65], [1,63], [63,1,64,1,127], [127,1], [128], [129,127,2],
 [10,54,64,128,1], [100,28,128,3,125], [7,7,7,7,7,7,7,7,7,7,7,7,7,7,7,7,7,7,7,7],
 [200,56,8,120,128,5], [3,125,128,1,127,64,63,1], [300,1,1,1,1,1,1], [4096,63,1], [100000,5],
]
bad=0; n=0
for pat in patterns:
    total=sum(pat)
    d=data(total)
    for algo in ["md5","sha1","sha256","sha384","sha512"]:
        exp=f"{algo} {hashlib.new(algo,d).hexdigest()}"
        for binname in ["stream_opt","stream_noopt"]:
            f=subprocess.Popen(["python3","-I",os.path.join(here,"cj_feed.py"),",".join(map(str,pat))],stdout=subprocess.PIPE)
            p=subprocess.run([os.path.join(bins,binname),algo],stdin=f.stdout,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            f.stdout.close(); f.wait()
            n+=1
            got=p.stdout.decode().strip()
            if got!=exp or p.returncode!=0:
                bad+=1; print("DIFF",pat,algo,binname,p.returncode,got[:60],exp[:60],p.stderr[:100])
print("runs",n,"bad",bad)
