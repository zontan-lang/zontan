import hashlib, hmac, sys
def data(n): return bytes((i*37+11)%256 for i in range(n))
out=[]
for n in range(300):
    d=data(n)
    out.append(f"d {n} {hashlib.md5(d).hexdigest()} {hashlib.sha1(d).hexdigest()} {hashlib.sha256(d).hexdigest()} {hashlib.sha384(d).hexdigest()} {hashlib.sha512(d).hexdigest()}")
import base64
for text in ["", "a", "ab", "abc", "abcd", "abcde", "abcdef", "abcdefg", "abcdefgh"]:
    t=text.encode()
    out.append(f"l [{text}] {hashlib.md5(t).hexdigest()} {hashlib.sha1(t).hexdigest()} {hashlib.sha256(t).hexdigest()} {hashlib.sha384(t).hexdigest()} {hashlib.sha512(t).hexdigest()} {hmac.new(t,t,'sha256').hexdigest()} {hmac.new(b'k',t,'sha512').hexdigest()} {t.hex()} {base64.b64encode(t).decode()} {base64.urlsafe_b64encode(t).decode().rstrip('=')}")
for n in range(10):
    d=data(n); out.append(f"t {n} {hashlib.md5(d).hexdigest()} {hashlib.sha256(d).hexdigest()}")
for k in [0,1,7,8,20,63,64,65,127,128,129,200]:
    for m in [0,1,7,55,56,63,64,65,111,112,127,128,200]:
        key=data(k); msg=bytes((i*11+3)%256 for i in range(m))
        out.append(f"h {k} {m} "+" ".join(hmac.new(key,msg,a).hexdigest() for a in ("sha1","sha256","sha384","sha512")))
for ln in [1,20,31,32,33,64,65,100]:
    for it in [1,2,10]:
        out.append(f"p {ln} {it} {hashlib.pbkdf2_hmac('sha256',data(5),data(3),it,ln).hex()}")
out.append(f"p 0 {hashlib.pbkdf2_hmac('sha256',b'',b'',1,7).hex()} {hashlib.pbkdf2_hmac('sha256',data(200),data(300),2,40).hex()}")
got=[l.rstrip("\n") for l in open(sys.argv[1])]
print(len(out),len(got),out==got)
for i,(a,b) in enumerate(zip(out,got)):
    if a!=b: print(i,a[:80],b[:80]); break
