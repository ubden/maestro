import math, struct, wave, sys
sr=44100; dur=15.0; n=int(sr*dur)
# Am - F - C - G, yavas, yumusak pad + seyrek calan cani notalar
chords=[(110.00,220.00,261.63,329.63),(87.31,174.61,220.00,261.63),(130.81,261.63,329.63,392.00),(98.00,196.00,246.94,293.66)]
mel=[659.25,587.33,523.25,587.33,659.25,783.99,659.25,523.25]
seg=dur/4
buf=[0.0]*n
for i in range(n):
    t=i/sr; ci=min(int(t/seg),3); lt=t-ci*seg
    env=min(1,lt/1.6)*min(1,(seg-lt)/1.2+0.35)
    s=0
    for j,f in enumerate(chords[ci]):
        w=0.09 if j==0 else 0.06
        s+=(math.sin(2*math.pi*f*t)+math.sin(2*math.pi*f*1.004*t))*w*0.5
        s+=math.sin(2*math.pi*f*2*t)*0.008
    s*=env*(0.92+0.08*math.sin(2*math.pi*0.25*t))
    step=1.875; k=int(t/step); at=t-k*step
    if k>=1:
        f=mel[k%8]
        a=math.exp(-at*1.6)*min(1,at/0.01)
        s+=(math.sin(2*math.pi*f*t)+0.25*math.sin(2*math.pi*f*2*t)+0.08*math.sin(2*math.pi*f*3*t))*0.09*a
    buf[i]=s
m=max(abs(x) for x in buf); fade=int(sr*2.0)
with wave.open(sys.argv[1],'w') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
    out=bytearray()
    for i,x in enumerate(buf):
        g=min(1,i/(sr*1.5))*min(1,(n-i)/fade)
        out+=struct.pack('<h',int(x/m*0.8*g*32767))
    w.writeframes(bytes(out))
